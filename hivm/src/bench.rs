//! Host-side timing/memory harness for the canonical render benchmark.
//!
//! Vine code calls `hivm:bench:begin_dep(frame, dep)` before a phase/frame's
//! work and `hivm:bench:end(frame, dep)` after it completes.  The begin/end
//! calls return/consume data-dependent values so the interaction net orders
//! them around the actual work; this module records monotonic `Instant`
//! timestamps plus diagnostic IVM-heap, Buffer/blob, interaction and RSS
//! snapshots at every marker.  Snapshots are diagnostic only and do not alter
//! production behavior when no markers are called.

use std::{
  collections::BTreeMap,
  fmt::Write as _,
  fs,
  path::Path,
  sync::{Arc, Mutex},
  time::Instant,
};

use anyhow::{Context, Result};
use ivm::{
  host::{Host, ext::ExtFn},
  runtime::{Runtime, stats::Stats},
};
use vine_util::register::Register;

use crate::buffer::{BufferRuntime, BufferStats};

#[derive(Clone, Default)]
pub struct BenchRecorder {
  inner: Arc<Mutex<BenchInner>>,
}

#[derive(Clone, Copy, Debug, Default)]
struct MemSnapshot {
  heap_alloc_words: u64,
  heap_free_words: u64,
  heap_peak_words: u64,
  heap_live_words: u64,
  interactions: u64,
  extrinsic: u64,
  buffer_live_buffers: u64,
  buffer_live_words: u64,
  buffer_live_blobs: u64,
  buffer_blob_words: u64,
  buffer_alloc_words: u64,
  buffer_free_words: u64,
  buffer_freeze_words: u64,
  buffer_peak_live_words: u64,
  buffer_peak_total_words: u64,
  buffer_ext_calls: u64,
  buffer_words_read: u64,
  buffer_words_written: u64,
  rss_bytes: u64,
  rss_peak_bytes: u64,
}

fn read_proc_status() -> (u64, u64) {
  // Linux: VmRSS / VmHWM in kB.  Missing file/unfields -> 0 (other hosts).
  let Ok(text) = fs::read_to_string("/proc/self/status") else { return (0, 0) };
  let mut rss = 0u64;
  let mut peak = 0u64;
  for line in text.lines() {
    if let Some(rest) = line.strip_prefix("VmRSS:") {
      if let Some(kb) = rest.split_whitespace().next().and_then(|s| s.parse::<u64>().ok()) {
        rss = kb.saturating_mul(1024);
      }
    } else if let Some(rest) = line.strip_prefix("VmHWM:") {
      if let Some(kb) = rest.split_whitespace().next().and_then(|s| s.parse::<u64>().ok()) {
        peak = kb.saturating_mul(1024);
      }
    }
  }
  (rss, peak)
}

fn snapshot(rt: &Runtime<'_, '_>, buffers: &BufferRuntime) -> MemSnapshot {
  let st = &rt.stats;
  let b: BufferStats = buffers.stats();
  let (rss_bytes, rss_peak_bytes) = read_proc_status();
  MemSnapshot {
    heap_alloc_words: st.mem_alloc,
    heap_free_words: st.mem_free,
    heap_peak_words: st.mem_heap,
    heap_live_words: st.mem_alloc.saturating_sub(st.mem_free),
    interactions: st.interactions(),
    extrinsic: st.extrinsic,
    buffer_live_buffers: b.live_buffers,
    buffer_live_words: b.live_words,
    buffer_live_blobs: b.live_blobs,
    buffer_blob_words: b.blob_words,
    buffer_alloc_words: b.alloc_words,
    buffer_free_words: b.free_words,
    buffer_freeze_words: b.freeze_words,
    buffer_peak_live_words: b.peak_live_words,
    buffer_peak_total_words: b.peak_total_words,
    buffer_ext_calls: b.ext_calls,
    buffer_words_read: b.words_read,
    buffer_words_written: b.words_written,
    rss_bytes,
    rss_peak_bytes,
  }
}

fn write_snapshot(out: &mut String, name: &str, snap: &MemSnapshot) {
  writeln!(out, "      \"{name}\": {{").unwrap();
  writeln!(out, "        \"heap_alloc_words\": {},", snap.heap_alloc_words).unwrap();
  writeln!(out, "        \"heap_free_words\": {},", snap.heap_free_words).unwrap();
  writeln!(out, "        \"heap_peak_words\": {},", snap.heap_peak_words).unwrap();
  writeln!(out, "        \"heap_live_words\": {},", snap.heap_live_words).unwrap();
  writeln!(out, "        \"interactions\": {},", snap.interactions).unwrap();
  writeln!(out, "        \"extrinsic\": {},", snap.extrinsic).unwrap();
  writeln!(out, "        \"buffer_live_buffers\": {},", snap.buffer_live_buffers).unwrap();
  writeln!(out, "        \"buffer_live_words\": {},", snap.buffer_live_words).unwrap();
  writeln!(out, "        \"buffer_live_blobs\": {},", snap.buffer_live_blobs).unwrap();
  writeln!(out, "        \"buffer_blob_words\": {},", snap.buffer_blob_words).unwrap();
  writeln!(out, "        \"buffer_alloc_words\": {},", snap.buffer_alloc_words).unwrap();
  writeln!(out, "        \"buffer_free_words\": {},", snap.buffer_free_words).unwrap();
  writeln!(out, "        \"buffer_freeze_words\": {},", snap.buffer_freeze_words).unwrap();
  writeln!(out, "        \"buffer_peak_live_words\": {},", snap.buffer_peak_live_words).unwrap();
  writeln!(out, "        \"buffer_peak_total_words\": {},", snap.buffer_peak_total_words).unwrap();
  writeln!(out, "        \"buffer_ext_calls\": {},", snap.buffer_ext_calls).unwrap();
  writeln!(out, "        \"buffer_words_read\": {},", snap.buffer_words_read).unwrap();
  writeln!(out, "        \"buffer_words_written\": {},", snap.buffer_words_written).unwrap();
  writeln!(out, "        \"rss_bytes\": {},", snap.rss_bytes).unwrap();
  writeln!(out, "        \"rss_peak_bytes\": {}", snap.rss_peak_bytes).unwrap();
  writeln!(out, "      }}").unwrap();
}

#[derive(Clone, Copy)]
struct MarkerRecord {
  render_ms: f64,
  begin: MemSnapshot,
  end: MemSnapshot,
}

#[derive(Default)]
struct BenchInner {
  begins: BTreeMap<u32, (Instant, MemSnapshot)>,
  records: BTreeMap<u32, MarkerRecord>,
}

impl BenchRecorder {
  pub fn new() -> Self {
    Self::default()
  }

  fn begin(&self, frame: u32, snap: MemSnapshot) {
    self.inner.lock().unwrap().begins.insert(frame, (Instant::now(), snap));
  }

  fn end(&self, frame: u32, snap: MemSnapshot) {
    let mut inner = self.inner.lock().unwrap();
    if let Some((start, begin)) = inner.begins.remove(&frame) {
      let ms = start.elapsed().as_secs_f64() * 1000.0;
      inner.records.insert(frame, MarkerRecord { render_ms: ms, begin, end: snap });
    }
  }

  pub fn frame_durations(&self) -> Vec<(u32, f64)> {
    self
      .inner
      .lock()
      .unwrap()
      .records
      .iter()
      .map(|(&frame, rec)| (frame, rec.render_ms))
      .collect()
  }
}

pub fn extrinsics<'ivm>(
  recorder: BenchRecorder,
  buffers: &'ivm BufferRuntime,
) -> impl Register<Host<'ivm>> {
  let rec_begin = recorder.clone();
  let rec_begin_dep = recorder.clone();
  let rec_end = recorder;
  (
    ExtFn("hivm:bench:begin", move |rt: &mut Runtime<'ivm, '_>, frame: u32| -> u32 {
      let snap = snapshot(rt, buffers);
      rec_begin.begin(frame, snap);
      0
    }),
    ExtFn(
      "hivm:bench:begin_dep",
      move |rt: &mut Runtime<'ivm, '_>, (frame, dep): (u32, u32)| -> u32 {
        let snap = snapshot(rt, buffers);
        rec_begin_dep.begin(frame, snap);
        dep.wrapping_add(1)
      },
    ),
    ExtFn(
      "hivm:bench:end",
      move |rt: &mut Runtime<'ivm, '_>, (frame, dep): (u32, u32)| -> u32 {
        let snap = snapshot(rt, buffers);
        rec_end.end(frame, snap);
        frame + dep * 0 + 1
      },
    ),
  )
}

pub fn write_raw_json(
  path: &Path,
  recorder: &BenchRecorder,
  buffers: &BufferRuntime,
  stats: &Stats,
  compile_ms: Option<f64>,
  normalize_wall_ms: f64,
  process_wall_ms: f64,
) -> Result<()> {
  let inner = recorder.inner.lock().unwrap();
  let records = &inner.records;
  let mut out = String::new();
  writeln!(&mut out, "{{").unwrap();
  writeln!(&mut out, "  \"frame_durations_ms\": [").unwrap();
  for (index, (&frame, rec)) in records.iter().enumerate() {
    let comma = if index + 1 == records.len() { "" } else { "," };
    let interactions = rec.end.interactions.saturating_sub(rec.begin.interactions);
    let extrinsic = rec.end.extrinsic.saturating_sub(rec.begin.extrinsic);
    writeln!(
      &mut out,
      "    {{\"frame\": {frame}, \"render_ms\": {:.6}, \"interactions\": {interactions}, \"extrinsic\": {extrinsic}}}{comma}",
      rec.render_ms
    )
    .unwrap();
  }
  writeln!(&mut out, "  ],").unwrap();
  writeln!(&mut out, "  \"frame_memory\": [").unwrap();
  for (index, (&frame, rec)) in records.iter().enumerate() {
    let comma = if index + 1 == records.len() { "" } else { "," };
    writeln!(&mut out, "    {{").unwrap();
    writeln!(&mut out, "      \"frame\": {frame},").unwrap();
    writeln!(&mut out, "      \"render_ms\": {:.6},", rec.render_ms).unwrap();
    write_snapshot(&mut out, "begin", &rec.begin);
    writeln!(&mut out, "      ,").unwrap();
    write_snapshot(&mut out, "end", &rec.end);
    writeln!(&mut out, "    }}{comma}").unwrap();
  }
  writeln!(&mut out, "  ],").unwrap();
  let compile_json = match compile_ms {
    Some(ms) => format!("{ms:.6}"),
    None => "null".to_string(),
  };
  writeln!(&mut out, "  \"setup_or_compile_ms\": {compile_json},").unwrap();
  writeln!(&mut out, "  \"normalize_wall_ms\": {normalize_wall_ms:.6},").unwrap();
  writeln!(&mut out, "  \"process_wall_ms\": {process_wall_ms:.6},").unwrap();
  writeln!(&mut out, "  \"interactions_total\": {},", stats.interactions()).unwrap();
  writeln!(&mut out, "  \"extrinsic_interactions\": {},", stats.extrinsic).unwrap();
  writeln!(&mut out, "  \"workers_spawned\": {},", stats.workers_spawned).unwrap();
  writeln!(&mut out, "  \"workers_used\": {},", stats.workers_used).unwrap();
  writeln!(&mut out, "  \"worker_min\": {},", stats.worker_min).unwrap();
  writeln!(&mut out, "  \"worker_avg\": {},", stats.worker_avg()).unwrap();
  writeln!(&mut out, "  \"worker_max\": {},", stats.worker_max).unwrap();
  writeln!(&mut out, "  \"work_move\": {},", stats.work_move).unwrap();
  writeln!(&mut out, "  \"time_clock_ms\": {:.6},", stats.time_clock.as_secs_f64() * 1000.0).unwrap();
  writeln!(&mut out, "  \"time_total_ms\": {:.6},", stats.time_total.as_secs_f64() * 1000.0).unwrap();
  writeln!(&mut out, "  \"interactions_breakdown\": {{").unwrap();
  writeln!(&mut out, "    \"annihilate\": {},", stats.annihilate).unwrap();
  writeln!(&mut out, "    \"commute\": {},", stats.commute).unwrap();
  writeln!(&mut out, "    \"copy\": {},", stats.copy).unwrap();
  writeln!(&mut out, "    \"erase\": {},", stats.erase).unwrap();
  writeln!(&mut out, "    \"graft\": {},", stats.graft).unwrap();
  writeln!(&mut out, "    \"extrinsic\": {}", stats.extrinsic).unwrap();
  writeln!(&mut out, "  }},").unwrap();
  writeln!(&mut out, "  \"heap_peak_bytes\": {},", stats.mem_heap * 8).unwrap();
  writeln!(&mut out, "  \"heap_allocated_words\": {},", stats.mem_alloc).unwrap();
  writeln!(&mut out, "  \"heap_freed_words\": {},", stats.mem_free).unwrap();
  let b = buffers.stats();
  let (rss_bytes, rss_peak_bytes) = read_proc_status();
  writeln!(&mut out, "  \"buffer_stats\": {{").unwrap();
  writeln!(&mut out, "    \"allocs\": {},", b.allocs).unwrap();
  writeln!(&mut out, "    \"frees\": {},", b.frees).unwrap();
  writeln!(&mut out, "    \"alloc_words\": {},", b.alloc_words).unwrap();
  writeln!(&mut out, "    \"free_words\": {},", b.free_words).unwrap();
  writeln!(&mut out, "    \"freeze_words\": {},", b.freeze_words).unwrap();
  writeln!(&mut out, "    \"live_buffers\": {},", b.live_buffers).unwrap();
  writeln!(&mut out, "    \"live_words\": {},", b.live_words).unwrap();
  writeln!(&mut out, "    \"live_blobs\": {},", b.live_blobs).unwrap();
  writeln!(&mut out, "    \"blob_words\": {},", b.blob_words).unwrap();
  writeln!(&mut out, "    \"peak_live_words\": {},", b.peak_live_words).unwrap();
  writeln!(&mut out, "    \"peak_total_words\": {},", b.peak_total_words).unwrap();
  writeln!(&mut out, "    \"ext_calls\": {},", b.ext_calls).unwrap();
  writeln!(&mut out, "    \"load_u32\": {},", b.load_u32).unwrap();
  writeln!(&mut out, "    \"store_u32\": {},", b.store_u32).unwrap();
  writeln!(&mut out, "    \"read_u32s\": {},", b.read_u32s).unwrap();
  writeln!(&mut out, "    \"write_u32s\": {},", b.write_u32s).unwrap();
  writeln!(&mut out, "    \"fills\": {},", b.fills).unwrap();
  writeln!(&mut out, "    \"copies\": {},", b.copies).unwrap();
  writeln!(&mut out, "    \"exports\": {},", b.exports).unwrap();
  writeln!(&mut out, "    \"words_read\": {},", b.words_read).unwrap();
  writeln!(&mut out, "    \"words_written\": {},", b.words_written).unwrap();
  writeln!(&mut out, "    \"read_into_calls\": {},", b.read_into_calls).unwrap();
  writeln!(&mut out, "    \"read_into_bytes\": {},", b.read_into_bytes).unwrap();
  writeln!(&mut out, "    \"cursor_reads\": {},", b.cursor_reads).unwrap();
  writeln!(&mut out, "    \"cursor_writes\": {},", b.cursor_writes).unwrap();
  writeln!(&mut out, "    \"cursor_seeks\": {}", b.cursor_seeks).unwrap();
  writeln!(&mut out, "  }},").unwrap();
  writeln!(&mut out, "  \"rss_final_bytes\": {},", rss_bytes).unwrap();
  writeln!(&mut out, "  \"rss_peak_bytes\": {}", rss_peak_bytes).unwrap();
  writeln!(&mut out, "}}").unwrap();
  drop(inner);
  fs::write(path, out).with_context(|| format!("writing benchmark JSON {}", path.display()))
}
