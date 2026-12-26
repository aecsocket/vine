//! Host window input pump: polls a minifb window and forwards edge/state
//! events into the linear `Keyboard` / `Mouse` capability feed.
//!
//! Event tuple layout matches `hivm:hivm/caps/caps.vi`:
//! * keyboard: `kind = 1`, `code` = stable key code, `value` = 1 down / 0 up;
//! * mouse: `kind = 1` move (`code` x, `value` y), `kind = 2` button
//!   (`code` = button index, `value` down), `kind = 3` wheel (`code` dx,
//!   `value` dy in wheel ticks).

use std::{
  collections::HashSet,
  time::Instant,
};

use minifb::{Key, MouseButton, MouseMode, Window};

use crate::caps::InputFeed;

/// Stable key codes consumed by game input adapters.
///
/// Printable keys use ASCII.  Arrows keep the codes used by the existing
/// `librw::caps::input` test consumer (Left=37, Up=38, Right=39, Down=40) and
/// Space is 32.  Non-printable keys use ASCII control codes where available.
pub const KEY_BACKSPACE: u32 = 8;
pub const KEY_TAB: u32 = 9;
pub const KEY_ENTER: u32 = 13;
pub const KEY_SHIFT: u32 = 16;
pub const KEY_CTRL: u32 = 17;
pub const KEY_ALT: u32 = 18;
pub const KEY_ESCAPE: u32 = 27;
pub const KEY_SPACE: u32 = 32;
pub const KEY_PAGE_UP: u32 = 33;
pub const KEY_PAGE_DOWN: u32 = 34;
pub const KEY_END: u32 = 35;
pub const KEY_HOME: u32 = 36;
pub const KEY_LEFT: u32 = 37;
pub const KEY_UP: u32 = 38;
pub const KEY_RIGHT: u32 = 39;
pub const KEY_DOWN: u32 = 40;
pub const KEY_INSERT: u32 = 45;
pub const KEY_DELETE: u32 = 127;

pub const MOUSE_MOVE: u32 = 1;
pub const MOUSE_BUTTON: u32 = 2;
pub const MOUSE_WHEEL: u32 = 3;

pub fn key_code(key: Key) -> u32 {
  match key {
    Key::Key0 => b'0' as u32,
    Key::Key1 => b'1' as u32,
    Key::Key2 => b'2' as u32,
    Key::Key3 => b'3' as u32,
    Key::Key4 => b'4' as u32,
    Key::Key5 => b'5' as u32,
    Key::Key6 => b'6' as u32,
    Key::Key7 => b'7' as u32,
    Key::Key8 => b'8' as u32,
    Key::Key9 => b'9' as u32,
    Key::A => b'A' as u32,
    Key::B => b'B' as u32,
    Key::C => b'C' as u32,
    Key::D => b'D' as u32,
    Key::E => b'E' as u32,
    Key::F => b'F' as u32,
    Key::G => b'G' as u32,
    Key::H => b'H' as u32,
    Key::I => b'I' as u32,
    Key::J => b'J' as u32,
    Key::K => b'K' as u32,
    Key::L => b'L' as u32,
    Key::M => b'M' as u32,
    Key::N => b'N' as u32,
    Key::O => b'O' as u32,
    Key::P => b'P' as u32,
    Key::Q => b'Q' as u32,
    Key::R => b'R' as u32,
    Key::S => b'S' as u32,
    Key::T => b'T' as u32,
    Key::U => b'U' as u32,
    Key::V => b'V' as u32,
    Key::W => b'W' as u32,
    Key::X => b'X' as u32,
    Key::Y => b'Y' as u32,
    Key::Z => b'Z' as u32,
    Key::Space => KEY_SPACE,
    Key::Left => KEY_LEFT,
    Key::Up => KEY_UP,
    Key::Right => KEY_RIGHT,
    Key::Down => KEY_DOWN,
    Key::Enter | Key::NumPadEnter => KEY_ENTER,
    Key::Escape => KEY_ESCAPE,
    Key::Tab => KEY_TAB,
    Key::Backspace => KEY_BACKSPACE,
    Key::Delete => KEY_DELETE,
    Key::Home => KEY_HOME,
    Key::End => KEY_END,
    Key::PageUp => KEY_PAGE_UP,
    Key::PageDown => KEY_PAGE_DOWN,
    Key::Insert => KEY_INSERT,
    Key::LeftShift | Key::RightShift => KEY_SHIFT,
    Key::LeftCtrl | Key::RightCtrl => KEY_CTRL,
    Key::LeftAlt | Key::RightAlt => KEY_ALT,
    Key::Minus | Key::NumPadMinus => b'-' as u32,
    Key::Equal | Key::NumPadPlus => b'=' as u32,
    Key::LeftBracket => b'[' as u32,
    Key::RightBracket => b']' as u32,
    Key::Comma => b',' as u32,
    Key::Period | Key::NumPadDot => b'.' as u32,
    Key::Slash | Key::NumPadSlash => b'/' as u32,
    Key::Backslash => b'\\' as u32,
    Key::Semicolon => b';' as u32,
    Key::Apostrophe => b'\'' as u32,
    Key::Backquote => b'`' as u32,
    Key::F1 => 0x120,
    Key::F2 => 0x121,
    Key::F3 => 0x122,
    Key::F4 => 0x123,
    Key::F5 => 0x124,
    Key::F6 => 0x125,
    Key::F7 => 0x126,
    Key::F8 => 0x127,
    Key::F9 => 0x128,
    Key::F10 => 0x129,
    Key::F11 => 0x12A,
    Key::F12 => 0x12B,
    other => 0x200 + other as u32,
  }
}

pub struct WindowInput {
  feed: InputFeed,
  keys: HashSet<Key>,
  buttons: [bool; 5],
  mouse: Option<(u32, u32)>,
  start: Instant,
}

impl WindowInput {
  pub fn new(feed: InputFeed) -> Self {
    Self {
      feed,
      keys: HashSet::new(),
      buttons: [false; 5],
      mouse: None,
      start: Instant::now(),
    }
  }

  /// Poll the current window state and enqueue edge events.  Call after
  /// `window.update()` / `update_with_buffer()` so minifb has processed the
  /// OS event queue.
  pub fn poll(&mut self, window: &Window) {
    let timestamp = self.start.elapsed().as_millis().min(u32::MAX as u128) as u32;
    let current: HashSet<Key> = window.get_keys().into_iter().collect();
    for &key in current.difference(&self.keys) {
      self.feed.push_keyboard(timestamp, 1, key_code(key), 1);
    }
    for &key in self.keys.difference(&current) {
      self.feed.push_keyboard(timestamp, 1, key_code(key), 0);
    }
    self.keys = current;

    if let Some((x, y)) = window.get_unscaled_mouse_pos(MouseMode::Clamp) {
      let pos = (
        x.max(0.0).min(65535.0).round() as u32,
        y.max(0.0).min(65535.0).round() as u32,
      );
      if self.mouse != Some(pos) {
        self.feed.push_mouse(timestamp, MOUSE_MOVE, pos.0, pos.1);
        self.mouse = Some(pos);
      }
    }

    let buttons = [
      window.get_mouse_down(MouseButton::Left),
      window.get_mouse_down(MouseButton::Middle),
      window.get_mouse_down(MouseButton::Right),
      window.get_mouse_down(MouseButton::Back),
      window.get_mouse_down(MouseButton::Forward),
    ];
    for index in 0..buttons.len() {
      if buttons[index] != self.buttons[index] {
        self.feed.push_mouse(
          timestamp,
          MOUSE_BUTTON,
          index as u32,
          if buttons[index] { 1 } else { 0 },
        );
      }
    }
    self.buttons = buttons;

    if let Some((sx, sy)) = window.get_scroll_wheel() {
      let dx = (sx * 10.0).round() as i32;
      let dy = (sy * 10.0).round() as i32;
      if dx != 0 || dy != 0 {
        self.feed.push_mouse(timestamp, MOUSE_WHEEL, dx as u32, dy as u32);
      }
    }
  }
}

#[cfg(test)]
mod tests {
  use super::*;

  #[test]
  fn key_codes_cover_game_keys() {
    assert_eq!(key_code(Key::W), b'W' as u32);
    assert_eq!(key_code(Key::A), b'A' as u32);
    assert_eq!(key_code(Key::S), b'S' as u32);
    assert_eq!(key_code(Key::D), b'D' as u32);
    assert_eq!(key_code(Key::Space), 32);
    assert_eq!(key_code(Key::Left), 37);
    assert_eq!(key_code(Key::Up), 38);
    assert_eq!(key_code(Key::Right), 39);
    assert_eq!(key_code(Key::Down), 40);
    assert_eq!(key_code(Key::Enter), 13);
    assert_eq!(key_code(Key::LeftShift), 16);
    assert_eq!(key_code(Key::Escape), 27);
    assert_eq!(key_code(Key::F1), 0x120);
  }
}
