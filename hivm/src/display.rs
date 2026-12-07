use ivm::host::{
  Host,
  ext::{ExtFn, ExtTyBoxed, platform::IO},
};
use vine_util::register::Register;

#[derive(Debug)]
pub struct Framebuffer(pub [u32; 640 * 480]);

pub fn display<'ivm>() -> impl Register<Host<'ivm>> {
  (ExtFn("hivm:display:next"))
}

//
// pub fn display<'ivm>(display: Display) -> impl Register<Host<'ivm>> {
//   (
//     ExtFn("hivm:display:get", move |_: IO| -> (Display, IO) {
//       let i = 3;
//       (Display {}, IO)
//     }),
//     ExtFn("hivm:display:acquire", move |display: (Display, IO)| -> (Display,
// IO) {       todo!();
//       (display, IO)
//     }),
//   )
// }
//
// impl<'ivm> ExtTyBoxed<'ivm> for Display {
//   type With<'x> = Display;
// }
