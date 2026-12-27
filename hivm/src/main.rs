use std::{fs, path::PathBuf, sync::mpsc, thread, time::Instant};

use anyhow::{Context, Result, anyhow};
use hivm::{Window, bench, buffer::BufferRuntime, caps, display, input::WindowInput, loading};
use ivm::{
  host::{Host, IVM, ext::{common, platform}, runner::Runner},
  runtime::{StdHooks, heap::Heap},
};
use ivy::{
  name::{NameId, Table},
  net::FlatNet,
  text::parser::Parser,
};
use minifb::{Key, Scale, WindowOptions};
use vine::{
  backend::{BackendConfig, Target, backend},
  compiler::Compiler,
  components::loader::{Loader, RealFS},
  structures::ast::Ident,
};

#[derive(clap::Parser)]
struct Cli {
  src: PathBuf,
  #[arg(long, default_value_t = 640)]
  width: usize,
  #[arg(long, default_value_t = 480)]
  height: usize,
  /// Run without opening a minifb window.
  #[arg(long)]
  headless: bool,
  /// Window title shown by the host window.
  #[arg(long, default_value = "HIVM")]
  title: String,
  /// Use a decorated/resizable desktop window instead of the borderless default.
  #[arg(long)]
  windowed: bool,
  /// Integer window scale (1, 2, 4, 8, 16, 32).
  #[arg(long, default_value_t = 1)]
  scale: u32,
  /// Write each presented frame to this path (.tga or .ppm).
  #[arg(long)]
  screenshot: Option<PathBuf>,
  /// Additional Vine library source/path (e.g. `hivm/hivm` or `name=path`).
  #[arg(long = "lib")]
  libs: Vec<String>,
  /// Compile Vine in debug mode.
  #[arg(long)]
  debug: bool,
  /// Write raw host benchmark timing/interaction metrics JSON to this path.
  #[arg(long)]
  bench_raw: Option<PathBuf>,
  /// Number of IVM worker threads (1 = one worker thread, >1 = parallel normalization).
  #[arg(long, default_value_t = 1)]
  workers: usize,
  /// Stop accepting presents after this many frames (0 = unlimited).
  #[arg(long, default_value_t = 0)]
  max_presents: usize,
  /// Disable the host-drawn loading screen shown until the first game frame.
  #[arg(long)]
  no_loading_screen: bool,
  /// Message shown on the loading screen while startup runs.
  #[arg(long, default_value_t = loading::DEFAULT_MESSAGE.to_string())]
  loading_message: String,
  /// Disable strict pure-arithmetic ext-chain fusion (for A/B benchmarks).
  #[arg(long)]
  no_fuse_alu: bool,
  /// Arguments forwarded to the Vine program (after `--`).
  #[arg(last = true)]
  prog_args: Vec<String>,
}

fn root_source() -> PathBuf {
  if let Ok(root) = std::env::var("VINE_ROOT_PATH") {
    return PathBuf::from(root);
  }
  PathBuf::from(env!("CARGO_MANIFEST_DIR")).parent().unwrap().join("root")
}

fn compile_vine(src: &PathBuf, libs: &[String], debug: bool) -> Result<(Table, vine_util::HashMap<NameId, FlatNet>)> {
  let mut compiler = Compiler::new(debug, Some(vec![Ident::new("main").unwrap()]), Default::default());
  let mut loader = Loader::new(&mut compiler, RealFS, None);

  loader.load_mod(Ident::new("root".into()).ok_or_else(|| anyhow!("invalid root name"))?, root_source());
  for spec in libs {
    let (name, path) = match spec.split_once('=') {
      Some((name, path)) => (
        Ident::new(name).ok_or_else(|| anyhow!("invalid lib name `{name}`"))?,
        PathBuf::from(path),
      ),
      None => {
        let path = PathBuf::from(spec);
        let name = RealFS::detect_name(&path)
          .ok_or_else(|| anyhow!("could not detect lib name for `{spec}`"))?;
        (name, path)
      }
    };
    loader.load_mod(name, path);
  }

  let main_name = RealFS::detect_name(src).ok_or_else(|| anyhow!("could not detect main name for `{}`", src.display()))?;
  loader.load_main_mod(main_name, src.clone());

  let mut table = Table::default();
  let mut nets = Default::default();
  if compiler.compile(&mut table, &mut nets, ()).is_err() {
    for spans in compiler.format_diags() {
      let mut line = String::new();
      for span in spans {
        line.push_str(&span.content);
      }
      eprintln!("{line}");
    }
    return Err(anyhow!("Vine compilation failed"));
  }

  let config = BackendConfig {
    target: Target::Ivm,
    entrypoints: None,
    optimize: true,
    optimize_all: false,
    optimize_limit: None,
    prune: true,
  };
  backend(&mut table, &config, &mut nets);
  Ok((table, nets))
}

fn parse_ivy(src: &PathBuf) -> Result<(Table, vine_util::HashMap<NameId, FlatNet>)> {
  let src_contents = fs::read_to_string(src).context("reading source")?;
  let mut table = Table::default();
  let nets =
    Parser::parse(&mut table, &src_contents).map_err(|err| anyhow!("parsing source: {err:?}"))?;
  let nets = nets.to_flat_nets().map_err(|err| anyhow!("creating flat nets: {err:?}"))?;
  Ok((table, nets))
}

fn run_headless(
  table: &mut Table,
  nets: &vine_util::HashMap<NameId, FlatNet>,
  config: display::DisplayConfig,
  bench_raw: Option<PathBuf>,
  compile_ms: Option<f64>,
  process_start: Instant,
  workers: usize,
  fuse_alu: bool,
  prog_args: Vec<String>,
) -> Result<()> {
  let args: &'static [String] = Box::leak(prog_args.into_boxed_slice());
  let recorder = bench::BenchRecorder::new();
  let buffers = BufferRuntime::new();
  let progress = loading::LoadingProgress::new();
  let mut heap = Heap::new();
  let mut ivm = IVM::new();
  let mut host = Host::new(&mut ivm);
  #[cfg(feature = "native-render")]
  let extrinsics = (
    common::all(),
    platform::all(args, std::io::stdin, std::io::stdout),
    display::extrinsics(config, &buffers),
    bench::extrinsics(recorder.clone(), &buffers),
    buffers.extrinsics(),
    caps::extrinsics_with_buffers(&buffers),
    loading::extrinsics(progress),
    hivm::native_render::extrinsics(&buffers),
  );
  #[cfg(not(feature = "native-render"))]
  let extrinsics = (
    common::all(),
    platform::all(args, std::io::stdin, std::io::stdout),
    display::extrinsics(config, &buffers),
    bench::extrinsics(recorder.clone(), &buffers),
    buffers.extrinsics(),
    caps::extrinsics_with_buffers(&buffers),
    loading::extrinsics(progress),
  );
  let runner = if fuse_alu {
    Runner::new_fused(&mut heap, &mut host, extrinsics, table, nets)
  } else {
    Runner::new(&mut heap, &mut host, extrinsics, table, nets)
  };
  let normalize_start = Instant::now();
  let (stats, flags) = runner.normalize(false, workers, StdHooks);
  let normalize_wall_ms = normalize_start.elapsed().as_secs_f64() * 1000.0;
  if !flags.success() {
    eprintln!("{}", flags.error_message(false));
    if let Some(path) = bench_raw.clone() {
      let _ = bench::write_raw_json(&path, &recorder, &buffers, &stats, compile_ms, normalize_wall_ms, process_start.elapsed().as_secs_f64() * 1000.0);
    }
    std::process::exit(1);
  }
  if let Some(path) = bench_raw {
    let process_wall_ms = process_start.elapsed().as_secs_f64() * 1000.0;
    bench::write_raw_json(&path, &recorder, &buffers, &stats, compile_ms, normalize_wall_ms, process_wall_ms)?;
  }
  Ok(())
}

fn main() -> Result<()> {
  let process_start = Instant::now();
  let cli = <Cli as clap::Parser>::parse();

  let (mut table, nets, compile_ms) = if cli.src.extension().and_then(|e| e.to_str()) == Some("vi") {
    let start = Instant::now();
    let (table, nets) = compile_vine(&cli.src, &cli.libs, cli.debug)?;
    (table, nets, Some(start.elapsed().as_secs_f64() * 1000.0))
  } else {
    let (table, nets) = parse_ivy(&cli.src)?;
    (table, nets, None)
  };

  let (width, height) = (cli.width, cli.height);
  let workers = cli.workers;
  let fuse_alu = !cli.no_fuse_alu;
  let mut config = display::DisplayConfig::new(width, height, cli.headless, cli.screenshot.clone())
    .with_max_presents(cli.max_presents);

  let prog_args = cli.prog_args;
  if cli.headless {
    run_headless(&mut table, &nets, config, cli.bench_raw.clone(), compile_ms, process_start, workers, fuse_alu, prog_args)?;
    return Ok(());
  }

  let input_feed = caps::InputFeed::new();
  let worker_feed = input_feed.clone();
  let progress = loading::LoadingProgress::new();
  let worker_progress = progress.clone();
  let scale = match cli.scale {
    2 => Scale::X2,
    4 => Scale::X4,
    8 => Scale::X8,
    16 => Scale::X16,
    32 => Scale::X32,
    _ => Scale::X1,
  };
  let mut window = Window::new(
    &cli.title,
    width,
    height,
    60,
    WindowOptions {
      borderless: !cli.windowed,
      scale,
      scale_mode: minifb::ScaleMode::AspectRatioStretch,
      ..Default::default()
    },
  )
  .context("creating window")?;
  let (tx_window_command, rx_window_command) = mpsc::sync_channel(16);
  config = config.with_window(tx_window_command);

  let worker = thread::spawn(move || {
    let args: &'static [String] = Box::leak(prog_args.into_boxed_slice());
    let buffers = BufferRuntime::new();
    let mut heap = Heap::new();
    let mut ivm = IVM::new();
    let mut host = Host::new(&mut ivm);
    #[cfg(feature = "native-render")]
    let extrinsics = (
      common::all(),
      platform::all(args, std::io::stdin, std::io::stdout),
      display::extrinsics(config, &buffers),
      buffers.extrinsics(),
      caps::extrinsics_with_feed_and_buffers(worker_feed, &buffers),
      loading::extrinsics(worker_progress),
      hivm::native_render::extrinsics(&buffers),
    );
    #[cfg(not(feature = "native-render"))]
    let extrinsics = (
      common::all(),
      platform::all(args, std::io::stdin, std::io::stdout),
      display::extrinsics(config, &buffers),
      buffers.extrinsics(),
      caps::extrinsics_with_feed_and_buffers(worker_feed, &buffers),
      loading::extrinsics(worker_progress),
    );
    let runner = if fuse_alu {
      Runner::new_fused(&mut heap, &mut host, extrinsics, &mut table, &nets)
    } else {
      Runner::new(&mut heap, &mut host, extrinsics, &mut table, &nets)
    };
    let (_stats, flags) = runner.normalize(false, workers, StdHooks);
    if !flags.success() {
      eprintln!("{}", flags.error_message(false));
    }
  });

  let mut input_pump = WindowInput::new(input_feed);
  let mut loading = if cli.no_loading_screen {
    None
  } else {
    Some(loading::LoadingScreen::with_progress(width, height, cli.loading_message.clone(), progress))
  };
  let mut display_state = display::WindowUpdate::new(loading.is_some());
  while window.is_open() && !window.is_key_down(Key::Escape) && !worker.is_finished() {
    display::update(
      &mut window,
      &rx_window_command,
      &mut display_state,
      loading.as_mut(),
    )
    .context("updating display")?;
    input_pump.poll(&window.window);
  }
  // If the worker finished (e.g. max-presents reached or game loop returned),
  // exit instead of leaving a window-only process running forever.
  if worker.is_finished() {
    let _ = worker.join();
  }

  Ok(())
}
