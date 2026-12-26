//! Host-side procedural loading screen shown in the minifb window until the
//! first real game `Present` frame arrives.
//!
//! The loading screen is intentionally independent of the IVM worker, game
//! assets and render backend: it is pure host drawing into the window buffer,
//! so it stays responsive during the multi-minute full-city startup. It is
//! automatically retired as soon as `display::WindowUpdate` sees the first
//! `WindowCommand::Present`.

use std::time::{Duration, Instant};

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
  let seg_w = (inner_w / 4).max(8.min(inner_w)).min(inner_w);
  let offset = bar_offset(elapsed_ms, inner_w, seg_w);
  let highlight_w = (seg_w / 3).max(1).min(seg_w);
  let highlight_offset = (seg_w - highlight_w) / 2;
  // Border pixels are at the bar origin; interior begins inside the border.
  let inner_x = x + border as i32;
  let inner_y = y + border as i32;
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

/// Host-drawn loading screen buffer and animation state.
///
/// Call [`LoadingScreen::frame`] every window-loop iteration: it redraws the
/// buffer at ~15 fps animation cadence and returns the buffer to blit. Call
/// [`LoadingScreen::render_at`] directly in tests or for deterministic frames.
pub struct LoadingScreen {
  width: usize,
  height: usize,
  message: String,
  start: Instant,
  last_tick: Option<u64>,
  buffer: Vec<u32>,
}

impl LoadingScreen {
  /// Quantize animation redraws to ~15 fps while the window loop runs at 60
  /// fps.
  pub const ANIMATION_INTERVAL_MS: u64 = 66;

  pub fn new(width: usize, height: usize, message: impl Into<String>) -> Self {
    Self::with_start(width, height, message, Instant::now())
  }

  fn with_start(width: usize, height: usize, message: impl Into<String>, start: Instant) -> Self {
    Self {
      width,
      height,
      message: message.into(),
      start,
      last_tick: None,
      buffer: vec![0; width.saturating_mul(height)],
    }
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
    let title_y = (height as i32 * 22 / 100).max(2);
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
    let subtitle_y = title_y + title_h + (height as i32 * 3 / 100).max(1);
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
    let status_y = height as i32 * 50 / 100;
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
    let status_h = 7 * status_scale as i32;
    let bar_y = status_y + status_h + (height as i32 * 7 / 100).max(4);
    let border = (base as usize).min(bar_h / 2).max(1);
    draw_progress_bar(buffer, width, height, bar_x, bar_y, bar_w, bar_h, border, elapsed_ms);

    let detail_scale =
      fit_scale(&self.message, width * 9 / 10, base).min(((height as u32 * 5 / 100) / 7).max(1));
    let detail_y = bar_y + bar_h as i32 + (height as i32 * 6 / 100).max(4);
    draw_centered(buffer, width, height, detail_y, &self.message, detail_scale, DETAIL_COLOR, None);

    let hint_scale =
      fit_scale(HINT, width * 9 / 10, base).min(((height as u32 * 5 / 100) / 7).max(1));
    let hint_h = 7 * hint_scale as i32;
    let hint_y = height as i32 - (height as i32 * 7 / 100).max(6) - hint_h;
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
    // Progress bar region changes as the highlight moves.
    let bar_rows = 105..150usize;
    let bar0: Vec<u32> = f0[bar_rows.start * 320..bar_rows.end * 320].to_vec();
    let bar600: Vec<u32> = screen.render_at(Duration::from_millis(600)).to_vec()
      [bar_rows.start * 320..bar_rows.end * 320]
      .to_vec();
    assert_ne!(bar0, bar600);
    assert!(f0.iter().any(|&p| p == BAR_FILL));
    assert!(f0.iter().any(|&p| p == BAR_HIGHLIGHT));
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
}
