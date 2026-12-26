//! Direct host implementations for primitive arithmetic extrinsics.
//!
//! The generic `ExtFn` registration path composes several type-erased wrapper
//! closures: tuple input decoding, `ExtVal` type checks/unwrapping, operation,
//! output wrapping, and wire linking.  For primitive `vi:n32:*` / `vi:f32:*`
//! operations we instead register a single monomorphized closure that checks
//! the two `ExtTyId` tags directly, reads raw payloads, runs the selected Rust
//! operation (inlined through the generic type parameter), and links the
//! result.  Semantics (including type-mismatch and division errors setting
//! `flags.ext_generic` and erasing output wires) are identical to the generic
//! path.  No game/graphics-specific logic lives here.

use ivy::name::NameId;

use crate::{
  alu::AluBinOp,
  host::Host,
  runtime::{
    Runtime,
    ext::{ExtTyId, ExtVal},
    port::Port,
    wire::Wire,
  },
};

#[derive(Clone, Copy)]
enum Ty {
  N32,
  F32,
}

impl<'ivm> Host<'ivm> {
  /// Registers a monomorphized binary (2 -> 1) builtin.  `eval` returns
  /// `None` for runtime arithmetic errors (division by zero / overflow).
  fn builtin_merge<F>(
    &mut self,
    name: NameId,
    a_ty: ExtTyId<'ivm>,
    b_ty: ExtTyId<'ivm>,
    out_ty: ExtTyId<'ivm>,
    eval: F,
  ) where
    F: 'static + Send + Sync + Fn(u32, u32) -> Option<u32>,
  {
    let a_bits = a_ty.bits();
    let b_bits = b_ty.bits();
    let out_bits = out_ty.bits();
    let f = move |rt: &mut Runtime<'ivm, '_>, a: ExtVal<'ivm>, b: ExtVal<'ivm>, out: Wire<'ivm>| {
      if a.ty_id().bits() == a_bits && b.ty_id().bits() == b_bits {
        if let Some(value) = eval(a.payload_u32(), b.payload_u32()) {
          rt.link_wire(out, Port::new_ext_val(ExtVal::from_payload_u32(out_bits, value)));
          return;
        }
      }
      rt.link_wire(out, Port::ERASE);
      rt.flags.ext_generic = true;
    };
    let f = self.extrinsics.new_ext_fn_merge(f);
    let old = self.ext_merge_lookup.insert(name, f);
    assert!(old.is_none());
  }

  /// Registers a monomorphized unary (1 -> 1) builtin.
  fn builtin_split<F>(&mut self, name: NameId, in_ty: ExtTyId<'ivm>, out_ty: ExtTyId<'ivm>, eval: F)
  where
    F: 'static + Send + Sync + Fn(u32) -> u32,
  {
    let in_bits = in_ty.bits();
    let out_bits = out_ty.bits();
    let f =
      move |rt: &mut Runtime<'ivm, '_>, arg: ExtVal<'ivm>, out0: Wire<'ivm>, out1: Wire<'ivm>| {
        if arg.ty_id().bits() == in_bits {
          let value = eval(arg.payload_u32());
          rt.link_wire(out1, Port::ERASE);
          rt.link_wire(out0, Port::new_ext_val(ExtVal::from_payload_u32(out_bits, value)));
          return;
        }
        rt.link_wire(out0, Port::ERASE);
        rt.link_wire(out1, Port::ERASE);
        rt.flags.ext_generic = true;
      };
    let f = self.extrinsics.new_ext_fn_split(f);
    let old = self.ext_split_lookup.insert(name, f);
    assert!(old.is_none());
  }

  fn builtin_ty(&self, ty: Ty) -> Option<ExtTyId<'ivm>> {
    match ty {
      Ty::N32 => self.get_ext_ty::<u32>().map(|t| t.id()),
      Ty::F32 => self.get_ext_ty::<f32>().map(|t| t.id()),
    }
  }

  /// Attempt to register `path` as a direct builtin.  Returns `true` when the
  /// path is a known primitive arithmetic builtin (so the caller must not also
  /// register the generic wrapper closure).
  pub(super) fn register_builtin(
    &mut self,
    name: NameId,
    path: &str,
    inputs: usize,
    outputs: usize,
  ) -> bool {
    if inputs == 2 && outputs == 1 {
      self.register_builtin_merge(name, path)
    } else if inputs == 1 && outputs == 1 {
      self.register_builtin_split(name, path)
    } else {
      false
    }
  }

  fn register_builtin_merge(&mut self, name: NameId, path: &str) -> bool {
    if path.starts_with("vi:f32:") {
      let Some(f32) = self.builtin_ty(Ty::F32) else { return false };
      let f = f32::from_bits;
      let fb = f32::to_bits;
      match path {
        "vi:f32:add" => self.builtin_merge(name, f32, f32, f32, move |a, b| Some(fb(f(a) + f(b)))),
        "vi:f32:sub" => self.builtin_merge(name, f32, f32, f32, move |a, b| Some(fb(f(a) - f(b)))),
        "vi:f32:mul" => self.builtin_merge(name, f32, f32, f32, move |a, b| Some(fb(f(a) * f(b)))),
        "vi:f32:div" => self.builtin_merge(name, f32, f32, f32, move |a, b| Some(fb(f(a) / f(b)))),
        "vi:f32:rem" => {
          self.builtin_merge(name, f32, f32, f32, move |a, b| Some(fb(f(a).rem_euclid(f(b)))))
        }
        "vi:f32:eq" => {
          let Some(n32) = self.builtin_ty(Ty::N32) else { return false };
          self.builtin_merge(name, f32, f32, n32, move |a, b| Some((f(a) == f(b)) as u32))
        }
        "vi:f32:ne" => {
          let Some(n32) = self.builtin_ty(Ty::N32) else { return false };
          self.builtin_merge(name, f32, f32, n32, move |a, b| Some((f(a) != f(b)) as u32))
        }
        "vi:f32:lt" => {
          let Some(n32) = self.builtin_ty(Ty::N32) else { return false };
          self.builtin_merge(name, f32, f32, n32, move |a, b| Some((f(a) < f(b)) as u32))
        }
        "vi:f32:le" => {
          let Some(n32) = self.builtin_ty(Ty::N32) else { return false };
          self.builtin_merge(name, f32, f32, n32, move |a, b| Some((f(a) <= f(b)) as u32))
        }
        _ => return false,
      }
    } else {
      let Some(n32) = self.builtin_ty(Ty::N32) else { return false };
      match path {
        "vi:n32:add" => {
          self.builtin_merge(name, n32, n32, n32, move |a, b| Some(a.wrapping_add(b)))
        }
        "vi:n32:sub" => {
          self.builtin_merge(name, n32, n32, n32, move |a, b| Some(a.wrapping_sub(b)))
        }
        "vi:n32:mul" => {
          self.builtin_merge(name, n32, n32, n32, move |a, b| Some(a.wrapping_mul(b)))
        }
        "vi:n32:div" => self.builtin_merge(name, n32, n32, n32, move |a, b| a.checked_div(b)),
        "vi:n32:rem" => self.builtin_merge(name, n32, n32, n32, move |a, b| a.checked_rem(b)),
        "vi:n32:eq" => self.builtin_merge(name, n32, n32, n32, move |a, b| Some((a == b) as u32)),
        "vi:n32:ne" => self.builtin_merge(name, n32, n32, n32, move |a, b| Some((a != b) as u32)),
        "vi:n32:lt" => self.builtin_merge(name, n32, n32, n32, move |a, b| Some((a < b) as u32)),
        "vi:n32:le" => self.builtin_merge(name, n32, n32, n32, move |a, b| Some((a <= b) as u32)),
        "vi:n32:shl" => {
          self.builtin_merge(name, n32, n32, n32, move |a, b| Some(a.wrapping_shl(b)))
        }
        "vi:n32:shr" => {
          self.builtin_merge(name, n32, n32, n32, move |a, b| Some(a.wrapping_shr(b)))
        }
        "vi:n32:rotl" => {
          self.builtin_merge(name, n32, n32, n32, move |a, b| Some(a.rotate_left(b)))
        }
        "vi:n32:rotr" => {
          self.builtin_merge(name, n32, n32, n32, move |a, b| Some(a.rotate_right(b)))
        }
        "vi:n32:and" => self.builtin_merge(name, n32, n32, n32, move |a, b| Some(a & b)),
        "vi:n32:or" => self.builtin_merge(name, n32, n32, n32, move |a, b| Some(a | b)),
        "vi:n32:xor" => self.builtin_merge(name, n32, n32, n32, move |a, b| Some(a ^ b)),
        "vi:n32:add_high" => self.builtin_merge(name, n32, n32, n32, move |a, b| {
          Some((((a as u64) + (b as u64)) >> 32 != 0) as u32)
        }),
        "vi:n32:mul_high" => self.builtin_merge(name, n32, n32, n32, move |a, b| {
          Some((((a as u64) * (b as u64)) >> 32) as u32)
        }),
        "vi:i32:div" => self.builtin_merge(name, n32, n32, n32, move |a, b| {
          (a as i32).checked_div(b as i32).map(|v| v as u32)
        }),
        "vi:i32:rem" => self.builtin_merge(name, n32, n32, n32, move |a, b| {
          (a as i32).checked_rem(b as i32).map(|v| v as u32)
        }),
        "vi:i32:shr" => self
          .builtin_merge(name, n32, n32, n32, move |a, b| Some((a as i32).wrapping_shr(b) as u32)),
        "vi:i32:lt" => {
          self.builtin_merge(name, n32, n32, n32, move |a, b| Some(((a as i32) < b as i32) as u32))
        }
        "vi:i32:le" => {
          self.builtin_merge(name, n32, n32, n32, move |a, b| Some(((a as i32) <= b as i32) as u32))
        }
        _ => return false,
      }
    }
    if let Some(op) = AluBinOp::from_path(path) {
      let id = *self.ext_merge_lookup.get(&name).unwrap();
      self.extrinsics.set_merge_alu(id, op);
    }
    true
  }

  fn register_builtin_split(&mut self, name: NameId, path: &str) -> bool {
    let (Some(n32), Some(f32)) = (self.builtin_ty(Ty::N32), self.builtin_ty(Ty::F32)) else {
      return false;
    };
    let f = f32::from_bits;
    let fb = f32::to_bits;
    match path {
      "vi:n32:to_f32" => self.builtin_split(name, n32, f32, move |a| fb(a as f32)),
      "vi:i32:to_f32" => self.builtin_split(name, n32, f32, move |a| fb(a as i32 as f32)),
      "vi:f32:to_n32" => self.builtin_split(name, f32, n32, move |a| f(a) as u32),
      "vi:f32:to_i32" => self.builtin_split(name, f32, n32, move |a| (f(a) as i32) as u32),
      "vi:f32:to_bits" => self.builtin_split(name, f32, n32, move |a| {
        let x = f(a);
        if x.is_nan() { 0x7FC0_0000 } else { fb(x) }
      }),
      "vi:f32:from_bits" => self.builtin_split(name, n32, f32, move |a| fb(f32::from_bits(a))),
      "vi:f32:sqrt" => self.builtin_split(name, f32, f32, move |a| fb(f(a).sqrt())),
      _ => return false,
    }
    true
  }
}
