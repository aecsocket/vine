//! Tiled/paged surface backing for the mesh-tiled experiment.
//!
//! A tiled surface is a `width x height` grid of fixed 32x32 tiles.  Each tile
//! is an independent colour + depth buffer (`32*32` u32 colour words plus
//! `32*32` u32 depth words, 8192 B total).  A per-surface page table maps a
//! screen tile index (row-major) to a slot in a shared `TilePool`; `u32::MAX`
//! means the tile is not allocated yet.  Tiles are allocated lazily on clear or
//! first bind and returned to the pool on `destroy`.
//!
//! The host only owns storage, page-table indirection, compositing/readback
//! (through the page table), and statistics.  All triangle setup, binning,
//! edge/scanline rasterization, perspective-correct UV interpolation, texture
//! sampling, shading and alpha classification stay in Vine.  Fragment updates
//! are fused host operations (`tile_frag` atomic depth-test+write and
//! `tile_blend` depth-test + alpha blend without depth write) so a tile can be
//! rasterized independently once its tile handle is bound.
//!
//! Key encoding (u32, N32):
//!   bits  0..8   surface id
//!   bits  8..16  tile index within the surface (row-major `ty*tiles_x + tx`)
//!   bits 16..21  local x inside the 32x32 tile
//!   bits 21..26  local y inside the 32x32 tile
//! Bits 26..32 are ignored by the host and used by Vine as dependency salts.

use std::{
  fs,
  path::{Path, PathBuf},
  sync::{Arc, Mutex},
};

use anyhow::{Context, Result};
use ivm::host::{Host, ext::ExtFn};
use vine_util::register::Register;

pub const TILE_SIZE: u32 = 32;
pub const TILE_PIXELS: usize = (TILE_SIZE * TILE_SIZE) as usize;
pub const TILE_BYTES: u64 = (TILE_PIXELS * 8) as u64;
const INVALID_SLOT: u32 = u32::MAX;
const DEFAULT_BG: u32 = 0xFF1B_222C;

#[derive(Clone)]
struct Tile {
  color: Vec<u32>,
  depth: Vec<u32>,
}

struct TilePool {
  slots: Vec<Option<Tile>>,
  free: Vec<u32>,
  live: usize,
  peak: usize,
  total_allocs: u64,
  total_frees: u64,
}

impl TilePool {
  fn new() -> Self {
    Self {
      slots: Vec::new(),
      free: Vec::new(),
      live: 0,
      peak: 0,
      total_allocs: 0,
      total_frees: 0,
    }
  }

  fn alloc(&mut self) -> u32 {
    let slot = if let Some(slot) = self.free.pop() {
      slot
    } else {
      let slot = self.slots.len() as u32;
      self.slots.push(None);
      slot
    };
    self.slots[slot as usize] =
      Some(Tile { color: vec![0; TILE_PIXELS], depth: vec![u32::MAX; TILE_PIXELS] });
    self.live += 1;
    self.peak = self.peak.max(self.live);
    self.total_allocs += 1;
    slot
  }

  fn free(&mut self, slot: u32) {
    if (slot as usize) < self.slots.len() && self.slots[slot as usize].take().is_some() {
      self.free.push(slot);
      self.live -= 1;
      self.total_frees += 1;
    }
  }
}

struct Surface {
  width: u32,
  height: u32,
  page_table: Vec<u32>,
}

impl Surface {
  fn tiles_x(&self) -> u32 {
    self.width.div_ceil(TILE_SIZE)
  }

  fn tiles_y(&self) -> u32 {
    self.height.div_ceil(TILE_SIZE)
  }

  fn tile_count(&self) -> u32 {
    self.tiles_x() * self.tiles_y()
  }
}

#[derive(Default)]
struct SurfaceStat {
  width: u32,
  height: u32,
  max_allocated: u32,
  clears: u64,
  binds: u64,
  saves: u64,
  last_composited_tiles: u32,
  destroyed: bool,
}

#[derive(Default)]
struct Stats {
  new_surfaces: u64,
  surface_entries_total: u64,
  clear_tiles: u64,
  tile_gets: u64,
  tile_binds: u64,
  tile_frag_tests: u64,
  tile_frag_puts: u64,
  tile_frag_rejects: u64,
  tile_blend_tests: u64,
  tile_blend_puts: u64,
  tile_blend_rejects: u64,
  checksum_ops: u64,
  saves: u64,
}

struct TiledState {
  surfaces: Vec<Option<Surface>>,
  surface_stats: Vec<SurfaceStat>,
  pool: TilePool,
  stats: Stats,
  out_dir: PathBuf,
  last_checksum: u32,
}

impl TiledState {
  fn new(out_dir: PathBuf) -> Self {
    Self {
      surfaces: Vec::new(),
      surface_stats: Vec::new(),
      pool: TilePool::new(),
      stats: Stats::default(),
      out_dir,
      last_checksum: 0,
    }
  }

  fn surface(&self, id: u32) -> Option<&Surface> {
    self.surfaces.get(id as usize).and_then(|s| s.as_ref())
  }

  fn surface_mut(&mut self, id: u32) -> Option<&mut Surface> {
    self.surfaces.get_mut(id as usize).and_then(|s| s.as_mut())
  }

  fn decode_key(key: u32) -> (u32, u32, u32, u32) {
    let surface = key & 0xff;
    let tile = (key >> 8) & 0xff;
    let lx = (key >> 16) & 0x1f;
    let ly = (key >> 21) & 0x1f;
    (surface, tile, lx, ly)
  }

  fn ensure_tile(&mut self, surface_id: u32, tile_idx: u32) -> Option<(u32, u32)> {
    let tile_count = self.surface(surface_id)?.tile_count();
    if tile_idx >= tile_count {
      return None;
    }
    let existing = self.surface(surface_id)?.page_table[tile_idx as usize];
    let slot = if existing == INVALID_SLOT {
      let slot = self.pool.alloc();
      self.surface_mut(surface_id)?.page_table[tile_idx as usize] = slot;
      let allocated = self
        .surface(surface_id)
        .map(|s| s.page_table.iter().filter(|&&x| x != INVALID_SLOT).count() as u32)
        .unwrap_or(0);
      if let Some(stat) = self.surface_stats.get_mut(surface_id as usize) {
        stat.max_allocated = stat.max_allocated.max(allocated);
      }
      slot
    } else {
      existing
    };
    Some((tile_idx, slot))
  }

  fn tile(&self, key: u32) -> Option<&Tile> {
    let (surface_id, tile_idx, lx, ly) = Self::decode_key(key);
    if lx >= TILE_SIZE || ly >= TILE_SIZE {
      return None;
    }
    let surface = self.surface(surface_id)?;
    let slot = *surface.page_table.get(tile_idx as usize)?;
    if slot == INVALID_SLOT {
      return None;
    }
    self.pool.slots[slot as usize].as_ref()
  }


  fn save(&mut self, surface_id: u32, name_index: u32) -> Result<u32, anyhow::Error> {
    let (width, height, tiles_x, tiles_y, page_table) = {
      let surface = self.surface(surface_id).ok_or_else(|| anyhow::anyhow!("bad surface"))?;
      (
        surface.width,
        surface.height,
        surface.tiles_x(),
        surface.tiles_y(),
        surface.page_table.clone(),
      )
    };
    let mut flat = vec![DEFAULT_BG; (width * height) as usize];
    let mut composited_tiles = 0u32;
    for ty in 0..tiles_y {
      for tx in 0..tiles_x {
        let tile_idx = (ty * tiles_x + tx) as usize;
        let slot = page_table[tile_idx];
        if slot == INVALID_SLOT {
          continue;
        }
        let Some(tile) = self.pool.slots.get(slot as usize).and_then(|t| t.as_ref()) else {
          continue;
        };
        composited_tiles += 1;
        for ly in 0..TILE_SIZE {
          let y = ty * TILE_SIZE + ly;
          if y >= height {
            break;
          }
          for lx in 0..TILE_SIZE {
            let x = tx * TILE_SIZE + lx;
            if x >= width {
              break;
            }
            flat[(y * width + x) as usize] = tile.color[(ly * TILE_SIZE + lx) as usize];
          }
        }
      }
    }

    fs::create_dir_all(&self.out_dir).context("creating tiled output directory")?;
    let stem = match name_index & 0xff {
      0 => "rear34",
      1 => "top",
      2 => "front34",
      3 => "multi3",
      _ => "view",
    };
    let ppm_path = self.out_dir.join(format!("{stem}.ppm"));
    let tga_path = self.out_dir.join(format!("{stem}.tga"));
    write_ppm(&ppm_path, &flat, width, height)?;
    write_tga(&tga_path, &flat, width, height)?;
    self.stats.saves += 1;
    if let Some(stat) = self.surface_stats.get_mut(surface_id as usize) {
      stat.saves += 1;
      stat.last_composited_tiles = composited_tiles;
    }
    Ok(composited_tiles)
  }
}

fn write_tga(path: &Path, pixels: &[u32], width: u32, height: u32) -> Result<()> {
  let mut out = Vec::with_capacity(18 + pixels.len() * 4);
  out.extend_from_slice(&[0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
  out.extend_from_slice(&(width as u16).to_le_bytes());
  out.extend_from_slice(&(height as u16).to_le_bytes());
  out.push(32);
  out.push(0x28);
  for &c in pixels {
    let r = ((c >> 16) & 0xff) as u8;
    let g = ((c >> 8) & 0xff) as u8;
    let b = (c & 0xff) as u8;
    let a = ((c >> 24) & 0xff) as u8;
    out.extend_from_slice(&[b, g, r, if a == 0 { 255 } else { a }]);
  }
  fs::write(path, out).with_context(|| format!("writing {}", path.display()))?;
  Ok(())
}

fn write_ppm(path: &Path, pixels: &[u32], width: u32, height: u32) -> Result<()> {
  let mut out = Vec::with_capacity(32 + pixels.len() * 3);
  out.extend_from_slice(format!("P6\n{width} {height}\n255\n").as_bytes());
  for &c in pixels {
    let r = ((c >> 16) & 0xff) as u8;
    let g = ((c >> 8) & 0xff) as u8;
    let b = (c & 0xff) as u8;
    out.extend_from_slice(&[r, g, b]);
  }
  fs::write(path, out).with_context(|| format!("writing {}", path.display()))?;
  Ok(())
}

pub struct TiledRuntime {
  state: Arc<Mutex<TiledState>>,
}

impl Default for TiledRuntime {
  fn default() -> Self {
    Self::new()
  }
}

impl TiledRuntime {
  pub fn new() -> Self {
    let out_dir = std::env::var("TILED_OUT_DIR")
      .map(PathBuf::from)
      .unwrap_or_else(|_| PathBuf::from("vine-city/experiments/mesh-tiled/screenshots"));
    Self { state: Arc::new(Mutex::new(TiledState::new(out_dir))) }
  }

  pub fn extrinsics<'ivm>(&self) -> impl Register<Host<'ivm>> {
    let s = self.state.clone();
    let new_s = s.clone();
    let destroy_s = s.clone();
    let clear_s = s.clone();
    let get_s = s.clone();
    let checksum_s = s.clone();
    let bind_s = s.clone();
    let frag_s = s.clone();
    let blend_s = s.clone();
    let save_s = s.clone();
    let count_s = s.clone();
    let alloc_s = s.clone();
    let tile_count_s = s.clone();
    let _ = s;
    (
      // tb:new(w, h) -> surface handle
      ExtFn("tb:new", move |(w, h): (u32, u32)| -> u32 {
        let mut st = new_s.lock().unwrap();
        let id = st.surfaces.len() as u32;
        let tiles_x = w.div_ceil(TILE_SIZE);
        let tiles_y = h.div_ceil(TILE_SIZE);
        let tiles = tiles_x * tiles_y;
        st.surfaces.push(Some(Surface {
          width: w,
          height: h,
          page_table: vec![INVALID_SLOT; tiles as usize],
        }));
        st.surface_stats.push(SurfaceStat {
          width: w,
          height: h,
          ..Default::default()
        });
        st.stats.new_surfaces += 1;
        st.stats.surface_entries_total += tiles as u64;
        id
      }),
      // tb:destroy(packed surface|dep) -> 1 if destroyed
      ExtFn("tb:destroy", move |packed: u32| -> u32 {
        let surface_id = packed & 0xff;
        let mut st = destroy_s.lock().unwrap();
        if let Some(Some(surface)) = st.surfaces.get_mut(surface_id as usize).map(Option::take) {
          for slot in surface.page_table {
            if slot != INVALID_SLOT {
              st.pool.free(slot);
            }
          }
          if let Some(stat) = st.surface_stats.get_mut(surface_id as usize) {
            stat.destroyed = true;
          }
          1
        } else {
          0
        }
      }),
      // tb:clear_tile(key, color) -> 1; lazily allocates tile, clears depth
      ExtFn("tb:clear_tile", move |(key, color): (u32, u32)| -> u32 {
        let mut st = clear_s.lock().unwrap();
        let (surface_id, tile_idx, _, _) = TiledState::decode_key(key);
        let Some((_, slot)) = st.ensure_tile(surface_id, tile_idx) else { return 0 };
        if let Some(tile) = st.pool.slots[slot as usize].as_mut() {
          tile.color.fill(color);
          tile.depth.fill(u32::MAX);
        }
        st.stats.clear_tiles += 1;
        if let Some(stat) = st.surface_stats.get_mut(surface_id as usize) {
          stat.clears += 1;
        }
        1
      }),
      // tb:get(key) -> color
      ExtFn("tb:get", move |key: u32| -> u32 {
        let mut st = get_s.lock().unwrap();
        st.stats.tile_gets += 1;
        let (_, _, lx, ly) = TiledState::decode_key(key);
        st.tile(key).map(|t| t.color[(ly * TILE_SIZE + lx) as usize]).unwrap_or(0)
      }),
      // tb:checksum(packed surface|dep) -> tile-traversal FNV-1a of tile colors
      ExtFn("tb:checksum", move |packed: u32| -> u32 {
        let surface_id = packed & 0xff;
        let mut st = checksum_s.lock().unwrap();
        let Some(surface) = st.surface(surface_id) else { return 0 };
        let tiles_x = surface.tiles_x();
        let tiles_y = surface.tiles_y();
        let page_table = surface.page_table.clone();
        let mut hash: u32 = 0x811c9dc5;
        let mut nonempty = 0u32;
        for ty in 0..tiles_y {
          for tx in 0..tiles_x {
            let tile_idx = (ty * tiles_x + tx) as usize;
            let slot = page_table[tile_idx];
            if slot == INVALID_SLOT {
              continue;
            }
            let Some(tile) = st.pool.slots.get(slot as usize).and_then(|t| t.as_ref()) else {
              continue;
            };
            nonempty += 1;
            for &c in &tile.color {
              hash ^= c;
              hash = hash.wrapping_mul(0x01000193);
            }
          }
        }
        st.stats.checksum_ops += 1;
        let result = if nonempty == 0 { 0 } else { (hash ^ nonempty).max(1) };
        st.last_checksum = result;
        result
      }),
      // tb:tile_bind(tile_key) -> bound tile handle (pool slot), allocates lazily
      ExtFn("tb:tile_bind", move |tile_key: u32| -> u32 {
        let mut st = bind_s.lock().unwrap();
        let (surface_id, tile_idx, _, _) = TiledState::decode_key(tile_key);
        match st.ensure_tile(surface_id, tile_idx) {
          Some((_, slot)) => {
            st.stats.tile_binds += 1;
            if let Some(stat) = st.surface_stats.get_mut(surface_id as usize) {
              stat.binds += 1;
            }
            slot
          }
          None => INVALID_SLOT,
        }
      }),
      // tb:tile_frag(packed handle|local_xy, color, depth, dep) -> token whose
      // low bit is the depth-test result (1 written / 0 rejected) and whose
      // upper bits carry an explicit dependency token for strict in-tile
      // ordering of side-effecting tile updates.
      ExtFn("tb:tile_frag", move |(packed, color, depth, dep): (u32, u32, u32, u32)| -> u32 {
        let mut st = frag_s.lock().unwrap();
        let slot = packed & 0xffff;
        let lx = (packed >> 16) & 0x1f;
        let ly = (packed >> 21) & 0x1f;
        st.stats.tile_frag_tests += 1;
        let passed;
        {
          let Some(Some(tile)) = st.pool.slots.get_mut(slot as usize) else {
            return (dep & 0xFFFF_FFFE).wrapping_add(2);
          };
          let idx = (ly * TILE_SIZE + lx) as usize;
          if depth < tile.depth[idx] {
            tile.color[idx] = color & 0x00FF_FFFF;
            tile.depth[idx] = depth;
            passed = 1u32;
          } else {
            passed = 0u32;
          }
        }
        if passed != 0 {
          st.stats.tile_frag_puts += 1;
        } else {
          st.stats.tile_frag_rejects += 1;
        }
        ((dep & 0xFFFF_FFFE).wrapping_add(2)) | passed
      }),
      // tb:tile_blend(packed handle|local_xy, color_with_alpha, depth, dep) ->
      // token whose low bit is depth-test result. Depth is tested but NOT
      // written; colour is alpha-blended into the tile.
      ExtFn("tb:tile_blend", move |(packed, color_alpha, depth, dep): (u32, u32, u32, u32)| -> u32 {
        let mut st = blend_s.lock().unwrap();
        let slot = packed & 0xffff;
        let lx = (packed >> 16) & 0x1f;
        let ly = (packed >> 21) & 0x1f;
        st.stats.tile_blend_tests += 1;
        let passed;
        {
          let Some(Some(tile)) = st.pool.slots.get_mut(slot as usize) else {
            return (dep & 0xFFFF_FFFE).wrapping_add(2);
          };
          let idx = (ly * TILE_SIZE + lx) as usize;
          if depth < tile.depth[idx] {
            let a = (color_alpha >> 24) & 0xff;
            let sr = (color_alpha >> 16) & 0xff;
            let sg = (color_alpha >> 8) & 0xff;
            let sb = color_alpha & 0xff;
            if a >= 250 {
              tile.color[idx] = color_alpha & 0x00FF_FFFF;
            } else if a > 0 {
              let dst = tile.color[idx];
              let dr = (dst >> 16) & 0xff;
              let dg = (dst >> 8) & 0xff;
              let db = dst & 0xff;
              let inv = 255 - a;
              let r = (sr * a + dr * inv) >> 8;
              let g = (sg * a + dg * inv) >> 8;
              let b = (sb * a + db * inv) >> 8;
              tile.color[idx] = (r << 16) | (g << 8) | b;
            }
            passed = 1u32;
          } else {
            passed = 0u32;
          }
        }
        if passed != 0 {
          st.stats.tile_blend_puts += 1;
        } else {
          st.stats.tile_blend_rejects += 1;
        }
        ((dep & 0xFFFF_FFFE).wrapping_add(2)) | passed
      }),
      // tb:save_as(surface, name_index|dep<<8) -> composited tile count
      ExtFn("tb:save_as", move |(surface_id, packed_name): (u32, u32)| -> u32 {
        let mut st = save_s.lock().unwrap();
        let name_index = packed_name & 0xff;
        match st.save(surface_id, name_index) {
          Ok(tiles) => tiles,
          Err(err) => {
            eprintln!("tb:save_as failed: {err:#}");
            0
          }
        }
      }),
      // tb:tile_count(surface) -> tile count
      ExtFn("tb:tile_count", move |surface_id: u32| -> u32 {
        let st = count_s.lock().unwrap();
        st.surface(surface_id).map(|s| s.tile_count()).unwrap_or(0)
      }),
      // tb:alloc_tiles(packed surface|dep) -> allocated tiles in page table
      ExtFn("tb:alloc_tiles", move |packed: u32| -> u32 {
        let surface_id = packed & 0xff;
        let st = alloc_s.lock().unwrap();
        st.surface(surface_id)
          .map(|s| s.page_table.iter().filter(|&&x| x != INVALID_SLOT).count() as u32)
          .unwrap_or(0)
      }),
      // tb:tiles_x(surface) helper (exposed for completeness)
      ExtFn("tb:tiles_x", move |surface_id: u32| -> u32 {
        let st = tile_count_s.lock().unwrap();
        st.surface(surface_id).map(|s| s.tiles_x()).unwrap_or(0)
      }),
    )
  }

  pub fn write_stats_json(&self, path: &Path) -> Result<()> {
    let st = self.state.lock().unwrap();
    let mut out = String::new();
    out.push_str("{\n");
    out.push_str(&format!(
      "  \"tile_size\": {},\n  \"tile_pixels\": {},\n  \"tile_bytes\": {},\n  \"tile_color_bytes\": {},\n  \"tile_depth_bytes\": {},\n",
      TILE_SIZE, TILE_PIXELS, TILE_BYTES, TILE_PIXELS * 4, TILE_PIXELS * 4
    ));
    out.push_str(&format!(
      "  \"pool\": {{\n    \"slots\": {},\n    \"live\": {},\n    \"peak_live\": {},\n    \"free_list\": {},\n    \"total_allocs\": {},\n    \"total_frees\": {},\n    \"peak_payload_bytes\": {}\n  }},\n",
      st.pool.slots.len(),
      st.pool.live,
      st.pool.peak,
      st.pool.free.len(),
      st.pool.total_allocs,
      st.pool.total_frees,
      st.pool.peak as u64 * TILE_BYTES
    ));
    out.push_str("  \"surfaces\": [\n");
    for (i, stat) in st.surface_stats.iter().enumerate() {
      let tx = stat.width.div_ceil(TILE_SIZE);
      let ty = stat.height.div_ceil(TILE_SIZE);
      let total_tiles = tx * ty;
      let flat_pixels = stat.width as u64 * stat.height as u64;
      let padded_pixels = total_tiles as u64 * (TILE_PIXELS as u64);
      let padding_pixels = padded_pixels.saturating_sub(flat_pixels);
      let flat_bytes = flat_pixels * 8;
      let payload_bytes = total_tiles as u64 * TILE_BYTES;
      let padding_bytes = payload_bytes as i64 - flat_bytes as i64;
      let padding_pct = if flat_bytes > 0 { 100.0 * padding_bytes as f64 / flat_bytes as f64 } else { 0.0 };
      out.push_str(&format!(
        "    {{\"id\": {}, \"width\": {}, \"height\": {}, \"tiles_x\": {}, \"tiles_y\": {}, \"tile_count\": {}, \"allocated_at_destroy\": {}, \"max_allocated\": {}, \"page_table_bytes\": {}, \"flat_payload_bytes\": {}, \"tile_payload_bytes\": {}, \"padding_pixels\": {}, \"padding_bytes\": {}, \"padding_pct\": {:.4}, \"clear_tiles\": {}, \"tile_binds\": {}, \"saves\": {}, \"last_composited_tiles\": {}, \"destroyed\": {}}}{}\n",
        i,
        stat.width,
        stat.height,
        tx,
        ty,
        total_tiles,
        stat.max_allocated,
        stat.max_allocated,
        total_tiles * 4,
        flat_bytes,
        payload_bytes,
        padding_pixels,
        padding_bytes,
        padding_pct,
        stat.clears,
        stat.binds,
        stat.saves,
        stat.last_composited_tiles,
        stat.destroyed,
        if i + 1 == st.surface_stats.len() { "" } else { "," }
      ));
    }
    out.push_str("  ],\n");
    out.push_str(&format!(
      "  \"operations\": {{\n    \"new_surfaces\": {},\n    \"surface_entries_total\": {},\n    \"clear_tiles\": {},\n    \"tile_gets\": {},\n    \"tile_binds\": {},\n    \"tile_frag_tests\": {},\n    \"tile_frag_puts\": {},\n    \"tile_frag_rejects\": {},\n    \"tile_blend_tests\": {},\n    \"tile_blend_puts\": {},\n    \"tile_blend_rejects\": {},\n    \"fragment_tests_total\": {},\n    \"fragment_puts_total\": {},\n    \"fragment_rejects_total\": {},\n    \"checksum_ops\": {},\n    \"saves\": {},\n    \"last_checksum\": {}\n  }},\n",
      st.stats.new_surfaces,
      st.stats.surface_entries_total,
      st.stats.clear_tiles,
      st.stats.tile_gets,
      st.stats.tile_binds,
      st.stats.tile_frag_tests,
      st.stats.tile_frag_puts,
      st.stats.tile_frag_rejects,
      st.stats.tile_blend_tests,
      st.stats.tile_blend_puts,
      st.stats.tile_blend_rejects,
      st.stats.tile_frag_tests + st.stats.tile_blend_tests,
      st.stats.tile_frag_puts + st.stats.tile_blend_puts,
      st.stats.tile_frag_rejects + st.stats.tile_blend_rejects,
      st.stats.checksum_ops,
      st.stats.saves,
      st.last_checksum
    ));
    let frags = (st.stats.tile_frag_tests + st.stats.tile_blend_tests).max(1) as f64;
    out.push_str(&format!(
      "  \"indirection\": {{\n    \"page_table_binds\": {},\n    \"fragment_tests\": {},\n    \"bind_pct_of_fragments\": {:.6}\n  }}\n",
      st.stats.tile_binds,
      st.stats.tile_frag_tests + st.stats.tile_blend_tests,
      100.0 * st.stats.tile_binds as f64 / frags
    ));
    out.push_str("}\n");
    fs::write(path, out).with_context(|| format!("writing {}", path.display()))?;
    Ok(())
  }
}
