use anyhow::{Context, Result};
use derive_more::{Deref, DerefMut};
use minifb::WindowOptions;

pub mod bench;
pub mod buffer;
pub mod caps;
pub mod display;
pub mod input;
pub mod loading;
#[cfg(feature = "native-render")]
pub mod native_render;

#[derive(Debug, Deref, DerefMut)]
pub struct Window {
  #[deref]
  #[deref_mut]
  pub window: minifb::Window,
  pub width: usize,
  pub height: usize,
}

impl Window {
  pub fn new(
    name: &str,
    width: usize,
    height: usize,
    fps: usize,
    opts: WindowOptions,
  ) -> Result<Self> {
    let mut window = minifb::Window::new(name, width, height, opts).context("creating window")?;
    window.set_target_fps(fps);
    window
      .update_with_buffer(&vec![0; width * height], width, height)
      .context("updating initial window buffer")?;
    Ok(Self { window, width, height })
  }
}
