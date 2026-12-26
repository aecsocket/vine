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
    Arc, Mutex, OnceLock,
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

pub const ERR_OK: u32 = 0;
pub const ERR_INVALID: u32 = 1;
pub const ERR_BOUNDS: u32 = 2;
pub const ERR_LEN: u32 = 3;
pub const ERR_IO: u32 = 4;
pub const ERR_STALE: u32 = 5;

const MAX_WORDS: u32 = 1 << 28;
const MAX_SLOTS: usize = 4096;
const MAX_BLOBS: usize = 4096;

// Packed `CursorHandle` ExtVal payload layout (45 bits total):
//   bits  0..28 : word offset into the owned Buffer (u32, 28 bits)
//   bits 28..37 : cursor slot generation (9 bits, 1..=511)
//   bits 37..45 : cursor slot index (8 bits, slots 1..=255; 0 invalid)
// The cursor slot in `BufferRuntime` holds ownership of the linear
// `BufferHandle` and a sticky error code; the hot word offset lives in the
// ExtVal itself so seek/read_next/write_next never mutate cursor metadata for
// positioning and never allocate a `Pair` for multi-input/multi-output calls.
const CURSOR_SLOT_BITS: u32 = 8;
const CURSOR_GEN_BITS: u32 = 9;
const CURSOR_OFF_BITS: u32 = 28;
const CURSOR_SLOT_MASK: u64 = (1 << CURSOR_SLOT_BITS) - 1;
const CURSOR_GEN_MASK: u64 = (1 << CURSOR_GEN_BITS) - 1;
const CURSOR_OFF_MASK: u64 = (1 << CURSOR_OFF_BITS) - 1;
const CURSOR_GEN_SHIFT: u32 = CURSOR_OFF_BITS;
const CURSOR_SLOT_SHIFT: u32 = CURSOR_OFF_BITS + CURSOR_GEN_BITS;
const MAX_CURSORS: usize = 1 << CURSOR_SLOT_BITS;
const MAX_CURSOR_OFF: u32 = CURSOR_OFF_MASK as u32;
const MAX_CURSOR_GEN: u16 = CURSOR_GEN_MASK as u16;

/// Flat growable Buffer growth policy.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum GrowthPolicy {
  /// Double capacity when growing (default amortized O(1)).
  Double,
  /// Grow ~1.5x (less slack, more copies).
  Growth15,
  /// Grow to exact needed size (no slack, O(n^2) append; tests only).
  Exact,
}

impl GrowthPolicy {
  fn next_capacity(self, current: usize, needed: usize) -> usize {
    let needed = needed.max(1);
    match self {
      GrowthPolicy::Exact => needed,
      GrowthPolicy::Double => {
        let mut cap = current.max(4);
        while cap < needed { cap = cap.saturating_mul(2); }
        cap
      }
      GrowthPolicy::Growth15 => {
        let mut cap = current.max(4);
        while cap < needed { cap = cap.saturating_add((cap / 2).max(1)); }
        cap
      }
    }
  }
}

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

/// Opaque linear sequential cursor over an owned `Buffer`.
///
/// The 45-bit ExtVal payload packs the cursor slot/generation and current word
/// offset. `CursorHandle` is linear (`COPY = false`); creating a cursor
/// consumes the `Buffer` handle and transfers exclusive ownership to the
/// cursor slot, so the buffer cannot be freed while the cursor exists. Use
/// `into_buffer` or `free` to end the cursor's ownership.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct CursorHandle(u64);

impl CursorHandle {
  fn new(slot: u8, generation: u16, offset: u32) -> Self {
    Self(
      (offset as u64 & CURSOR_OFF_MASK)
        | ((generation as u64 & CURSOR_GEN_MASK) << CURSOR_GEN_SHIFT)
        | ((slot as u64 & CURSOR_SLOT_MASK) << CURSOR_SLOT_SHIFT),
    )
  }

  fn slot(self) -> usize {
    ((self.0 >> CURSOR_SLOT_SHIFT) & CURSOR_SLOT_MASK) as usize
  }

  fn generation(self) -> u16 {
    ((self.0 >> CURSOR_GEN_SHIFT) & CURSOR_GEN_MASK) as u16
  }

  fn offset(self) -> u32 {
    (self.0 & CURSOR_OFF_MASK) as u32
  }

  fn with_offset(self, offset: u32) -> Self {
    Self((self.0 & !CURSOR_OFF_MASK) | (offset as u64 & CURSOR_OFF_MASK))
  }

  fn is_zero(self) -> bool {
    self.0 == 0
  }
}

impl<'ivm> ExtTyRegister<'ivm> for CursorHandle {
  type With<'x> = Self;
}

impl<'ivm> ExtTyCastStatic<'ivm> for CursorHandle {
  // Linear sequential stream capability: duplication/erasure is flagged.
  const COPY: bool = false;

  fn into_payload_static(value: Self) -> Word {
    debug_assert!(
      value.0
        <= (CURSOR_OFF_MASK
          | (CURSOR_GEN_MASK << CURSOR_GEN_SHIFT)
          | (CURSOR_SLOT_MASK << CURSOR_SLOT_SHIFT))
    );
    Word::from_bits(value.0 << 3)
  }

  unsafe fn from_payload_static(payload: Word) -> Self {
    Self((payload.bits() >> 3) & ((1u64 << 45) - 1))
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
  // Cumulative/capacity-accounting counters (diagnostics only).
  pub alloc_words: u64,
  pub free_words: u64,
  pub freeze_words: u64,
  pub live_blobs: u64,
  pub blob_words: u64,
  pub peak_live_words: u64,
  pub peak_total_words: u64,
  // Growable flat Buffer diagnostics.
  pub live_logical_words: u64,
  pub reallocs: u64,
  pub realloc_copy_words: u64,
  pub reserves: u64,
  pub resizes: u64,
  pub truncates: u64,
  pub shrinks: u64,
  pub appends: u64,
  pub appended_words: u64,
  pub appended_bytes: u64,
  pub extend_buffer_words: u64,
  pub extend_blob_words: u64,
  pub bytes_written: u64,
  // Direct byte-range ingest (e.g. Asset -> Buffer read/DMA, no List staging).
  pub read_into_calls: u64,
  pub read_into_bytes: u64,
  // Packed sequential cursor primitive diagnostics.
  pub cursor_reads: u64,
  pub cursor_writes: u64,
  pub cursor_seeks: u64,
}

/// Shared backing for disjoint linear regions created by `Buffer::split`.
/// Regions prove disjointness through linear ownership; each child accesses
/// only its own `[offset, offset+len)` subrange.  `UnsafeCell` permits
/// concurrent disjoint mutable access across child slots (no global lock).
struct RegionBacking {
  words: Box<[UnsafeCell<u32>]>,
}
unsafe impl Sync for RegionBacking {}
unsafe impl Send for RegionBacking {}

enum BufferData {
  Owned(Vec<u32>),
  Region { backing: Arc<RegionBacking>, offset: usize, len: usize },
}

impl BufferData {
  #[inline]
  fn len(&self) -> usize {
    match self {
      BufferData::Owned(v) => v.len(),
      BufferData::Region { len, .. } => *len,
    }
  }

}

struct SlotData {
  active: bool,
  generation: u16,
  data: BufferData,
  byte_len: usize,
  cursor_owned: bool,
  stats: BufferStats,
  /// Cached base pointer and word length for the hot load/store path.
  /// Valid while `active`; refreshed whenever `data` is installed/changed.
  ptr: *mut u32,
  words: usize,
}

impl SlotData {
  fn refresh_ptr(&mut self) {
    let len = self.data.len();
    self.words = len;
    self.ptr = match &mut self.data {
      BufferData::Owned(v) => v.as_mut_ptr(),
      BufferData::Region { backing, offset, .. } => {
        // SAFETY: offset <= backing.len; pointer arithmetic within backing.
        unsafe { backing.words.as_ptr().add(*offset) as *mut u32 }
      }
    };
  }

  #[inline]
  unsafe fn load(&self, index: usize) -> u32 {
    unsafe { *self.ptr.add(index) }
  }

  #[inline]
  unsafe fn store(&mut self, index: usize, value: u32) {
    unsafe { *self.ptr.add(index) = value; }
  }

  #[inline]
  fn capacity(&self) -> usize {
    match &self.data {
      BufferData::Owned(v) => v.capacity(),
      BufferData::Region { len, .. } => *len,
    }
  }

  #[inline]
  fn as_slice(&self) -> &[u32] {
    if self.words == 0 {
      &[]
    } else {
      // SAFETY: active slot's `ptr`/`words` describe its disjoint logical range.
      unsafe { std::slice::from_raw_parts(self.ptr, self.words) }
    }
  }

  #[inline]
  fn as_slice_mut(&mut self) -> &mut [u32] {
    if self.words == 0 {
      &mut []
    } else {
      // SAFETY: linear handle ownership guarantees exclusive access to this
      // slot's disjoint range (split siblings touch disjoint ranges).
      unsafe { std::slice::from_raw_parts_mut(self.ptr, self.words) }
    }
  }

  #[inline]
  fn owned_mut(&mut self) -> Result<&mut Vec<u32>, u32> {
    match &mut self.data {
      BufferData::Owned(v) => Ok(v),
      BufferData::Region { .. } => Err(ERR_LEN),
    }
  }
}

struct BufferSlot {
  data: UnsafeCell<SlotData>,
}

struct CursorState {
  active: bool,
  generation: u16,
  buffer: BufferHandle,
  error: u32,
}

struct CursorSlot {
  state: UnsafeCell<CursorState>,
}

impl Default for CursorState {
  fn default() -> Self {
    Self { active: false, generation: 0, buffer: BufferHandle(0), error: ERR_OK }
  }
}

struct FrozenData {
  words: Box<[u32]>,
  byte_len: usize,
}

struct AllocState {
  free: Vec<u16>,
  next_slot: u16,
  cursor_free: Vec<u8>,
  cursor_next: usize,
  blob_next: u32,
  alloc_words: u64,
  free_words: u64,
  freeze_words: u64,
  live_words: u64,
  live_blobs: u64,
  blob_words: u64,
  peak_live_words: u64,
  peak_total_words: u64,
}

impl AllocState {
  fn new() -> Self {
    Self {
      free: Vec::new(),
      next_slot: 1,
      cursor_free: Vec::new(),
      cursor_next: 1,
      blob_next: 0,
      alloc_words: 0,
      free_words: 0,
      freeze_words: 0,
      live_words: 0,
      live_blobs: 0,
      blob_words: 0,
      peak_live_words: 0,
      peak_total_words: 0,
    }
  }

  fn note_alloc(&mut self, words: u64) {
    self.alloc_words += words;
    self.live_words += words;
    self.peak_live_words = self.peak_live_words.max(self.live_words);
    self.peak_total_words = self.peak_total_words.max(self.live_words + self.blob_words);
  }

  fn note_free(&mut self, words: u64) {
    self.free_words += words;
    self.live_words = self.live_words.saturating_sub(words);
  }

  fn note_freeze(&mut self, words: u64) {
    self.freeze_words += words;
    self.live_words = self.live_words.saturating_sub(words);
    self.blob_words += words;
    self.live_blobs += 1;
    self.peak_total_words = self.peak_total_words.max(self.live_words + self.blob_words);
  }
}

pub struct BufferRuntime {
  slots: Box<[BufferSlot]>,
  cursors: Box<[CursorSlot]>,
  blobs: Box<[OnceLock<FrozenData>]>,
  alloc: Mutex<AllocState>,
  blob_refs: AtomicU32,
  growth: GrowthPolicy,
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
    Self::with_growth_policy(GrowthPolicy::Double)
  }

  pub fn with_growth_policy(growth: GrowthPolicy) -> Self {
    let slots = (0..MAX_SLOTS)
      .map(|_| BufferSlot {
        data: UnsafeCell::new(SlotData {
          active: false,
          generation: 1,
          data: BufferData::Owned(Vec::new()),
          byte_len: 0,
          cursor_owned: false,
          stats: BufferStats::default(),
          ptr: std::ptr::null_mut(),
          words: 0,
        }),
      })
      .collect::<Vec<_>>()
      .into_boxed_slice();
    let cursors = (0..MAX_CURSORS)
      .map(|_| CursorSlot { state: UnsafeCell::new(CursorState::default()) })
      .collect::<Vec<_>>()
      .into_boxed_slice();
    let blobs = (0..MAX_BLOBS).map(|_| OnceLock::new()).collect::<Vec<_>>().into_boxed_slice();
    Self {
      slots,
      cursors,
      blobs,
      // slot 0 is reserved so a zero handle is always invalid.
      alloc: Mutex::new(AllocState::new()),
      blob_refs: AtomicU32::new(0),
      growth,
    }
  }

  #[inline]
  unsafe fn slot_mut(&self, handle: BufferHandle) -> Result<&mut SlotData, u32> {
    let data = unsafe { self.slot_raw_mut(handle)? };
    if data.cursor_owned {
      // A live cursor owns the buffer exclusively until into_buffer/free.
      return Err(ERR_STALE);
    }
    Ok(data)
  }

  #[inline]
  unsafe fn slot_shared(&self, handle: BufferHandle) -> Result<&SlotData, u32> {
    let data = unsafe { self.slot_raw_shared(handle)? };
    if data.cursor_owned {
      return Err(ERR_STALE);
    }
    Ok(data)
  }

  /// Buffer slot access ignoring cursor ownership (used by the cursor that
  /// owns this buffer; linear cursor ownership guarantees exclusivity).
  #[inline]
  unsafe fn slot_raw_shared(&self, handle: BufferHandle) -> Result<&SlotData, u32> {
    if handle.generation() == 0 {
      return Err(ERR_INVALID);
    }
    let slot = self.slots.get(handle.slot()).ok_or(ERR_INVALID)?;
    // SAFETY: see `unsafe impl Sync for BufferRuntime` above.  A live linear
    // handle is the unique owner of this slot; alloc/free only touch inactive
    // slots or slots whose handle has been consumed.
    let data = unsafe { &*slot.data.get() };
    if !data.active || data.generation != handle.generation() {
      return Err(ERR_STALE);
    }
    Ok(data)
  }

  #[inline]
  unsafe fn slot_raw_mut(&self, handle: BufferHandle) -> Result<&mut SlotData, u32> {
    if handle.generation() == 0 {
      return Err(ERR_INVALID);
    }
    let slot = self.slots.get(handle.slot()).ok_or(ERR_INVALID)?;
    // SAFETY: see `unsafe impl Sync for BufferRuntime` above.
    let data = unsafe { &mut *slot.data.get() };
    if !data.active || data.generation != handle.generation() {
      return Err(ERR_STALE);
    }
    Ok(data)
  }

  #[inline]
  unsafe fn cursor_state(&self, handle: CursorHandle) -> Result<&CursorState, u32> {
    if handle.is_zero() || handle.generation() == 0 {
      return Err(ERR_INVALID);
    }
    let slot = self.cursors.get(handle.slot()).ok_or(ERR_INVALID)?;
    let state = unsafe { &*slot.state.get() };
    if !state.active || state.generation != handle.generation() {
      return Err(ERR_STALE);
    }
    Ok(state)
  }

  #[inline]
  unsafe fn cursor_state_mut(&self, handle: CursorHandle) -> Result<&mut CursorState, u32> {
    if handle.is_zero() || handle.generation() == 0 {
      return Err(ERR_INVALID);
    }
    let slot = self.cursors.get(handle.slot()).ok_or(ERR_INVALID)?;
    let state = unsafe { &mut *slot.state.get() };
    if !state.active || state.generation != handle.generation() {
      return Err(ERR_STALE);
    }
    Ok(state)
  }

  fn cursor_gen_next(generation: u16) -> u16 {
    let next = generation.wrapping_add(1) & MAX_CURSOR_GEN;
    if next == 0 { 1 } else { next }
  }

  fn check_range(data: &[u32], offset: u32, len: u32) -> Result<Range<usize>, u32> {
    let start = offset as usize;
    let end = start.checked_add(len as usize).ok_or(ERR_BOUNDS)?;
    if end > data.len() {
      return Err(ERR_BOUNDS);
    }
    Ok(start..end)
  }

  fn check_byte_range(byte_len: usize, offset: u32, len: u32) -> Result<Range<usize>, u32> {
    let start = offset as usize;
    let end = start.checked_add(len as usize).ok_or(ERR_BOUNDS)?;
    if end > byte_len { return Err(ERR_BOUNDS); }
    Ok(start..end)
  }

  /// Ensure backing capacity for `needed` logical words, growing flat storage
  /// using the configured GrowthPolicy.  Counts capacity growth in memory stats.
  fn ensure_capacity(&self, d: &mut SlotData, needed: usize) -> Result<(), u32> {
    if needed > MAX_WORDS as usize { return Err(ERR_LEN); }
    let (old_cap, old_len) = match &d.data {
      BufferData::Owned(v) => (v.capacity(), v.len()),
      BufferData::Region { .. } => return Err(ERR_LEN),
    };
    if needed <= old_cap { return Ok(()); }
    let target = self.growth.next_capacity(old_cap, needed);
    if target > MAX_WORDS as usize { return Err(ERR_LEN); }
    let additional = target.saturating_sub(old_len);
    let new_cap = {
      let vec = d.owned_mut()?;
      vec.try_reserve_exact(additional).map_err(|_| ERR_LEN)?;
      vec.capacity()
    };
    d.refresh_ptr();
    if new_cap > old_cap {
      d.stats.reallocs += 1;
      d.stats.realloc_copy_words += old_len as u64;
      let mut st = self.alloc.lock().unwrap();
      st.note_alloc((new_cap - old_cap) as u64);
    }
    Ok(())
  }

  fn clear_partial_word_padding(d: &mut SlotData) {
    let rem = d.byte_len % 4;
    if rem != 0 && d.words > 0 {
      let last = d.words - 1;
      let mask = (1u32 << (rem * 8)) - 1;
      let word = unsafe { d.load(last) };
      unsafe { d.store(last, word & mask); }
    }
  }

  pub(crate) fn new_buffer_impl(&self, capacity: u32) -> Result<BufferHandle, u32> {
    if capacity > MAX_WORDS { return Err(ERR_LEN); }
    let mut data: Vec<u32> = Vec::new();
    data.try_reserve_exact(capacity as usize).map_err(|_| ERR_LEN)?;
    let mut st = self.alloc.lock().unwrap();
    self.install_locked(&mut st, BufferData::Owned(data), 0)
  }

  /// Install a prepared backing into a free slot.  Caller holds `alloc`.
  fn install_locked(&self, st: &mut AllocState, data: BufferData, byte_len: usize) -> Result<BufferHandle, u32> {
    let cap = match &data {
      BufferData::Owned(v) => v.capacity() as u64,
      BufferData::Region { len, .. } => *len as u64,
    };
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
    // SAFETY: lock held; slot is not in free list and has no live handle.
    let d = unsafe { &mut *self.slots[slot as usize].data.get() };
    debug_assert!(!d.active);
    d.active = true;
    d.cursor_owned = false;
    d.data = data;
    d.refresh_ptr();
    d.byte_len = byte_len;
    d.stats = BufferStats::default();
    d.stats.ext_calls += 1;
    d.stats.allocs += 1;
    st.note_alloc(cap);
    Ok(BufferHandle::new(slot, d.generation))
  }

  pub(crate) fn alloc_impl(&self, len: u32) -> Result<BufferHandle, u32> {
    if len > MAX_WORDS {
      return Err(ERR_LEN);
    }
    let mut vec = Vec::new();
    vec.try_reserve_exact(len as usize).map_err(|_| ERR_LEN)?;
    vec.resize(len as usize, 0);
    let mut st = self.alloc.lock().unwrap();
    self.install_locked(&mut st, BufferData::Owned(vec), (len as usize).saturating_mul(4))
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
    self.install_locked(&mut st, BufferData::Owned(data), bytes.len())
  }

  fn free_buffer_locked(&self, st: &mut AllocState, handle: BufferHandle) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    let words = d.capacity() as u64;
    d.active = false;
    d.cursor_owned = false;
    d.data = BufferData::Owned(Vec::new());
    d.refresh_ptr();
    d.byte_len = 0;
    d.generation = if d.generation == u16::MAX { 1 } else { d.generation + 1 };
    d.stats.ext_calls += 1;
    d.stats.frees += 1;
    st.note_free(words);
    st.free.push(handle.slot() as u16);
    Ok(())
  }

  pub(crate) fn free_impl(&self, handle: BufferHandle) -> Result<(), u32> {
    let mut st = self.alloc.lock().unwrap();
    self.free_buffer_locked(&mut st, handle)
  }

  fn freeze_impl(&self, handle: BufferHandle) -> Result<BlobHandle, u32> {
    let mut st = self.alloc.lock().unwrap();
    if st.blob_next as usize >= MAX_BLOBS {
      return Err(ERR_LEN);
    }
    let blob_slot = st.blob_next;
    st.blob_next += 1;
    let d = unsafe { self.slot_mut(handle)? };
    if d.cursor_owned { return Err(ERR_STALE); }
    let old_cap = d.capacity() as u64;
    let byte_len = d.byte_len;
    let data = std::mem::replace(&mut d.data, BufferData::Owned(Vec::new()));
    let vec: Vec<u32> = match data {
      BufferData::Owned(v) => v,
      BufferData::Region { backing, offset, len } => {
        let mut out = Vec::with_capacity(len);
        for i in 0..len {
          out.push(unsafe { *backing.words[offset + i].get() });
        }
        out
      }
    };
    d.active = false;
    d.cursor_owned = false;
    d.data = BufferData::Owned(Vec::new());
    d.refresh_ptr();
    d.byte_len = 0;
    d.generation = if d.generation == u16::MAX { 1 } else { d.generation + 1 };
    d.stats.ext_calls += 1;
    d.stats.frees += 1;
    st.free.push(handle.slot() as u16);
    let boxed = vec.into_boxed_slice();
    let words = boxed.len() as u64;
    if old_cap > words { st.note_free(old_cap - words); }
    st.note_freeze(words);
    self.blobs[blob_slot as usize]
      .set(FrozenData { words: boxed, byte_len })
      .map_err(|_| ERR_INVALID)?;
    self.blob_refs.fetch_add(1, Ordering::Relaxed);
    Ok(BlobHandle(blob_slot))
  }

  fn blob_data(&self, handle: BlobHandle) -> Option<&FrozenData> {
    self.blobs.get(handle.0 as usize)?.get()
  }

  fn blob_len_impl(&self, handle: BlobHandle) -> u32 {
    self.blob_data(handle).map(|d| d.words.len() as u32).unwrap_or(0)
  }

  fn blob_load_u32_impl(&self, handle: BlobHandle, index: u32) -> Result<u32, u32> {
    let data = self.blob_data(handle).ok_or(ERR_INVALID)?;
    data.words.get(index as usize).copied().ok_or(ERR_BOUNDS)
  }

  /// Copy the immutable blob words (used by isolated native-backend uploads).
  pub(crate) fn blob_words_clone(&self, handle: BlobHandle) -> Result<Vec<u32>, u32> {
    let data = self.blob_data(handle).ok_or(ERR_INVALID)?;
    Ok(data.words.to_vec())
  }

  /// Copy a live linear Buffer's words (used by isolated native-backend uploads).
  pub(crate) fn buffer_words_clone(&self, handle: BufferHandle) -> Result<Vec<u32>, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    Ok(d.as_slice().to_vec())
  }

  /// Borrow a live linear Buffer's words for a host-side bulk operation.
  pub(crate) fn buffer_words_with<R>(
    &self,
    handle: BufferHandle,
    f: impl FnOnce(&[u32]) -> R,
  ) -> Result<R, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    Ok(f(d.as_slice()))
  }

  /// Overwrite a live linear Buffer's words from native output.
  pub(crate) fn buffer_words_write(&self, handle: BufferHandle, src: &[u32]) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    if src.len() != d.words {
      return Err(ERR_LEN);
    }
    d.as_slice_mut().copy_from_slice(src);
    d.stats.ext_calls += 1;
    d.stats.words_written += src.len() as u64;
    Ok(())
  }

  /// Generic typed read: interpret one immutable word as an IEEE-754 f32.
  /// Avoids a second Vine `F32::from_bits` extrinsic per packed float.
  fn blob_load_f32_impl(&self, handle: BlobHandle, index: u32) -> Result<f32, u32> {
    let data = self.blob_data(handle).ok_or(ERR_INVALID)?;
    data.words.get(index as usize).copied().map(f32::from_bits).ok_or(ERR_BOUNDS)
  }

  fn capacity_impl(&self, handle: BufferHandle) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    Ok(d.capacity().min(u32::MAX as usize) as u32)
  }

  fn reserve_impl(&self, handle: BufferHandle, additional: u32) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    let needed = d.words.checked_add(additional as usize).ok_or(ERR_LEN)?;
    if needed > MAX_WORDS as usize { return Err(ERR_LEN); }
    self.ensure_capacity(d, needed)?;
    d.stats.ext_calls += 1;
    d.stats.reserves += 1;
    Ok(())
  }

  fn resize_impl(&self, handle: BufferHandle, len: u32, value: u32) -> Result<(), u32> {
    if len > MAX_WORDS { return Err(ERR_LEN); }
    let d = unsafe { self.slot_mut(handle)? };
    let new_len = len as usize;
    self.ensure_capacity(d, new_len)?;
    let old_len = d.words;
    if new_len > old_len {
      Self::clear_partial_word_padding(d);
      let vec = d.owned_mut()?;
      vec.resize(new_len, value);
      d.refresh_ptr();
      d.stats.words_written += (new_len - old_len) as u64;
    } else if new_len < old_len {
      let vec = d.owned_mut()?;
      vec.truncate(new_len);
      d.refresh_ptr();
    }
    d.byte_len = new_len.saturating_mul(4);
    d.stats.ext_calls += 1;
    d.stats.resizes += 1;
    Ok(())
  }

  fn truncate_impl(&self, handle: BufferHandle, len: u32) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    let old_len = d.words;
    let new_len = (len as usize).min(old_len);
    if new_len < old_len {
      match &mut d.data {
        BufferData::Owned(vec) => {
          vec.truncate(new_len);
          d.refresh_ptr();
        }
        BufferData::Region { len, .. } => {
          *len = new_len;
          d.words = new_len;
        }
      }
    }
    let old_byte_len = d.byte_len;
    let new_byte_len = old_byte_len.min(new_len.saturating_mul(4));
    if new_byte_len < old_byte_len && new_byte_len % 4 != 0 && new_len > 0 {
      let idx = new_len - 1;
      let rem = new_byte_len % 4;
      let mask = (1u32 << (rem * 8)) - 1;
      let word = unsafe { d.load(idx) };
      unsafe { d.store(idx, word & mask); }
    }
    d.byte_len = new_byte_len;
    d.stats.ext_calls += 1;
    d.stats.truncates += 1;
    Ok(())
  }

  fn shrink_to_fit_impl(&self, handle: BufferHandle) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    let len = d.words;
    let old_cap = d.capacity();
    match &mut d.data {
      BufferData::Owned(vec) => {
        vec.shrink_to_fit();
        d.refresh_ptr();
      }
      BufferData::Region { .. } => {}
    }
    let new_cap = d.capacity();
    if new_cap < old_cap {
      let removed = (old_cap - new_cap) as u64;
      d.stats.realloc_copy_words += len as u64;
      let mut st = self.alloc.lock().unwrap();
      st.note_free(removed);
    }
    d.stats.ext_calls += 1;
    d.stats.shrinks += 1;
    Ok(())
  }

  fn append_u32_impl(&self, handle: BufferHandle, value: u32) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    let old_len = d.words;
    let new_len = old_len.checked_add(1).ok_or(ERR_LEN)?;
    if new_len > MAX_WORDS as usize { return Err(ERR_LEN); }
    self.ensure_capacity(d, new_len)?;
    Self::clear_partial_word_padding(d);
    {
      let vec = d.owned_mut()?;
      vec.push(value);
    }
    d.refresh_ptr();
    d.byte_len = new_len * 4;
    d.stats.ext_calls += 1;
    d.stats.appends += 1;
    d.stats.appended_words += 1;
    d.stats.words_written += 1;
    Ok(())
  }

  fn append_words_impl(&self, handle: BufferHandle, values: &[u32]) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    let old_len = d.words;
    let add = values.len();
    let new_len = old_len.checked_add(add).ok_or(ERR_LEN)?;
    if new_len > MAX_WORDS as usize { return Err(ERR_LEN); }
    self.ensure_capacity(d, new_len)?;
    Self::clear_partial_word_padding(d);
    {
      let vec = d.owned_mut()?;
      vec.extend_from_slice(values);
    }
    d.refresh_ptr();
    d.byte_len = new_len * 4;
    d.stats.ext_calls += 1;
    d.stats.appends += 1;
    d.stats.appended_words += add as u64;
    d.stats.words_written += add as u64;
    Ok(())
  }

  fn append_bytes_impl(&self, handle: BufferHandle, bytes: &[u32]) -> Result<(), u32> {
    for &b in bytes { if b > 0xFF { return Err(ERR_BOUNDS); } }
    let n = bytes.len();
    let d = unsafe { self.slot_mut(handle)? };
    let start = d.byte_len;
    let end = start.checked_add(n).ok_or(ERR_LEN)?;
    let needed_words = end.div_ceil(4);
    if needed_words > MAX_WORDS as usize { return Err(ERR_LEN); }
    self.ensure_capacity(d, needed_words)?;
    if needed_words > d.words {
      let vec = d.owned_mut()?;
      vec.resize(needed_words, 0);
      d.refresh_ptr();
    }
    for (i, &b) in bytes.iter().enumerate() {
      let pos = start + i;
      let idx = pos / 4;
      let shift = (pos % 4) * 8;
      let word = unsafe { d.load(idx) };
      unsafe { d.store(idx, (word & !(0xFFu32 << shift)) | ((b & 0xFF) << shift)); }
    }
    d.byte_len = end;
    d.stats.ext_calls += 1;
    d.stats.appends += 1;
    d.stats.appended_bytes += n as u64;
    Ok(())
  }

  fn extend_from_buffer_impl(
    &self,
    dst: BufferHandle,
    src: BufferHandle,
    src_off: u32,
    src_len: u32,
  ) -> Result<(), u32> {
    if dst.slot() == src.slot() { return Err(ERR_INVALID); }
    let src_words = {
      let src_data = unsafe { self.slot_shared(src)? };
      let slice = src_data.as_slice();
      let range = Self::check_range(slice, src_off, src_len)?;
      let mut out = Vec::with_capacity(range.len());
      // Snapshot source to avoid aliasing/borrow interactions with dst growth.
      out.extend_from_slice(&slice[range]);
      out
    };
    let add = src_len as usize;
    let d = unsafe { self.slot_mut(dst)? };
    let old_len = d.words;
    let new_len = old_len.checked_add(add).ok_or(ERR_LEN)?;
    if new_len > MAX_WORDS as usize { return Err(ERR_LEN); }
    self.ensure_capacity(d, new_len)?;
    Self::clear_partial_word_padding(d);
    if add > 0 {
      {
        let vec = d.owned_mut()?;
        vec.resize(new_len, 0);
      }
      d.refresh_ptr();
      d.as_slice_mut()[old_len..new_len].copy_from_slice(&src_words);
    }
    d.byte_len = new_len * 4;
    d.stats.ext_calls += 1;
    d.stats.appends += 1;
    d.stats.extend_buffer_words += add as u64;
    d.stats.words_read += add as u64;
    d.stats.words_written += add as u64;
    Ok(())
  }

  fn extend_from_blob_impl(
    &self,
    handle: BufferHandle,
    blob: BlobHandle,
    src_off: u32,
    src_len: u32,
  ) -> Result<(), u32> {
    let frozen = self.blob_data(blob).ok_or(ERR_INVALID)?;
    let range = Self::check_range(&frozen.words, src_off, src_len)?;
    let add = range.len();
    let d = unsafe { self.slot_mut(handle)? };
    let old_len = d.words;
    let new_len = old_len.checked_add(add).ok_or(ERR_LEN)?;
    if new_len > MAX_WORDS as usize { return Err(ERR_LEN); }
    self.ensure_capacity(d, new_len)?;
    Self::clear_partial_word_padding(d);
    if add > 0 {
      {
        let vec = d.owned_mut()?;
        vec.resize(new_len, 0);
      }
      d.refresh_ptr();
      d.as_slice_mut()[old_len..new_len].copy_from_slice(&frozen.words[range]);
    }
    d.byte_len = new_len * 4;
    d.stats.ext_calls += 1;
    d.stats.appends += 1;
    d.stats.extend_blob_words += add as u64;
    d.stats.words_read += add as u64;
    d.stats.words_written += add as u64;
    Ok(())
  }

  fn read_bytes_impl(&self, handle: BufferHandle, offset: u32, len: u32) -> Result<Vec<u32>, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let range = Self::check_byte_range(d.byte_len, offset, len)?;
    let mut out = Vec::new();
    out.try_reserve_exact(range.len()).map_err(|_| ERR_LEN)?;
    for at in range {
      let word = unsafe { d.load(at / 4) };
      out.push((word >> ((at % 4) * 8)) & 0xFF);
    }
    Ok(out)
  }

  fn write_bytes_impl(&self, handle: BufferHandle, offset: u32, bytes: Vec<u32>) -> Result<(), u32> {
    for &b in &bytes { if b > 0xFF { return Err(ERR_BOUNDS); } }
    let d = unsafe { self.slot_mut(handle)? };
    let range = Self::check_byte_range(d.byte_len, offset, bytes.len() as u32)?;
    for (i, b) in bytes.iter().enumerate() {
      let pos = range.start + i;
      let idx = pos / 4;
      let shift = (pos % 4) * 8;
      let word = unsafe { d.load(idx) };
      unsafe { d.store(idx, (word & !(0xFFu32 << shift)) | ((b & 0xFF) << shift)); }
    }
    d.stats.ext_calls += 1;
    d.stats.bytes_written += bytes.len() as u64;
    Ok(())
  }

  fn blob_byte_len_impl(&self, handle: BlobHandle) -> Result<u32, u32> {
    self.blob_data(handle).map(|d| d.byte_len as u32).ok_or(ERR_INVALID)
  }

  fn blob_load_u8_impl(&self, handle: BlobHandle, offset: u32) -> Result<u32, u32> {
    let d = self.blob_data(handle).ok_or(ERR_INVALID)?;
    let off = offset as usize;
    if off >= d.byte_len { return Err(ERR_BOUNDS); }
    Ok((d.words[off / 4] >> ((off % 4) * 8)) & 0xFF)
  }

  fn blob_load_u16_le_impl(&self, handle: BlobHandle, offset: u32) -> Result<u32, u32> {
    let d = self.blob_data(handle).ok_or(ERR_INVALID)?;
    let off = offset as usize;
    if off.checked_add(2).is_none_or(|end| end > d.byte_len) { return Err(ERR_BOUNDS); }
    let byte = |at: usize| (d.words[at / 4] >> ((at % 4) * 8)) & 0xFF;
    Ok(byte(off) | (byte(off + 1) << 8))
  }

  fn blob_load_u32_le_impl(&self, handle: BlobHandle, offset: u32) -> Result<u32, u32> {
    let d = self.blob_data(handle).ok_or(ERR_INVALID)?;
    let off = offset as usize;
    if off.checked_add(4).is_none_or(|end| end > d.byte_len) { return Err(ERR_BOUNDS); }
    if off % 4 == 0 { return Ok(d.words[off / 4]); }
    let byte = |at: usize| (d.words[at / 4] >> ((at % 4) * 8)) & 0xFF;
    Ok(byte(off) | (byte(off + 1) << 8) | (byte(off + 2) << 16) | (byte(off + 3) << 24))
  }

  fn blob_read_u32s_impl(&self, handle: BlobHandle, offset: u32, len: u32) -> Result<Vec<u32>, u32> {
    let d = self.blob_data(handle).ok_or(ERR_INVALID)?;
    let range = Self::check_range(&d.words, offset, len)?;
    Ok(d.words[range].to_vec())
  }

  pub(crate) fn len_impl(&self, handle: BufferHandle) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    Ok(d.words as u32)
  }

  pub(crate) fn byte_len_impl(&self, handle: BufferHandle) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    Ok(d.byte_len as u32)
  }

  pub(crate) fn load_u32_impl(&self, handle: BufferHandle, index: u32) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let idx = index as usize;
    if idx >= d.words {
      return Err(ERR_BOUNDS);
    }
    Ok(unsafe { d.load(idx) })
  }

  fn store_u32_impl(&self, handle: BufferHandle, index: u32, value: u32) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    d.stats.ext_calls += 1;
    d.stats.store_u32 += 1;
    let idx = index as usize;
    if idx >= d.words {
      return Err(ERR_BOUNDS);
    }
    unsafe { d.store(idx, value); }
    d.stats.words_written += 1;
    Ok(())
  }

  fn fill_impl(&self, handle: BufferHandle, offset: u32, len: u32, value: u32) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    d.stats.ext_calls += 1;
    d.stats.fills += 1;
    let start = offset as usize;
    let end = start.checked_add(len as usize).ok_or(ERR_BOUNDS)?;
    if end > d.words {
      return Err(ERR_BOUNDS);
    }
    let n = (end - start) as u64;
    if len != 0 {
      // SAFETY: linear ownership of this slot; disjoint split children have
      // disjoint ranges; slab is alive while slot is active.
      unsafe {
        std::slice::from_raw_parts_mut(d.ptr.add(start), end - start).fill(value);
      }
    }
    d.stats.words_written += n;
    Ok(())
  }

  fn copy_impl(&self, handle: BufferHandle, dst: u32, src: u32, len: u32) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    d.stats.ext_calls += 1;
    d.stats.copies += 1;
    let src_start = src as usize;
    let src_end = src_start.checked_add(len as usize).ok_or(ERR_BOUNDS)?;
    let dst_start = dst as usize;
    let dst_end = dst_start.checked_add(len as usize).ok_or(ERR_BOUNDS)?;
    if src_end > d.words || dst_end > d.words {
      return Err(ERR_BOUNDS);
    }
    let n = len as usize;
    if n != 0 {
      // SAFETY: within this uniquely owned region; ptr::copy is memmove-like.
      unsafe { std::ptr::copy(d.ptr.add(src_start), d.ptr.add(dst_start), n); }
    }
    d.stats.words_read += n as u64;
    d.stats.words_written += n as u64;
    Ok(())
  }

  fn read_u32s_impl(&self, handle: BufferHandle, offset: u32, len: u32) -> Result<Vec<u32>, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let start = offset as usize;
    let end = start.checked_add(len as usize).ok_or(ERR_BOUNDS)?;
    if end > d.words {
      return Err(ERR_BOUNDS);
    }
    if len == 0 {
      return Ok(Vec::new());
    }
    // SAFETY: bounds checked; immutable shared access for this linear handle.
    Ok(unsafe { std::slice::from_raw_parts(d.ptr.add(start), len as usize).to_vec() })
  }

  fn write_u32s_impl(&self, handle: BufferHandle, offset: u32, values: Vec<u32>) -> Result<(), u32> {
    let d = unsafe { self.slot_mut(handle)? };
    d.stats.ext_calls += 1;
    d.stats.write_u32s += 1;
    let len = u32::try_from(values.len()).unwrap_or(u32::MAX);
    let start = offset as usize;
    let end = start.checked_add(len as usize).ok_or(ERR_BOUNDS)?;
    if end > d.words {
      return Err(ERR_BOUNDS);
    }
    if len != 0 {
      // SAFETY: bounds checked; linear ownership gives unique mutable access.
      unsafe {
        std::slice::from_raw_parts_mut(d.ptr.add(start), len as usize).copy_from_slice(&values);
      }
    }
    d.stats.words_written += len as u64;
    Ok(())
  }

  /// Fill `len` logical bytes at `byte_off` by invoking `fill` on the buffer's
  /// backing storage directly (no intermediate copy on little-endian hosts).
  ///
  /// Byte semantics are always little-endian packed into u32 words: byte `i`
  /// at logical byte offset `p` occupies bits `(p % 4) * 8 .. +8` of word
  /// `p / 4`. The range must lie within the buffer's logical `byte_len`;
  /// bytes outside the range are preserved. Returns buffer error codes
  /// (`ERR_INVALID`, `ERR_BOUNDS`, `ERR_STALE`, or the closure's error).
  pub fn write_bytes_with<F>(
    &self,
    handle: BufferHandle,
    byte_off: u32,
    len: u32,
    fill: F,
  ) -> Result<(), u32>
  where
    F: FnOnce(&mut [u8]) -> Result<(), u32>,
  {
    let d = unsafe { self.slot_mut(handle)? };
    let range = Self::check_byte_range(d.byte_len, byte_off, len)?;
    if range.end > d.words.saturating_mul(4) {
      return Err(ERR_BOUNDS);
    }
    let written = len as usize;
    if written > 0 {
      #[cfg(target_endian = "little")]
      {
        let base = d.ptr as *mut u8;
        // SAFETY: `range` is in bounds of this slot's word span and no other
        // reference to the slot data is used while `slice` is live.  On
        // little-endian targets the raw bytes are already little-endian packed
        // words (the buffer's documented byte layout).
        let slice = unsafe { std::slice::from_raw_parts_mut(base.add(range.start), written) };
        fill(slice)?;
      }
      #[cfg(not(target_endian = "little"))]
      {
        let mut tmp = Vec::new();
        tmp.try_reserve_exact(written).map_err(|_| ERR_LEN)?;
        tmp.resize(written, 0);
        fill(&mut tmp)?;
        for (i, &byte) in tmp.iter().enumerate() {
          let pos = range.start + i;
          let idx = pos / 4;
          let shift = (pos % 4) * 8;
          let word = unsafe { d.load(idx) };
          unsafe { d.store(idx, (word & !(0xFFu32 << shift)) | ((byte as u32) << shift)); }
        }
      }
    }
    d.stats.ext_calls += 1;
    d.stats.read_into_calls += 1;
    d.stats.read_into_bytes += written as u64;
    d.stats.bytes_written += written as u64;
    Ok(())
  }

  fn cursor_new_impl(&self, buffer: BufferHandle, word_off: u32) -> Result<CursorHandle, u32> {
    let len = {
      let d = unsafe { self.slot_raw_shared(buffer)? };
      if d.cursor_owned {
        return Err(ERR_STALE);
      }
      if d.words > MAX_CURSOR_OFF as usize {
        return Err(ERR_LEN);
      }
      d.words as u32
    };
    if word_off > len || word_off > MAX_CURSOR_OFF {
      return Err(ERR_BOUNDS);
    }
    let mut st = self.alloc.lock().unwrap();
    let cursor_slot = if let Some(slot) = st.cursor_free.pop() {
      slot as usize
    } else {
      if st.cursor_next >= MAX_CURSORS {
        return Err(ERR_LEN);
      }
      let slot = st.cursor_next;
      st.cursor_next += 1;
      slot
    };
    let c = unsafe { &mut *self.cursors[cursor_slot].state.get() };
    debug_assert!(!c.active);
    let generation = Self::cursor_gen_next(c.generation);
    c.active = true;
    c.generation = generation;
    c.buffer = buffer;
    c.error = ERR_OK;
    let d = unsafe { self.slot_raw_mut(buffer)? };
    d.cursor_owned = true;
    Ok(CursorHandle::new(cursor_slot as u8, generation, word_off))
  }

  fn cursor_into_buffer_impl(&self, cursor: CursorHandle) -> Result<BufferHandle, u32> {
    let mut st = self.alloc.lock().unwrap();
    let (buffer, cursor_slot) = {
      let c = unsafe { self.cursor_state_mut(cursor)? };
      let buffer = c.buffer;
      c.active = false;
      c.generation = Self::cursor_gen_next(c.generation);
      c.error = ERR_OK;
      (buffer, cursor.slot())
    };
    let d = unsafe { self.slot_raw_mut(buffer)? };
    if !d.cursor_owned {
      return Err(ERR_STALE);
    }
    d.cursor_owned = false;
    st.cursor_free.push(cursor_slot as u8);
    Ok(buffer)
  }

  fn cursor_free_impl(&self, cursor: CursorHandle) -> Result<(), u32> {
    let mut st = self.alloc.lock().unwrap();
    let (buffer, cursor_slot) = {
      let c = unsafe { self.cursor_state_mut(cursor)? };
      let buffer = c.buffer;
      c.active = false;
      c.generation = Self::cursor_gen_next(c.generation);
      c.error = ERR_OK;
      (buffer, cursor.slot())
    };
    {
      let d = unsafe { self.slot_raw_mut(buffer)? };
      if !d.cursor_owned {
        return Err(ERR_STALE);
      }
      d.cursor_owned = false;
    }
    st.cursor_free.push(cursor_slot as u8);
    self.free_buffer_locked(&mut st, buffer)
  }

  fn cursor_status_impl(&self, cursor: CursorHandle) -> u32 {
    match unsafe { self.cursor_state(cursor) } {
      Ok(c) => c.error,
      Err(code) => code,
    }
  }

  fn cursor_position_impl(&self, cursor: CursorHandle) -> u32 {
    match unsafe { self.cursor_state(cursor) } {
      Ok(_) => cursor.offset(),
      Err(_) => 0,
    }
  }

  fn cursor_len_impl(&self, cursor: CursorHandle) -> u32 {
    let buffer = match unsafe { self.cursor_state(cursor) } {
      Ok(c) => c.buffer,
      Err(_) => return 0,
    };
    match unsafe { self.slot_raw_shared(buffer) } {
      Ok(d) if d.cursor_owned => d.words as u32,
      _ => 0,
    }
  }

  fn cursor_read_next_inner(&self, cursor: CursorHandle) -> Result<(u32, CursorHandle), u32> {
    let c = unsafe { self.cursor_state_mut(cursor) }?;
    let buffer = c.buffer;
    let off = cursor.offset();
    let result = (|| -> Result<(u32, CursorHandle), u32> {
      let d = unsafe { self.slot_raw_mut(buffer) }?;
      if !d.cursor_owned {
        return Err(ERR_STALE);
      }
      let index = off as usize;
      if index >= d.words {
        return Err(ERR_BOUNDS);
      }
      if off == MAX_CURSOR_OFF {
        return Err(ERR_BOUNDS);
      }
      let value = unsafe { d.load(index) };
      d.stats.cursor_reads += 1;
      d.stats.words_read += 1;
      Ok((value, cursor.with_offset(off + 1)))
    })();
    match result {
      Ok((value, next)) => {
        c.error = ERR_OK;
        Ok((value, next))
      }
      Err(code) => {
        c.error = code;
        Err(code)
      }
    }
  }

  /// Sequential read: returns the word at the cursor offset and advances the
  /// cursor by one word. On error returns 0 and leaves the offset unchanged,
  /// recording the error for `cursor_status_impl`.
  fn cursor_read_next_impl(&self, cursor: CursorHandle) -> (u32, CursorHandle) {
    match self.cursor_read_next_inner(cursor) {
      Ok((value, next)) => (value, next),
      Err(_) => (0, cursor),
    }
  }

  fn cursor_write_next_inner(
    &self,
    cursor: CursorHandle,
    value: u32,
  ) -> Result<CursorHandle, u32> {
    let c = unsafe { self.cursor_state_mut(cursor) }?;
    let buffer = c.buffer;
    let off = cursor.offset();
    let result = (|| -> Result<CursorHandle, u32> {
      let d = unsafe { self.slot_raw_mut(buffer) }?;
      if !d.cursor_owned {
        return Err(ERR_STALE);
      }
      let index = off as usize;
      if index >= d.words {
        return Err(ERR_BOUNDS);
      }
      if off == MAX_CURSOR_OFF {
        return Err(ERR_BOUNDS);
      }
      unsafe { d.store(index, value); }
      d.stats.cursor_writes += 1;
      d.stats.words_written += 1;
      Ok(cursor.with_offset(off + 1))
    })();
    match result {
      Ok(next) => {
        c.error = ERR_OK;
        Ok(next)
      }
      Err(code) => {
        c.error = code;
        Err(code)
      }
    }
  }

  /// Sequential write: stores `value` at the cursor offset and advances by one
  /// word. On error leaves the offset unchanged and records the error.
  fn cursor_write_next_impl(&self, cursor: CursorHandle, value: u32) -> CursorHandle {
    match self.cursor_write_next_inner(cursor, value) {
      Ok(next) => next,
      Err(_) => cursor,
    }
  }

  fn cursor_seek_inner(&self, cursor: CursorHandle, word_off: u32) -> Result<CursorHandle, u32> {
    let c = unsafe { self.cursor_state_mut(cursor) }?;
    let buffer = c.buffer;
    let result = (|| -> Result<CursorHandle, u32> {
      let d = unsafe { self.slot_raw_mut(buffer) }?;
      if !d.cursor_owned {
        return Err(ERR_STALE);
      }
      if word_off as usize > d.words || word_off > MAX_CURSOR_OFF {
        return Err(ERR_BOUNDS);
      }
      d.stats.cursor_seeks += 1;
      Ok(cursor.with_offset(word_off))
    })();
    match result {
      Ok(next) => {
        c.error = ERR_OK;
        Ok(next)
      }
      Err(code) => {
        c.error = code;
        Err(code)
      }
    }
  }

  fn cursor_seek_impl(&self, cursor: CursorHandle, word_off: u32) -> CursorHandle {
    match self.cursor_seek_inner(cursor, word_off) {
      Ok(next) => next,
      Err(_) => cursor,
    }
  }

  fn hash_fnv1a32_impl(&self, handle: BufferHandle, offset: u32, len: u32) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let range = Self::check_range(d.as_slice(), offset, len)?;
    let mut h: u32 = 0x811C9DC5;
    for &word in &d.as_slice()[range] {
      for byte in word.to_le_bytes() {
        h = (h ^ byte as u32).wrapping_mul(0x01000193);
      }
    }
    Ok(h)
  }

  fn hash_fnv1a64_impl(&self, handle: BufferHandle, offset: u32, len: u32) -> Result<Vec<u32>, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let range = Self::check_range(d.as_slice(), offset, len)?;
    let mut h: u64 = 1469598103934665603;
    for &word in &d.as_slice()[range] {
      for byte in word.to_le_bytes() {
        h = (h ^ byte as u64).wrapping_mul(1099511628211);
      }
    }
    Ok(vec![h as u32, (h >> 32) as u32])
  }

  fn find_u8_impl(&self, handle: BufferHandle, offset: u32, len: u32, needle: u32) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let start = offset as usize;
    let end = start.checked_add(len as usize).ok_or(ERR_BOUNDS)?;
    if end > d.byte_len || needle > 0xFF {
      return Err(ERR_BOUNDS);
    }
    let needle = needle as u8;
    let data = d.as_slice();
    for at in start..end {
      let byte = ((data[at / 4] >> ((at % 4) * 8)) & 0xFF) as u8;
      if byte == needle {
        return Ok(at as u32);
      }
    }
    Ok(offset.checked_add(len).ok_or(ERR_BOUNDS)?)
  }

  pub(crate) fn load_u8_impl(&self, handle: BufferHandle, offset: u32) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let off = offset as usize;
    if off >= d.byte_len {
      return Err(ERR_BOUNDS);
    }
    let word = unsafe { d.load(off / 4) };
    Ok((word >> ((off % 4) * 8)) & 0xFF)
  }

  fn load_u16_le_impl(&self, handle: BufferHandle, offset: u32) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let off = offset as usize;
    if off.checked_add(2).is_none_or(|end| end > d.byte_len) {
      return Err(ERR_BOUNDS);
    }
    let byte = |at: usize| (unsafe { d.load(at / 4) } >> ((at % 4) * 8)) & 0xFF;
    Ok(byte(off) | (byte(off + 1) << 8))
  }

  fn load_u32_le_impl(&self, handle: BufferHandle, offset: u32) -> Result<u32, u32> {
    let d = unsafe { self.slot_shared(handle)? };
    let off = offset as usize;
    if off.checked_add(4).is_none_or(|end| end > d.byte_len) {
      return Err(ERR_BOUNDS);
    }
    if off % 4 == 0 {
      Ok(unsafe { d.load(off / 4) })
    } else {
      let byte = |at: usize| (unsafe { d.load(at / 4) } >> ((at % 4) * 8)) & 0xFF;
      Ok(byte(off) | (byte(off + 1) << 8) | (byte(off + 2) << 16) | (byte(off + 3) << 24))
    }
  }

  /// Split a linear buffer at word offset `at` into two disjoint linear
  /// regions.  Out-of-range `at` is clamped to `[0, len]`.  Both children
  /// share one backing allocation (freed when the last region is freed) but
  /// own disjoint ranges and may be mutated concurrently by workers.
  fn split_impl(&self, handle: BufferHandle, at: u32) -> Result<(BufferHandle, BufferHandle), u32> {
    let mut st = self.alloc.lock().unwrap();
    let (l_data, r_data, l_bytes, r_bytes) = {
      let d = unsafe { self.slot_mut(handle)? };
      // Need two slots; freeing `handle` returns one slot itself.
      let free_now = st.free.len() + 1;
      let fresh = MAX_SLOTS.saturating_sub(st.next_slot as usize);
      if free_now + fresh < 2 {
        return Err(ERR_LEN);
      }
      let total = d.words;
      let old_cap = d.capacity() as u64;
      let byte_len = d.byte_len;
      let cut = (at as usize).min(total);
      let old = std::mem::replace(&mut d.data, BufferData::Owned(Vec::new()));
      let (l_data, r_data) = match old {
        BufferData::Owned(vec) => {
          let words: Box<[UnsafeCell<u32>]> =
            vec.into_iter().map(UnsafeCell::new).collect();
          let backing = Arc::new(RegionBacking { words });
          (
            BufferData::Region { backing: backing.clone(), offset: 0, len: cut },
            BufferData::Region { backing, offset: cut, len: total - cut },
          )
        }
        BufferData::Region { backing, offset, len } => (
          BufferData::Region { backing: backing.clone(), offset, len: cut },
          BufferData::Region { backing, offset: offset + cut, len: len - cut },
        ),
      };
      d.active = false;
      d.data = BufferData::Owned(Vec::new());
      d.refresh_ptr();
      d.byte_len = 0;
      d.generation = if d.generation == u16::MAX { 1 } else { d.generation + 1 };
      d.stats.ext_calls += 1;
      d.stats.frees += 1;
      st.free.push(handle.slot() as u16);
      st.note_free(old_cap);
      let l_bytes = byte_len.min(cut.saturating_mul(4));
      let r_bytes = byte_len.saturating_sub(cut.saturating_mul(4));
      (l_data, r_data, l_bytes, r_bytes)
    };
    let left = self.install_locked(&mut st, l_data, l_bytes)?;
    let right = self.install_locked(&mut st, r_data, r_bytes)?;
    Ok((left, right))
  }

  /// Join two adjacent regions from the same `split` allocation.  On error
  /// both inputs are freed (linearity preserved) and an error code returned.
  fn join_impl(&self, left: BufferHandle, right: BufferHandle) -> Result<BufferHandle, u32> {
    let mut st = self.alloc.lock().unwrap();
    if left.slot() == right.slot() {
      return Err(ERR_INVALID);
    }
    let joined = {
      let dl = unsafe { self.slot_mut(left)? };
      let dr = unsafe { self.slot_mut(right)? };
      let dl_cap = dl.capacity() as u64;
      let dr_cap = dr.capacity() as u64;
      let ok = match (&dl.data, &dr.data) {
        (
          BufferData::Region { backing: bl, offset: ol, len: ll },
          BufferData::Region { backing: br, offset: or, len: lr },
        ) => Arc::ptr_eq(bl, br) && *ol + *ll == *or && *or + *lr <= bl.words.len(),
        _ => false,
      };
      let joined = if ok {
        match (
          std::mem::replace(&mut dl.data, BufferData::Owned(Vec::new())),
          std::mem::replace(&mut dr.data, BufferData::Owned(Vec::new())),
        ) {
          (
            BufferData::Region { backing: bl, offset: ol, len: ll },
            BufferData::Region { backing: _br, offset: _or, len: lr },
          ) => Some((bl, ol, ll + lr)),
          _ => unreachable!(),
        }
      } else {
        None
      };
      // Consume/free both inputs on both success and failure.
      for d in [&mut *dl, &mut *dr] {
        d.data = BufferData::Owned(Vec::new());
        d.active = false;
        d.cursor_owned = false;
        d.refresh_ptr();
        d.byte_len = 0;
        d.generation = if d.generation == u16::MAX { 1 } else { d.generation + 1 };
        d.stats.ext_calls += 1;
        d.stats.frees += 1;
      }
      st.note_free(dl_cap + dr_cap);
      joined
    };
    st.free.push(left.slot() as u16);
    st.free.push(right.slot() as u16);
    match joined {
      Some((backing, offset, len)) => {
        self.install_locked(&mut st, BufferData::Region { backing, offset, len }, len * 4)
      }
      None => Err(ERR_INVALID),
    }
  }

  fn copy_from_blob_impl(
    &self,
    handle: BufferHandle,
    dst: u32,
    blob: BlobHandle,
    src: u32,
    len: u32,
  ) -> Result<(), u32> {
    let source = self.blob_data(blob).ok_or(ERR_INVALID)?;
    let src_start = src as usize;
    let src_end = src_start.checked_add(len as usize).ok_or(ERR_BOUNDS)?;
    if src_end > source.words.len() {
      return Err(ERR_BOUNDS);
    }
    let d = unsafe { self.slot_mut(handle)? };
    d.stats.ext_calls += 1;
    let range = Self::check_range(d.as_slice(), dst, len)?;
    d.as_slice_mut()[range].copy_from_slice(&source.words[src_start..src_end]);
    d.stats.words_read += len as u64;
    d.stats.words_written += len as u64;
    Ok(())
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
    if expected != d.words as u32 {
      return Err(ERR_BOUNDS);
    }
    let file = std::fs::File::create(path).map_err(|_| ERR_IO)?;
    let mut out = BufWriter::new(file);
    write!(out, "P6\n{} {}\n255\n", width, height).map_err(|_| ERR_IO)?;
    for index in 0..d.words {
      let pixel = unsafe { d.load(index) };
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
      total.reallocs += d.stats.reallocs;
      total.realloc_copy_words += d.stats.realloc_copy_words;
      total.reserves += d.stats.reserves;
      total.resizes += d.stats.resizes;
      total.truncates += d.stats.truncates;
      total.shrinks += d.stats.shrinks;
      total.appends += d.stats.appends;
      total.appended_words += d.stats.appended_words;
      total.appended_bytes += d.stats.appended_bytes;
      total.extend_buffer_words += d.stats.extend_buffer_words;
      total.extend_blob_words += d.stats.extend_blob_words;
      total.bytes_written += d.stats.bytes_written;
      total.read_into_calls += d.stats.read_into_calls;
      total.read_into_bytes += d.stats.read_into_bytes;
      total.cursor_reads += d.stats.cursor_reads;
      total.cursor_writes += d.stats.cursor_writes;
      total.cursor_seeks += d.stats.cursor_seeks;
      if d.active {
        total.live_buffers += 1;
        total.live_words += d.capacity() as u64;
        total.live_logical_words += d.words as u64;
      }
    }
    let st = self.alloc.lock().unwrap();
    total.alloc_words = st.alloc_words;
    total.free_words = st.free_words;
    total.freeze_words = st.freeze_words;
    total.live_blobs = st.live_blobs;
    total.blob_words = st.blob_words;
    total.peak_live_words = st.peak_live_words;
    total.peak_total_words = st.peak_total_words;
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
        "hivm:buffer:load_u32_raw",
        move |(handle, index): (BufferHandle, u32)| -> (u32, BufferHandle) {
          (self.load_u32_impl(handle, index).unwrap_or(0), handle)
        },
      ),
      ExtFn(
        "hivm:buffer:store_u32_raw",
        move |(handle, index, value): (BufferHandle, u32, u32)| -> (u32, BufferHandle) {
          (self.store_u32_impl(handle, index, value).err().unwrap_or(0), handle)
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
      ExtFn(
        "hivm:buffer:hash_fnv1a32_words",
        move |(handle, offset, len): (BufferHandle, u32, u32)| -> (Result<u32, u32>, BufferHandle) {
          (self.hash_fnv1a32_impl(handle, offset, len), handle)
        },
      ),
      ExtFn(
        "hivm:buffer:hash_fnv1a64_words",
        move |(handle, offset, len): (BufferHandle, u32, u32)| -> (Result<Vec<u32>, u32>, BufferHandle) {
          (self.hash_fnv1a64_impl(handle, offset, len), handle)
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
        "hivm:buffer:find_u8",
        move |(handle, offset, len, needle): (BufferHandle, u32, u32, u32)| -> (Result<u32, u32>, BufferHandle) {
          (self.find_u8_impl(handle, offset, len, needle), handle)
        },
      ),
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
      ExtFn("hivm:buffer:with_capacity", move |capacity: u32| -> Result<BufferHandle, u32> {
        self.new_buffer_impl(capacity)
      }),
      ExtFn("hivm:buffer:capacity", move |handle: BufferHandle| -> (Result<u32, u32>, BufferHandle) {
        (self.capacity_impl(handle), handle)
      }),
      ExtFn("hivm:buffer:reserve", move |(handle, additional): (BufferHandle, u32)| -> (Result<Nil, u32>, BufferHandle) {
        (self.reserve_impl(handle, additional).map(|()| Nil), handle)
      }),
      ExtFn("hivm:buffer:resize", move |(handle, len, value): (BufferHandle, u32, u32)| -> (Result<Nil, u32>, BufferHandle) {
        (self.resize_impl(handle, len, value).map(|()| Nil), handle)
      }),
      ExtFn("hivm:buffer:truncate", move |(handle, len): (BufferHandle, u32)| -> (Result<Nil, u32>, BufferHandle) {
        (self.truncate_impl(handle, len).map(|()| Nil), handle)
      }),
      ExtFn("hivm:buffer:shrink_to_fit", move |handle: BufferHandle| -> (Result<Nil, u32>, BufferHandle) {
        (self.shrink_to_fit_impl(handle).map(|()| Nil), handle)
      }),
      ExtFn("hivm:buffer:append_u32", move |(handle, value): (BufferHandle, u32)| -> (Result<Nil, u32>, BufferHandle) {
        (self.append_u32_impl(handle, value).map(|()| Nil), handle)
      }),
      ExtFn("hivm:buffer:append_words", move |(handle, values): (BufferHandle, Vec<u32>)| -> (Result<Nil, u32>, BufferHandle) {
        (self.append_words_impl(handle, &values).map(|()| Nil), handle)
      }),
      ExtFn("hivm:buffer:append_bytes", move |(handle, bytes): (BufferHandle, Vec<u32>)| -> (Result<Nil, u32>, BufferHandle) {
        (self.append_bytes_impl(handle, &bytes).map(|()| Nil), handle)
      }),
      ExtFn("hivm:buffer:extend_from_buffer", move |(dst, src, src_off, src_len): (BufferHandle, BufferHandle, u32, u32)| -> (Result<Nil, u32>, BufferHandle, BufferHandle) {
        (self.extend_from_buffer_impl(dst, src, src_off, src_len).map(|()| Nil), dst, src)
      }),
      ExtFn("hivm:buffer:extend_from_blob", move |(handle, blob, src_off, src_len): (BufferHandle, BlobHandle, u32, u32)| -> (Result<Nil, u32>, BufferHandle) {
        (self.extend_from_blob_impl(handle, blob, src_off, src_len).map(|()| Nil), handle)
      }),
      ExtFn("hivm:buffer:read_bytes", move |(handle, offset, len): (BufferHandle, u32, u32)| -> (Result<Vec<u32>, u32>, BufferHandle) {
        (self.read_bytes_impl(handle, offset, len), handle)
      }),
      ExtFn("hivm:buffer:write_bytes", move |(handle, offset, bytes): (BufferHandle, u32, Vec<u32>)| -> (Result<Nil, u32>, BufferHandle) {
        (self.write_bytes_impl(handle, offset, bytes).map(|()| Nil), handle)
      }),
      ExtFn("hivm:buffer:freeze_flat", move |handle: BufferHandle| -> Result<BlobHandle, u32> {
        self.freeze_impl(handle)
      }),
      ExtFn(
        "hivm:buffer:copy_from_blob",
        move |(handle, dst, blob, src, len): (BufferHandle, u32, BlobHandle, u32, u32)| -> (Result<Nil, u32>, BufferHandle) {
          (self.copy_from_blob_impl(handle, dst, blob, src, len).map(|()| Nil), handle)
        },
      ),
      ExtFn(
        "hivm:buffer:split",
        move |(handle, at): (BufferHandle, u32)| -> (u32, BufferHandle, BufferHandle) {
          match self.split_impl(handle, at) {
            Ok((a, b)) => (0, a, b),
            Err(code) => (code, handle, BufferHandle(0)),
          }
        },
      ),
      ExtFn(
        "hivm:buffer:join",
        move |(left, right): (BufferHandle, BufferHandle)| -> (Result<BufferHandle, u32>, BufferHandle) {
          match self.join_impl(left, right) {
            Ok(h) => (Ok(h), h),
            Err(code) => (Err(code), BufferHandle(0)),
          }
        },
      ),
      // Immutable readonly Blob operations.  `freeze` consumes the linear Buffer.
      ExtFn("hivm:buffer:freeze", move |handle: BufferHandle| -> Result<BlobHandle, u32> {
        self.freeze_impl(handle)
      }),
      ExtFn("hivm:buffer:blob_byte_len", move |handle: BlobHandle| -> (Result<u32, u32>, BlobHandle) {
        (self.blob_byte_len_impl(handle), handle)
      }),
      ExtFn("hivm:buffer:blob_load_u8", move |(handle, offset): (BlobHandle, u32)| -> (Result<u32, u32>, BlobHandle) {
        (self.blob_load_u8_impl(handle, offset), handle)
      }),
      ExtFn("hivm:buffer:blob_load_u16_le", move |(handle, offset): (BlobHandle, u32)| -> (Result<u32, u32>, BlobHandle) {
        (self.blob_load_u16_le_impl(handle, offset), handle)
      }),
      ExtFn("hivm:buffer:blob_load_u32_le", move |(handle, offset): (BlobHandle, u32)| -> (Result<u32, u32>, BlobHandle) {
        (self.blob_load_u32_le_impl(handle, offset), handle)
      }),
      ExtFn("hivm:buffer:blob_read_u32s", move |(handle, offset, len): (BlobHandle, u32, u32)| -> (Result<Vec<u32>, u32>, BlobHandle) {
        (self.blob_read_u32s_impl(handle, offset, len), handle)
      }),
      ExtFn("hivm:buffer:blob_len", move |handle: BlobHandle| -> u32 {
        self.blob_len_impl(handle)
      }),
      // Stable identity of an immutable blob slot (for generic dedupe/caching;
      // carries no rendering semantics).
      ExtFn("hivm:buffer:blob_id", move |handle: BlobHandle| -> (u32, BlobHandle) {
        (handle.0, handle)
      }),
      ExtFn(
        "hivm:buffer:blob_load_u32",
        move |(handle, index): (BlobHandle, u32)| -> u32 {
          self.blob_load_u32_impl(handle, index).unwrap_or(0)
        },
      ),
      // Packed sequential BufferCursor primitives.  New cursor (consumes the
      // linear Buffer handle) and lifecycle calls return Results; hot
      // seek/read_next/write_next use raw 1/2-input, 1/2-output static ExtVals
      // with zero Pair allocations/interactions and a sticky error code in the
      // cursor slot inspected by cursor_status.
      ExtFn(
        "hivm:buffer:cursor_new",
        move |(handle, word_off): (BufferHandle, u32)| -> Result<CursorHandle, u32> {
          self.cursor_new_impl(handle, word_off)
        },
      ),
      ExtFn(
        "hivm:buffer:cursor_into_buffer",
        move |cursor: CursorHandle| -> Result<BufferHandle, u32> {
          self.cursor_into_buffer_impl(cursor)
        },
      ),
      ExtFn(
        "hivm:buffer:cursor_free",
        move |cursor: CursorHandle| -> Result<Nil, u32> {
          self.cursor_free_impl(cursor).map(|()| Nil)
        },
      ),
      ExtFn(
        "hivm:buffer:cursor_status",
        move |cursor: CursorHandle| -> (u32, CursorHandle) {
          (self.cursor_status_impl(cursor), cursor)
        },
      ),
      ExtFn(
        "hivm:buffer:cursor_position",
        move |cursor: CursorHandle| -> (u32, CursorHandle) {
          (self.cursor_position_impl(cursor), cursor)
        },
      ),
      ExtFn(
        "hivm:buffer:cursor_len",
        move |cursor: CursorHandle| -> (u32, CursorHandle) {
          (self.cursor_len_impl(cursor), cursor)
        },
      ),
      ExtFn(
        "hivm:buffer:cursor_read_next",
        move |cursor: CursorHandle| -> (u32, CursorHandle) {
          self.cursor_read_next_impl(cursor)
        },
      ),
      ExtFn(
        "hivm:buffer:cursor_write_next",
        move |(cursor, value): (CursorHandle, u32)| -> CursorHandle {
          self.cursor_write_next_impl(cursor, value)
        },
      ),
      ExtFn(
        "hivm:buffer:cursor_seek",
        move |(cursor, word_off): (CursorHandle, u32)| -> CursorHandle {
          self.cursor_seek_impl(cursor, word_off)
        },
      ),
      ExtFn(
        "hivm:buffer:blob_load_f32",
        move |(handle, index): (BlobHandle, u32)| -> (Result<f32, u32>, BlobHandle) {
          (self.blob_load_f32_impl(handle, index), handle)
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
  fn linear_scan_and_checksum_helpers() {
    let rt = BufferRuntime::new();
    let h = rt.alloc_impl(4).unwrap();
    rt.store_u32_impl(h, 0, 0x00414243).unwrap(); // bytes C B A 00
    rt.store_u32_impl(h, 1, 0x0A444546).unwrap(); // bytes F E D \n
    assert_eq!(rt.find_u8_impl(h, 0, 8, b'A' as u32).unwrap(), 2);
    assert_eq!(rt.find_u8_impl(h, 3, 5, b'A' as u32).unwrap(), 8);
    assert_eq!(rt.find_u8_impl(h, 0, 8, 0x0A).unwrap(), 7);
    assert_eq!(rt.find_u8_impl(h, 0, 17, b'A' as u32).unwrap_err(), ERR_BOUNDS);
    let mut h32: u32 = 0x811C9DC5;
    let mut h64: u64 = 1469598103934665603;
    for w in [0x00414243u32, 0x0A444546u32] {
      for byte in w.to_le_bytes() {
        h32 = (h32 ^ byte as u32).wrapping_mul(0x01000193);
        h64 = (h64 ^ byte as u64).wrapping_mul(1099511628211);
      }
    }
    assert_eq!(rt.hash_fnv1a32_impl(h, 0, 2).unwrap(), h32);
    let pair = rt.hash_fnv1a64_impl(h, 0, 2).unwrap();
    assert_eq!(pair, vec![h64 as u32, (h64 >> 32) as u32]);
    rt.free_impl(h).unwrap();
  }

  #[test]
  fn split_regions_are_disjoint_and_joinable() {
    let rt = BufferRuntime::new();
    let h = rt.alloc_impl(6).unwrap();
    for i in 0..6 { rt.store_u32_impl(h, i, 10 + i).unwrap(); }
    let (a, b) = rt.split_impl(h, 2).unwrap();
    assert_eq!(rt.len_impl(a).unwrap(), 2);
    assert_eq!(rt.len_impl(b).unwrap(), 4);
    assert_eq!(rt.load_u32_impl(a, 1).unwrap(), 11);
    assert_eq!(rt.load_u32_impl(b, 0).unwrap(), 12);
    assert_eq!(rt.load_u32_impl(b, 4).unwrap_err(), ERR_BOUNDS);
    // disjoint mutation does not affect sibling.
    rt.store_u32_impl(a, 0, 99).unwrap();
    assert_eq!(rt.load_u32_impl(a, 0).unwrap(), 99);
    assert_eq!(rt.load_u32_impl(b, 0).unwrap(), 12);
    // copy_from_blob works on region and supports overlap-safe bulk copy.
    let (c, d) = rt.split_impl(b, 2).unwrap();
    rt.fill_impl(d, 0, 2, 7).unwrap();
    rt.copy_impl(c, 1, 0, 1).unwrap();
    assert_eq!(rt.load_u32_impl(c, 0).unwrap(), 12);
    assert_eq!(rt.load_u32_impl(d, 1).unwrap(), 7);
    let joined = rt.join_impl(c, d).unwrap();
    assert_eq!(rt.len_impl(joined).unwrap(), 4);
    assert_eq!(rt.load_u32_impl(joined, 3).unwrap(), 7);
    // bulk blob -> buffer copy works into a split region.
    let src = rt.alloc_impl(3).unwrap();
    for i in 0..3 { rt.store_u32_impl(src, i, 30 + i).unwrap(); }
    let blob = rt.freeze_impl(src).unwrap();
    let (r1, r2) = rt.split_impl(rt.alloc_impl(4).unwrap(), 1).unwrap();
    rt.copy_from_blob_impl(r2, 1, blob, 0, 2).unwrap();
    assert_eq!(rt.load_u32_impl(r1, 0).unwrap(), 0);
    assert_eq!(rt.load_u32_impl(r2, 1).unwrap(), 30);
    assert_eq!(rt.load_u32_impl(r2, 2).unwrap(), 31);
    assert_eq!(rt.copy_from_blob_impl(r2, 2, blob, 0, 2).unwrap_err(), ERR_BOUNDS);
    rt.free_impl(r1).unwrap();
    rt.free_impl(r2).unwrap();
    // invalid join frees both and errors.
    let h2 = rt.alloc_impl(2).unwrap();
    let (e, f) = rt.split_impl(h2, 1).unwrap();
    let g = rt.alloc_impl(1).unwrap();
    assert_eq!(rt.join_impl(e, g).unwrap_err(), ERR_INVALID);
    assert_eq!(rt.load_u32_impl(f, 0).unwrap(), 0);
    rt.free_impl(f).unwrap();
    rt.free_impl(a).unwrap();
    rt.free_impl(joined).unwrap();
    let st = rt.stats();
    assert_eq!(st.live_buffers, 0);
    assert_eq!(st.live_words, 0);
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

  #[test]
  fn blob_load_f32_preserves_bits() {
    let rt = BufferRuntime::new();
    let h = rt.alloc_impl(2).unwrap();
    rt.store_u32_impl(h, 0, 1.5f32.to_bits()).unwrap();
    rt.store_u32_impl(h, 1, (-0.25f32).to_bits()).unwrap();
    let b = rt.freeze_impl(h).unwrap();
    assert_eq!(rt.blob_load_f32_impl(b, 0).unwrap(), 1.5);
    assert_eq!(rt.blob_load_f32_impl(b, 1).unwrap(), -0.25);
    assert_eq!(rt.blob_load_f32_impl(b, 2).unwrap_err(), ERR_BOUNDS);
  }
  #[test]
  fn cursor_stream_roundtrip_bounds_and_ownership() {
    let rt = BufferRuntime::new();
    let b = rt.alloc_impl(4).unwrap();
    // while cursor owns the buffer, other Buffer handles must not access it
    let c = rt.cursor_new_impl(b, 0).unwrap();
    assert_eq!(rt.load_u32_impl(b, 0).unwrap_err(), ERR_STALE);
    assert_eq!(rt.free_impl(b).unwrap_err(), ERR_STALE);
    assert_eq!(rt.cursor_new_impl(b, 0).unwrap_err(), ERR_STALE);
    assert_eq!(rt.cursor_len_impl(c), 4);
    assert_eq!(rt.cursor_position_impl(c), 0);
    let c = rt.cursor_write_next_impl(c, 11);
    let c = rt.cursor_write_next_impl(c, 22);
    let c = rt.cursor_write_next_impl(c, 33);
    let c = rt.cursor_write_next_impl(c, 44);
    assert_eq!(rt.cursor_status_impl(c), ERR_OK);
    assert_eq!(rt.cursor_position_impl(c), 4);
    let c = rt.cursor_write_next_impl(c, 55);
    assert_eq!(rt.cursor_status_impl(c), ERR_BOUNDS);
    assert_eq!(rt.cursor_position_impl(c), 4);
    let c = rt.cursor_seek_impl(c, 0);
    assert_eq!(rt.cursor_status_impl(c), ERR_OK);
    let (v, c) = rt.cursor_read_next_impl(c);
    assert_eq!(v, 11);
    let (v, c) = rt.cursor_read_next_impl(c);
    assert_eq!(v, 22);
    assert_eq!(rt.cursor_position_impl(c), 2);
    let c = rt.cursor_seek_impl(c, 99);
    assert_eq!(rt.cursor_status_impl(c), ERR_BOUNDS);
    assert_eq!(rt.cursor_position_impl(c), 2);
    let c = rt.cursor_seek_impl(c, 4);
    assert_eq!(rt.cursor_status_impl(c), ERR_OK);
    let (v, c) = rt.cursor_read_next_impl(c);
    assert_eq!(v, 0);
    assert_eq!(rt.cursor_status_impl(c), ERR_BOUNDS);
    // seeking to the end is valid; reading/writing there is bounds error
    let b = rt.cursor_into_buffer_impl(c).unwrap();
    assert_eq!(rt.len_impl(b).unwrap(), 4);
    assert_eq!(rt.load_u32_impl(b, 1).unwrap(), 22);
    // creating a cursor at end/out-of-range
    let c = rt.cursor_new_impl(b, 4).unwrap();
    let (v, c) = rt.cursor_read_next_impl(c);
    assert_eq!(v, 0);
    assert_eq!(rt.cursor_status_impl(c), ERR_BOUNDS);
    let b = rt.cursor_into_buffer_impl(c).unwrap();
    assert_eq!(rt.cursor_new_impl(b, 5).unwrap_err(), ERR_BOUNDS);
    let c = rt.cursor_new_impl(b, 0).unwrap();
    rt.cursor_free_impl(c).unwrap();
    assert_eq!(rt.len_impl(b).unwrap_err(), ERR_STALE);
    assert_eq!(rt.stats().live_buffers, 0);
  }

  #[test]
  fn cursor_stale_generation_and_slot_reuse() {
    let rt = BufferRuntime::new();
    let b = rt.alloc_impl(2).unwrap();
    let c1 = rt.cursor_new_impl(b, 0).unwrap();
    let b = rt.cursor_into_buffer_impl(c1).unwrap();
    let (v, _) = rt.cursor_read_next_impl(c1);
    assert_eq!(v, 0);
    assert_eq!(rt.cursor_status_impl(c1), ERR_STALE);
    assert_eq!(rt.cursor_write_next_impl(c1, 9), c1);
    assert_eq!(rt.cursor_seek_impl(c1, 0), c1);
    assert_eq!(rt.cursor_into_buffer_impl(c1).unwrap_err(), ERR_STALE);
    assert_eq!(rt.cursor_free_impl(c1).unwrap_err(), ERR_STALE);
    // cursor slot reuse bumps generation: old handle remains stale
    let c2 = rt.cursor_new_impl(b, 0).unwrap();
    assert_ne!(c1, c2);
    rt.cursor_write_next_impl(c2, 123);
    assert_eq!(rt.cursor_status_impl(c1), ERR_STALE);
    let (v, c2) = rt.cursor_read_next_impl(c2);
    assert_eq!(v, 123);
    let b = rt.cursor_into_buffer_impl(c2).unwrap();
    // buffer slot generation bump after free makes old buffer handle stale
    let old = b;
    rt.free_impl(old).unwrap();
    assert_eq!(rt.load_u32_impl(old, 0).unwrap_err(), ERR_STALE);
    let b2 = rt.alloc_impl(1).unwrap();
    let c3 = rt.cursor_new_impl(b2, 0).unwrap();
    assert_eq!(rt.cursor_status_impl(c1), ERR_STALE);
    rt.cursor_free_impl(c3).unwrap();
  }

  #[test]
  fn cursor_handle_is_linear_in_ivm() {
    use ivm::{
      host::{Host, IVM},
      runtime::{NoopHooks, heap::Heap, port::Port},
    };
    let mut ivm = IVM::new();
    let mut host = Host::new(&mut ivm);
    let ty = host.register_ext_ty::<CursorHandle>();
    assert!(!ty.id().is_copy());
    let heap = host.heap(Heap::with_size(4096).unwrap());
    let mut rt = host.init(heap);
    let handle = ty.wrap_static(CursorHandle::new(1, 1, 0));
    let (dup_principal, _aux0, _aux1) = unsafe { rt.new_node(ivm::runtime::port::Tag::Comb, 1) };
    rt.link(dup_principal, Port::new_ext_val(handle));
    rt.normalize(NoopHooks);
    assert!(rt.flags.ext_copy, "IVM must flag duplication of a CursorHandle");
  }

  #[test]
  fn write_bytes_with_little_endian_packing_and_bounds() {
    let rt = BufferRuntime::new();
    let h = rt.alloc_impl(3).unwrap();
    rt.write_bytes_with(h, 1, 6, |slice| {
      for (i, b) in slice.iter_mut().enumerate() {
        *b = 0x20 + i as u8;
      }
      Ok(())
    })
    .unwrap();
    // bytes 1..6 => word0 bytes 0..3 = [00,20,21,22] => 0x22212000
    assert_eq!(rt.load_u32_impl(h, 0).unwrap(), 0x22212000);
    // word1 bytes = [23,24,25,00] => 0x00252423
    assert_eq!(rt.load_u32_impl(h, 1).unwrap(), 0x00252423);
    assert_eq!(rt.byte_len_impl(h).unwrap(), 12);
    assert_eq!(rt.write_bytes_with(h, 10, 3, |_| Ok(())).unwrap_err(), ERR_BOUNDS);
    assert_eq!(rt.write_bytes_with(h, 0, 2, |_| Err(ERR_IO)).unwrap_err(), ERR_IO);
    let st = rt.stats();
    assert_eq!(st.read_into_calls, 1);
    assert_eq!(st.read_into_bytes, 6);
    rt.free_impl(h).unwrap();
    assert_eq!(rt.write_bytes_with(h, 0, 1, |_| Ok(())).unwrap_err(), ERR_STALE);
  }

  #[test]
  fn growable_flat_buffer_append_extend_freeze() {
    let rt = BufferRuntime::with_growth_policy(GrowthPolicy::Double);
    let h = rt.new_buffer_impl(0).unwrap();
    assert_eq!(rt.capacity_impl(h).unwrap(), 0);
    rt.reserve_impl(h, 100).unwrap();
    let cap = rt.capacity_impl(h).unwrap();
    assert!(cap >= 100);
    for i in 0..100u32 { rt.append_u32_impl(h, i).unwrap(); }
    assert_eq!(rt.len_impl(h).unwrap(), 100);
    assert_eq!(rt.load_u32_impl(h, 99).unwrap(), 99);
    assert_eq!(rt.capacity_impl(h).unwrap(), cap);
    let h2 = rt.new_buffer_impl(8).unwrap();
    rt.append_bytes_impl(h2, &[1,2,3]).unwrap();
    assert_eq!(rt.byte_len_impl(h2).unwrap(), 3);
    assert_eq!(rt.load_u16_le_impl(h2, 0).unwrap(), 0x0201);
    rt.append_u32_impl(h2, 0xAABBCCDD).unwrap();
    assert_eq!(rt.len_impl(h2).unwrap(), 2);
    assert_eq!(rt.byte_len_impl(h2).unwrap(), 8);
    assert_eq!(rt.load_u32_impl(h2, 1).unwrap(), 0xAABBCCDD);
    let src = rt.alloc_impl(3).unwrap();
    for i in 0..3 { rt.store_u32_impl(src, i, 100 + i).unwrap(); }
    rt.extend_from_buffer_impl(h2, src, 1, 2).unwrap();
    assert_eq!(rt.len_impl(h2).unwrap(), 4);
    assert_eq!(rt.load_u32_impl(h2, 2).unwrap(), 101);
    assert_eq!(rt.load_u32_impl(h2, 3).unwrap(), 102);
    let b = rt.freeze_impl(h).unwrap();
    assert_eq!(rt.blob_len_impl(b), 100);
    assert_eq!(rt.blob_byte_len_impl(b).unwrap(), 400);
    let h3 = rt.new_buffer_impl(0).unwrap();
    rt.extend_from_blob_impl(h3, b, 10, 2).unwrap();
    assert_eq!(rt.len_impl(h3).unwrap(), 2);
    assert_eq!(rt.load_u32_impl(h3, 0).unwrap(), 10);
    rt.truncate_impl(h3, 1).unwrap();
    assert_eq!(rt.len_impl(h3).unwrap(), 1);
    rt.resize_impl(h3, 3, 7).unwrap();
    assert_eq!(rt.load_u32_impl(h3, 2).unwrap(), 7);
    rt.shrink_to_fit_impl(h3).unwrap();
    rt.free_impl(src).unwrap();
    rt.free_impl(h2).unwrap();
    rt.free_impl(h3).unwrap();
  }

}
