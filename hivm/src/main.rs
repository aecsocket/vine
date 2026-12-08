use std::{fs, path::PathBuf, sync::mpsc, thread};

use anyhow::{Context, Result, anyhow};
use hivm::{Window, display};
use ivm::{
  host::{Host, IVM, ext::common, runner::Runner},
  runtime::{StdHooks, heap::Heap},
};
use ivy::{name::Table, text::parser::Parser};
use minifb::{Key, WindowOptions};

#[derive(clap::Parser)]
struct Cli {
  src: PathBuf,
  #[arg(long, default_value_t = 640)]
  width: usize,
  #[arg(long, default_value_t = 480)]
  height: usize,
}

fn main() -> Result<()> {
  let cli = <Cli as clap::Parser>::parse();

  let src_contents = fs::read_to_string(cli.src).context("reading source")?;
  let mut table = Table::default();
  let nets =
    Parser::parse(&mut table, &src_contents).map_err(|err| anyhow!("parsing source: {err:?}"))?;
  let nets = nets.to_flat_nets().map_err(|err| anyhow!("creating flat nets: {err:?}"))?;

  let (width, height) = (cli.width, cli.height);
  let mut window = Window::new(
    "HIVM",
    width,
    height,
    60,
    WindowOptions { borderless: true, ..Default::default() },
  )
  .context("creating window")?;
  let (tx_window_command, rx_window_command) = mpsc::sync_channel(16);

  thread::spawn(move || {
    let mut heap = Heap::new();
    let mut ivm = IVM::new();
    let mut host = Host::new(&mut ivm);
    let extrinsics = (common::all(), display::extrinsics(width, height, tx_window_command));
    let runner = Runner::new(&mut heap, &mut host, extrinsics, &mut table, &nets);
    runner.normalize(false, 1, StdHooks);
  });

  while window.is_open() && !window.is_key_down(Key::Escape) {
    display::update(&mut window, &rx_window_command).context("updating display")?;
  }

  Ok(())
}
