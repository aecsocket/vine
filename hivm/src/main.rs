use std::{fs, path::PathBuf};

use anyhow::{Context, Result, anyhow};
use ivy::{name::Table, text::parser::Parser};

#[derive(clap::Parser)]
struct Cli {
  src: PathBuf,
}

fn main() -> Result<()> {
  let cli = <Cli as clap::Parser>::parse();

  let src_contents = fs::read_to_string(cli.src).context("reading source")?;
  let table = &mut Table::default();
  let nets =
    Parser::parse(table, &src_contents).map_err(|err| anyhow!("parsing source: {err:?}"))?;
  let nets = nets.to_flat_nets().map_err(|err| anyhow!("creating flat nets: {err:?}"))?;

  hivm::run(table, &nets)
}
