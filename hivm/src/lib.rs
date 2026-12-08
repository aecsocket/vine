use std::{
  ops::Deref,
  sync::{Arc, Mutex, mpsc},
  thread,
};

use anyhow::{Context, Result};
use derive_more::{Deref, DerefMut};
use ivm::{
  host::{Host, IVM, ext::common, runner::Runner},
  runtime::{StdHooks, heap::Heap},
};
use ivy::{
  name::{NameId, Table},
  net::FlatNet,
};
use minifb::{Key, WindowOptions};
use vine_util::HashMap;

pub mod display;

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

//
// pub fn run(table: Table, nets: HashMap<NameId, FlatNet>) -> Result<()> {
//   let (tx_window_command, rx_window_command) = mpsc::sync_channel(16);
//
//   thread::spawn(move || {
//     // std::process::exit(0);
//   });
//
//   while window.is_open() && !window.is_key_down(Key::Escape) {
//     display::update(&mut window, &rx_window_command).context("updating
// display")?;   }
//
//   Ok(())
// }
