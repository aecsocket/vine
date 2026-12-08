use std::sync::{Mutex, mpsc};

use anyhow::{Context, Result};
use ivm::{
  host::{
    Host,
    ext::{ExtFn, ExtTyBoxed, Invalid, platform::IO},
  },
  runtime::ext::Boxed,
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
  fb: Framebuffer,
}

impl<'ivm> ExtTyBoxed<'ivm> for Display {
  type With<'x> = Display;
}

#[derive(Debug)]
struct Frame {
  tx_command: mpsc::SyncSender<WindowCommand>,
  fb: Framebuffer,
}

impl<'ivm> ExtTyBoxed<'ivm> for Frame {
  type With<'x> = Frame;
}

pub fn extrinsics<'ivm>(
  width: usize,
  height: usize,
  tx_command: mpsc::SyncSender<WindowCommand>,
) -> impl Register<Host<'ivm>> {
  let fb = vec![0; width * height].into_boxed_slice();
  let display = Mutex::new(Some(Display { tx_command, fb: Framebuffer(fb) }));

  (
    ExtFn("hivm:display:take", move |_: IO| -> Result<(Boxed<Display>, IO), Invalid> {
      let display = display.lock().unwrap().take().ok_or(Invalid)?;
      Ok((Boxed::new(display), IO))
    }),
    ExtFn("hivm:display:acquire", |display: Boxed<Display>| -> Boxed<Frame> {
      let Display { tx_command, fb } = display.into_inner();
      Boxed::new(Frame { tx_command, fb })
    }),
    ExtFn("hivm:display:present", |frame: Boxed<Frame>| -> Result<Display, Invalid> {
      let frame = frame.into_inner();
      let (tx_done, rx_done) = mpsc::sync_channel(0);
      frame
        .tx_command
        .send(WindowCommand::Present { fb: frame.fb, tx_done })
        .map_err(|_| Invalid)?;
      let fb = rx_done.recv().map_err(|_| Invalid)?;
      Ok(Display { tx_command: frame.tx_command, fb })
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
