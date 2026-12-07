use anyhow::{Context, Result};
use hashbrown::HashMap;
use ivm::{
  host::{Host, IVM, ext::common, runner::Runner},
  runtime::heap::Heap,
};
use ivy::{
  name::{NameId, Table},
  net::FlatNet,
};
use minifb::{Key, Window, WindowOptions};

mod display;

pub fn run(table: &mut Table, nets: &HashMap<NameId, FlatNet>) -> Result<()> {
  let width = 640;
  let height = 480;

  let mut heap = Heap::new();
  let mut ivm = IVM::new();
  let mut host = Host::new(&mut ivm);

  let mut window =
    Window::new("HIVM", width, height, WindowOptions { borderless: true, ..Default::default() })
      .context("creating window")?;
  window.set_target_fps(60);
  let mut fb = vec![0u32; width * height];
  let extrinsics = common::all();

  let mut runner = Runner::new(&mut heap, &mut host, extrinsics, table, nets);

  while window.is_open() && !window.is_key_down(Key::Escape) {
    for y in 0..640 {
      for x in 0..480 {
        fb[y * 480 + x] = if (x / 8 + y / 8) % 2 == 0 { 0x00FF_5050 } else { 0x0020_2020 };
      }
    }

    window.update_with_buffer(&fb, width, height).context("updating window buffer")?;
  }

  Ok(())
}
