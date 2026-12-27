//! Host-side procedural loading screen shown in the minifb window until the
//! first real game `Present` frame arrives.
//!
//! The loading screen is intentionally independent of the IVM worker, game
//! assets and render backend: it is pure host drawing into the window buffer,
//! so it stays responsive during the multi-minute full-city startup. It is
//! automatically retired as soon as `display::WindowUpdate` sees the first
//! `WindowCommand::Present`.

use std::{
  sync::{Arc, Mutex},
  time::{Duration, Instant},
};

use ivm::host::{Host, ext::ExtFn};
use vine_util::register::Register;

const BG_TOP: (u32, u32, u32) = (10, 14, 22);
const BG_BOTTOM: (u32, u32, u32) = (18, 26, 42);
const TITLE_COLOR: u32 = rgb(255, 111, 168);
const TITLE_SHADOW: u32 = rgb(66, 22, 48);
const SUBTITLE_COLOR: u32 = rgb(91, 213, 232);
const SUBTITLE_SHADOW: u32 = rgb(20, 48, 60);
const STATUS_COLOR: u32 = rgb(240, 244, 248);
const SPINNER_COLOR: u32 = rgb(91, 213, 232);
const BAR_BORDER: u32 = rgb(42, 58, 78);
const BAR_BACKGROUND: u32 = rgb(16, 22, 34);
const BAR_FILL: u32 = rgb(91, 213, 232);
const BAR_HIGHLIGHT: u32 = rgb(184, 244, 255);
const DETAIL_COLOR: u32 = rgb(168, 184, 200);
const HINT_COLOR: u32 = rgb(110, 127, 146);

pub const DEFAULT_MESSAGE: &str = "Loading city, assets and first frame...";
const TITLE: &str = "VINE CITY";
const SUBTITLE: &str = "REVC HIVM";
const HINT: &str = "WASD MOVE  MOUSE LOOK  F ENTER CAR  ESC QUIT";

/// Number of startup progress stages (stage codes 0..=6).
pub const STAGE_COUNT: usize = 7;
pub const STAGE_STARTUP: u32 = 0;
pub const STAGE_CITY_FILES: u32 = 1;
pub const STAGE_BUILD_CITY: u32 = 2;
pub const STAGE_ASSETS: u32 = 3;
pub const STAGE_STREAMING: u32 = 4;
pub const STAGE_FIRST_FRAME: u32 = 5;
pub const STAGE_READY: u32 = 6;

/// Stage weights in permille of total startup progress (sum = 1000).
///
/// City file parsing (300), initial streaming (200) and the first native frame
/// upload (150) dominate, matching the observed startup cost profile; the
/// remaining stages cover manifest read, placement/sector build, asset loads
/// and the final ready transition.
const STAGE_WEIGHTS_PERMILLE: [u32; STAGE_COUNT] = [50, 300, 100, 150, 200, 150, 50];
const STAGE_LABELS: [&str; STAGE_COUNT] = [
  "STARTUP",
  "CITY FILES",
  "BUILDING CITY",
  "LOADING ASSETS",
  "STREAMING CITY",
  "UPLOADING FRAME",
  "READY",
];

fn stage_label(stage: u32) -> &'static str {
  STAGE_LABELS[stage.min(STAGE_COUNT as u32 - 1) as usize]
}

/// Cumulative start (permille) and weight (permille) of a clamped stage.
fn stage_band(stage: u32) -> (u32, u32) {
  let stage = stage.min(STAGE_COUNT as u32 - 1) as usize;
  let start: u32 = STAGE_WEIGHTS_PERMILLE[..stage].iter().sum();
  (start, STAGE_WEIGHTS_PERMILLE[stage])
}

/// Map `(stage, current, total)` to an overall progress value in permille.
///
/// Counts are clamped (`current <= total`, `total == 0` contributes zero
/// within the stage) and the stage is clamped to `0..STAGE_COUNT-1`.
pub fn stage_progress_permille(stage: u32, current: u32, total: u32) -> u32 {
  let (base, weight) = stage_band(stage);
  let fraction =
    if total == 0 { 0 } else { (current.min(total) as u64 * 1000 / total as u64) as u32 };
  let added = (weight as u64 * fraction as u64 / 1000) as u32;
  (base + added).min(1000)
}

/// Snapshot of the latest progress report plus the monotonic high-water
/// overall permille used to draw the bar.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct ProgressSnapshot {
  pub active: bool,
  pub stage: u32,
  pub current: u32,
  pub total: u32,
  pub overall_permille: u32,
}

impl ProgressSnapshot {
  pub fn stage_label(&self) -> &'static str {
    stage_label(self.stage)
  }

  pub fn percent(&self) -> u32 {
    self.overall_permille.min(1000) / 10
  }

  /// Full-width phase/status line, e.g.
  /// `CITY FILES 18/71 LOADED - 53 LEFT  12%`.
  pub fn status_text(&self) -> String {
    let label = self.stage_label();
    let current = self.current;
    let total = self.total;
    let percent = self.percent();
    if total > 1 {
      let left = total.saturating_sub(current);
      format!("{label} {current}/{total} LOADED - {left} LEFT  {percent}%")
    } else {
      format!("{label} {current}/{total}  {percent}%")
    }
  }
}

/// Shared host-side startup progress report written by the IVM worker and
/// read by the window loading screen.
#[derive(Debug, Clone, Default)]
pub struct LoadingProgress {
  inner: Arc<Mutex<ProgressState>>,
}

#[derive(Debug, Default)]
struct ProgressState {
  active: bool,
  stage: u32,
  current: u32,
  total: u32,
  overall_permille: u32,
}

impl LoadingProgress {
  pub fn new() -> Self {
    Self::default()
  }

  /// Record a coarse progress report. Safe to call from any thread; the
  /// overall fraction is monotonic (never regresses) and counts/stage are
  /// clamped to valid ranges.
  pub fn report(&self, stage: u32, current: u32, total: u32) {
    let stage = stage.min(STAGE_COUNT as u32 - 1);
    let (current, total) = if total == 0 { (0, 0) } else { (current.min(total), total) };
    let permille = stage_progress_permille(stage, current, total);
    let mut state = self.inner.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    state.active = true;
    state.stage = stage;
    state.current = current;
    state.total = total;
    state.overall_permille = state.overall_permille.max(permille);
  }

  pub fn snapshot(&self) -> ProgressSnapshot {
    let state = self.inner.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    ProgressSnapshot {
      active: state.active,
      stage: state.stage,
      current: state.current,
      total: state.total,
      overall_permille: state.overall_permille,
    }
  }
}

/// Register the generic `hivm:loading:progress(dep, stage, current, total)`
/// host extrinsic. Pure integer status only; `dep` is an ordering token
/// (ignored for the UI) and the returned `dep + 1` lets callers chain reports
/// through IVM data dependencies. Works in headless runs as no-op state.
pub fn extrinsics<'ivm>(progress: LoadingProgress) -> impl Register<Host<'ivm>> {
  ExtFn("hivm:loading:progress", move |(dep, stage, current, total): (u32, u32, u32, u32)| -> u32 {
    progress.report(stage, current, total);
    dep.wrapping_add(1)
  })
}

const fn rgb(r: u32, g: u32, b: u32) -> u32 {
  (r << 16) | (g << 8) | b
}

/// 5x7 bitmap glyph, rows top-to-bottom, bit 4 is the leftmost column.
fn glyph(ch: char) -> [u8; 7] {
  match ch.to_ascii_uppercase() {
    'A' => [0b01110, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001],
    'B' => [0b11110, 0b10001, 0b10001, 0b11110, 0b10001, 0b10001, 0b11110],
    'C' => [0b01110, 0b10001, 0b10000, 0b10000, 0b10000, 0b10001, 0b01110],
    'D' => [0b11110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b11110],
    'E' => [0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b11111],
    'F' => [0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b10000],
    'G' => [0b01110, 0b10001, 0b10000, 0b10111, 0b10001, 0b10001, 0b01110],
    'H' => [0b10001, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001],
    'I' => [0b01110, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110],
    'J' => [0b00111, 0b00010, 0b00010, 0b00010, 0b00010, 0b10010, 0b01100],
    'K' => [0b10001, 0b10010, 0b10100, 0b11000, 0b10100, 0b10010, 0b10001],
    'L' => [0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b11111],
    'M' => [0b10001, 0b11011, 0b10101, 0b10101, 0b10001, 0b10001, 0b10001],
    'N' => [0b10001, 0b11001, 0b10101, 0b10011, 0b10001, 0b10001, 0b10001],
    'O' => [0b01110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110],
    'P' => [0b11110, 0b10001, 0b10001, 0b11110, 0b10000, 0b10000, 0b10000],
    'Q' => [0b01110, 0b10001, 0b10001, 0b10001, 0b10101, 0b10010, 0b01101],
    'R' => [0b11110, 0b10001, 0b10001, 0b11110, 0b10100, 0b10010, 0b10001],
    'S' => [0b01111, 0b10000, 0b10000, 0b01110, 0b00001, 0b00001, 0b11110],
    'T' => [0b11111, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100],
    'U' => [0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110],
    'V' => [0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01010, 0b00100],
    'W' => [0b10001, 0b10001, 0b10001, 0b10101, 0b10101, 0b10101, 0b01010],
    'X' => [0b10001, 0b10001, 0b01010, 0b00100, 0b01010, 0b10001, 0b10001],
    'Y' => [0b10001, 0b10001, 0b01010, 0b00100, 0b00100, 0b00100, 0b00100],
    'Z' => [0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b10000, 0b11111],
    '0' => [0b01110, 0b10001, 0b10011, 0b10101, 0b11001, 0b10001, 0b01110],
    '1' => [0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110],
    '2' => [0b01110, 0b10001, 0b00001, 0b00010, 0b00100, 0b01000, 0b11111],
    '3' => [0b11110, 0b00001, 0b00001, 0b01110, 0b00001, 0b00001, 0b11110],
    '4' => [0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010],
    '5' => [0b11111, 0b10000, 0b11110, 0b00001, 0b00001, 0b10001, 0b01110],
    '6' => [0b00110, 0b01000, 0b10000, 0b11110, 0b10001, 0b10001, 0b01110],
    '7' => [0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b01000, 0b01000],
    '8' => [0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110],
    '9' => [0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00010, 0b01100],
    '.' => [0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00110, 0b00110],
    ',' => [0b00000, 0b00000, 0b00000, 0b00000, 0b00110, 0b00110, 0b00100],
    ':' => [0b00000, 0b00110, 0b00110, 0b00000, 0b00110, 0b00110, 0b00000],
    ';' => [0b00000, 0b00110, 0b00110, 0b00000, 0b00110, 0b00110, 0b00100],
    '!' => [0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00000, 0b00100],
    '?' => [0b01110, 0b10001, 0b00001, 0b00010, 0b00100, 0b00000, 0b00100],
    '-' => [0b00000, 0b00000, 0b00000, 0b11111, 0b00000, 0b00000, 0b00000],
    '_' => [0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b11111],
    '/' => [0b00001, 0b00001, 0b00010, 0b00100, 0b01000, 0b10000, 0b10000],
    '\\' => [0b10000, 0b10000, 0b01000, 0b00100, 0b00010, 0b00001, 0b00001],
    '|' => [0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100],
    '(' => [0b00010, 0b00100, 0b01000, 0b01000, 0b01000, 0b00100, 0b00010],
    ')' => [0b01000, 0b00100, 0b00010, 0b00010, 0b00010, 0b00100, 0b01000],
    '[' => [0b01110, 0b01000, 0b01000, 0b01000, 0b01000, 0b01000, 0b01110],
    ']' => [0b01110, 0b00010, 0b00010, 0b00010, 0b00010, 0b00010, 0b01110],
    '+' => [0b00000, 0b00100, 0b00100, 0b11111, 0b00100, 0b00100, 0b00000],
    '=' => [0b00000, 0b00000, 0b11111, 0b00000, 0b11111, 0b00000, 0b00000],
    '\'' => [0b00100, 0b00100, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000],
    '"' => [0b01010, 0b01010, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000],
    '>' => [0b01000, 0b00100, 0b00010, 0b00001, 0b00010, 0b00100, 0b01000],
    '<' => [0b00010, 0b00100, 0b01000, 0b10000, 0b01000, 0b00100, 0b00010],
    '*' => [0b00000, 0b10101, 0b01110, 0b11111, 0b01110, 0b10101, 0b00000],
    '#' => [0b01010, 0b01010, 0b11111, 0b01010, 0b11111, 0b01010, 0b01010],
    '%' => [0b11001, 0b11010, 0b00010, 0b00100, 0b01000, 0b01011, 0b10011],
    '&' => [0b01100, 0b10010, 0b10100, 0b01000, 0b10101, 0b10010, 0b01101],
    _ => [0b01110, 0b10001, 0b00001, 0b00010, 0b00100, 0b00000, 0b00100],
  }
}

pub fn text_width(text: &str, scale: u32) -> usize {
  let count = text.chars().count();
  if count == 0 {
    return 0;
  }
  let scale = scale.max(1) as usize;
  count * 5 * scale + (count - 1) * scale
}

fn fit_scale(text: &str, max_width: usize, preferred: u32) -> u32 {
  let mut scale = preferred.max(1);
  while scale > 1 && text_width(text, scale) > max_width {
    scale -= 1;
  }
  scale
}

fn draw_text(
  buffer: &mut [u32],
  width: usize,
  height: usize,
  x: i32,
  y: i32,
  text: &str,
  scale: u32,
  color: u32,
) {
  let scale = scale.max(1) as i32;
  let mut cursor = x;
  for ch in text.chars() {
    if ch != ' ' {
      let rows = glyph(ch);
      for (row, bits) in rows.iter().enumerate() {
        for col in 0..5i32 {
          if bits & (1 << (4 - col)) == 0 {
            continue;
          }
          let px0 = cursor + col * scale;
          let py0 = y + row as i32 * scale;
          for dy in 0..scale {
            let py = py0 + dy;
            if py < 0 || py >= height as i32 {
              continue;
            }
            for dx in 0..scale {
              let px = px0 + dx;
              if px >= 0 && px < width as i32 {
                buffer[py as usize * width + px as usize] = color;
              }
            }
          }
        }
      }
    }
    cursor += 6 * scale;
  }
}

fn draw_centered(
  buffer: &mut [u32],
  width: usize,
  height: usize,
  y: i32,
  text: &str,
  scale: u32,
  color: u32,
  shadow: Option<u32>,
) {
  let x = (width as i32 - text_width(text, scale) as i32) / 2;
  if let Some(shadow_color) = shadow {
    let offset = ((scale as i32 + 1) / 2).max(1);
    draw_text(buffer, width, height, x + offset, y + offset, text, scale, shadow_color);
  }
  draw_text(buffer, width, height, x, y, text, scale, color);
}

fn fill_background(buffer: &mut [u32], width: usize, height: usize) {
  for y in 0..height {
    let (r, g, b) = if height <= 1 {
      BG_TOP
    } else {
      let t = y as u32 * 255 / (height as u32 - 1);
      (
        BG_TOP.0 + (BG_BOTTOM.0 - BG_TOP.0) * t / 255,
        BG_TOP.1 + (BG_BOTTOM.1 - BG_TOP.1) * t / 255,
        BG_TOP.2 + (BG_BOTTOM.2 - BG_TOP.2) * t / 255,
      )
    };
    let color = rgb(r, g, b);
    let start = y * width;
    buffer[start..start + width].fill(color);
  }
}

/// Indeterminate bar offset: ping-pongs a highlight segment across the track.
fn bar_offset(elapsed_ms: u64, inner_width: usize, segment_width: usize) -> usize {
  if inner_width <= segment_width {
    return 0;
  }
  let span = (inner_width - segment_width) as f64;
  let phase = (elapsed_ms % 2400) as f64 / 2400.0;
  let ping = 1.0 - (phase * 2.0 - 1.0).abs();
  (span * ping).round() as usize
}

fn draw_progress_bar(
  buffer: &mut [u32],
  width: usize,
  height: usize,
  x: i32,
  y: i32,
  bar_w: usize,
  bar_h: usize,
  border: usize,
  elapsed_ms: u64,
  progress: Option<u32>,
) {
  if bar_w == 0 || bar_h == 0 {
    return;
  }
  let x0 = x.max(0) as usize;
  let y0 = y.max(0) as usize;
  let x1 = (x + bar_w as i32).min(width as i32).max(0) as usize;
  let y1 = (y + bar_h as i32).min(height as i32).max(0) as usize;
  for py in y0..y1 {
    for px in x0..x1 {
      let lx = px.saturating_sub(x.max(0) as usize);
      let ly = py.saturating_sub(y.max(0) as usize);
      let is_border = lx < border || ly < border || lx + border >= bar_w || ly + border >= bar_h;
      let color = if is_border { BAR_BORDER } else { BAR_BACKGROUND };
      buffer[py * width + px] = color;
    }
  }
  if bar_w <= border * 2 || bar_h <= border * 2 {
    return;
  }
  let inner_w = bar_w - border * 2;
  let inner_h = bar_h - border * 2;
  // Border pixels are at the bar origin; interior begins inside the border.
  let inner_x = x + border as i32;
  let inner_y = y + border as i32;
  if let Some(permille) = progress {
    let permille = permille.min(1000);
    let filled_w = (inner_w as u64 * permille as u64 / 1000) as usize;
    let marker_w = (inner_h / 3).max(1);
    for dy in 0..inner_h {
      let py = inner_y + dy as i32;
      if py < 0 || py >= height as i32 {
        continue;
      }
      for dx in 0..filled_w {
        let px = inner_x + dx as i32;
        if px < 0 || px >= width as i32 {
          continue;
        }
        let color = if dx + marker_w >= filled_w { BAR_HIGHLIGHT } else { BAR_FILL };
        buffer[py as usize * width + px as usize] = color;
      }
    }
    return;
  }
  // Fallback indeterminate ping-pong highlight while no progress report has
  // arrived (other scripts/probes without progress reporting still animate).
  let seg_w = (inner_w / 4).max(8.min(inner_w)).min(inner_w);
  let offset = bar_offset(elapsed_ms, inner_w, seg_w);
  let highlight_w = (seg_w / 3).max(1).min(seg_w);
  let highlight_offset = (seg_w - highlight_w) / 2;
  for dy in 0..inner_h {
    let py = inner_y + dy as i32;
    if py < 0 || py >= height as i32 {
      continue;
    }
    for dx in 0..seg_w {
      let px = inner_x + (offset + dx) as i32;
      if px < 0 || px >= width as i32 {
        continue;
      }
      let color = if dx >= highlight_offset && dx < highlight_offset + highlight_w {
        BAR_HIGHLIGHT
      } else {
        BAR_FILL
      };
      buffer[py as usize * width + px as usize] = color;
    }
  }
}

/// Pick a phase/status line that fits `max_width` pixels at font scale 1.
fn phase_text_for_width(snapshot: &ProgressSnapshot, max_width: usize) -> String {
  let full = snapshot.status_text();
  if text_width(&full, 1) <= max_width {
    return full;
  }
  let compact = format!(
    "{} {}/{}  {}%",
    snapshot.stage_label(),
    snapshot.current,
    snapshot.total,
    snapshot.percent()
  );
  if text_width(&compact, 1) <= max_width {
    return compact;
  }
  format!("{}  {}%", snapshot.stage_label(), snapshot.percent())
}

/// Host-drawn loading screen buffer and animation state.
///
/// Call [`LoadingScreen::frame`] every window-loop iteration: it redraws the
/// buffer at ~15 fps animation cadence and returns the buffer to blit. Call
/// [`LoadingScreen::render_at`] directly in tests or for deterministic frames.
pub struct LoadingScreen {
  width: usize,
  height: usize,
  message: String,
  progress: LoadingProgress,
  start: Instant,
  last_tick: Option<u64>,
  buffer: Vec<u32>,
}

impl LoadingScreen {
  /// Quantize animation redraws to ~15 fps while the window loop runs at 60
  /// fps.
  pub const ANIMATION_INTERVAL_MS: u64 = 66;

  pub fn new(width: usize, height: usize, message: impl Into<String>) -> Self {
    Self::with_progress_and_start(width, height, message, LoadingProgress::new(), Instant::now())
  }

  pub fn with_progress(
    width: usize,
    height: usize,
    message: impl Into<String>,
    progress: LoadingProgress,
  ) -> Self {
    Self::with_progress_and_start(width, height, message, progress, Instant::now())
  }

  fn with_start(width: usize, height: usize, message: impl Into<String>, start: Instant) -> Self {
    Self::with_progress_and_start(width, height, message, LoadingProgress::new(), start)
  }

  fn with_progress_and_start(
    width: usize,
    height: usize,
    message: impl Into<String>,
    progress: LoadingProgress,
    start: Instant,
  ) -> Self {
    Self {
      width,
      height,
      message: message.into(),
      progress,
      start,
      last_tick: None,
      buffer: vec![0; width.saturating_mul(height)],
    }
  }

  pub fn progress(&self) -> LoadingProgress {
    self.progress.clone()
  }

  pub fn width(&self) -> usize {
    self.width
  }

  pub fn height(&self) -> usize {
    self.height
  }

  pub fn message(&self) -> &str {
    &self.message
  }

  pub fn started_at(&self) -> Instant {
    self.start
  }

  pub fn buffer(&self) -> &[u32] {
    &self.buffer
  }

  /// Return a freshly rendered buffer when the ~15 fps animation tick changes,
  /// or `None` when the previously returned buffer is still current.
  pub fn frame(&mut self, now: Instant) -> Option<&[u32]> {
    let elapsed = now.checked_duration_since(self.start).unwrap_or_default();
    let tick = elapsed.as_millis() as u64 / Self::ANIMATION_INTERVAL_MS;
    if self.last_tick != Some(tick) {
      self.render_at(elapsed);
      self.last_tick = Some(tick);
      Some(&self.buffer)
    } else {
      None
    }
  }

  /// Render a frame for the given elapsed time, updating and returning the
  /// buffer.
  pub fn render_at(&mut self, elapsed: Duration) -> &[u32] {
    let width = self.width;
    let height = self.height;
    let buffer = &mut self.buffer;
    if width == 0 || height == 0 {
      return buffer;
    }
    buffer.fill(0);
    fill_background(buffer, width, height);

    let base = ((width / 320).min(height / 180)).max(1) as u32;
    let elapsed_ms = elapsed.as_millis().min(u64::MAX as u128) as u64;
    let elapsed_secs = elapsed.as_secs();

    let title_scale =
      fit_scale(TITLE, width * 4 / 5, 3 * base).min(((height as u32 * 14 / 100) / 7).max(1));
    let title_h = 7 * title_scale as i32;
    let title_y = (height as i32 * 18 / 100).max(2);
    draw_centered(
      buffer,
      width,
      height,
      title_y,
      TITLE,
      title_scale,
      TITLE_COLOR,
      Some(TITLE_SHADOW),
    );

    let subtitle_scale =
      fit_scale(SUBTITLE, width * 4 / 5, 2 * base).min(((height as u32 * 8 / 100) / 7).max(1));
    let subtitle_h = 7 * subtitle_scale as i32;
    let subtitle_y = title_y + title_h + (height as i32 * 2 / 100).max(1);
    draw_centered(
      buffer,
      width,
      height,
      subtitle_y,
      SUBTITLE,
      subtitle_scale,
      SUBTITLE_COLOR,
      Some(SUBTITLE_SHADOW),
    );

    let dots = 1 + (elapsed_ms / 350 % 3) as usize;
    let status = format!("LOADING{} {}S", ".".repeat(dots), elapsed_secs);
    let spinner_frames = ['|', '/', '-', '\\'];
    let spinner = spinner_frames[(elapsed_ms / 150 % 4) as usize];
    let status_sample = "LOADING... 000S";
    let preferred_status_scale = (2 * base).min(((height as u32 * 10 / 100) / 7).max(1));
    let status_scale = fit_scale(
      status_sample,
      (width * 4 / 5).saturating_sub(18 * preferred_status_scale as usize),
      preferred_status_scale,
    );
    let spinner_w = 5 * status_scale;
    let gap = 2 * status_scale;
    let combined_w = spinner_w + gap + text_width(&status, status_scale) as u32;
    let status_x = (width as i32 - combined_w as i32) / 2;
    let status_h = 7 * status_scale as i32;
    let status_y =
      (subtitle_y + subtitle_h + (height as i32 * 3 / 100).max(1)).max(height as i32 * 38 / 100);
    draw_text(
      buffer,
      width,
      height,
      status_x,
      status_y,
      &spinner.to_string(),
      status_scale,
      SPINNER_COLOR,
    );
    draw_text(
      buffer,
      width,
      height,
      status_x + spinner_w as i32 + gap as i32,
      status_y,
      &status,
      status_scale,
      STATUS_COLOR,
    );

    let bar_w = (width * 7 / 10).min(480 * base as usize).min(width.saturating_sub(4)).max(1);
    let bar_h = (8 * base as usize).min((height / 12).max(4)).max(4);
    let bar_x = ((width as i32 - bar_w as i32) / 2).max(0);
    let bar_y = status_y + status_h + (height as i32 * 4 / 100).max(3);
    let border = (base as usize).min(bar_h / 2).max(1);
    let snapshot = self.progress.snapshot();
    let bar_progress = snapshot.active.then_some(snapshot.overall_permille);
    draw_progress_bar(
      buffer,
      width,
      height,
      bar_x,
      bar_y,
      bar_w,
      bar_h,
      border,
      elapsed_ms,
      bar_progress,
    );

    let phase_sample = "CITY FILES 71/71 LOADED - 0 LEFT  100%";
    let phase_max_w = width * 9 / 10;
    let phase_text = snapshot.active.then(|| phase_text_for_width(&snapshot, phase_max_w));
    let phase_preferred = base.min(((height as u32 * 6 / 100) / 7).max(1));
    let phase_scale =
      fit_scale(phase_text.as_deref().unwrap_or(phase_sample), phase_max_w, phase_preferred);
    let phase_h = 7 * phase_scale as i32;
    let phase_y = bar_y + bar_h as i32 + (height as i32 * 3 / 100).max(3);
    if let Some(text) = phase_text.as_deref() {
      draw_centered(buffer, width, height, phase_y, text, phase_scale, STATUS_COLOR, None);
    }

    let detail_scale =
      fit_scale(&self.message, width * 9 / 10, base).min(((height as u32 * 5 / 100) / 7).max(1));
    let detail_y = phase_y + phase_h + (height as i32 * 2 / 100).max(2);
    draw_centered(buffer, width, height, detail_y, &self.message, detail_scale, DETAIL_COLOR, None);

    let hint_scale =
      fit_scale(HINT, width * 9 / 10, base).min(((height as u32 * 5 / 100) / 7).max(1));
    let hint_h = 7 * hint_scale as i32;
    let hint_y = height as i32 - (height as i32 * 5 / 100).max(4) - hint_h;
    draw_centered(buffer, width, height, hint_y, HINT, hint_scale, HINT_COLOR, None);

    buffer
  }
}

#[cfg(test)]
mod tests {
  use super::*;

  fn count_bright(pixels: &[u32], threshold: u32) -> usize {
    pixels
      .iter()
      .filter(|&&p| {
        let r = (p >> 16) & 0xFF;
        let g = (p >> 8) & 0xFF;
        let b = p & 0xFF;
        r + g + b > threshold
      })
      .count()
  }

  /// Locate the progress bar region by its border color.
  fn bar_region(frame: &[u32], width: usize) -> (usize, usize, usize, usize) {
    let mut min_x = width;
    let mut max_x = 0;
    let mut min_y = frame.len() / width;
    let mut max_y = 0;
    for (i, &p) in frame.iter().enumerate() {
      if p == BAR_BORDER {
        let x = i % width;
        let y = i / width;
        min_x = min_x.min(x);
        max_x = max_x.max(x);
        min_y = min_y.min(y);
        max_y = max_y.max(y);
      }
    }
    assert!(min_y <= max_y, "bar border not found");
    (min_x, min_y, max_x - min_x + 1, max_y - min_y + 1)
  }

  fn bar_colors(frame: &[u32], width: usize) -> (usize, usize) {
    let (x, y, w, h) = bar_region(frame, width);
    let mut fill = 0;
    let mut highlight = 0;
    for py in y..y + h {
      for px in x..x + w {
        match frame[py * width + px] {
          BAR_FILL => fill += 1,
          BAR_HIGHLIGHT => highlight += 1,
          _ => {}
        }
      }
    }
    (fill, highlight)
  }

  #[test]
  fn background_and_text_render_at_320x180() {
    let mut screen = LoadingScreen::new(320, 180, DEFAULT_MESSAGE);
    let frame = screen.render_at(Duration::ZERO).to_vec();
    assert_eq!(frame.len(), 320 * 180);
    assert_eq!(screen.width(), 320);
    assert_eq!(screen.height(), 180);
    assert_eq!(frame[0], rgb(BG_TOP.0, BG_TOP.1, BG_TOP.2));
    let last = frame[179 * 320 + 319];
    assert_eq!(last, rgb(BG_BOTTOM.0, BG_BOTTOM.1, BG_BOTTOM.2));
    // Title/subtitle/status/detail/hint glyph pixels are present.
    let title_pixels = frame.iter().filter(|&&p| p == TITLE_COLOR).count();
    let subtitle_pixels = frame.iter().filter(|&&p| p == SUBTITLE_COLOR).count();
    let status_pixels = frame.iter().filter(|&&p| p == STATUS_COLOR).count();
    assert!(title_pixels > 100, "title pixels: {title_pixels}");
    assert!(subtitle_pixels > 50, "subtitle pixels: {subtitle_pixels}");
    assert!(status_pixels > 50, "status pixels: {status_pixels}");
    assert!(count_bright(&frame, 400) > 500);
  }

  #[test]
  fn animation_spinner_dots_and_bar_advance() {
    let mut screen = LoadingScreen::new(320, 180, DEFAULT_MESSAGE);
    let f0 = screen.render_at(Duration::ZERO).to_vec();
    let f200 = screen.render_at(Duration::from_millis(200)).to_vec();
    let f1000 = screen.render_at(Duration::from_millis(1000)).to_vec();
    assert_ne!(f0, f200);
    assert_ne!(f0, f1000);
    assert_ne!(f200, f1000);
    // Fallback indeterminate bar region changes as the highlight ping-pongs.
    let f600 = screen.render_at(Duration::from_millis(600)).to_vec();
    let (x, y, w, h) = bar_region(&f0, 320);
    let slice = |frame: &[u32]| -> Vec<u32> {
      let mut out = Vec::new();
      for py in y..y + h {
        out.extend_from_slice(&frame[py * 320 + x..py * 320 + x + w]);
      }
      out
    };
    assert_ne!(slice(&f0), slice(&f600));
    let (fill, highlight) = bar_colors(&f0, 320);
    assert!(fill > 0, "indeterminate bar has fill pixels");
    assert!(highlight > 0, "indeterminate bar has highlight pixels");
  }

  #[test]
  fn animation_redraw_is_quantized_to_tick() {
    let start = Instant::now();
    let mut screen = LoadingScreen::with_start(160, 90, "Loading", start);
    let first = screen.frame(start).expect("initial frame").to_vec();
    assert!(screen.frame(start + Duration::from_millis(10)).is_none());
    assert_eq!(screen.buffer(), first.as_slice(), "same tick keeps the buffer");
    let later = screen.frame(start + Duration::from_millis(500)).expect("later frame").to_vec();
    assert_ne!(first, later);
  }

  #[test]
  fn general_sizes_and_custom_message() {
    for (w, h) in [(160, 90), (640, 360), (400, 300)] {
      let mut screen = LoadingScreen::new(w, h, "Waiting for first frame");
      let frame = screen.render_at(Duration::from_secs(12)).to_vec();
      assert_eq!(frame.len(), w * h);
      assert!(count_bright(&frame, 300) > 50, "size {w}x{h} has content");
      // Every pixel stays inside the buffer and background is non-black.
      assert!(frame.iter().all(|&p| p != 0xFFFFFFFF));
      assert!(frame[0] != 0);
    }
  }

  #[test]
  fn glyphs_cover_default_strings() {
    for text in [TITLE, SUBTITLE, DEFAULT_MESSAGE, HINT, "LOADING... 123S", "|/-\\"] {
      for ch in text.chars() {
        if ch == ' ' {
          continue;
        }
        assert_ne!(glyph(ch), [0u8; 7], "missing glyph for {ch:?}");
      }
    }
  }

  #[test]
  fn stage_weights_cover_startup_and_reach_100_percent() {
    let total_weight: u32 = STAGE_WEIGHTS_PERMILLE.iter().sum();
    assert_eq!(total_weight, 1000);
    assert_eq!(stage_progress_permille(STAGE_STARTUP, 0, 1), 0);
    assert_eq!(stage_progress_permille(STAGE_STARTUP, 1, 1), 50);
    assert_eq!(stage_progress_permille(STAGE_CITY_FILES, 0, 71), 50);
    assert_eq!(stage_progress_permille(STAGE_CITY_FILES, 71, 71), 350);
    assert_eq!(stage_progress_permille(STAGE_BUILD_CITY, 1, 2), 400);
    assert_eq!(stage_progress_permille(STAGE_BUILD_CITY, 2, 2), 450);
    assert_eq!(stage_progress_permille(STAGE_ASSETS, 10, 10), 600);
    assert_eq!(stage_progress_permille(STAGE_STREAMING, 0, 1), 600);
    assert_eq!(stage_progress_permille(STAGE_STREAMING, 1, 1), 800);
    assert_eq!(stage_progress_permille(STAGE_FIRST_FRAME, 0, 1), 800);
    assert_eq!(stage_progress_permille(STAGE_FIRST_FRAME, 1, 1), 950);
    assert_eq!(stage_progress_permille(STAGE_READY, 1, 1), 1000);
    // City file counting advances within its weighted band.
    let p18 = stage_progress_permille(STAGE_CITY_FILES, 18, 71);
    let p36 = stage_progress_permille(STAGE_CITY_FILES, 36, 71);
    assert!(p18 > 50 && p18 < p36 && p36 < 350, "p18={p18} p36={p36}");
  }

  #[test]
  fn progress_is_monotonic_and_clamps_inputs() {
    let progress = LoadingProgress::new();
    let shared = progress.clone();
    assert!(!progress.snapshot().active);
    shared.report(STAGE_CITY_FILES, 18, 71);
    let first = progress.snapshot();
    assert!(first.active);
    assert_eq!(first.stage, STAGE_CITY_FILES);
    assert_eq!(first.current, 18);
    assert_eq!(first.total, 71);
    assert_eq!(first.overall_permille, stage_progress_permille(STAGE_CITY_FILES, 18, 71));
    // A lower/overlapping report must not move the overall bar backwards.
    progress.report(STAGE_STARTUP, 1, 1);
    let regressed = progress.snapshot();
    assert_eq!(regressed.overall_permille, first.overall_permille);
    // current > total clamps to total; reduced count cannot exceed total.
    progress.report(STAGE_CITY_FILES, 999, 71);
    let clamped = progress.snapshot();
    assert_eq!(clamped.current, 71);
    assert_eq!(clamped.total, 71);
    assert_eq!(clamped.overall_permille, 350);
    // total == 0 is safe (no division by zero) and shows 0/0 counts.
    progress.report(STAGE_CITY_FILES, 3, 0);
    let zero = progress.snapshot();
    assert_eq!(zero.total, 0);
    assert_eq!(zero.current, 0);
    assert_eq!(zero.overall_permille, 350);
    // Out-of-range stage clamps to READY; counts > total clamp; 100% sticks.
    progress.report(999, 5, 2);
    let ready = progress.snapshot();
    assert_eq!(ready.stage, STAGE_READY);
    assert_eq!(ready.current, 2);
    assert_eq!(ready.total, 2);
    assert_eq!(ready.overall_permille, 1000);
    progress.report(STAGE_CITY_FILES, 1, 71);
    assert_eq!(progress.snapshot().overall_permille, 1000);
  }

  #[test]
  fn status_text_formats_phase_counts_and_percent() {
    let mut progress = LoadingProgress::new();
    progress.report(STAGE_CITY_FILES, 18, 71);
    let snap = progress.snapshot();
    assert_eq!(snap.stage_label(), "CITY FILES");
    assert_eq!(snap.status_text(), "CITY FILES 18/71 LOADED - 53 LEFT  12%");
    assert_eq!(phase_text_for_width(&snap, 288), snap.status_text());
    assert_eq!(phase_text_for_width(&snap, 144), "CITY FILES 18/71  12%");
    assert_eq!(phase_text_for_width(&snap, 80), "CITY FILES  12%");

    let mut ready = LoadingProgress::new();
    ready.report(STAGE_READY, 1, 1);
    assert_eq!(ready.snapshot().status_text(), "READY 1/1  100%");

    let mut streaming = LoadingProgress::new();
    streaming.report(STAGE_STREAMING, 0, 1);
    assert_eq!(streaming.snapshot().status_text(), "STREAMING CITY 0/1  60%");

    let mut assets = LoadingProgress::new();
    assets.report(STAGE_ASSETS, 5, 12);
    let assets_snap = assets.snapshot();
    assert_eq!(
      assets_snap.status_text(),
      format!("LOADING ASSETS 5/12 LOADED - 7 LEFT  {}%", assets_snap.percent())
    );
    assert_eq!(assets_snap.percent(), 51);
    // Every label character used by the phase line has a glyph.
    for stage in 0..STAGE_COUNT as u32 {
      let mut p = LoadingProgress::new();
      p.report(stage, 1, 2);
      for ch in p.snapshot().status_text().chars() {
        if ch != ' ' {
          assert_ne!(glyph(ch), [0u8; 7], "missing glyph for {ch:?}");
        }
      }
    }
  }

  #[test]
  fn determinate_bar_fill_matches_permille() {
    let (w, h) = (120, 20);
    let (x, y, bar_w, bar_h, border) = (10, 5, 100, 10, 1);
    let inner_w = bar_w - border * 2;
    let inner_h = bar_h - border * 2;
    let render = |permille: Option<u32>| {
      let mut buffer = vec![0u32; w * h];
      draw_progress_bar(&mut buffer, w, h, x, y, bar_w, bar_h, border, 0, permille);
      buffer
    };
    let count = |buf: &[u32], color: u32| buf.iter().filter(|&&p| p == color).count();
    let b0 = render(Some(0));
    assert_eq!(count(&b0, BAR_FILL) + count(&b0, BAR_HIGHLIGHT), 0);
    let b500 = render(Some(500));
    let filled = inner_w * inner_h / 2;
    assert_eq!(count(&b500, BAR_FILL) + count(&b500, BAR_HIGHLIGHT), filled);
    assert!(count(&b500, BAR_FILL) > 0);
    assert!(count(&b500, BAR_HIGHLIGHT) > 0);
    // Leading edge column is filled; next column is still background.
    let inner_x = (x as usize) + border;
    let inner_y = (y as usize) + border;
    let edge = inner_x + inner_w / 2 - 1;
    assert_eq!(b500[inner_y * w + edge], BAR_HIGHLIGHT);
    assert_eq!(b500[inner_y * w + edge + 1], BAR_BACKGROUND);
    let b1000 = render(Some(1000));
    assert_eq!(count(&b1000, BAR_FILL) + count(&b1000, BAR_HIGHLIGHT), inner_w * inner_h);
    assert_eq!(count(&b1000, BAR_HIGHLIGHT), inner_h * (inner_h / 3).max(1).min(inner_w));
    // Values beyond 1000 clamp to full, not overflow.
    let b_over = render(Some(2500));
    assert_eq!(b_over, b1000);
  }

  #[test]
  fn screen_renders_determinate_progress_and_fallback() {
    let progress = LoadingProgress::new();
    let mut screen = LoadingScreen::with_progress(320, 180, DEFAULT_MESSAGE, progress.clone());
    // No report yet: indeterminate fallback, no phase line.
    let fallback = screen.render_at(Duration::ZERO).to_vec();
    let (fb_fill, fb_highlight) = bar_colors(&fallback, 320);
    assert!(fb_fill > 0 && fb_highlight > 0);
    // Active report at 0%, 50%, 100%: bar fills proportionally and monotonically.
    progress.report(STAGE_STARTUP, 0, 1);
    let f0 = screen.render_at(Duration::from_millis(100)).to_vec();
    let (f0_fill, f0_highlight) = bar_colors(&f0, 320);
    assert_eq!(f0_fill + f0_highlight, 0);
    progress.report(STAGE_STREAMING, 1, 2);
    let f50 = screen.render_at(Duration::from_millis(200)).to_vec();
    let (f50_fill, f50_highlight) = bar_colors(&f50, 320);
    assert!(f50_fill > 0 && f50_highlight > 0);
    progress.report(STAGE_READY, 1, 1);
    let f100 = screen.render_at(Duration::from_millis(300)).to_vec();
    let (f100_fill, f100_highlight) = bar_colors(&f100, 320);
    assert!(f50_fill + f50_highlight < f100_fill + f100_highlight);
    // Full bar = inner width * inner height: bar_w=224, bar_h=8, border=1.
    assert_eq!(f100_fill + f100_highlight, (224 - 2) * (8 - 2));
    // The active phase line adds status-colored glyph pixels vs fallback.
    let status_pixels = |frame: &[u32]| frame.iter().filter(|&&p| p == STATUS_COLOR).count();
    assert!(status_pixels(&f100) > status_pixels(&fallback));
    // Determinate rendering does not animate the bar by itself.
    let f100_later = screen.render_at(Duration::from_millis(900)).to_vec();
    // Spinner/dots change, but bar region should stay at full fill.
    let (later_fill, later_highlight) = bar_colors(&f100_later, 320);
    assert_eq!(later_fill + later_highlight, (224 - 2) * (8 - 2));
  }
}
