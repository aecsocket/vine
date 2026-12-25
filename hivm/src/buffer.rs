//! Generic linear memory for Vine/IVM: mutable `Buffer` extents + immutable
//! read-only `Blob`s.  No tiling or rendering semantics live here.
//!
//! `Buffer` is a linear ExtVal (COPY = false) holding a (slot, generation)
//! handle to one contiguous `Vec<u32>`.  Because linear ownership guarantees
//! at most one live handle refers to a slot at a time, buffer operations do not
//! take a global lock: disjoint buffers (e.g. per-tile scratch buffers) can be
//! accessed concurrently by different IVM workers.  Allocation/free metadata
//! uses a small mutex, while the hot load/store path only touches the owned
//! slot.
//!
//! `Blob` is a copyable handle to an immutable word slice frozen from a linear
//! `Buffer`.  Frozen blobs live for the runtime lifetime and can be read
//! concurrently from any number of workers with no lock (OnceLock publish).

use std::{
  cell::UnsafeCell,
  io::{BufWriter, Write},
  ops::Range,
  sync::{
    Mutex, OnceLock,
    atomic::{AtomicU32, Ordering},
  },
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
const MAX_SLOTS: usize = 4096;
const MAX_BLOBS: usize = 4096;

/// Opaque mutable linear-memory handle: low 16 bits = slot, high 16 bits = generation.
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
  // Linear: accidental dup/erase sets an IVM error flag.
  const COPY: bool = false;

  fn into_payload_static(value: Self) -> Word {
    Word::from_bits((value.0 as u64) << 3)
  }

  unsafe fn from_payload_static(payload: Word) -> Self {
    Self((payload.bits() >> 3) as u32)
  }
}

/// Opaque immutable read-only handle to a frozen Blob slot.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct BlobHandle(u32);

impl<'ivm> ExtTyRegister<'ivm> for BlobHandle {
  type With<'x> = Self;
}

impl<'ivm> ExtTyCastStatic<'ivm> for BlobHandle {
  // Copyable/read-only: safe to fan out to any number of workers.
  const COPY: bool = true;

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

struct SlotData {
  active: bool,
  generation: u16,
  data: Vec<u32>,
  byte_len: usize,
  stats: BufferStats,
}

struct BufferSlot {
  data: UnsafeCell<SlotData>,
}

struct AllocState {
  free: Vec<u16>,
  next_slot: u16,
  blob_next: u32,
}

pub struct BufferRuntime {
  slots: Box<[BufferSlot]>,
  blobs: Box<[OnceLock<Box<[u32]>>]>,
  alloc: Mutex<AllocState>,
  blob_refs: AtomicU32,
}

// SAFETY: `Buffer` handles are linear at the IVM level (`COPY = false`).
// The IVM's linearity invariant ensures each live Buffer slot has at most one
// active access chain, so operations on the same slot cannot run concurrently;
// operations on different slots touch disjoint UnsafeCells.  Allocation/free
// mutate slot metadata only while no handle to that slot is live (protected by
// `alloc`).  `Blob`s are published once via OnceLock and then read immutably.
unsafe impl Sync for BufferRuntime {}
unsafe impl Send for BufferRuntime {}

impl Default for BufferRuntime {
  fn default() -> Self {
    Self::new()
  }
}

impl BufferRuntime {
  pub fn new() -> Self {
    let slots = (0..MAX_SLOTS)
      .map(|_| BufferSlot {
        data: UnsafeCell::new(SlotData {
          active: false,
          generation: 1,
          data: Vec::new(),
          byte_len: 0,
          stats: BufferStats::default(),
        }),
      })
      .collect::<Vec<_>>()
      .into_boxed_slice();
    let blobs = (0..MAX_BLOBS).map(|_| OnceLock::new()).collect::<Vec<_>>().into_boxed_slice();
    Self {
      slots,
      blobs,
      // slot 0 is reserved so a zero handle is always invalid.
      alloc: Mutex::new(AllocState { free: Vec::new(), next_slot: 1, blob_next: 0 }),
      blob_refs: AtomicU32::new(0),
    }
  }

  #[inline]
  unsafe fn slot_mut(&self, handle: BufferHandle) -> Result<&mut SlotData, u32> {
    let slot = self.slots.get(handle.slot()).ok_or(ERR_INVALID)?;
    // SAFETY: see `unsafe impl Sync for BufferRuntime` above.  A live linear
    // handle is the unique owner of this slot; alloc/free only touch inactive
    // slots or slots whose handle has been consumed.
    let data = unsafe { &mut *slot.data.get() };
    if !data.active || data.generation != handle.generation() {
      return Err(ERR_STALE);
    }
    Ok(data)
  }

  #[inline]
  unsafe fn slot_shared(&self, handle: BufferHandle) -> Result<&SlotData, u32> {
    let slot = self.slots.get(handle.slot()).ok_or(ERR_INVALID)?;
    let data = unsafe { &*slot.data.get() };
    if !data.active || data.generation != handle.generation() {
      return Err(ERR_STALE);
    }
    Ok(data)
  }

  fn check_range(data: &[u32], offset: u32, len: u32) -> Result<Range<usize>, u32> {
    let start = offset as usize;
    let end = start.checked_add(len as usize).ok_or(ERR_BOUNDS)?;
    if end > data.len() {
      return Err(ERR_BOUNDS);
    }
    Ok(start..end)
  }

  fn alloc_impl(&self, len: u32) -> Result<BufferHandle, u32> {
    if len > MAX_WORDS {
      return Err(ERR_LEN);
    }
    let mut vec = Vec::new();
    vec.try_reserve_exact(len as usize).map_err(|_| ERR_LEN)?;
    vec.resize(len as usize, 0);
    let mut st = self.alloc.lock().unwrap();
    let slot = if let Some(slot) = st.free.pop() {
      slot
    } else {
      if st.next_slot as usize >= MAX_SLOTS {
        return Err(ERR_LEN);
      }
      let slot = st.next_slot;
      st.next_slot += 1;
      slot
    };
    // SAFETY: slot is not in the free list and no live handle refers to it.
    let d = unsafe { &mut *self.slots[slot as usize].data.get() };
    debug_assert!(!d.active);
    d.active = true;
    d.data = vec;
    d.byte_len = (len as usize).saturating_mul(4);
    d.stats.ext_calls += 1;
    d.stats.allocs += 1;
    Ok(BufferHandle::new(slot, d.generation))
  }

  fn alloc_bytes_impl(&self, bytes: &[u8]) -> Result<BufferHandle, u32> {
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
    let mut st = self.alloc.lock().unwrap();
    let slot = if let Some(slot) = st.free.pop() {
      slot
    } else {
      if st.next_slot as usize >= MAX_SLOTS {
        return Err(ERR_LEN);
      }
      let slot = st.next_slot;
      st.next_slot += 1;
      slot
    };
    let d = unsafe { &mut *self.slots[slot as usize].data.get() };
    debug_assert!(!d.active);
    d.active = true;
    d.data = data;
    d.byte_len = bytes.len();
    d.stats.ext_calls += 1;
    d.stats.allocs += 1;
    Ok(BufferHandle::new(slot, d.generation))
  }

  fn free_impl(&self, handle: BufferHandle) -> Result<(), u32> {
    let mut st = self.alloc.lock().unwrap();
    let d = unsafe { self.slot_mut(handle)? };
    d.active = false;
    d.data = Vec::new();
    d.byte_len = 0;
    d.generation = if d.generation == u16::MAX { 1 } else { d.generation + 1 };
    d.stats.ext_calls += 1;
    d.stats.frees += 1;
    let slot = handle.slot() as u16;
    st.free.push(slot);
    Ok(())
  }

  fn freeze_impl(&self, handle: BufferHandle) -> Result<BlobHandle, u32> {
    let mut st = self.alloc.lock().unwrap();
    if st.blob_next as usize >= MAX_BLOBS {
      return Err(ERR_LEN);
    }
    let blob_slot = st.blob_next;
    st.blob_next += 1;
    let d = unsafe { self.slot_mut(handle)? };
    let data = std::mem::take(&mut d.data);
    d.active = false;
    d.byte_len = 0;
    d.generation = if d.generation == u16::MAX { 1 } else { d.generation + 1 };
    d.stats.ext_calls += 1;
    d.stats.frees += 1;
    st.free.push(handle.slot() as u16);
    let boxed = data.into_boxed_slice();
    self.blobs[blob_slot as usize]
      .set(boxed)
      .map_err(|_| ERR_INVALID)?;
    self.blob_refs.fetch_add(1, Ordering::Relaxed);
    Ok(BlobHandle(blob_slot))
  }

  fn blob_data(&self, handle: BlobHandle) -> Option<&[u32]> {
    self.blobs.get(handle.0 as usize)?.get().map(|b| &b[..])
  }

  fn blob_len_impl(&self, handle: BlobHandle) -> u32 {
    self.blob_data(handle).map(|d| d.len() as u32).unwrap_or(0)
  }

  fn blob_load_u32_impl(&self, handle: BlobHandle, index: u32) -> Result<u32, u32> {
    let data = self.blob_data(handle).ok_or(ERR_INVALID)?;
    data.get(index as usize).copied().ok_or(ERR_BOUNDS)
  }

  fn len_impl(&self, handle: BufferHandle) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    Ok(d.data.len() as u32)
  }

  fn byte_len_impl(&self, handle: BufferHandle) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    Ok(d.byte_len as u32)
  }

  fn load_u32_impl(&self, handle: BufferHandle, index: u32) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    d.data.get(index as usize).copied().ok_or(ERR_BOUNDS)
  }

  fn store_u32_impl(&self, handle: BufferHandle, index: u32, value: u32) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    d.stats.ext_calls += 1;
    d.stats.store_u32 += 1;
    let slot = d.data.get_mut(index as usize).ok_or(ERR_BOUNDS)?;
    *slot = value;
    d.stats.words_written += 1;
    Ok(())
  }

  fn fill_impl(&self, handle: BufferHandle, offset: u32, len: u32, value: u32) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    d.stats.ext_calls += 1;
    d.stats.fills += 1;
    let range = Self::check_range(&d.data, offset, len)?;
    let n = range.len() as u64;
    d.data[range].fill(value);
    d.stats.words_written += n;
    Ok(())
  }

  fn copy_impl(&self, handle: BufferHandle, dst: u32, src: u32, len: u32) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    d.stats.ext_calls += 1;
    d.stats.copies += 1;
    let src_range = Self::check_range(&d.data, src, len)?;
    let dst_range = Self::check_range(&d.data, dst, len)?;
    let n = len as usize;
    if dst_range.start > src_range.start {
      for i in (0..n).rev() {
        d.data[dst_range.start + i] = d.data[src_range.start + i];
      }
    } else {
      for i in 0..n {
        d.data[dst_range.start + i] = d.data[src_range.start + i];
      }
    }
    d.stats.words_read += n as u64;
    d.stats.words_written += n as u64;
    Ok(())
  }

  fn read_u32s_impl(&self, handle: BufferHandle, offset: u32, len: u32) -> Result<Vec<u32>, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let range = Self::check_range(&d.data, offset, len)?;
    Ok(d.data[range].to_vec())
  }

  fn write_u32s_impl(&self, handle: BufferHandle, offset: u32, values: Vec<u32>) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    d.stats.ext_calls += 1;
    d.stats.write_u32s += 1;
    let len = u32::try_from(values.len()).unwrap_or(u32::MAX);
    let range = Self::check_range(&d.data, offset, len)?;
    d.data[range].copy_from_slice(&values);
    d.stats.words_written += len as u64;
    Ok(())
  }

  fn load_u8_impl(&self, handle: BufferHandle, offset: u32) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let off = offset as usize;
    if off >= d.byte_len {
      return Err(ERR_BOUNDS);
    }
    let word = *d.data.get(off / 4).unwrap();
    Ok((word >> ((off % 4) * 8)) & 0xFF)
  }

  fn load_u16_le_impl(&self, handle: BufferHandle, offset: u32) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let off = offset as usize;
    if off.checked_add(2).is_none_or(|end| end > d.byte_len) {
      return Err(ERR_BOUNDS);
    }
    let data = &d.data;
    let byte = |at: usize| (data[at / 4] >> ((at % 4) * 8)) & 0xFF;
    Ok(byte(off) | (byte(off + 1) << 8))
  }

  fn load_u32_le_impl(&self, handle: BufferHandle, offset: u32) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let off = offset as usize;
    if off.checked_add(4).is_none_or(|end| end > d.byte_len) {
      return Err(ERR_BOUNDS);
    }
    if off % 4 == 0 {
      Ok(d.data[off / 4])
    } else {
      let data = &d.data;
      let byte = |at: usize| (data[at / 4] >> ((at % 4) * 8)) & 0xFF;
      Ok(byte(off) | (byte(off + 1) << 8) | (byte(off + 2) << 16) | (byte(off + 3) << 24))
    }
  }

  fn export_ppm_impl(
    &self,
    handle: BufferHandle,
    path: &str,
    width: u32,
    height: u32,
  ) -> Result<(), u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let expected = width.checked_mul(height).ok_or(ERR_BOUNDS)?;
    if expected != d.data.len() as u32 {
      return Err(ERR_BOUNDS);
    }
    let file = std::fs::File::create(path).map_err(|_| ERR_IO)?;
    let mut out = BufWriter::new(file);
    write!(out, "P6\n{} {}\n255\n", width, height).map_err(|_| ERR_IO)?;
    for &pixel in &d.data {
      out
        .write_all(&[(pixel >> 16) as u8, (pixel >> 8) as u8, pixel as u8])
        .map_err(|_| ERR_IO)?;
    }
    out.flush().map_err(|_| ERR_IO)?;
    Ok(())
  }

  pub fn stats(&self) -> BufferStats {
    let mut total = BufferStats::default();
    for slot in self.slots.iter() {
      // SAFETY: diagnostics; callers observe after normalization or while no
      // worker is mutating a slot.  Reads are only of plain counters/activation.
      let d = unsafe { &*slot.data.get() };
      total.ext_calls += d.stats.ext_calls;
      total.allocs += d.stats.allocs;
      total.frees += d.stats.frees;
      total.load_u32 += d.stats.load_u32;
      total.store_u32 += d.stats.store_u32;
      total.read_u32s += d.stats.read_u32s;
      total.write_u32s += d.stats.write_u32s;
      total.fills += d.stats.fills;
      total.copies += d.stats.copies;
      total.exports += d.stats.exports;
      total.words_read += d.stats.words_read;
      total.words_written += d.stats.words_written;
      if d.active {
        total.live_buffers += 1;
        total.live_words += d.data.len() as u64;
      }
    }
    total
  }

  pub fn extrinsics<'ivm>(&'ivm self) -> impl Register<Host<'ivm>> {
    (
      ExtFn("hivm:buffer:alloc", move |len: u32| -> Result<BufferHandle, u32> { self.alloc_impl(len) }),
      ExtFn("hivm:buffer:free", move |handle: BufferHandle| -> Result<Nil, u32> {
        self.free_impl(handle).map(|()| Nil)
      }),
      ExtFn("hivm:buffer:len", move |handle: BufferHandle| -> (Result<u32, u32>, BufferHandle) {
        (self.len_impl(handle), handle)
      }),
      ExtFn(
        "hivm:buffer:load_u32",
        move |(handle, index): (BufferHandle, u32)| -> (Result<u32, u32>, BufferHandle) {
          (self.load_u32_impl(handle, index), handle)
        },
      ),
      ExtFn(
        "hivm:buffer:store_u32",
        move |(handle, index, value): (BufferHandle, u32, u32)| -> (Result<Nil, u32>, BufferHandle) {
          (self.store_u32_impl(handle, index, value).map(|()| Nil), handle)
        },
      ),
      ExtFn(
        "hivm:buffer:read_u32s",
        move |(handle, offset, len): (BufferHandle, u32, u32)| -> (Result<Vec<u32>, u32>, BufferHandle) {
          (self.read_u32s_impl(handle, offset, len), handle)
        },
      ),
      ExtFn(
        "hivm:buffer:write_u32s",
        move |(handle, offset, values): (BufferHandle, u32, Vec<u32>)| -> (Result<Nil, u32>, BufferHandle) {
          (self.write_u32s_impl(handle, offset, values).map(|()| Nil), handle)
        },
      ),
      ExtFn(
        "hivm:buffer:fill",
        move |(handle, offset, len, value): (BufferHandle, u32, u32, u32)| -> (Result<Nil, u32>, BufferHandle) {
          (self.fill_impl(handle, offset, len, value).map(|()| Nil), handle)
        },
      ),
      ExtFn(
        "hivm:buffer:copy",
        move |(handle, dst, src, len): (BufferHandle, u32, u32, u32)| -> (Result<Nil, u32>, BufferHandle) {
          (self.copy_impl(handle, dst, src, len).map(|()| Nil), handle)
        },
      ),
      ExtFn("hivm:buffer:from_file", move |path: String| -> Result<BufferHandle, u32> {
        let bytes = std::fs::read(&path).map_err(|_| ERR_IO)?;
        self.alloc_bytes_impl(&bytes)
      }),
      ExtFn("hivm:buffer:byte_len", move |handle: BufferHandle| -> (Result<u32, u32>, BufferHandle) {
        (self.byte_len_impl(handle), handle)
      }),
      ExtFn(
        "hivm:buffer:load_u8",
        move |(handle, offset): (BufferHandle, u32)| -> (Result<u32, u32>, BufferHandle) {
          (self.load_u8_impl(handle, offset), handle)
        },
      ),
      ExtFn(
        "hivm:buffer:load_u16_le",
        move |(handle, offset): (BufferHandle, u32)| -> (Result<u32, u32>, BufferHandle) {
          (self.load_u16_le_impl(handle, offset), handle)
        },
      ),
      ExtFn(
        "hivm:buffer:load_u32_le",
        move |(handle, offset): (BufferHandle, u32)| -> (Result<u32, u32>, BufferHandle) {
          (self.load_u32_le_impl(handle, offset), handle)
        },
      ),
      ExtFn(
        "hivm:buffer:export_ppm",
        move |(handle, path, width, height): (BufferHandle, String, u32, u32)| -> (Result<Nil, u32>, BufferHandle) {
          (self.export_ppm_impl(handle, &path, width, height).map(|()| Nil), handle)
        },
      ),
      // Immutable readonly Blob operations.  `freeze` consumes the linear Buffer.
      ExtFn("hivm:buffer:freeze", move |handle: BufferHandle| -> Result<BlobHandle, u32> {
        self.freeze_impl(handle)
      }),
      ExtFn("hivm:buffer:blob_len", move |handle: BlobHandle| -> (u32, BlobHandle) {
        (self.blob_len_impl(handle), handle)
      }),
      ExtFn(
        "hivm:buffer:blob_load_u32",
        move |(handle, index): (BlobHandle, u32)| -> (Result<u32, u32>, BlobHandle) {
          (self.blob_load_u32_impl(handle, index), handle)
        },
      ),
    )
  }
}

/// Register the buffer/blob ext fns into a `Host`.
pub fn extrinsics<'ivm>(runtime: &'ivm BufferRuntime) -> impl Register<Host<'ivm>> {
  runtime.extrinsics()
}

#[cfg(test)]
mod tests {
  use super::*;

  #[test]
  fn flat_buffer_lifetime_and_bounds() {
    let rt = BufferRuntime::new();
    let h = rt.alloc_impl(8).unwrap();
    assert_eq!(rt.len_impl(h).unwrap(), 8);
    rt.store_u32_impl(h, 3, 0x1234).unwrap();
    assert_eq!(rt.load_u32_impl(h, 3).unwrap(), 0x1234);
    assert!(rt.alloc_impl(MAX_WORDS + 1).is_err());
    assert_eq!(rt.load_u32_impl(h, 8).unwrap_err(), ERR_BOUNDS);
    rt.free_impl(h).unwrap();
    assert_eq!(rt.load_u32_impl(h, 0).unwrap_err(), ERR_STALE);
    // slot reuse bumps generation; old handle stays stale.
    let h2 = rt.alloc_impl(4).unwrap();
    assert_ne!(h, h2);
    assert_eq!(rt.load_u32_impl(h, 0).unwrap_err(), ERR_STALE);
    assert_eq!(rt.len_impl(h2).unwrap(), 4);
    let st = rt.stats();
    assert_eq!(st.live_buffers, 1);
    assert_eq!(st.live_words, 4);
    rt.free_impl(h2).unwrap();
    assert_eq!(rt.stats().live_buffers, 0);
    assert_eq!(rt.stats().live_words, 0);
  }

  #[test]
  fn freeze_buffer_becomes_immutable_blob() {
    let rt = BufferRuntime::new();
    let h = rt.alloc_impl(4).unwrap();
    for i in 0..4 { rt.store_u32_impl(h, i, 10 + i).unwrap(); }
    let b = rt.freeze_impl(h).unwrap();
    assert_eq!(rt.blob_len_impl(b), 4);
    assert_eq!(rt.blob_load_u32_impl(b, 2).unwrap(), 12);
    assert_eq!(rt.blob_load_u32_impl(b, 4).unwrap_err(), ERR_BOUNDS);
    assert_eq!(rt.load_u32_impl(h, 0).unwrap_err(), ERR_STALE);
    assert_eq!(rt.stats().live_buffers, 0);
  }
}
