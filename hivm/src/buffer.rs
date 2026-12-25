//! Experimental flat linear buffers for Vine/IVM.
//!
//! A `Buffer` is one contiguous `Vec<u32>` owned by a host-side table. Vine
//! only sees an opaque `(slot, generation)` handle (packed into an `ExtVal`)
//! plus a small set of explicit operations. This is intentionally a prototype
//! for the "flat extent" option from `slop/MEMORY.md`: no paging, no per-word
//! net nodes, one whole-allocation lifetime, bulk fill/copy/export.

use std::{
  io::{BufWriter, Write},
  ops::Range,
  sync::{Arc, Mutex},
};

use ivm::{
  host::{
    Host,
    ext::{ExtFn, ExtTyRegister, common::Nil},
  },
  runtime::{ext::ExtTyCastStatic, word::Word},
};
use vine_util::register::Register;

pub const ERR_INVALID: u32 = 1;
pub const ERR_BOUNDS: u32 = 2;
pub const ERR_LEN: u32 = 3;
pub const ERR_IO: u32 = 4;
pub const ERR_STALE: u32 = 5;

const MAX_WORDS: u32 = 1 << 28;

/// Opaque handle: low 16 bits = slot, high 16 bits = generation.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct BufferHandle(u32);

impl BufferHandle {
  fn new(slot: u16, generation: u16) -> Self {
    Self(((generation as u32) << 16) | slot as u32)
  }

  fn slot(self) -> usize {
    (self.0 & 0xFFFF) as usize
  }

  fn generation(self) -> u16 {
    (self.0 >> 16) as u16
  }
}

impl<'ivm> ExtTyRegister<'ivm> for BufferHandle {
  type With<'x> = Self;
}

impl<'ivm> ExtTyCastStatic<'ivm> for BufferHandle {
  // Linear at the IVM level too: accidental dup/erase sets an IVM error flag.
  const COPY: bool = false;

  fn into_payload_static(value: Self) -> Word {
    Word::from_bits((value.0 as u64) << 3)
  }

  unsafe fn from_payload_static(payload: Word) -> Self {
    Self((payload.bits() >> 3) as u32)
  }
}

#[derive(Clone, Copy, Debug, Default)]
pub struct BufferStats {
  pub ext_calls: u64,
  pub allocs: u64,
  pub frees: u64,
  pub live_buffers: u64,
  pub live_words: u64,
  pub load_u32: u64,
  pub store_u32: u64,
  pub read_u32s: u64,
  pub write_u32s: u64,
  pub fills: u64,
  pub copies: u64,
  pub exports: u64,
  pub words_read: u64,
  pub words_written: u64,
}

struct Slot {
  generation: u16,
  data: Option<Vec<u32>>,
  byte_len: usize,
}

pub struct BufferState {
  slots: Vec<Slot>,
  free: Vec<u32>,
  pub stats: BufferStats,
}

impl BufferState {
  fn new() -> Self {
    Self {
      // slot 0 is reserved so a zero handle is always invalid.
      slots: vec![Slot { generation: 0, data: None, byte_len: 0 }],
      free: Vec::new(),
      stats: BufferStats::default(),
    }
  }

  fn resolve(&self, handle: BufferHandle) -> Result<usize, u32> {
    let slot = handle.slot();
    let entry = self.slots.get(slot).ok_or(ERR_INVALID)?;
    if entry.data.is_none() {
      return Err(ERR_STALE);
    }
    if entry.generation != handle.generation() {
      return Err(ERR_STALE);
    }
    Ok(slot)
  }

  fn data(&self, handle: BufferHandle) -> Result<&[u32], u32> {
    let slot = self.resolve(handle)?;
    Ok(self.slots[slot].data.as_deref().unwrap())
  }

  fn data_mut(&mut self, handle: BufferHandle) -> Result<&mut Vec<u32>, u32> {
    let slot = self.resolve(handle)?;
    Ok(self.slots[slot].data.as_mut().unwrap())
  }

  fn alloc(&mut self, len: u32) -> Result<BufferHandle, u32> {
    if len > MAX_WORDS {
      return Err(ERR_LEN);
    }
    let mut data = Vec::new();
    data.try_reserve_exact(len as usize).map_err(|_| ERR_LEN)?;
    data.resize(len as usize, 0);

    let slot = self.place(data);
    let slot = slot?;
    self.slots[slot as usize].byte_len = (len as usize).saturating_mul(4);
    let handle = BufferHandle::new(slot as u16, self.slots[slot as usize].generation);
    self.stats.allocs += 1;
    self.stats.live_buffers += 1;
    self.stats.live_words += len as u64;
    Ok(handle)
  }

  fn place(&mut self, data: Vec<u32>) -> Result<u32, u32> {
    let slot = if let Some(slot) = self.free.pop() {
      let entry = &mut self.slots[slot as usize];
      let generation = entry.generation.wrapping_add(1);
      entry.generation = if generation == 0 { 1 } else { generation };
      entry.data = Some(data);
      entry.byte_len = 0;
      slot
    } else {
      let slot = u16::try_from(self.slots.len()).map_err(|_| ERR_LEN)?;
      self.slots.push(Slot { generation: 1, data: Some(data), byte_len: 0 });
      slot as u32
    };
    Ok(slot)
  }

  fn alloc_from_bytes(&mut self, bytes: &[u8]) -> Result<BufferHandle, u32> {
    let words = bytes.len().div_ceil(4);
    if words > MAX_WORDS as usize {
      return Err(ERR_LEN);
    }
    let mut data = Vec::new();
    data.try_reserve_exact(words).map_err(|_| ERR_LEN)?;
    data.resize(words, 0);
    for (index, &byte) in bytes.iter().enumerate() {
      data[index / 4] |= (byte as u32) << ((index % 4) * 8);
    }
    let slot = self.place(data)?;
    self.slots[slot as usize].byte_len = bytes.len();
    let handle = BufferHandle::new(slot as u16, self.slots[slot as usize].generation);
    self.stats.allocs += 1;
    self.stats.live_buffers += 1;
    self.stats.live_words += words as u64;
    Ok(handle)
  }

  fn free(&mut self, handle: BufferHandle) -> Result<(), u32> {
    let slot = self.resolve(handle)?;
    let data = self.slots[slot].data.take().unwrap();
    self.slots[slot].byte_len = 0;
    self.stats.live_buffers -= 1;
    self.stats.live_words -= data.len() as u64;
    self.free.push(slot as u32);
    self.stats.frees += 1;
    Ok(())
  }

  fn check_range(data: &[u32], offset: u32, len: u32) -> Result<Range<usize>, u32> {
    let start = offset as usize;
    let end = start.checked_add(len as usize).ok_or(ERR_BOUNDS)?;
    if end > data.len() {
      return Err(ERR_BOUNDS);
    }
    Ok(start..end)
  }
}

#[derive(Clone)]
pub struct BufferRuntime {
  state: Arc<Mutex<BufferState>>,
}

impl Default for BufferRuntime {
  fn default() -> Self {
    Self::new()
  }
}

impl BufferRuntime {
  pub fn new() -> Self {
    Self { state: Arc::new(Mutex::new(BufferState::new())) }
  }

  pub fn stats(&self) -> BufferStats {
    self.state.lock().unwrap().stats
  }

  pub fn extrinsics<'ivm>(&self) -> impl Register<Host<'ivm>> {
    let s = &self.state;
    (
      ExtFn("hivm:buffer:alloc", {
        let s = Arc::clone(s);
        move |len: u32| -> Result<BufferHandle, u32> {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          state.alloc(len)
        }
      }),
      ExtFn("hivm:buffer:free", {
        let s = Arc::clone(s);
        move |handle: BufferHandle| -> Result<Nil, u32> {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          state.free(handle).map(|()| Nil)
        }
      }),
      ExtFn("hivm:buffer:len", {
        let s = Arc::clone(s);
        move |handle: BufferHandle| -> (Result<u32, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          let result = state.data(handle).map(|data| data.len() as u32);
          (result, handle)
        }
      }),
      ExtFn("hivm:buffer:load_u32", {
        let s = Arc::clone(s);
        move |(handle, index): (BufferHandle, u32)| -> (Result<u32, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          state.stats.load_u32 += 1;
          let result = match state.data(handle) {
            Ok(data) => match data.get(index as usize).copied() {
              Some(value) => Ok(value),
              None => Err(ERR_BOUNDS),
            },
            Err(err) => Err(err),
          };
          if result.is_ok() {
            state.stats.words_read += 1;
          }
          (result, handle)
        }
      }),
      ExtFn("hivm:buffer:store_u32", {
        let s = Arc::clone(s);
        move |(handle, index, value): (BufferHandle, u32, u32)| -> (Result<Nil, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          state.stats.store_u32 += 1;
          let result = match state.data_mut(handle) {
            Ok(data) => match data.get_mut(index as usize) {
              Some(slot) => {
                *slot = value;
                state.stats.words_written += 1;
                Ok(Nil)
              }
              None => Err(ERR_BOUNDS),
            },
            Err(err) => Err(err),
          };
          (result, handle)
        }
      }),
      ExtFn("hivm:buffer:read_u32s", {
        let s = Arc::clone(s);
        move |(handle, offset, len): (BufferHandle, u32, u32)| -> (Result<Vec<u32>, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          state.stats.read_u32s += 1;
          let result = (|| {
            let data = state.data(handle)?;
            let range = BufferState::check_range(data, offset, len)?;
            Ok(data[range].to_vec())
          })();
          if result.is_ok() {
            state.stats.words_read += len as u64;
          }
          (result, handle)
        }
      }),
      ExtFn("hivm:buffer:write_u32s", {
        let s = Arc::clone(s);
        move |(handle, offset, values): (BufferHandle, u32, Vec<u32>)| -> (Result<Nil, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          state.stats.write_u32s += 1;
          let len = u32::try_from(values.len()).unwrap_or(u32::MAX);
          let result = (|| {
            let data = state.data_mut(handle)?;
            let range = BufferState::check_range(data, offset, len)?;
            data[range].copy_from_slice(&values);
            state.stats.words_written += len as u64;
            Ok(Nil)
          })();
          (result, handle)
        }
      }),
      ExtFn("hivm:buffer:fill", {
        let s = Arc::clone(s);
        move |(handle, offset, len, value): (BufferHandle, u32, u32, u32)| -> (Result<Nil, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          state.stats.fills += 1;
          let result = (|| {
            let data = state.data_mut(handle)?;
            let range = BufferState::check_range(data, offset, len)?;
            data[range].fill(value);
            state.stats.words_written += len as u64;
            Ok(Nil)
          })();
          (result, handle)
        }
      }),
      ExtFn("hivm:buffer:copy", {
        let s = Arc::clone(s);
        move |(handle, dst_offset, src_offset, len): (BufferHandle, u32, u32, u32)| -> (Result<Nil, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          state.stats.copies += 1;
          let result = (|| {
            let data = state.data_mut(handle)?;
            let src = BufferState::check_range(data, src_offset, len)?;
            let dst = BufferState::check_range(data, dst_offset, len)?;
            if dst.start > src.start {
              for i in (0..len as usize).rev() {
                data[dst.start + i] = data[src.start + i];
              }
            } else {
              for i in 0..len as usize {
                data[dst.start + i] = data[src.start + i];
              }
            }
            state.stats.words_read += len as u64;
            state.stats.words_written += len as u64;
            Ok(Nil)
          })();
          (result, handle)
        }
      }),
      ExtFn("hivm:buffer:from_file", {
        let s = Arc::clone(s);
        move |path: String| -> Result<BufferHandle, u32> {
          let bytes = std::fs::read(&path).map_err(|_| ERR_IO)?;
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          state.alloc_from_bytes(&bytes)
        }
      }),
      ExtFn("hivm:buffer:byte_len", {
        let s = Arc::clone(s);
        move |handle: BufferHandle| -> (Result<u32, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          let result = match state.resolve(handle) {
            Ok(slot) => Ok(state.slots[slot].byte_len as u32),
            Err(err) => Err(err),
          };
          (result, handle)
        }
      }),
      ExtFn("hivm:buffer:load_u8", {
        let s = Arc::clone(s);
        move |(handle, offset): (BufferHandle, u32)| -> (Result<u32, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          let result = match state.resolve(handle) {
            Ok(slot) => {
              let entry = &state.slots[slot];
              let off = offset as usize;
              if off < entry.byte_len {
                let word = entry.data.as_ref().unwrap()[off / 4];
                Ok((word >> ((off % 4) * 8)) & 0xFF)
              } else {
                Err(ERR_BOUNDS)
              }
            }
            Err(err) => Err(err),
          };
          if result.is_ok() {
            state.stats.words_read += 1;
          }
          (result, handle)
        }
      }),
      ExtFn("hivm:buffer:load_u16_le", {
        let s = Arc::clone(s);
        move |(handle, offset): (BufferHandle, u32)| -> (Result<u32, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          let result = match state.resolve(handle) {
            Ok(slot) => {
              let entry = &state.slots[slot];
              let off = offset as usize;
              if off.checked_add(2).is_some_and(|end| end <= entry.byte_len) {
                let data = entry.data.as_ref().unwrap();
                let byte = |at: usize| (data[at / 4] >> ((at % 4) * 8)) & 0xFF;
                Ok(byte(off) | (byte(off + 1) << 8))
              } else {
                Err(ERR_BOUNDS)
              }
            }
            Err(err) => Err(err),
          };
          if result.is_ok() {
            state.stats.words_read += 1;
          }
          (result, handle)
        }
      }),
      ExtFn("hivm:buffer:load_u32_le", {
        let s = Arc::clone(s);
        move |(handle, offset): (BufferHandle, u32)| -> (Result<u32, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          let result = match state.resolve(handle) {
            Ok(slot) => {
              let entry = &state.slots[slot];
              let off = offset as usize;
              if off % 4 == 0 && off.checked_add(4).is_some_and(|end| end <= entry.byte_len) {
                Ok(entry.data.as_ref().unwrap()[off / 4])
              } else if off.checked_add(4).is_some_and(|end| end <= entry.byte_len) {
                let data = entry.data.as_ref().unwrap();
                let byte = |at: usize| (data[at / 4] >> ((at % 4) * 8)) & 0xFF;
                Ok(byte(off) | (byte(off + 1) << 8) | (byte(off + 2) << 16) | (byte(off + 3) << 24))
              } else {
                Err(ERR_BOUNDS)
              }
            }
            Err(err) => Err(err),
          };
          if result.is_ok() {
            state.stats.words_read += 1;
          }
          (result, handle)
        }
      }),
      ExtFn("hivm:buffer:export_ppm", {
        let s = Arc::clone(s);
        move |(handle, path, width, height): (BufferHandle, String, u32, u32)| -> (Result<Nil, u32>, BufferHandle) {
          let mut state = s.lock().unwrap();
          state.stats.ext_calls += 1;
          state.stats.exports += 1;
          let result = (|| {
            let expected = width.checked_mul(height).ok_or(ERR_BOUNDS)?;
            if expected != state.data(handle)?.len() as u32 {
              return Err(ERR_BOUNDS);
            }
            let data = state.data(handle)?.to_vec();
            let file = std::fs::File::create(&path).map_err(|_| ERR_IO)?;
            let mut out = BufWriter::new(file);
            write!(out, "P6\n{} {}\n255\n", width, height).map_err(|_| ERR_IO)?;
            for &pixel in &data {
              out
                .write_all(&[(pixel >> 16) as u8, (pixel >> 8) as u8, pixel as u8])
                .map_err(|_| ERR_IO)?;
            }
            out.flush().map_err(|_| ERR_IO)?;
            state.stats.words_read += expected as u64;
            Ok(Nil)
          })();
          (result, handle)
        }
      }),
    )
  }
}

/// Register the experimental buffer ext fns into any `Host` (including the
/// display-capable `hivm` binary).
pub fn extrinsics<'ivm>(runtime: &BufferRuntime) -> impl Register<Host<'ivm>> {
  runtime.extrinsics()
}

#[cfg(test)]
mod tests {
  use super::*;

  #[test]
  fn flat_buffer_table_lifetime_and_bounds() {
    let rt = BufferRuntime::new();
    let mut state = rt.state.lock().unwrap();
    let h = state.alloc(8).unwrap();
    assert_eq!(state.data(h).unwrap().len(), 8);
    state.data_mut(h).unwrap()[3] = 0x1234;
    assert_eq!(state.data(h).unwrap()[3], 0x1234);
    assert!(state.alloc(MAX_WORDS + 1).is_err());
    assert!(BufferState::check_range(state.data(h).unwrap(), 7, 2).is_err());
    assert!(BufferState::check_range(state.data(h).unwrap(), u32::MAX, 1).is_err());
    state.free(h).unwrap();
    assert_eq!(state.data(h).unwrap_err(), ERR_STALE);
    // slot reuse bumps generation; old handle stays stale.
    let h2 = state.alloc(4).unwrap();
    assert_ne!(h, h2);
    assert_eq!(state.data(h).unwrap_err(), ERR_STALE);
    assert_eq!(state.data(h2).unwrap().len(), 4);
    assert_eq!(state.stats.live_buffers, 1);
    assert_eq!(state.stats.live_words, 4);
    state.free(h2).unwrap();
    assert_eq!(state.stats.live_buffers, 0);
    assert_eq!(state.stats.live_words, 0);
  }
}
