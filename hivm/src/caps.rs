//! Kernel-minted linear capabilities and IO boundary for HIVM / Vine City.
//!
//! The coarse `&IO` handle is only accepted by the *minting* extrinsics in
//! this module (which are called by the kernel wrapper).  Applications and
//! libraries such as RenderWare only receive scoped linear capabilities:
//!
//! * `Asset` — read-only access to a file under the configured asset root.
//! * `Keyboard` / `Mouse` — device capabilities split from an `Input` grant,
//!   backed by bounded timestamped-event rings.
//! * `Clock` — frame tick + acquire-next-frame source. `next_frame` creates a
//!   pending future and `tick` resolves it by fulfilling the stored output
//!   wire from the interaction net.
//! * `Ring` — generic bounded ring/queue capability used for input and
//!   available to future audio / streaming IO.
//! * `Promise` — generic split linear promise (resolver + awaiter). `await`
//!   leaves its output wire unresolved until `resolve` links the value into
//!   the net; no blocking host loops or Condvars are used.
//!
//! All capability handles are non-copyable (`COPY = false`) `(slot, generation)`
//! ExtVals.  IVM flags accidental duplication/erasure; releasing/consuming a
//! capability bumps the slot generation so stale handles fail safely.

use std::{
  collections::VecDeque,
  fs::{File, OpenOptions},
  io::{Read, Seek, SeekFrom},
  path::{Component, Path, PathBuf},
  sync::{Arc, Mutex},
};

use ivm::{
  host::{
    Host,
    ext::{
      ExtFn, ExtTyRegister,
      common::{Nil, Pair},
      platform::IO,
    },
  },
  runtime::{
    Runtime,
    addr::Addr,
    ext::{ExtTyCastStatic, ExtVal},
    port::Port,
    wire::Wire,
    word::Word,
  },
};
use ivy::name::Table as IvyTable;
use vine_util::register::Register;

use crate::buffer::{BufferHandle, BufferRuntime};

pub const ERR_OK: u32 = 0;
pub const ERR_BAD_HANDLE: u32 = 1;
pub const ERR_STALE: u32 = 2;
pub const ERR_BAD_PARAMS: u32 = 3;
pub const ERR_NOT_FOUND: u32 = 4;
pub const ERR_IO: u32 = 5;
pub const ERR_FULL: u32 = 6;
pub const ERR_EMPTY: u32 = 7;
pub const ERR_DENIED: u32 = 8;
pub const ERR_BOUNDS: u32 = 9;

const MAX_CAPS: usize = 4096;
const MAX_RING_CAPACITY: u32 = 1 << 20;
const MAX_ASSET_READ: u32 = 16 << 20;

fn bump_generation(generation: u16) -> u16 {
  let next = generation.wrapping_add(1);
  if next == 0 { 1 } else { next }
}

fn make_handle(slot: usize, generation: u16) -> u32 {
  ((generation as u32) << 16) | (slot as u32)
}

fn split_handle(raw: u32) -> (usize, u16) {
  ((raw & 0xFFFF) as usize, (raw >> 16) as u16)
}

macro_rules! cap_handle {
  ($name:ident) => {
    #[derive(Debug, Clone, Copy, PartialEq, Eq)]
    pub struct $name(pub u32);

    impl<'ivm> ExtTyRegister<'ivm> for $name {
      type With<'x> = Self;
    }

    impl<'ivm> ExtTyCastStatic<'ivm> for $name {
      // Linear capability: duplication/erasure is flagged by IVM.
      const COPY: bool = false;

      fn into_payload_static(handle: $name) -> Word {
        Word::from_bits((handle.0 as u64) << 3)
      }

      unsafe fn from_payload_static(payload: Word) -> Self {
        Self((payload.bits() >> 3) as u32)
      }
    }
  };
}

cap_handle!(AssetHandle);
cap_handle!(InputHandle);
cap_handle!(KeyboardHandle);
cap_handle!(MouseHandle);
cap_handle!(RingHandle);
cap_handle!(PromiseHandle);
cap_handle!(PromiseResolverHandle);
cap_handle!(PromiseAwaiterHandle);
cap_handle!(ClockHandle);

/// A single slot in a generational capability table.
struct Slot<T> {
  generation: u16,
  value: Option<T>,
}

impl<T> Default for Slot<T> {
  fn default() -> Self {
    Self { generation: 0, value: None }
  }
}

struct SlotTable<T> {
  slots: Vec<Slot<T>>,
}

impl<T> Default for SlotTable<T> {
  fn default() -> Self {
    Self { slots: Vec::new() }
  }
}

impl<T> SlotTable<T> {
  fn insert(&mut self, value: T) -> Result<u32, u32> {
    let index = match self.slots.iter().position(|slot| slot.value.is_none()) {
      Some(index) => index,
      None if self.slots.len() < MAX_CAPS => {
        self.slots.push(Slot::default());
        self.slots.len() - 1
      }
      None => return Err(ERR_BAD_PARAMS),
    };
    let slot = &mut self.slots[index];
    slot.generation = bump_generation(slot.generation);
    slot.value = Some(value);
    Ok(make_handle(index, slot.generation))
  }

  fn lookup(&self, raw: u32) -> Result<usize, u32> {
    if raw == 0 {
      return Err(ERR_BAD_HANDLE);
    }
    let (index, generation) = split_handle(raw);
    let Some(slot) = self.slots.get(index) else {
      return Err(ERR_BAD_HANDLE);
    };
    if generation == 0 || slot.generation != generation {
      return Err(ERR_STALE);
    }
    if slot.value.is_none() {
      return Err(ERR_STALE);
    }
    Ok(index)
  }

  fn get(&self, raw: u32) -> Result<&T, u32> {
    let index = self.lookup(raw)?;
    Ok(self.slots[index].value.as_ref().unwrap())
  }

  fn get_mut(&mut self, raw: u32) -> Result<&mut T, u32> {
    let index = self.lookup(raw)?;
    Ok(self.slots[index].value.as_mut().unwrap())
  }

  fn take(&mut self, raw: u32) -> Result<T, u32> {
    let index = self.lookup(raw)?;
    let slot = &mut self.slots[index];
    let value = slot.value.take().unwrap();
    slot.generation = bump_generation(slot.generation);
    Ok(value)
  }

  fn remove(&mut self, raw: u32) -> Result<(), u32> {
    let index = self.lookup(raw)?;
    let slot = &mut self.slots[index];
    slot.value = None;
    slot.generation = bump_generation(slot.generation);
    Ok(())
  }
}

/// Generic bounded FIFO ring / bounded queue.
///
/// The storage is a fixed-capacity circular buffer; pushing when full either
/// rejects the item (`overwrite == false`) or evicts the oldest item
/// (`overwrite == true`). Both cases count as an overrun so callers can
/// observe dropped input/IO. This is the single abstraction used by the input
/// device rings and exposed as the generic `Ring` capability for future IO
/// (audio, asset streams, etc.).
#[derive(Debug, Clone)]
pub struct Ring<T> {
  buf: Vec<Option<T>>,
  head: usize,
  len: usize,
  overwrite: bool,
  pushed: u64,
  popped: u64,
  overruns: u64,
  dropped: u64,
}

impl<T> Ring<T> {
  pub fn with_capacity(capacity: u32, overwrite: bool) -> Result<Self, u32> {
    if capacity == 0 || capacity > MAX_RING_CAPACITY {
      return Err(ERR_BAD_PARAMS);
    }
    let mut buf = Vec::with_capacity(capacity as usize);
    for _ in 0..capacity {
      buf.push(None);
    }
    Ok(Self { buf, head: 0, len: 0, overwrite, pushed: 0, popped: 0, overruns: 0, dropped: 0 })
  }

  pub fn capacity(&self) -> usize {
    self.buf.len()
  }

  pub fn len(&self) -> usize {
    self.len
  }

  pub fn is_empty(&self) -> bool {
    self.len == 0
  }

  pub fn is_full(&self) -> bool {
    self.len == self.buf.len()
  }

  pub fn overruns(&self) -> u64 {
    self.overruns
  }

  pub fn dropped(&self) -> u64 {
    self.dropped
  }

  fn tail(&self) -> usize {
    (self.head + self.len) % self.buf.len()
  }

  /// Account for events dropped before they could reach a device ring.
  pub fn note_dropped(&mut self, count: u64) {
    self.overruns = self.overruns.saturating_add(count);
    self.dropped = self.dropped.saturating_add(count);
  }

  /// Push at the back. Returns `Err(ERR_FULL)` if full and not overwriting;
  /// if overwriting, evicts the oldest element and returns `Ok(Some(evicted))`.
  pub fn push(&mut self, value: T) -> Result<Option<T>, u32> {
    let mut evicted = None;
    if self.is_full() {
      self.overruns += 1;
      if !self.overwrite {
        return Err(ERR_FULL);
      }
      let old = self.buf[self.head].take();
      debug_assert!(old.is_some());
      self.head = (self.head + 1) % self.buf.len();
      self.len -= 1;
      self.dropped += 1;
      evicted = old;
    }
    let tail = self.tail();
    self.buf[tail] = Some(value);
    self.len += 1;
    self.pushed += 1;
    Ok(evicted)
  }

  /// Pop the oldest element (FIFO).
  pub fn pop(&mut self) -> Option<T> {
    if self.len == 0 {
      return None;
    }
    let value = self.buf[self.head].take();
    self.head = (self.head + 1) % self.buf.len();
    self.len -= 1;
    self.popped += 1;
    value
  }
}

struct AssetState {
  file: File,
  len: u32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct InputEvent {
  timestamp: u32,
  kind: u32,
  code: u32,
  value: u32,
}

struct DeviceState {
  ring: Ring<InputEvent>,
}

/// Bounded host/OS input queue feeding the linear `Keyboard`/`Mouse`
/// capabilities.
///
/// The platform window loop pushes real key/mouse events here; the caps
/// extrinsic handlers drain the queue into the active device rings on the
/// next pop/stat call.  This preserves the existing linear-capability model:
/// host code never stores raw capability handles, and all events still flow
/// through the same bounded `Ring<InputEvent>` with overrun/dropped counters.
#[derive(Debug, Clone, Default)]
pub struct InputFeed {
  inner: Arc<Mutex<InputFeedState>>,
}

#[derive(Debug, Default)]
struct InputFeedState {
  keyboard: VecDeque<InputEvent>,
  mouse: VecDeque<InputEvent>,
  keyboard_dropped: u64,
  mouse_dropped: u64,
}

const MAX_FEED_EVENTS: usize = 65536;

impl InputFeed {
  pub fn new() -> Self {
    Self::default()
  }

  /// Enqueue a keyboard event: `kind` 1 = key, `value` 1 = down / 0 = up.
  pub fn push_keyboard(&self, timestamp: u32, kind: u32, code: u32, value: u32) {
    let mut state = self.inner.lock().unwrap();
    if state.keyboard.len() >= MAX_FEED_EVENTS {
      state.keyboard.pop_front();
      state.keyboard_dropped = state.keyboard_dropped.saturating_add(1);
    }
    state.keyboard.push_back(InputEvent { timestamp, kind, code, value });
  }

  /// Enqueue a mouse event: kind 1 = move (`code` x, `value` y),
  /// kind 2 = button (`code` button, `value` down), kind 3 = wheel delta.
  pub fn push_mouse(&self, timestamp: u32, kind: u32, code: u32, value: u32) {
    let mut state = self.inner.lock().unwrap();
    if state.mouse.len() >= MAX_FEED_EVENTS {
      state.mouse.pop_front();
      state.mouse_dropped = state.mouse_dropped.saturating_add(1);
    }
    state.mouse.push_back(InputEvent { timestamp, kind, code, value });
  }

  fn take_keyboard(&self) -> (Vec<InputEvent>, u64) {
    let mut state = self.inner.lock().unwrap();
    let events = state.keyboard.drain(..).collect();
    let dropped = std::mem::take(&mut state.keyboard_dropped);
    (events, dropped)
  }

  fn take_mouse(&self) -> (Vec<InputEvent>, u64) {
    let mut state = self.inner.lock().unwrap();
    let events = state.mouse.drain(..).collect();
    let dropped = std::mem::take(&mut state.mouse_dropped);
    (events, dropped)
  }
}

struct CellState {
  resolved: Option<u32>,
  waiter: Option<Addr>,
}

#[derive(Clone, Copy)]
enum PromiseRole {
  Root { cell: usize },
  Resolver { cell: usize },
  Awaiter { cell: usize },
}

struct ClockState {
  frame: u32,
  pending: Vec<(u32, usize)>, // (target frame, cell id)
}

struct CapsTable {
  assets: SlotTable<AssetState>,
  rings: SlotTable<Ring<u32>>,
  inputs: SlotTable<()>,
  keyboards: SlotTable<DeviceState>,
  mouses: SlotTable<DeviceState>,
  feed: InputFeed,
  promise_slots: SlotTable<PromiseRole>,
  cells: Vec<CellState>,
  clocks: SlotTable<ClockState>,
}

impl Default for CapsTable {
  fn default() -> Self {
    Self {
      assets: SlotTable::default(),
      rings: SlotTable::default(),
      inputs: SlotTable::default(),
      keyboards: SlotTable::default(),
      mouses: SlotTable::default(),
      feed: InputFeed::new(),
      promise_slots: SlotTable::default(),
      cells: Vec::new(),
      clocks: SlotTable::default(),
    }
  }
}

impl CapsTable {
  fn new_cell(&mut self) -> Result<usize, u32> {
    if self.cells.len() >= MAX_CAPS {
      return Err(ERR_BAD_PARAMS);
    }
    let id = self.cells.len();
    self.cells.push(CellState { resolved: None, waiter: None });
    Ok(id)
  }

  fn ensure_root_clean(path: &str) -> Result<PathBuf, u32> {
    let root = match std::env::var_os("VINE_ASSET_ROOT") {
      Some(root) => PathBuf::from(root),
      None => {
        let cwd = std::env::current_dir().map_err(|_| ERR_IO)?;
        let candidate = cwd.join("vine-city/references/gtavc");
        if candidate.exists() {
          candidate
        } else {
          cwd.join("../vine-city/references/gtavc")
        }
      }
    };
    let root = root.canonicalize().map_err(|_| ERR_IO)?;
    let rel = Path::new(path);
    if rel.is_absolute() {
      return Err(ERR_DENIED);
    }
    // Reject lexical `..` / root components even before canonicalization so
    // symlink traversal cannot be smuggled through an unusual spelling.
    for component in rel.components() {
      match component {
        Component::Normal(_) | Component::CurDir => {}
        Component::ParentDir | Component::RootDir | Component::Prefix(_) => {
          return Err(ERR_DENIED)
        }
      }
    }
    let candidate = root.join(rel);
    let canonical = candidate.canonicalize().map_err(|_| ERR_NOT_FOUND)?;
    if !canonical.starts_with(&root) {
      return Err(ERR_DENIED);
    }
    Ok(canonical)
  }

  fn asset_open(&mut self, path: &str) -> Result<u32, u32> {
    let canonical = Self::ensure_root_clean(path)?;
    let metadata = std::fs::metadata(&canonical).map_err(|_| ERR_NOT_FOUND)?;
    if !metadata.is_file() {
      return Err(ERR_IO);
    }
    let len = u32::try_from(metadata.len()).map_err(|_| ERR_IO)?;
    let file = OpenOptions::new().read(true).open(&canonical).map_err(|_| ERR_IO)?;
    self.assets.insert(AssetState { file, len })
  }

  fn asset_len(&self, handle: u32) -> Result<u32, u32> {
    self.assets.get(handle).map(|asset| asset.len)
  }

  fn asset_read(
    &mut self,
    handle: u32,
    offset: u32,
    len: u32,
  ) -> Result<Vec<u32>, u32> {
    if len > MAX_ASSET_READ {
      return Err(ERR_BAD_PARAMS);
    }
    let asset = self.assets.get_mut(handle)?;
    let end = offset.checked_add(len).ok_or(ERR_BAD_PARAMS)?;
    if end > asset.len {
      return Err(ERR_BAD_PARAMS);
    }
    asset.file.seek(SeekFrom::Start(offset as u64)).map_err(|_| ERR_IO)?;
    let mut bytes = vec![0u8; len as usize];
    asset.file.read_exact(&mut bytes).map_err(|_| ERR_IO)?;
    Ok(bytes.into_iter().map(u32::from).collect())
  }

  fn asset_release(&mut self, handle: u32) -> u32 {
    match self.assets.remove(handle) {
      Ok(()) => ERR_OK,
      Err(code) => code,
    }
  }

  fn map_buffer_error(code: u32) -> u32 {
    match code {
      crate::buffer::ERR_INVALID => ERR_BAD_HANDLE,
      crate::buffer::ERR_BOUNDS => ERR_BOUNDS,
      crate::buffer::ERR_LEN => ERR_BAD_PARAMS,
      crate::buffer::ERR_IO => ERR_IO,
      crate::buffer::ERR_STALE => ERR_STALE,
      other => other,
    }
  }

  /// Direct Asset -> Buffer byte copy: reads `len` bytes at `byte_off` from the
  /// open asset into the owned linear Buffer's backing words starting at word
  /// offset `word_off`, little-endian byte packed with no List/repack staging.
  fn asset_read_into_buffer(
    &mut self,
    handle: u32,
    byte_off: u32,
    len: u32,
    buffers: Option<&BufferRuntime>,
    buf: BufferHandle,
    word_off: u32,
  ) -> Result<(), u32> {
    let buffers = buffers.ok_or(ERR_BAD_PARAMS)?;
    let asset = self.assets.get_mut(handle)?;
    let end = byte_off.checked_add(len).ok_or(ERR_BAD_PARAMS)?;
    if end > asset.len {
      return Err(ERR_BAD_PARAMS);
    }
    let dst_byte_off = word_off.checked_mul(4).ok_or(ERR_BOUNDS)?;
    let result = buffers.write_bytes_with(buf, dst_byte_off, len, |slice| {
      if slice.is_empty() {
        return Ok(());
      }
      asset.file.seek(SeekFrom::Start(byte_off as u64)).map_err(|_| crate::buffer::ERR_IO)?;
      asset.file.read_exact(slice).map_err(|_| crate::buffer::ERR_IO)?;
      Ok(())
    });
    result.map_err(Self::map_buffer_error)
  }

  fn ring_create(&mut self, capacity: u32, overwrite: u32) -> Result<u32, u32> {
    if overwrite > 1 {
      return Err(ERR_BAD_PARAMS);
    }
    let ring = Ring::<u32>::with_capacity(capacity, overwrite != 0)?;
    self.rings.insert(ring)
  }

  fn ring_push(&mut self, handle: u32, value: u32) -> Result<(), u32> {
    let ring = self.rings.get_mut(handle)?;
    ring.push(value).map(|_| ())
  }

  fn ring_pop(&mut self, handle: u32) -> Result<u32, u32> {
    let ring = self.rings.get_mut(handle)?;
    ring.pop().ok_or(ERR_EMPTY)
  }

  fn ring_stat(&self, handle: u32, which: u32) -> Result<u32, u32> {
    let ring = self.rings.get(handle)?;
    let value = match which {
      0 => ring.len() as u32,
      1 => ring.capacity() as u32,
      2 => ring.overruns().min(u32::MAX as u64) as u32,
      3 => ring.dropped().min(u32::MAX as u64) as u32,
      _ => return Err(ERR_BAD_PARAMS),
    };
    Ok(value)
  }

  fn input_take(&mut self) -> Result<u32, u32> {
    self.inputs.insert(())
  }

  fn input_split(&mut self, handle: u32, capacity: u32) -> Result<(u32, u32), u32> {
    self.inputs.take(handle)?;
    if capacity == 0 || capacity > MAX_RING_CAPACITY {
      return Err(ERR_BAD_PARAMS);
    }
    let keyboard = self
      .keyboards
      .insert(DeviceState { ring: Ring::with_capacity(capacity, true)? })?;
    let mouse = self
      .mouses
      .insert(DeviceState { ring: Ring::with_capacity(capacity, true)? })?;
    self.drain_keyboard_feed();
    self.drain_mouse_feed();
    Ok((keyboard, mouse))
  }

  fn drain_keyboard_feed(&mut self) {
    if !self.keyboards.slots.iter().any(|slot| slot.value.is_some()) {
      return;
    }
    let (events, dropped) = self.feed.take_keyboard();
    if events.is_empty() && dropped == 0 {
      return;
    }
    for slot in self.keyboards.slots.iter_mut() {
      if let Some(device) = &mut slot.value {
        for &event in &events {
          let _ = device.ring.push(event);
        }
        device.ring.note_dropped(dropped);
      }
    }
  }

  fn drain_mouse_feed(&mut self) {
    if !self.mouses.slots.iter().any(|slot| slot.value.is_some()) {
      return;
    }
    let (events, dropped) = self.feed.take_mouse();
    if events.is_empty() && dropped == 0 {
      return;
    }
    for slot in self.mouses.slots.iter_mut() {
      if let Some(device) = &mut slot.value {
        for &event in &events {
          let _ = device.ring.push(event);
        }
        device.ring.note_dropped(dropped);
      }
    }
  }

  fn device_inject(
    table: &mut SlotTable<DeviceState>,
    handle: u32,
    event: InputEvent,
  ) -> Result<(), u32> {
    table.get_mut(handle)?.ring.push(event).map(|_| ())
  }

  fn device_pop(
    table: &mut SlotTable<DeviceState>,
    handle: u32,
  ) -> Result<Vec<u32>, u32> {
    let event = table.get_mut(handle)?.ring.pop().ok_or(ERR_EMPTY)?;
    Ok(vec![event.timestamp, event.kind, event.code, event.value])
  }

  fn device_stat(
    table: &SlotTable<DeviceState>,
    handle: u32,
    which: u32,
  ) -> Result<u32, u32> {
    let ring = &table.get(handle)?.ring;
    let value = match which {
      0 => ring.len() as u32,
      1 => ring.capacity() as u32,
      2 => ring.overruns().min(u32::MAX as u64) as u32,
      3 => ring.dropped().min(u32::MAX as u64) as u32,
      _ => return Err(ERR_BAD_PARAMS),
    };
    Ok(value)
  }

  fn clock_take(&mut self) -> Result<u32, u32> {
    self.clocks.insert(ClockState { frame: 0, pending: Vec::new() })
  }

  fn clock_release(&mut self, handle: u32) -> u32 {
    match self.clocks.remove(handle) {
      Ok(()) => ERR_OK,
      Err(code) => code,
    }
  }

  fn clock_frame(&self, handle: u32) -> Result<u32, u32> {
    Ok(self.clocks.get(handle)?.frame)
  }

  fn clock_next_frame(&mut self, handle: u32) -> Result<u32, u32> {
    // Validate the clock handle while mutably borrowing its state.
    let frame = {
      let clock = self.clocks.get(handle)?;
      clock.frame
    };
    let cell = self.new_cell()?;
    let awaiter = self.promise_slots.insert(PromiseRole::Awaiter { cell })?;
    let clock = self.clocks.get_mut(handle)?;
    clock.pending.push((frame.wrapping_add(1), cell));
    Ok(awaiter)
  }

  fn clock_tick(&mut self, handle: u32) -> Result<(u32, Vec<Addr>), u32> {
    let clock = self.clocks.get_mut(handle)?;
    clock.frame = clock.frame.wrapping_add(1);
    let frame = clock.frame;
    let mut keep = Vec::new();
    let mut ready_cells = Vec::new();
    for (target, cell) in clock.pending.drain(..) {
      if target <= frame {
        ready_cells.push(cell);
      } else {
        keep.push((target, cell));
      }
    }
    clock.pending = keep;
    let mut waiters = Vec::new();
    for cell_id in ready_cells {
      if let Some(waiter) = self.resolve_cell(cell_id, frame) {
        waiters.push(waiter);
      }
    }
    Ok((frame, waiters))
  }

  fn resolve_cell(&mut self, cell_id: usize, value: u32) -> Option<Addr> {
    let cell = self.cells.get_mut(cell_id)?;
    if cell.resolved.is_some() {
      return None;
    }
    cell.resolved = Some(value);
    cell.waiter.take()
  }

  fn promise_new(&mut self) -> Result<u32, u32> {
    let cell = self.new_cell()?;
    self.promise_slots.insert(PromiseRole::Root { cell })
  }

  fn promise_split(&mut self, handle: u32) -> Result<(u32, u32), u32> {
    let role = self.promise_slots.take(handle)?;
    let PromiseRole::Root { cell } = role else {
      return Err(ERR_BAD_HANDLE);
    };
    let resolver = self.promise_slots.insert(PromiseRole::Resolver { cell })?;
    let awaiter = self.promise_slots.insert(PromiseRole::Awaiter { cell })?;
    Ok((resolver, awaiter))
  }

  fn promise_release(&mut self, handle: u32) -> u32 {
    match self.promise_slots.remove(handle) {
      Ok(()) => ERR_OK,
      Err(code) => code,
    }
  }

  fn resolver_resolve(&mut self, handle: u32, value: u32) -> Result<Option<Addr>, u32> {
    let role = self.promise_slots.take(handle)?;
    let PromiseRole::Resolver { cell } = role else {
      return Err(ERR_BAD_HANDLE);
    };
    if self.cells.get(cell).is_none_or(|cell| cell.resolved.is_some()) {
      return Err(ERR_STALE);
    }
    Ok(self.resolve_cell(cell, value))
  }

  /// Consume the awaiter and either return an already-resolved value or
  /// register `waiter` as the unresolved output wire of the net.
  fn awaiter_await(&mut self, handle: u32, waiter: Addr) -> Result<Option<u32>, u32> {
    let role = self.promise_slots.take(handle)?;
    let PromiseRole::Awaiter { cell } = role else {
      return Err(ERR_BAD_HANDLE);
    };
    let Some(cell) = self.cells.get_mut(cell) else {
      return Err(ERR_STALE);
    };
    if let Some(value) = cell.resolved {
      return Ok(Some(value));
    }
    if cell.waiter.is_some() {
      return Err(ERR_BAD_HANDLE);
    }
    cell.waiter = Some(waiter);
    Ok(None)
  }
}

type Shared = Arc<Mutex<CapsTable>>;

fn encode_result_u32<'ivm>(
  rt: &mut Runtime<'ivm, '_>,
  pair: ivm::runtime::ext::ExtTy<'ivm, Pair<'ivm>>,
  u32_ty: ivm::runtime::ext::ExtTy<'ivm, u32>,
  result: Result<u32, u32>,
) -> ExtVal<'ivm> {
  let (tag, value) = match result {
    Ok(value) => (1u32, u32_ty.wrap_static(value)),
    Err(code) => (0u32, u32_ty.wrap_static(code)),
  };
  pair.wrap(rt, Pair(u32_ty.wrap_static(tag), value))
}

fn encode_result_unit<'ivm>(
  rt: &mut Runtime<'ivm, '_>,
  pair: ivm::runtime::ext::ExtTy<'ivm, Pair<'ivm>>,
  u32_ty: ivm::runtime::ext::ExtTy<'ivm, u32>,
  nil_ty: ivm::runtime::ext::ExtTy<'ivm, Nil>,
  result: Result<(), u32>,
) -> ExtVal<'ivm> {
  let (tag, value) = match result {
    Ok(()) => (1u32, nil_ty.wrap_static(Nil)),
    Err(code) => (0u32, u32_ty.wrap_static(code)),
  };
  pair.wrap(rt, Pair(u32_ty.wrap_static(tag), value))
}

fn link_waiter<'ivm>(
  rt: &mut Runtime<'ivm, '_>,
  waiter: Addr,
  value: ExtVal<'ivm>,
) {
  let wire = unsafe { Wire::from_addr(waiter) };
  rt.link_wire(wire, Port::new_ext_val(value));
}

pub fn extrinsics<'ivm>() -> impl Register<Host<'ivm>> {
  extrinsics_with_feed_and_optional_buffers(InputFeed::new(), None)
}

/// Build the capabilities extrinsics with an explicit host/OS input feed
/// (used by the real window loop; tests use a private default feed).
pub fn extrinsics_with_feed<'ivm>(feed: InputFeed) -> impl Register<Host<'ivm>> {
  extrinsics_with_feed_and_optional_buffers(feed, None)
}

/// Capability extrinsics with the shared linear-memory runtime attached so
/// `Asset::read_into_buffer` can read host asset bytes directly into Buffer
/// backing words.
pub fn extrinsics_with_buffers<'ivm>(buffers: &'ivm BufferRuntime) -> impl Register<Host<'ivm>> {
  extrinsics_with_feed_and_optional_buffers(InputFeed::new(), Some(buffers))
}

/// Capability extrinsics with both the explicit input feed (window loop) and
/// the shared linear-memory runtime (direct Asset -> Buffer reads).
pub fn extrinsics_with_feed_and_buffers<'ivm>(
  feed: InputFeed,
  buffers: &'ivm BufferRuntime,
) -> impl Register<Host<'ivm>> {
  extrinsics_with_feed_and_optional_buffers(feed, Some(buffers))
}

fn extrinsics_with_feed_and_optional_buffers<'ivm>(
  feed: InputFeed,
  buffers: Option<&'ivm BufferRuntime>,
) -> impl Register<Host<'ivm>> {
  let caps: Shared = Arc::new(Mutex::new(CapsTable { feed, ..Default::default() }));

  macro_rules! shared {
    ($name:ident) => {
      let $name = caps.clone();
    };
  }

  shared!(s_asset_open);
  shared!(s_asset_len);
  shared!(s_asset_read);
  shared!(s_asset_read_into_buffer);
  shared!(s_asset_release);
  shared!(s_input_take);
  shared!(s_input_split);
  shared!(s_input_release);
  shared!(s_keyboard_inject);
  shared!(s_keyboard_pop);
  shared!(s_keyboard_len);
  shared!(s_keyboard_capacity);
  shared!(s_keyboard_overruns);
  shared!(s_keyboard_dropped);
  shared!(s_keyboard_release);
  shared!(s_mouse_inject);
  shared!(s_mouse_pop);
  shared!(s_mouse_len);
  shared!(s_mouse_capacity);
  shared!(s_mouse_overruns);
  shared!(s_mouse_dropped);
  shared!(s_mouse_release);
  shared!(s_ring_create);
  shared!(s_ring_push);
  shared!(s_ring_pop);
  shared!(s_ring_len);
  shared!(s_ring_capacity);
  shared!(s_ring_overruns);
  shared!(s_ring_dropped);
  shared!(s_ring_release);
  shared!(s_clock_take);
  shared!(s_clock_release);
  shared!(s_clock_frame);
  shared!(s_clock_next_frame);
  shared!(s_clock_tick);
  shared!(s_promise_new);
  shared!(s_promise_split);
  shared!(s_promise_release);
  shared!(s_resolver_resolve);
  shared!(s_awaiter_await);
  shared!(s_awaiter_release);
  shared!(s_resolver_release);

  (
    ExtFn("hivm:caps:asset:open", move |(io, path): (IO, String)| -> (Result<AssetHandle, u32>, IO) {
      let result = s_asset_open.lock().unwrap().asset_open(&path).map(AssetHandle);
      (result, io)
    }),
    ExtFn(
      "hivm:caps:asset:len",
      move |handle: AssetHandle| -> (Result<u32, u32>, AssetHandle) {
        let result = s_asset_len.lock().unwrap().asset_len(handle.0);
        (result, handle)
      },
    ),
    ExtFn(
      "hivm:caps:asset:read",
      move |(handle, offset, len): (AssetHandle, u32, u32)| -> (Result<Vec<u32>, u32>, AssetHandle) {
        let result = s_asset_read.lock().unwrap().asset_read(handle.0, offset, len);
        (result, handle)
      },
    ),
    ExtFn(
      "hivm:caps:asset:read_into_buffer",
      move |(handle, byte_off, len, buf, word_off): (AssetHandle, u32, u32, BufferHandle, u32)| -> (
        Result<Nil, u32>,
        AssetHandle,
        BufferHandle,
      ) {
        let result = s_asset_read_into_buffer.lock().unwrap().asset_read_into_buffer(
          handle.0,
          byte_off,
          len,
          buffers,
          buf,
          word_off,
        );
        (result.map(|()| Nil), handle, buf)
      },
    ),
    ExtFn("hivm:caps:asset:release", move |handle: AssetHandle| -> u32 {
      s_asset_release.lock().unwrap().asset_release(handle.0)
    }),
    ExtFn("hivm:caps:input:take", move |io: IO| -> (Result<InputHandle, u32>, IO) {
      let result = s_input_take.lock().unwrap().input_take().map(InputHandle);
      (result, io)
    }),
    ExtFn(
      "hivm:caps:input:split",
      move |(handle, capacity): (InputHandle, u32)| -> (
        Result<KeyboardHandle, u32>,
        Result<MouseHandle, u32>,
      ) {
        let input_result = s_input_split.lock().unwrap().input_split(handle.0, capacity);
        match input_result {
          Ok((keyboard, mouse)) => (
            Ok(KeyboardHandle(keyboard)),
            Ok(MouseHandle(mouse)),
          ),
          Err(code) => (Err(code), Err(code)),
        }
      },
    ),
    ExtFn("hivm:caps:input:release", move |handle: InputHandle| -> u32 {
      match s_input_release.lock().unwrap().inputs.remove(handle.0) {
        Ok(()) => ERR_OK,
        Err(code) => code,
      }
    }),
    ExtFn(
      "hivm:caps:keyboard:inject",
      move |(handle, timestamp, kind, code, value): (KeyboardHandle, u32, u32, u32, u32)| -> (
        Result<Nil, u32>,
        KeyboardHandle,
      ) {
        let event = InputEvent { timestamp, kind, code, value };
        let status = {
          let mut caps = s_keyboard_inject.lock().unwrap();
          CapsTable::device_inject(&mut caps.keyboards, handle.0, event)
        };
        (status.map(|()| Nil), handle)
      },
    ),
    ExtFn("hivm:caps:keyboard:pop", move |handle: KeyboardHandle| -> (Result<Vec<u32>, u32>, KeyboardHandle) {
      let result = {
        let mut caps = s_keyboard_pop.lock().unwrap();
        caps.drain_keyboard_feed();
        CapsTable::device_pop(&mut caps.keyboards, handle.0)
      };
      (result, handle)
    }),
    ExtFn("hivm:caps:keyboard:len", move |handle: KeyboardHandle| -> (Result<u32, u32>, KeyboardHandle) {
      let result = {
        let mut caps = s_keyboard_len.lock().unwrap();
        caps.drain_keyboard_feed();
        CapsTable::device_stat(&caps.keyboards, handle.0, 0)
      };
      (result, handle)
    }),
    ExtFn("hivm:caps:keyboard:capacity", move |handle: KeyboardHandle| -> (Result<u32, u32>, KeyboardHandle) {
      let result = {
        let caps = s_keyboard_capacity.lock().unwrap();
        CapsTable::device_stat(&caps.keyboards, handle.0, 1)
      };
      (result, handle)
    }),
    ExtFn("hivm:caps:keyboard:overruns", move |handle: KeyboardHandle| -> (Result<u32, u32>, KeyboardHandle) {
      let result = {
        let mut caps = s_keyboard_overruns.lock().unwrap();
        caps.drain_keyboard_feed();
        CapsTable::device_stat(&caps.keyboards, handle.0, 2)
      };
      (result, handle)
    }),
    ExtFn("hivm:caps:keyboard:dropped", move |handle: KeyboardHandle| -> (Result<u32, u32>, KeyboardHandle) {
      let result = {
        let mut caps = s_keyboard_dropped.lock().unwrap();
        caps.drain_keyboard_feed();
        CapsTable::device_stat(&caps.keyboards, handle.0, 3)
      };
      (result, handle)
    }),
    ExtFn("hivm:caps:keyboard:release", move |handle: KeyboardHandle| -> u32 {
      match s_keyboard_release.lock().unwrap().keyboards.remove(handle.0) {
        Ok(()) => ERR_OK,
        Err(code) => code,
      }
    }),
    ExtFn(
      "hivm:caps:mouse:inject",
      move |(handle, timestamp, kind, code, value): (MouseHandle, u32, u32, u32, u32)| -> (
        Result<Nil, u32>,
        MouseHandle,
      ) {
        let event = InputEvent { timestamp, kind, code, value };
        let status = {
          let mut caps = s_mouse_inject.lock().unwrap();
          CapsTable::device_inject(&mut caps.mouses, handle.0, event)
        };
        (status.map(|()| Nil), handle)
      },
    ),
    ExtFn("hivm:caps:mouse:pop", move |handle: MouseHandle| -> (Result<Vec<u32>, u32>, MouseHandle) {
      let result = {
        let mut caps = s_mouse_pop.lock().unwrap();
        caps.drain_mouse_feed();
        CapsTable::device_pop(&mut caps.mouses, handle.0)
      };
      (result, handle)
    }),
    ExtFn("hivm:caps:mouse:len", move |handle: MouseHandle| -> (Result<u32, u32>, MouseHandle) {
      let result = {
        let mut caps = s_mouse_len.lock().unwrap();
        caps.drain_mouse_feed();
        CapsTable::device_stat(&caps.mouses, handle.0, 0)
      };
      (result, handle)
    }),
    ExtFn("hivm:caps:mouse:capacity", move |handle: MouseHandle| -> (Result<u32, u32>, MouseHandle) {
      let result = {
        let caps = s_mouse_capacity.lock().unwrap();
        CapsTable::device_stat(&caps.mouses, handle.0, 1)
      };
      (result, handle)
    }),
    ExtFn("hivm:caps:mouse:overruns", move |handle: MouseHandle| -> (Result<u32, u32>, MouseHandle) {
      let result = {
        let mut caps = s_mouse_overruns.lock().unwrap();
        caps.drain_mouse_feed();
        CapsTable::device_stat(&caps.mouses, handle.0, 2)
      };
      (result, handle)
    }),
    ExtFn("hivm:caps:mouse:dropped", move |handle: MouseHandle| -> (Result<u32, u32>, MouseHandle) {
      let result = {
        let mut caps = s_mouse_dropped.lock().unwrap();
        caps.drain_mouse_feed();
        CapsTable::device_stat(&caps.mouses, handle.0, 3)
      };
      (result, handle)
    }),
    ExtFn("hivm:caps:mouse:release", move |handle: MouseHandle| -> u32 {
      match s_mouse_release.lock().unwrap().mouses.remove(handle.0) {
        Ok(()) => ERR_OK,
        Err(code) => code,
      }
    }),
    ExtFn(
      "hivm:caps:ring:create",
      move |(capacity, overwrite): (u32, u32)| -> Result<RingHandle, u32> {
        s_ring_create.lock().unwrap().ring_create(capacity, overwrite).map(RingHandle)
      },
    ),
    ExtFn(
      "hivm:caps:ring:push",
      move |(handle, value): (RingHandle, u32)| -> (Result<Nil, u32>, RingHandle) {
        let result = s_ring_push.lock().unwrap().ring_push(handle.0, value);
        (result.map(|()| Nil), handle)
      },
    ),
    ExtFn("hivm:caps:ring:pop", move |handle: RingHandle| -> (Result<u32, u32>, RingHandle) {
      let result = s_ring_pop.lock().unwrap().ring_pop(handle.0);
      (result, handle)
    }),
    ExtFn("hivm:caps:ring:len", move |handle: RingHandle| -> (Result<u32, u32>, RingHandle) {
      let result = s_ring_len.lock().unwrap().ring_stat(handle.0, 0);
      (result, handle)
    }),
    ExtFn("hivm:caps:ring:capacity", move |handle: RingHandle| -> (Result<u32, u32>, RingHandle) {
      let result = s_ring_capacity.lock().unwrap().ring_stat(handle.0, 1);
      (result, handle)
    }),
    ExtFn("hivm:caps:ring:overruns", move |handle: RingHandle| -> (Result<u32, u32>, RingHandle) {
      let result = s_ring_overruns.lock().unwrap().ring_stat(handle.0, 2);
      (result, handle)
    }),
    ExtFn("hivm:caps:ring:dropped", move |handle: RingHandle| -> (Result<u32, u32>, RingHandle) {
      let result = s_ring_dropped.lock().unwrap().ring_stat(handle.0, 3);
      (result, handle)
    }),
    ExtFn("hivm:caps:ring:release", move |handle: RingHandle| -> u32 {
      match s_ring_release.lock().unwrap().rings.remove(handle.0) {
        Ok(()) => ERR_OK,
        Err(code) => code,
      }
    }),
    ExtFn("hivm:caps:clock:take", move |io: IO| -> (Result<ClockHandle, u32>, IO) {
      let result = s_clock_take.lock().unwrap().clock_take().map(ClockHandle);
      (result, io)
    }),
    ExtFn("hivm:caps:clock:release", move |handle: ClockHandle| -> u32 {
      s_clock_release.lock().unwrap().clock_release(handle.0)
    }),
    ExtFn("hivm:caps:clock:frame", move |handle: ClockHandle| -> (Result<u32, u32>, ClockHandle) {
      let result = s_clock_frame.lock().unwrap().clock_frame(handle.0);
      (result, handle)
    }),
    ExtFn(
      "hivm:caps:clock:next_frame",
      move |handle: ClockHandle| -> (Result<PromiseAwaiterHandle, u32>, ClockHandle) {
        let result = s_clock_next_frame.lock().unwrap().clock_next_frame(handle.0);
        (result.map(PromiseAwaiterHandle), handle)
      },
    ),
    ExtFn(
      "hivm:caps:clock:tick",
      |host: &mut Host<'ivm>, _: &mut IvyTable| {
        let clock_ty = host.register_ext_ty::<ClockHandle>();
        let pair_ty = host.register_ext_ty::<Pair>();
        let u32_ty = host.register_ext_ty::<u32>();
        move |rt: &mut Runtime<'ivm, '_>, inputs: [ExtVal<'ivm>; 1], [out_status, out_clock]: [Wire<'ivm>; 2]| {
          let raw = unsafe { ExtVal::from_bits(inputs[0].bits()) };
          let handle = clock_ty.unwrap_static(raw);
          let (status, waiters, frame) = match handle {
            Some(handle) => {
              let result = s_clock_tick.lock().unwrap().clock_tick(handle.0);
              match result {
                Ok((frame, waiters)) => (Ok(frame), waiters, Some(frame)),
                Err(code) => (Err(code), Vec::new(), None),
              }
            }
            None => (Err(ERR_BAD_HANDLE), Vec::new(), None),
          };
          if let Some(frame) = frame {
            for waiter in waiters {
              let value = encode_result_u32(rt, pair_ty, u32_ty, Ok(frame));
              link_waiter(rt, waiter, value);
            }
          }
          let encoded = encode_result_u32(rt, pair_ty, u32_ty, status);
          rt.link_wire(out_status, Port::new_ext_val(encoded));
          match handle {
            Some(handle) => {
              rt.link_wire(out_clock, Port::new_ext_val(clock_ty.wrap_static(handle)));
            }
            None => rt.link_wire(out_clock, Port::ERASE),
          }
        }
      },
    ),
    ExtFn("hivm:caps:promise:new", move |io: IO| -> (Result<PromiseHandle, u32>, IO) {
      let result = s_promise_new.lock().unwrap().promise_new().map(PromiseHandle);
      (result, io)
    }),
    ExtFn(
      "hivm:caps:promise:split",
      move |handle: PromiseHandle| -> (
        Result<PromiseResolverHandle, u32>,
        Result<PromiseAwaiterHandle, u32>,
      ) {
        match s_promise_split.lock().unwrap().promise_split(handle.0) {
          Ok((resolver, awaiter)) => (
            Ok(PromiseResolverHandle(resolver)),
            Ok(PromiseAwaiterHandle(awaiter)),
          ),
          Err(code) => (Err(code), Err(code)),
        }
      },
    ),
    ExtFn("hivm:caps:promise:release", move |handle: PromiseHandle| -> u32 {
      s_promise_release.lock().unwrap().promise_release(handle.0)
    }),
    ExtFn(
      "hivm:caps:promise:resolve",
      |host: &mut Host<'ivm>, _: &mut IvyTable| {
        let resolver_ty = host.register_ext_ty::<PromiseResolverHandle>();
        let pair_ty = host.register_ext_ty::<Pair>();
        let u32_ty = host.register_ext_ty::<u32>();
        let nil_ty = host.register_ext_ty::<Nil>();
        move |rt: &mut Runtime<'ivm, '_>, inputs: [ExtVal<'ivm>; 2], [out_status]: [Wire<'ivm>; 1]| {
          let raw_handle = unsafe { ExtVal::from_bits(inputs[0].bits()) };
          let raw_value = unsafe { ExtVal::from_bits(inputs[1].bits()) };
          let handle = resolver_ty.unwrap_static(raw_handle);
          let value = u32_ty.unwrap_static(raw_value);
          let (status, waiter) = match (handle, value) {
            (Some(handle), Some(value)) => {
              let result = s_resolver_resolve.lock().unwrap().resolver_resolve(handle.0, value);
              match result {
                Ok(waiter) => (Ok(()), waiter),
                Err(code) => (Err(code), None),
              }
            }
            _ => (Err(ERR_BAD_HANDLE), None),
          };
          if let Some(waiter) = waiter {
            let encoded_ok = encode_result_u32(rt, pair_ty, u32_ty, Ok(value.unwrap()));
            link_waiter(rt, waiter, encoded_ok);
          }
          let encoded = encode_result_unit(rt, pair_ty, u32_ty, nil_ty, status);
          rt.link_wire(out_status, Port::new_ext_val(encoded));
        }
      },
    ),
    ExtFn(
      "hivm:caps:promise:await",
      |host: &mut Host<'ivm>, _: &mut IvyTable| {
        let awaiter_ty = host.register_ext_ty::<PromiseAwaiterHandle>();
        let pair_ty = host.register_ext_ty::<Pair>();
        let u32_ty = host.register_ext_ty::<u32>();
        move |rt: &mut Runtime<'ivm, '_>, inputs: [ExtVal<'ivm>; 1], [out_result]: [Wire<'ivm>; 1]| {
          let raw = unsafe { ExtVal::from_bits(inputs[0].bits()) };
          let handle = awaiter_ty.unwrap_static(raw);
          let outcome = match handle {
            Some(handle) => {
              let waiter = out_result.addr();
              s_awaiter_await.lock().unwrap().awaiter_await(handle.0, waiter)
            }
            None => Err(ERR_BAD_HANDLE),
          };
          match outcome {
            Ok(Some(value)) => {
              let encoded = encode_result_u32(rt, pair_ty, u32_ty, Ok(value));
              rt.link_wire(out_result, Port::new_ext_val(encoded));
            }
            Ok(None) => {
              // Intentionally leave `out_result` unresolved: the net
              // interaction depending on this value stays pending until a
              // resolver/tick links the stored wire.
            }
            Err(code) => {
              let encoded = encode_result_u32(rt, pair_ty, u32_ty, Err(code));
              rt.link_wire(out_result, Port::new_ext_val(encoded));
            }
          }
        }
      },
    ),
    ExtFn(
      "hivm:caps:promise:awaiter_release",
      move |handle: PromiseAwaiterHandle| -> u32 {
        s_awaiter_release.lock().unwrap().promise_release(handle.0)
      },
    ),
    ExtFn(
      "hivm:caps:promise:resolver_release",
      move |handle: PromiseResolverHandle| -> u32 {
        s_resolver_release.lock().unwrap().promise_release(handle.0)
      },
    ),
  )
}

#[cfg(test)]
mod tests {
  use super::*;
  use ivm::{
    host::{Host, IVM},
    runtime::{NoopHooks, heap::Heap, port::Tag},
  };

  #[test]
  fn capability_types_are_linear_and_ivm_flags_dup() {
    let mut ivm = IVM::new();
    let mut host = Host::new(&mut ivm);
    let types = [
      host.register_ext_ty::<AssetHandle>().id(),
      host.register_ext_ty::<InputHandle>().id(),
      host.register_ext_ty::<KeyboardHandle>().id(),
      host.register_ext_ty::<MouseHandle>().id(),
      host.register_ext_ty::<RingHandle>().id(),
      host.register_ext_ty::<PromiseHandle>().id(),
      host.register_ext_ty::<PromiseResolverHandle>().id(),
      host.register_ext_ty::<PromiseAwaiterHandle>().id(),
      host.register_ext_ty::<ClockHandle>().id(),
    ];
    assert!(types.iter().all(|ty| !ty.is_copy()));

    let asset_ty = host.register_ext_ty::<AssetHandle>();
    let heap = host.heap(Heap::with_size(4096).unwrap());
    let mut rt = host.init(heap);
    let handle = asset_ty.wrap_static(AssetHandle(0x0001_0001));
    // A `dup` combinator (Comb label 1) interacting with a linear ExtVal sets
    // the IVM `ext_copy` error flag.
    let (dup_principal, _aux0, _aux1) = unsafe { rt.new_node(Tag::Comb, 1) };
    rt.link(dup_principal, Port::new_ext_val(handle));
    rt.normalize(NoopHooks);
    assert!(rt.flags.ext_copy, "IVM must flag duplication of a capability ExtVal");
  }

  #[test]
  fn ring_wraps_and_handles_overrun() {
    let mut ring = Ring::<u32>::with_capacity(3, false).unwrap();
    assert_eq!(ring.push(1), Ok(None));
    assert_eq!(ring.push(2), Ok(None));
    assert_eq!(ring.push(3), Ok(None));
    assert_eq!(ring.push(4), Err(ERR_FULL));
    assert_eq!(ring.overruns(), 1);
    assert_eq!(ring.pop(), Some(1));
    assert_eq!(ring.push(4), Ok(None));
    assert_eq!(ring.push(5), Err(ERR_FULL));
    assert_eq!(ring.pop(), Some(2));
    assert_eq!(ring.push(5), Ok(None));
    assert_eq!(ring.pop(), Some(3));
    assert_eq!(ring.pop(), Some(4));
    assert_eq!(ring.pop(), Some(5));
    assert_eq!(ring.pop(), None);
  }

  #[test]
  fn ring_overwrite_drops_oldest_and_wraps() {
    let mut ring = Ring::<u32>::with_capacity(3, true).unwrap();
    for value in 1..=4 {
      ring.push(value).unwrap();
    }
    assert_eq!(ring.len(), 3);
    assert_eq!(ring.overruns(), 1);
    assert_eq!(ring.dropped(), 1);
    assert_eq!(ring.pop(), Some(2));
    assert_eq!(ring.pop(), Some(3));
    assert_eq!(ring.push(5), Ok(None));
    assert_eq!(ring.push(6), Ok(None));
    assert_eq!(ring.pop(), Some(4));
    assert_eq!(ring.pop(), Some(5));
    assert_eq!(ring.pop(), Some(6));
    assert_eq!(ring.pop(), None);
  }

  #[test]
  fn asset_read_into_buffer_is_direct_packed_and_bounded() {
    let mut caps = CapsTable::default();
    let path = std::env::temp_dir()
      .join(format!("vine-caps-asset-dma-{}.bin", std::process::id()));
    let file_bytes = [0x10u8, 0x20, 0x30, 0x40, 0x50, 0x60, 0x70, 0x80, 0x90, 0xA0];
    std::fs::write(&path, file_bytes).unwrap();
    let file = File::open(&path).unwrap();
    let handle = caps.assets.insert(AssetState { file, len: 10 }).unwrap();
    let rt = BufferRuntime::new();
    let buf = rt.alloc_impl(3).unwrap();

    // unaligned asset offset + partial trailing word: surrounding bytes preserved
    caps
      .asset_read_into_buffer(handle, 1, 6, Some(&rt), buf, 0)
      .unwrap();
    assert_eq!(rt.load_u32_impl(buf, 0).unwrap(), 0x50403020);
    assert_eq!(rt.load_u32_impl(buf, 1).unwrap(), 0x00007060);
    // word offset targeting the middle of the buffer
    caps
      .asset_read_into_buffer(handle, 0, 4, Some(&rt), buf, 1)
      .unwrap();
    assert_eq!(rt.load_u32_impl(buf, 1).unwrap(), 0x40302010);
    // zero length at exact end is valid
    caps
      .asset_read_into_buffer(handle, 10, 0, Some(&rt), buf, 3)
      .unwrap();
    // asset source out of bounds -> ERR_BAD_PARAMS
    assert_eq!(
      caps.asset_read_into_buffer(handle, 9, 2, Some(&rt), buf, 0).unwrap_err(),
      ERR_BAD_PARAMS
    );
    assert_eq!(
      caps.asset_read_into_buffer(handle, u32::MAX, 2, Some(&rt), buf, 0).unwrap_err(),
      ERR_BAD_PARAMS
    );
    // destination buffer byte range out of bounds -> ERR_BOUNDS
    assert_eq!(
      caps.asset_read_into_buffer(handle, 0, 5, Some(&rt), buf, 2).unwrap_err(),
      ERR_BOUNDS
    );
    assert_eq!(
      caps.asset_read_into_buffer(handle, 0, 1, Some(&rt), buf, u32::MAX).unwrap_err(),
      ERR_BOUNDS
    );
    // missing attached BufferRuntime -> ERR_BAD_PARAMS
    assert_eq!(
      caps.asset_read_into_buffer(handle, 0, 1, None, buf, 0).unwrap_err(),
      ERR_BAD_PARAMS
    );
    // stale buffer handle -> ERR_STALE (distinct from caps ERR_IO)
    let stale_buf = buf;
    rt.free_impl(stale_buf).unwrap();
    assert_eq!(
      caps.asset_read_into_buffer(handle, 0, 1, Some(&rt), stale_buf, 0).unwrap_err(),
      ERR_STALE
    );
    // stale asset handle after release -> ERR_STALE
    assert_eq!(caps.asset_release(handle), ERR_OK);
    assert_eq!(
      caps.asset_read_into_buffer(handle, 0, 1, Some(&rt), stale_buf, 0).unwrap_err(),
      ERR_STALE
    );
    let _ = std::fs::remove_file(&path);
  }

  #[test]
  fn asset_policy_bounds_and_stale_rejection() {
    let mut caps = CapsTable::default();
    let path = std::env::temp_dir()
      .join(format!("vine-caps-asset-bounds-{}.bin", std::process::id()));
    std::fs::write(&path, b"ABCDEFGHIJ").unwrap();
    let file = File::open(&path).unwrap();
    let handle = caps.assets.insert(AssetState { file, len: 10 }).unwrap();
    assert_eq!(caps.asset_len(handle), Ok(10));
    assert_eq!(caps.asset_read(handle, 2, 4), Ok(vec![67, 68, 69, 70]));
    assert_eq!(caps.asset_read(handle, 8, 2), Ok(vec![73, 74]));
    assert_eq!(caps.asset_read(handle, 9, 2).err(), Some(ERR_BAD_PARAMS));
    assert_eq!(caps.asset_read(handle, 10, 1).err(), Some(ERR_BAD_PARAMS));
    assert_eq!(
      caps.asset_read(handle, 0, MAX_ASSET_READ + 1).err(),
      Some(ERR_BAD_PARAMS)
    );
    assert_eq!(caps.asset_release(handle), ERR_OK);
    assert_eq!(caps.asset_len(handle).err(), Some(ERR_STALE));
    assert_eq!(caps.asset_read(handle, 0, 1).err(), Some(ERR_STALE));
    assert_eq!(caps.asset_release(handle), ERR_STALE);
    let _ = std::fs::remove_file(&path);

    // Root policy checks when the workspace's default asset root is present.
    let root = std::env::current_dir().unwrap().join("vine-city/references/gtavc");
    if root.exists() {
      assert_eq!(caps.asset_open("../Cargo.toml").err(), Some(ERR_DENIED));
      assert_eq!(caps.asset_open("/etc/passwd").err(), Some(ERR_DENIED));
      assert_eq!(
        caps.asset_open("extracted/definitely_missing_xyz.dff").err(),
        Some(ERR_NOT_FOUND)
      );
    }
  }

  #[test]
  fn capability_generation_stale_ops_fail() {
    let mut caps = CapsTable::default();
    let asset = caps.asset_open("extracted/infernus.dff");
    // Asset root may be unavailable outside the workspace; skip the IO part
    // if the repo fixture isn't reachable, but always exercise generation
    // bumping on synthetic tables.
    if let Ok(asset) = asset {
      assert!(caps.asset_len(asset).is_ok());
      assert_eq!(caps.asset_release(asset), ERR_OK);
      assert_eq!(caps.asset_len(asset).err(), Some(ERR_STALE));
      assert_eq!(caps.asset_release(asset), ERR_STALE);
    }

    let input = caps.input_take().unwrap();
    let (keyboard, mouse) = caps.input_split(input, 4).unwrap();
    assert_eq!(caps.input_split(input, 4).err(), Some(ERR_STALE));
    assert_eq!(caps.keyboards.remove(keyboard), Ok(()));
    let mut caps = caps;
    assert_eq!(CapsTable::device_stat(&caps.keyboards, keyboard, 0).err(), Some(ERR_STALE));
    // mouse still valid after keyboard release
    assert!(caps.mouses.get(mouse).is_ok());
    assert_eq!(caps.mouses.remove(mouse), Ok(()));
    assert_eq!(caps.mouses.remove(mouse), Err(ERR_STALE));
  }

  #[test]
  fn device_ring_overrun_and_pop_event() {
    let mut caps = CapsTable::default();
    let input = caps.input_take().unwrap();
    let (keyboard, mouse) = caps.input_split(input, 2).unwrap();
    for i in 0..3 {
      CapsTable::device_inject(
        &mut caps.keyboards,
        keyboard,
        InputEvent { timestamp: i, kind: 1, code: 65 + i, value: 1 },
      )
      .unwrap();
    }
    assert_eq!(CapsTable::device_stat(&caps.keyboards, keyboard, 2), Ok(1));
    assert_eq!(CapsTable::device_stat(&caps.keyboards, keyboard, 3), Ok(1));
    let event = CapsTable::device_pop(&mut caps.keyboards, keyboard).unwrap();
    assert_eq!(event, vec![1, 1, 66, 1]);
    let event = CapsTable::device_pop(&mut caps.keyboards, keyboard).unwrap();
    assert_eq!(event, vec![2, 1, 67, 1]);
    assert_eq!(CapsTable::device_pop(&mut caps.keyboards, keyboard).err(), Some(ERR_EMPTY));
    assert!(caps.mouses.get(mouse).is_ok());
  }

  #[test]
  fn input_feed_drains_os_events_into_device_rings() {
    let feed = InputFeed::new();
    feed.push_keyboard(10, 1, 65, 1);
    feed.push_mouse(11, 2, 0, 1);
    let mut caps = CapsTable { feed, ..Default::default() };
    let input = caps.input_take().unwrap();
    let (keyboard, mouse) = caps.input_split(input, 4).unwrap();
    assert_eq!(caps.keyboards.get(keyboard).unwrap().ring.len(), 1);
    assert_eq!(caps.mouses.get(mouse).unwrap().ring.len(), 1);
    let kbd = CapsTable::device_pop(&mut caps.keyboards, keyboard).unwrap();
    assert_eq!(kbd, vec![10, 1, 65, 1]);
    let mse = CapsTable::device_pop(&mut caps.mouses, mouse).unwrap();
    assert_eq!(mse, vec![11, 2, 0, 1]);
    // Events arriving after split are drained lazily on pop/len/stat.
    caps.feed.push_keyboard(12, 1, 65, 0);
    caps.feed.push_mouse(13, 1, 100, 80);
    caps.drain_keyboard_feed();
    caps.drain_mouse_feed();
    assert_eq!(
      CapsTable::device_pop(&mut caps.keyboards, keyboard).unwrap(),
      vec![12, 1, 65, 0]
    );
    assert_eq!(
      CapsTable::device_pop(&mut caps.mouses, mouse).unwrap(),
      vec![13, 1, 100, 80]
    );
    assert!(CapsTable::device_pop(&mut caps.keyboards, keyboard).is_err());
  }

  #[test]
  fn clock_pending_frame_resolves_on_tick() {
    let mut caps = CapsTable::default();
    let clock = caps.clock_take().unwrap();
    let awaiter = caps.clock_next_frame(clock).unwrap();
    // Resolver path is not created for clock frames; directly observe the
    // pending cell via tick and the awaiter slot's role.
    assert!(matches!(caps.promise_slots.get(awaiter), Ok(PromiseRole::Awaiter { .. })));
    let (frame, waiters) = caps.clock_tick(clock).unwrap();
    assert_eq!(frame, 1);
    assert!(waiters.is_empty()); // awaiter has not registered its output wire yet
    assert_eq!(caps.clock_frame(clock), Ok(1));
    caps.clock_release(clock);
    assert_eq!(caps.clock_frame(clock).err(), Some(ERR_STALE));
    // Cell was resolved with frame 1, so awaiting now returns immediately.
    let wire = Addr(std::ptr::NonNull::<u64>::dangling().as_ptr().cast());
    let value = caps.awaiter_await(awaiter, wire).unwrap();
    assert_eq!(value, Some(1));
    assert_eq!(caps.awaiter_await(awaiter, wire).err(), Some(ERR_STALE));
  }

  #[test]
  fn promise_split_resolver_await_orders() {
    let mut caps = CapsTable::default();
    let promise = caps.promise_new().unwrap();
    let (resolver, awaiter) = caps.promise_split(promise).unwrap();
    // Resolve first: awaiting later returns the stored value immediately.
    assert_eq!(caps.resolver_resolve(resolver, 77), Ok(None));
    let wire = Addr(std::ptr::NonNull::<u64>::dangling().as_ptr().cast());
    assert_eq!(caps.awaiter_await(awaiter, wire).unwrap(), Some(77));
    // Stale resolver fails safely.
    assert_eq!(caps.resolver_resolve(resolver, 1).err(), Some(ERR_STALE));

    // Await first: output wire is stored and returned by resolve.
    let promise = caps.promise_new().unwrap();
    let (resolver, awaiter) = caps.promise_split(promise).unwrap();
    assert_eq!(caps.awaiter_await(awaiter, wire).unwrap(), None);
    assert_eq!(caps.resolver_resolve(resolver, 88).unwrap(), Some(wire));
  }
}
