use std::sync::{Mutex, mpsc};

use anyhow::{Context, Result};
use ivm::host::{
  Host,
  ext::{ExtFn, ExtTyBoxed, Invalid, platform::IO},
};
use vine_util::register::Register;

use crate::Window;

#[derive(Debug)]
pub struct Framebuffer(pub Box<[u32]>);

#[derive(Debug)]
pub enum WindowCommand {
  Present { fb: Framebuffer, tx_done: mpsc::SyncSender<Framebuffer> },
}

#[derive(Debug)]
struct Display {
  tx_command: mpsc::SyncSender<WindowCommand>,
  width: usize,
  height: usize,
  fb: Framebuffer,
}

impl<'ivm> ExtTyBoxed<'ivm> for Display {
  type With<'x> = Display;
}

#[derive(Debug)]
struct Frame(Display);

impl<'ivm> ExtTyBoxed<'ivm> for Frame {
  type With<'x> = Frame;
}

pub fn extrinsics<'ivm>(
  width: usize,
  height: usize,
  tx_command: mpsc::SyncSender<WindowCommand>,
) -> impl Register<Host<'ivm>> {
  let fb = vec![0; width * height].into_boxed_slice();
  let display = Mutex::new(Some(Display { tx_command, width, height, fb: Framebuffer(fb) }));

  (
    ExtFn("hivm:display:take", move |_: IO| -> Result<(Display, IO), Invalid> {
      let display = display.lock().unwrap().take().ok_or(Invalid)?;
      Ok((display, IO))
    }),
    ExtFn("hivm:display:drop", |_: Display| {}),
    ExtFn("hivm:display:params", |display: Display| -> (u32, u32, Display) {
      (display.width as u32, display.height as u32, display)
    }),
    ExtFn("hivm:display:acquire", |display: Display| -> Frame { Frame(display) }),
    ExtFn(
      "hivm:display:frame:write",
      |(Frame(mut display), x, y, data): (Frame, u32, u32, u32)| -> Frame {
        display.fb.0[y as usize * display.width + x as usize] = data;
        Frame(display)
      },
    ),
    ExtFn("hivm:display:frame:present", |Frame(mut display): Frame| -> Result<Display, Invalid> {
      let (tx_done, rx_done) = mpsc::sync_channel(0);
      display
        .tx_command
        .send(WindowCommand::Present { fb: display.fb, tx_done })
        .map_err(|_| Invalid)?;
      display.fb = rx_done.recv().map_err(|_| Invalid)?;
      Ok(display)
    }),
  )
}

pub fn update(window: &mut Window, rx_command: &mpsc::Receiver<WindowCommand>) -> Result<()> {
  match rx_command.try_recv() {
    Ok(WindowCommand::Present { fb, tx_done }) => {
      let (width, height) = (window.width, window.height);
      window.update_with_buffer(&fb.0, width, height).context("updating window buffer")?;
      tx_done.send(fb).context("returning framebuffer")?;
    }
    Err(_) => {}
  }
  Ok(())
}
