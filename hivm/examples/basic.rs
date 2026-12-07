use std::fs;

use anyhow::{Context, Result, anyhow};
use ivy::{name::Table, text::parser::Parser};

fn main() -> Result<()> {
  let src_contents = fs::read_to_string("example.iv").context("reading source")?;
  let table = &mut Table::default();
  let nets =
    Parser::parse(table, &src_contents).map_err(|err| anyhow!("parsing source: {err:?}"))?;
  let nets = nets.to_flat_nets().map_err(|err| anyhow!("creating flat nets: {err:?}"))?;

  hivm::run(table, &nets)
}
