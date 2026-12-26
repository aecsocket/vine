//! Host-side timing harness for the canonical render benchmark.
//!
//! Vine code calls `hivm:bench:begin(frame)` before a frame's render/flush and
//! `hivm:bench:end(frame, status)` after its flush completes.  The begin/end
//! calls return/consume data-dependent values so the interaction net orders
//! them around the actual render work; this module only records monotonic
//! `Instant` timestamps and exports JSON metrics.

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
  runtime::stats::Stats,
};
use vine_util::register::Register;

#[derive(Clone, Default)]
pub struct BenchRecorder {
  inner: Arc<Mutex<BenchInner>>,
}

#[derive(Default)]
struct BenchInner {
  begins: BTreeMap<u32, Instant>,
  durations: BTreeMap<u32, f64>,
}

impl BenchRecorder {
  pub fn new() -> Self {
    Self::default()
  }

  fn begin(&self, frame: u32) {
    self.inner.lock().unwrap().begins.insert(frame, Instant::now());
  }

  fn end(&self, frame: u32) {
    let mut inner = self.inner.lock().unwrap();
    if let Some(start) = inner.begins.remove(&frame) {
      let ms = start.elapsed().as_secs_f64() * 1000.0;
      inner.durations.insert(frame, ms);
    }
  }

  pub fn frame_durations(&self) -> Vec<(u32, f64)> {
    self.inner.lock().unwrap().durations.iter().map(|(&frame, &ms)| (frame, ms)).collect()
  }
}

pub fn extrinsics<'ivm>(recorder: BenchRecorder) -> impl Register<Host<'ivm>> {
  let rec_begin = recorder.clone();
  let rec_begin_dep = recorder.clone();
  let rec_end = recorder;
  (
    ExtFn("hivm:bench:begin", move |frame: u32| -> u32 {
      rec_begin.begin(frame);
      0
    }),
    ExtFn("hivm:bench:begin_dep", move |(frame, dep): (u32, u32)| -> u32 {
      rec_begin_dep.begin(frame);
      dep.wrapping_add(1)
    }),
    ExtFn("hivm:bench:end", move |(frame, dep): (u32, u32)| -> u32 {
      rec_end.end(frame);
      frame + dep * 0 + 1
    }),
  )
}

pub fn write_raw_json(
  path: &Path,
  recorder: &BenchRecorder,
  stats: &Stats,
  compile_ms: Option<f64>,
  normalize_wall_ms: f64,
  process_wall_ms: f64,
) -> Result<()> {
  let durations = recorder.frame_durations();
  let mut out = String::new();
  writeln!(&mut out, "{{").unwrap();
  writeln!(&mut out, "  \"frame_durations_ms\": [").unwrap();
  for (index, (frame, ms)) in durations.iter().enumerate() {
    let comma = if index + 1 == durations.len() { "" } else { "," };
    writeln!(&mut out, "    {{\"frame\": {frame}, \"render_ms\": {ms:.6}}}{comma}").unwrap();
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
  writeln!(&mut out, "  \"heap_freed_words\": {}", stats.mem_free).unwrap();
  writeln!(&mut out, "}}").unwrap();
  fs::write(path, out).with_context(|| format!("writing benchmark JSON {}", path.display()))
}
