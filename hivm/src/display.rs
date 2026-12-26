//! HIVM display / surface capabilities.
//!
//! The display model is split into two linear capabilities:
//!
//! * [`SurfaceHandle`] names a render-target capability owned by the renderer.
//!   Pixel storage lives in a host-side table addressed by an opaque
//!   `(generation << 8) | slot` handle.  The handle is a **linear** non-copyable
//!   ExtVal (`COPY = false`): every operation consumes the handle and returns
//!   it again, so writes are ordered by data dependence and accidental
//!   duplication/erasure is flagged by the IVM.  Explicit `release` consumes
//!   the handle and bumps the slot generation, so any stale handle fails with
//!   `ERR_STALE_HANDLE`.
//! * [`DisplayHandle`] names the presenter capability.  It does not own
//!   renderer pixels: `present` / `present_async` take a finished surface and
//!   copy it into the presenter's output stream (headless screenshot and/or
//!   minifb window).  `present_async` returns a completion token; `wait_present`
//!   blocks on it (host-side simulation of a completion promise wire).
//!
//! Bulk surface operations are deliberately coarse: `write_span` uploads up to
//! 16 pixels (64 bytes) per extrinsic call so the rasterizer can keep a local
//! Vine framebuffer and avoid per-pixel host calls in its hot loop.

use std::{
  collections::HashMap,
  fs,
  path::{Path, PathBuf},
  sync::{
    Arc, Condvar, Mutex,
    atomic::{AtomicU32, AtomicU64, Ordering},
    mpsc::{self, Sender, SyncSender},
  },
  thread,
};

use anyhow::{Context, Result};
use ivm::{
  host::{
    Host,
    ext::{ExtFn, ExtTyRegister, platform::IO},
  },
  runtime::{
    Runtime,
    ext::{ExtTyCastStatic, ExtVal},
    port::Port,
    wire::Wire,
    word::Word,
  },
};
use ivy::name::Table;
use vine_util::register::Register;

use crate::{
  Window,
  buffer::{BufferHandle, BufferRuntime},
  loading::LoadingScreen,
};

/// Pixel format 0: 0x00RRGGBB (32-bit, top byte ignored).
pub const FORMAT_RGB888: u32 = 0;
pub const MAX_DIMENSION: u32 = 4096;
pub const MAX_SURFACES: usize = 256;

pub const ERR_OK: u32 = 0;
pub const ERR_BAD_HANDLE: u32 = 1;
pub const ERR_STALE_HANDLE: u32 = 2;
pub const ERR_OUT_OF_BOUNDS: u32 = 3;
pub const ERR_BAD_PARAMS: u32 = 4;
pub const ERR_MISMATCH: u32 = 5;
pub const ERR_TAKEN: u32 = 6;
pub const ERR_BAD_TOKEN: u32 = 7;
pub const ERR_IO: u32 = 8;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SurfaceHandle(pub u32);

impl<'ivm> ExtTyRegister<'ivm> for SurfaceHandle {
  type With<'x> = Self;
}

impl<'ivm> ExtTyCastStatic<'ivm> for SurfaceHandle {
  const COPY: bool = false;

  fn into_payload_static(handle: SurfaceHandle) -> Word {
    Word::from_bits((handle.0 as u64) << 3)
  }

  unsafe fn from_payload_static(payload: Word) -> Self {
    Self((payload.bits() >> 3) as u32)
  }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct DisplayHandle(pub u32);

impl<'ivm> ExtTyRegister<'ivm> for DisplayHandle {
  type With<'x> = Self;
}

impl<'ivm> ExtTyCastStatic<'ivm> for DisplayHandle {
  const COPY: bool = false;

  fn into_payload_static(handle: DisplayHandle) -> Word {
    Word::from_bits((handle.0 as u64) << 3)
  }

  unsafe fn from_payload_static(payload: Word) -> Self {
    Self((payload.bits() >> 3) as u32)
  }
}

#[derive(Debug)]
struct SurfaceEntry {
  width: u32,
  height: u32,
  format: u32,
  pixels: Vec<u32>,
}

#[derive(Debug, Default)]
struct SurfaceSlot {
  generation: u32,
  surface: Option<SurfaceEntry>,
}

#[derive(Debug, Default)]
struct SurfaceTable {
  slots: Vec<SurfaceSlot>,
}

fn bump_generation(generation: u32) -> u32 {
  let next = (generation + 1) & 0x00FF_FFFF;
  if next == 0 { 1 } else { next }
}

impl SurfaceTable {
  fn create(&mut self, width: u32, height: u32, format: u32) -> Result<SurfaceHandle, u32> {
    if width == 0 || height == 0 || width > MAX_DIMENSION || height > MAX_DIMENSION {
      return Err(ERR_BAD_PARAMS);
    }
    if format != FORMAT_RGB888 {
      return Err(ERR_BAD_PARAMS);
    }
    let len = (width as usize).checked_mul(height as usize).ok_or(ERR_BAD_PARAMS)?;
    let slot_index = match self.slots.iter().position(|slot| slot.surface.is_none()) {
      Some(index) => index,
      None if self.slots.len() < MAX_SURFACES => {
        self.slots.push(SurfaceSlot::default());
        self.slots.len() - 1
      }
      None => return Err(ERR_BAD_PARAMS),
    };
    let slot = &mut self.slots[slot_index];
    slot.generation = bump_generation(slot.generation);
    slot.surface =
      Some(SurfaceEntry { width, height, format, pixels: vec![0; len] });
    let raw = (slot.generation << 8) | (slot_index as u32);
    Ok(SurfaceHandle(raw))
  }

  fn validate(&self, handle: SurfaceHandle) -> Result<(usize, u32), u32> {
    let raw = handle.0;
    if raw == 0 {
      return Err(ERR_BAD_HANDLE);
    }
    let slot_index = (raw & 0xFF) as usize;
    let generation = raw >> 8;
    let Some(slot) = self.slots.get(slot_index) else {
      return Err(ERR_BAD_HANDLE);
    };
    if slot.generation != generation || generation == 0 {
      return Err(ERR_STALE_HANDLE);
    }
    Ok((slot_index, generation))
  }

  fn entry(&self, handle: SurfaceHandle) -> Result<&SurfaceEntry, u32> {
    let (slot_index, _) = self.validate(handle)?;
    self.slots[slot_index].surface.as_ref().ok_or(ERR_STALE_HANDLE)
  }

  fn entry_mut(&mut self, handle: SurfaceHandle) -> Result<&mut SurfaceEntry, u32> {
    let (slot_index, _) = self.validate(handle)?;
    self.slots[slot_index].surface.as_mut().ok_or(ERR_STALE_HANDLE)
  }

  fn release(&mut self, handle: SurfaceHandle) -> u32 {
    let Ok((slot_index, _)) = self.validate(handle) else {
      return ERR_STALE_HANDLE;
    };
    let slot = &mut self.slots[slot_index];
    slot.surface = None;
    slot.generation = bump_generation(slot.generation);
    ERR_OK
  }
}

#[derive(Debug)]
struct DisplayState {
  width: u32,
  height: u32,
  present_count: u64,
}

#[derive(Debug, Default)]
struct DisplayTable {
  generation: u32,
  state: Option<DisplayState>,
}

impl DisplayTable {
  fn validate(&self, handle: DisplayHandle) -> Result<&DisplayState, u32> {
    let raw = handle.0;
    if raw == 0 {
      return Err(ERR_BAD_HANDLE);
    }
    let slot_index = raw & 0xFF;
    let generation = raw >> 8;
    if slot_index != 0 || self.generation != generation || generation == 0 {
      return Err(ERR_STALE_HANDLE);
    }
    self.state.as_ref().ok_or(ERR_STALE_HANDLE)
  }
}

#[derive(Debug, Default)]
struct Pending {
  state: Mutex<Option<u32>>,
  cv: Condvar,
}

impl Pending {
  fn complete(&self, status: u32) {
    *self.state.lock().unwrap() = Some(status);
    self.cv.notify_all();
  }

  fn wait(&self) -> u32 {
    let mut state = self.state.lock().unwrap();
    while state.is_none() {
      state = self.cv.wait(state).unwrap();
    }
    state.unwrap()
  }
}

#[derive(Debug)]
struct Job {
  frame: Vec<u32>,
  width: u32,
  height: u32,
  pending: Arc<Pending>,
}

#[derive(Debug, Clone)]
pub struct DisplayConfig {
  pub width: usize,
  pub height: usize,
  pub headless: bool,
  pub screenshot: Option<PathBuf>,
  pub window_tx: Option<SyncSender<WindowCommand>>,
  pub max_presents: usize,
}

impl DisplayConfig {
  pub fn new(width: usize, height: usize, headless: bool, screenshot: Option<PathBuf>) -> Self {
    Self { width, height, headless, screenshot, window_tx: None, max_presents: 0 }
  }

  pub fn with_window(mut self, tx: SyncSender<WindowCommand>) -> Self {
    self.window_tx = Some(tx);
    self
  }

  pub fn with_max_presents(mut self, max_presents: usize) -> Self {
    self.max_presents = max_presents;
    self
  }
}

#[derive(Debug)]
pub enum WindowCommand {
  Present { fb: Vec<u32> },
}

struct Shared {
  surfaces: Mutex<SurfaceTable>,
  displays: Mutex<DisplayTable>,
  tokens: Mutex<HashMap<u32, Arc<Pending>>>,
  next_token: AtomicU32,
  next_hop: AtomicU64,
  config: DisplayConfig,
}

impl Shared {
  fn allocate_token(&self) -> u32 {
    loop {
      let id = self.next_token.fetch_add(1, Ordering::Relaxed).wrapping_add(1);
      if id != 0 {
        return id;
      }
    }
  }
}

fn write_screenshot(path: &Path, width: u32, height: u32, pixels: &[u32]) -> std::io::Result<()> {
  let is_ppm = path.extension().and_then(|ext| ext.to_str()) == Some("ppm");
  if is_ppm {
    let mut out = Vec::with_capacity(64 + pixels.len() * 3);
    out.extend_from_slice(format!("P6\n{width} {height}\n255\n").as_bytes());
    for &pixel in pixels {
      out.push(((pixel >> 16) & 0xFF) as u8);
      out.push(((pixel >> 8) & 0xFF) as u8);
      out.push((pixel & 0xFF) as u8);
    }
    fs::write(path, out)
  } else {
    // Uncompressed 24-bit BGR TGA, top-left origin.
    let mut out = Vec::with_capacity(18 + pixels.len() * 3);
    out.extend_from_slice(&[0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
    out.extend_from_slice(&(width as u16).to_le_bytes());
    out.extend_from_slice(&(height as u16).to_le_bytes());
    out.push(24);
    out.push(0x20);
    for &pixel in pixels {
      out.push((pixel & 0xFF) as u8);
      out.push(((pixel >> 8) & 0xFF) as u8);
      out.push(((pixel >> 16) & 0xFF) as u8);
    }
    fs::write(path, out)
  }
}

fn run_job(shared: &Shared, job: Job) {
  let mut status = ERR_OK;
  if let Some(path) = &shared.config.screenshot {
    if let Err(error) = write_screenshot(path, job.width, job.height, &job.frame) {
      eprintln!("hivm: failed to write screenshot {}: {error}", path.display());
      status = ERR_IO;
    }
  }
  if let Some(tx) = &shared.config.window_tx {
    if tx.send(WindowCommand::Present { fb: job.frame }).is_err() {
      eprintln!("hivm: display window closed before present completed");
      status = ERR_IO;
    }
  }
  shared.next_hop.fetch_add(1, Ordering::Relaxed);
  job.pending.complete(status);
}

fn submit_present(
  shared: &Arc<Shared>,
  tx_job: &Sender<Job>,
  display: DisplayHandle,
  surface: SurfaceHandle,
) -> Result<Arc<Pending>, u32> {
  {
    let displays = shared.displays.lock().unwrap();
    displays.validate(display)?;
  }

  let (width, height, frame) = {
    let surfaces = shared.surfaces.lock().unwrap();
    let entry = surfaces.entry(surface)?;
    (entry.width, entry.height, entry.pixels.clone())
  };

  {
    let mut displays = shared.displays.lock().unwrap();
    let state = displays.state.as_mut().ok_or(ERR_STALE_HANDLE)?;
    if state.width != width || state.height != height {
      return Err(ERR_MISMATCH);
    }
    state.present_count += 1;
    if shared.config.max_presents > 0
      && state.present_count > shared.config.max_presents as u64
    {
      return Err(ERR_IO);
    }
  }

  let pending = Arc::new(Pending::default());
  let job = Job { frame, width, height, pending: pending.clone() };
  tx_job.send(job).map_err(|_| ERR_IO)?;
  Ok(pending)
}

pub fn extrinsics<'ivm>(config: DisplayConfig, buffers: &'ivm BufferRuntime) -> impl Register<Host<'ivm>> {
  let shared = Arc::new(Shared {
    surfaces: Mutex::new(SurfaceTable::default()),
    displays: Mutex::new(DisplayTable::default()),
    tokens: Mutex::new(HashMap::new()),
    next_token: AtomicU32::new(0),
    next_hop: AtomicU64::new(0),
    config: config.clone(),
  });

  let (tx_job, rx_job) = mpsc::channel::<Job>();
  {
    let shared = shared.clone();
    thread::spawn(move || {
      while let Ok(job) = rx_job.recv() {
        run_job(&shared, job);
      }
    });
  }

  let s_surface_create = shared.clone();
  let s_surface_release = shared.clone();
  let s_params = shared.clone();
  let s_format = shared.clone();
  let s_clear = shared.clone();
  let s_fill_rect = shared.clone();
  let s_write_span = shared.clone();
  let s_write_buffer = shared.clone();
  let s_read_pixel = shared.clone();
  let s_read_span = shared.clone();
  let s_checksum = shared.clone();
  let s_display_take = shared.clone();
  let s_display_release = shared.clone();
  let s_display_params = shared.clone();
  let s_present = shared.clone();
  let tx_present = tx_job.clone();
  let s_present_async = shared.clone();
  let tx_present_async = tx_job.clone();
  let s_wait_present = shared.clone();

  (
    ExtFn("hivm:surface:create", move |(io, width, height, format): (IO, u32, u32, u32)| {
      let result = s_surface_create.surfaces.lock().unwrap().create(width, height, format);
      (result, io)
    }),
    ExtFn("hivm:surface:release", move |handle: SurfaceHandle| -> u32 {
      s_surface_release.surfaces.lock().unwrap().release(handle)
    }),
    ExtFn("hivm:surface:params", move |handle: SurfaceHandle| -> (u32, SurfaceHandle) {
      let packed = match s_params.surfaces.lock().unwrap().entry(handle) {
        Ok(entry) => (entry.width << 16) | entry.height,
        Err(_) => 0,
      };
      (packed, handle)
    }),
    ExtFn("hivm:surface:format", move |handle: SurfaceHandle| -> (u32, SurfaceHandle) {
      let format = match s_format.surfaces.lock().unwrap().entry(handle) {
        Ok(entry) => entry.format,
        Err(_) => u32::MAX,
      };
      (format, handle)
    }),
    ExtFn("hivm:surface:clear", move |(handle, color): (SurfaceHandle, u32)| -> (u32, SurfaceHandle) {
      let status = match s_clear.surfaces.lock().unwrap().entry_mut(handle) {
        Ok(entry) => {
          entry.pixels.fill(color);
          ERR_OK
        }
        Err(status) => status,
      };
      (status, handle)
    }),
    ExtFn(
      "hivm:surface:fill_rect",
      move |(handle, x, y, width, height, color): (SurfaceHandle, u32, u32, u32, u32, u32)| -> (u32, SurfaceHandle) {
        let status = {
          let mut table = s_fill_rect.surfaces.lock().unwrap();
          match table.entry_mut(handle) {
            Err(status) => status,
            Ok(entry) => {
              if width == 0 || height == 0 {
                ERR_OK
              } else if let (Some(x1), Some(y1)) =
                (x.checked_add(width), y.checked_add(height))
                && x1 <= entry.width && y1 <= entry.height {
                for row in y..y1 {
                  let start = (row * entry.width + x) as usize;
                  entry.pixels[start..start + width as usize].fill(color);
                }
                ERR_OK
              } else {
                ERR_OUT_OF_BOUNDS
              }
            }
          }
        };
        (status, handle)
      },
    ),
    ExtFn(
      "hivm:surface:write_buffer",
      move |(surface, buffer, width, height, format): (SurfaceHandle, BufferHandle, u32, u32, u32)| -> (u32, SurfaceHandle, BufferHandle) {
        let status = if format != FORMAT_RGB888 && format != 1 {
          ERR_BAD_PARAMS
        } else if width == 0 || height == 0 || width > MAX_DIMENSION || height > MAX_DIMENSION {
          ERR_BAD_PARAMS
        } else {
          let words = (width as usize).checked_mul(height as usize);
          match words {
            None => ERR_BAD_PARAMS,
            Some(n) => buffers
              .buffer_words_with(buffer, |src| {
                if src.len() < n {
                  return ERR_BAD_PARAMS;
                }
                let mut table = s_write_buffer.surfaces.lock().unwrap();
                match table.entry_mut(surface) {
                  Err(code) => code,
                  Ok(entry) => {
                    if entry.width != width || entry.height != height {
                      return ERR_BAD_PARAMS;
                    }
                    if format == FORMAT_RGB888 {
                      for i in 0..n {
                        entry.pixels[i] = src[i] & 0x00FF_FFFF;
                      }
                    } else {
                      for i in 0..n {
                        let c = src[i];
                        entry.pixels[i] =
                          ((c & 0xFF) << 16) | (((c >> 8) & 0xFF) << 8) | ((c >> 16) & 0xFF);
                      }
                    }
                    ERR_OK
                  }
                }
              })
              .unwrap_or(ERR_BAD_PARAMS),
          }
        };
        (status, surface, buffer)
      },
    ),
    ExtFn("hivm:surface:read_pixel", move |(handle, x, y): (SurfaceHandle, u32, u32)| -> (u32, SurfaceHandle) {
      let color = match s_read_pixel.surfaces.lock().unwrap().entry(handle) {
        Ok(entry) if x < entry.width && y < entry.height => {
          entry.pixels[(y * entry.width + x) as usize]
        }
        _ => 0,
      };
      (color, handle)
    }),
    ExtFn(
      "hivm:surface:read_span",
      move |(handle, x, y, len): (SurfaceHandle, u32, u32, u32)| -> (Vec<u32>, SurfaceHandle) {
        let mut colors = Vec::new();
        if let Ok(entry) = s_read_span.surfaces.lock().unwrap().entry(handle)
          && y < entry.height
          && x < entry.width
        {
          let count = len.min(entry.width - x) as usize;
          let start = (y * entry.width + x) as usize;
          colors.extend_from_slice(&entry.pixels[start..start + count]);
        }
        (colors, handle)
      },
    ),
    ExtFn("hivm:surface:checksum", move |handle: SurfaceHandle| -> (u32, SurfaceHandle) {
      let hash = match s_checksum.surfaces.lock().unwrap().entry(handle) {
        Ok(entry) => {
          let mut hash = 2166136261u32;
          for &pixel in &entry.pixels {
            hash = (hash ^ pixel).wrapping_mul(16777619);
          }
          hash
        }
        Err(_) => 0,
      };
      (hash, handle)
    }),
    ExtFn(
      "hivm:surface:write_span",
      |host: &mut Host<'ivm>, _: &mut Table| {
        let u32_ty = host.register_ext_ty::<u32>();
        let surface_ty = host.register_ext_ty::<SurfaceHandle>();
        move |rt: &mut Runtime<'ivm, '_>, inputs: [ExtVal<'ivm>; 20], [out_status, out_surface]: [Wire<'ivm>; 2]| {
          let raw = |index: usize| unsafe { ExtVal::from_bits(inputs[index].bits()) };
          let get_u32 = |index: usize| u32_ty.unwrap_static(raw(index)).unwrap_or(u32::MAX);
          let handle = surface_ty.unwrap_static(raw(0));
          let x = get_u32(1);
          let y = get_u32(2);
          let count = get_u32(3);
          let mut colors = [0u32; 16];
          for (i, color) in colors.iter_mut().enumerate() {
            *color = get_u32(4 + i);
          }
          let status = match handle {
            Some(handle) if (1..=16).contains(&count) => {
              let mut table = s_write_span.surfaces.lock().unwrap();
              match table.entry_mut(handle) {
                Ok(entry) => {
                  if let Some(x1) = x.checked_add(count)
                    && x1 <= entry.width
                    && y < entry.height
                  {
                    let start = (y * entry.width + x) as usize;
                    for i in 0..count as usize {
                      entry.pixels[start + i] = colors[i];
                    }
                    ERR_OK
                  } else {
                    ERR_OUT_OF_BOUNDS
                  }
                }
                Err(status) => status,
              }
            }
            Some(_) => ERR_BAD_PARAMS,
            None => ERR_BAD_HANDLE,
          };
          rt.link_wire(out_status, Port::new_ext_val(u32_ty.wrap_static(status)));
          match handle {
            Some(handle) => {
              rt.link_wire(out_surface, Port::new_ext_val(surface_ty.wrap_static(handle)));
            }
            None => {
              // Malformed input: the runtime will have already flagged it; erase the output.
              rt.link_wire(out_surface, Port::ERASE);
            }
          }
        }
      },
    ),
    ExtFn("hivm:display:take", move |io: IO| -> (std::result::Result<DisplayHandle, u32>, IO) {
      let mut displays = s_display_take.displays.lock().unwrap();
      if displays.state.is_some() {
        return (Err(ERR_TAKEN), io);
      }
      displays.generation = bump_generation(displays.generation);
      let handle = DisplayHandle(displays.generation << 8);
      displays.state = Some(DisplayState {
        width: s_display_take.config.width as u32,
        height: s_display_take.config.height as u32,
        present_count: 0,
      });
      (Ok(handle), io)
    }),
    ExtFn("hivm:display:release", move |handle: DisplayHandle| -> u32 {
      let mut displays = s_display_release.displays.lock().unwrap();
      match displays.validate(handle) {
        Ok(_) => {
          displays.state = None;
          displays.generation = bump_generation(displays.generation);
          ERR_OK
        }
        Err(status) => status,
      }
    }),
    ExtFn("hivm:display:params", move |handle: DisplayHandle| -> (u32, DisplayHandle) {
      let packed = match s_display_params.displays.lock().unwrap().validate(handle) {
        Ok(state) => (state.width << 16) | state.height,
        Err(_) => 0,
      };
      (packed, handle)
    }),
    ExtFn(
      "hivm:display:present",
      move |(display, surface): (DisplayHandle, SurfaceHandle)| -> (u32, DisplayHandle, SurfaceHandle) {
        let status = match submit_present(&s_present, &tx_present, display, surface) {
          Ok(pending) => pending.wait(),
          Err(status) => status,
        };
        (status, display, surface)
      },
    ),
    ExtFn(
      "hivm:display:present_async",
      move |(display, surface): (DisplayHandle, SurfaceHandle)| -> (u32, DisplayHandle, SurfaceHandle) {
        let status = match submit_present(&s_present_async, &tx_present_async, display, surface) {
          Ok(pending) => {
            let token = s_present_async.allocate_token();
            s_present_async.tokens.lock().unwrap().insert(token, pending);
            token
          }
          Err(_) => 0,
        };
        (status, display, surface)
      },
    ),
    ExtFn(
      "hivm:display:wait_present",
      move |(display, token): (DisplayHandle, u32)| -> (u32, DisplayHandle) {
        let status = match s_wait_present.displays.lock().unwrap().validate(display) {
          Err(status) => status,
          Ok(_) => match s_wait_present.tokens.lock().unwrap().remove(&token) {
            Some(pending) => pending.wait(),
            None => ERR_BAD_TOKEN,
          },
        };
        (status, display)
      },
    ),
  )
}

/// What the host window loop did for a display update.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum UpdateMode {
  /// A real game `Present` frame was blitted.
  Present,
  /// No game frame has arrived yet; the host loading screen was blitted.
  Loading,
  /// No new game frame and no loading screen (events were polled only).
  Idle,
}

/// Tracks whether the first real game frame has arrived.
///
/// Kept as a pure state machine (independent of `minifb::Window`) so the
/// loading-screen -> game-frame transition is unit-testable and so the loading
/// screen can never overwrite a game frame once presentation has started.
#[derive(Debug, Clone)]
pub struct WindowUpdate {
  loading_enabled: bool,
  presented: bool,
}

impl WindowUpdate {
  pub fn new(loading_enabled: bool) -> Self {
    Self { loading_enabled, presented: false }
  }

  pub fn has_presented(&self) -> bool {
    self.presented
  }

  pub fn mode_for(&mut self, present_available: bool) -> UpdateMode {
    if present_available {
      self.presented = true;
      UpdateMode::Present
    } else if self.loading_enabled && !self.presented {
      UpdateMode::Loading
    } else {
      UpdateMode::Idle
    }
  }
}

pub fn update(
  window: &mut Window,
  rx_command: &mpsc::Receiver<WindowCommand>,
  state: &mut WindowUpdate,
  mut loading: Option<&mut LoadingScreen>,
) -> Result<UpdateMode> {
  // Handle at most one present per call so the caller can poll input between
  // every window update (a backing queue can hold several frames).
  let present = match rx_command.try_recv() {
    Ok(WindowCommand::Present { fb }) => Some(fb),
    Err(_) => None,
  };
  let mode = state.mode_for(present.is_some());
  match present {
    Some(fb) => {
      let (width, height) = (window.width, window.height);
      window.update_with_buffer(&fb, width, height).context("updating window buffer")?;
    }
    None if mode == UpdateMode::Loading => {
      if let Some(loading) = loading.as_deref_mut() {
        if let Some(buffer) = loading.frame(std::time::Instant::now()) {
          let (width, height) = (window.width, window.height);
          window.update_with_buffer(buffer, width, height).context("updating loading screen")?;
        } else {
          // Animation tick unchanged: keep polling OS events at target FPS
          // without re-blitting the loading buffer every loop.
          window.update();
        }
      } else {
        window.update();
      }
    }
    None => {
      // Keep polling OS events while the game loads / computes a frame.
      window.update();
    }
  }
  Ok(mode)
}

#[cfg(test)]
mod tests {
  use super::*;

  #[test]
  fn surface_handle_generation_and_stale_release() {
    let mut table = SurfaceTable::default();
    let first = table.create(8, 8, FORMAT_RGB888).expect("create");
    assert!(table.entry(first).is_ok());
    assert_eq!(table.release(first), ERR_OK);
    assert_eq!(table.entry(first).err(), Some(ERR_STALE_HANDLE));
    let second = table.create(4, 4, FORMAT_RGB888).expect("create again");
    assert_ne!(first, second);
    assert!(table.entry_mut(second).is_ok());
    // A stale handle must not release the newly allocated slot.
    assert_eq!(table.release(first), ERR_STALE_HANDLE);
    assert!(table.entry(second).is_ok());
  }

  #[test]
  fn invalid_surface_parameters() {
    let mut table = SurfaceTable::default();
    assert!(table.create(0, 4, FORMAT_RGB888).is_err());
    assert!(table.create(4, 0, FORMAT_RGB888).is_err());
    assert!(table.create(4, 4, 1).is_err());
  }

  #[test]
  fn window_update_shows_loading_until_first_present() {
    let mut state = WindowUpdate::new(true);
    assert!(!state.has_presented());
    assert_eq!(state.mode_for(false), UpdateMode::Loading);
    assert_eq!(state.mode_for(false), UpdateMode::Loading);
    // First real present retires the loading screen permanently.
    assert_eq!(state.mode_for(true), UpdateMode::Present);
    assert!(state.has_presented());
    assert_eq!(state.mode_for(false), UpdateMode::Idle);
    // Later presents still draw normally; subsequent idle loops stay idle.
    assert_eq!(state.mode_for(true), UpdateMode::Present);
    assert_eq!(state.mode_for(false), UpdateMode::Idle);
  }

  #[test]
  fn window_update_with_loading_disabled_is_idle_until_present() {
    let mut state = WindowUpdate::new(false);
    assert_eq!(state.mode_for(false), UpdateMode::Idle);
    assert!(!state.has_presented());
    assert_eq!(state.mode_for(true), UpdateMode::Present);
    assert_eq!(state.mode_for(false), UpdateMode::Idle);
  }
}
