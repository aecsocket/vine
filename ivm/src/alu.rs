//! Generic pure-ALU operation descriptors and fused ALU bytecode.
//!
//! This module is deliberately free of graphics/game semantics: it describes
//! only the primitive `vi:n32:*` / `vi:f32:*` / `vi:i32:*` arithmetic and
//! comparison operations registered by the host, plus a small register
//! bytecode used by the strict arithmetic-fusion prototype.

use alloc::vec::Vec;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum AluTy {
  N32,
  F32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum AluBinOp {
  N32Add,
  N32Sub,
  N32Mul,
  N32Div,
  N32Rem,
  N32Eq,
  N32Ne,
  N32Lt,
  N32Le,
  N32Shl,
  N32Shr,
  N32Rotl,
  N32Rotr,
  N32And,
  N32Or,
  N32Xor,
  N32AddHigh,
  N32MulHigh,
  I32Div,
  I32Rem,
  I32Shr,
  I32Lt,
  I32Le,
  F32Add,
  F32Sub,
  F32Mul,
  F32Div,
  F32Rem,
  F32Eq,
  F32Ne,
  F32Lt,
  F32Le,
}

impl AluBinOp {
  pub(crate) fn from_path(path: &str) -> Option<Self> {
    Some(match path {
      "vi:n32:add" => Self::N32Add,
      "vi:n32:sub" => Self::N32Sub,
      "vi:n32:mul" => Self::N32Mul,
      "vi:n32:div" => Self::N32Div,
      "vi:n32:rem" => Self::N32Rem,
      "vi:n32:eq" => Self::N32Eq,
      "vi:n32:ne" => Self::N32Ne,
      "vi:n32:lt" => Self::N32Lt,
      "vi:n32:le" => Self::N32Le,
      "vi:n32:shl" => Self::N32Shl,
      "vi:n32:shr" => Self::N32Shr,
      "vi:n32:rotl" => Self::N32Rotl,
      "vi:n32:rotr" => Self::N32Rotr,
      "vi:n32:and" => Self::N32And,
      "vi:n32:or" => Self::N32Or,
      "vi:n32:xor" => Self::N32Xor,
      "vi:n32:add_high" => Self::N32AddHigh,
      "vi:n32:mul_high" => Self::N32MulHigh,
      "vi:i32:div" => Self::I32Div,
      "vi:i32:rem" => Self::I32Rem,
      "vi:i32:shr" => Self::I32Shr,
      "vi:i32:lt" => Self::I32Lt,
      "vi:i32:le" => Self::I32Le,
      "vi:f32:add" => Self::F32Add,
      "vi:f32:sub" => Self::F32Sub,
      "vi:f32:mul" => Self::F32Mul,
      "vi:f32:div" => Self::F32Div,
      "vi:f32:rem" => Self::F32Rem,
      "vi:f32:eq" => Self::F32Eq,
      "vi:f32:ne" => Self::F32Ne,
      "vi:f32:lt" => Self::F32Lt,
      "vi:f32:le" => Self::F32Le,
      _ => return None,
    })
  }

  /// (lhs type, rhs type, result type) for the primitive operation.
  pub(crate) fn signature(self) -> (AluTy, AluTy, AluTy) {
    use AluBinOp::*;
    use AluTy::*;
    match self {
      N32Add | N32Sub | N32Mul | N32Div | N32Rem | N32Shl | N32Shr | N32Rotl | N32Rotr | N32And
      | N32Or | N32Xor | N32AddHigh | N32MulHigh | I32Div | I32Rem | I32Shr => (N32, N32, N32),
      N32Eq | N32Ne | N32Lt | N32Le | I32Lt | I32Le => (N32, N32, N32),
      F32Add | F32Sub | F32Mul | F32Div | F32Rem => (F32, F32, F32),
      F32Eq | F32Ne | F32Lt | F32Le => (F32, F32, N32),
    }
  }

  #[inline]
  pub(crate) fn eval(self, x: u32, y: u32) -> Option<u32> {
    use AluBinOp::*;
    Some(match self {
      N32Add => x.wrapping_add(y),
      N32Sub => x.wrapping_sub(y),
      N32Mul => x.wrapping_mul(y),
      N32Div => x.checked_div(y)?,
      N32Rem => x.checked_rem(y)?,
      N32Eq => (x == y) as u32,
      N32Ne => (x != y) as u32,
      N32Lt => (x < y) as u32,
      N32Le => (x <= y) as u32,
      N32Shl => x.wrapping_shl(y),
      N32Shr => x.wrapping_shr(y),
      N32Rotl => x.rotate_left(y),
      N32Rotr => x.rotate_right(y),
      N32And => x & y,
      N32Or => x | y,
      N32Xor => x ^ y,
      N32AddHigh => (((x as u64) + (y as u64)) >> 32 != 0) as u32,
      N32MulHigh => (((x as u64) * (y as u64)) >> 32) as u32,
      I32Div => (x as i32).checked_div(y as i32)? as u32,
      I32Rem => (x as i32).checked_rem(y as i32)? as u32,
      I32Shr => (x as i32).wrapping_shr(y) as u32,
      I32Lt => ((x as i32) < y as i32) as u32,
      I32Le => ((x as i32) <= y as i32) as u32,
      F32Add => (f32::from_bits(x) + f32::from_bits(y)).to_bits(),
      F32Sub => (f32::from_bits(x) - f32::from_bits(y)).to_bits(),
      F32Mul => (f32::from_bits(x) * f32::from_bits(y)).to_bits(),
      F32Div => (f32::from_bits(x) / f32::from_bits(y)).to_bits(),
      F32Rem => f32::from_bits(x).rem_euclid(f32::from_bits(y)).to_bits(),
      F32Eq => (f32::from_bits(x) == f32::from_bits(y)) as u32,
      F32Ne => (f32::from_bits(x) != f32::from_bits(y)) as u32,
      F32Lt => (f32::from_bits(x) < f32::from_bits(y)) as u32,
      F32Le => (f32::from_bits(x) <= f32::from_bits(y)) as u32,
    })
  }
}

pub(crate) const ALU_MAX_REGS: usize = 32;

#[derive(Clone, Copy, Debug)]
pub(crate) enum AluOperand {
  Reg(u8),
  Const(u32),
}

#[derive(Clone, Copy, Debug)]
pub(crate) struct AluInstr {
  pub op: AluBinOp,
  pub a: AluOperand,
  pub b: AluOperand,
  pub dst: u8,
}

#[derive(Clone, Debug)]
pub(crate) struct AluProgram {
  pub instrs: Vec<AluInstr>,
  pub inputs: u8,
  pub out_reg: u8,
}

impl AluProgram {
  #[inline]
  pub(crate) fn eval(&self, inputs: &[u32]) -> Option<u32> {
    let mut regs = [0u32; ALU_MAX_REGS];
    debug_assert_eq!(inputs.len(), self.inputs as usize);
    regs[..inputs.len()].copy_from_slice(inputs);
    for instr in &self.instrs {
      let a = match instr.a {
        AluOperand::Reg(r) => regs[r as usize],
        AluOperand::Const(c) => c,
      };
      let b = match instr.b {
        AluOperand::Reg(r) => regs[r as usize],
        AluOperand::Const(c) => c,
      };
      regs[instr.dst as usize] = instr.op.eval(a, b)?;
    }
    Some(regs[self.out_reg as usize])
  }
}

#[cfg(test)]
mod tests {
  use alloc::vec;

  use super::*;

  #[test]
  fn path_mapping_and_signatures() {
    assert_eq!(AluBinOp::from_path("vi:n32:add"), Some(AluBinOp::N32Add));
    assert_eq!(AluBinOp::from_path("vi:f32:mul"), Some(AluBinOp::F32Mul));
    assert_eq!(AluBinOp::from_path("vi:i32:shr"), Some(AluBinOp::I32Shr));
    assert_eq!(AluBinOp::from_path("vi:n32:nope"), None);
    assert_eq!(AluBinOp::N32Add.signature(), (AluTy::N32, AluTy::N32, AluTy::N32));
    assert_eq!(AluBinOp::F32Lt.signature(), (AluTy::F32, AluTy::F32, AluTy::N32));
  }

  #[test]
  fn integer_and_float_semantics() {
    assert_eq!(AluBinOp::N32Add.eval(0xFFFF_FFFF, 2), Some(1));
    assert_eq!(AluBinOp::N32Shl.eval(1, 33), Some(2));
    assert_eq!(AluBinOp::N32Rotl.eval(0x8000_0001, 1), Some(3));
    assert_eq!(AluBinOp::N32AddHigh.eval(0xFFFF_FFFF, 2), Some(1));
    assert_eq!(AluBinOp::N32MulHigh.eval(0xFFFF_FFFF, 0xFFFF_FFFF), Some(0xFFFF_FFFE));
    assert_eq!(AluBinOp::I32Shr.eval(0xFFFF_FFF0, 1), Some(0xFFFF_FFF8));
    assert_eq!(AluBinOp::I32Lt.eval(0xFFFF_FFFF, 0), Some(1));
    assert_eq!(AluBinOp::F32Add.eval(0x3F80_0000, 0x4000_0000), Some(0x4040_0000));
    assert_eq!(AluBinOp::F32Lt.eval(0x3F80_0000, 0x4000_0000), Some(1));
    assert_eq!(AluBinOp::F32Sub.eval(0x3F80_0000, 0x3F80_0000), Some(0));
  }

  #[test]
  fn errors_return_none() {
    assert_eq!(AluBinOp::N32Div.eval(5, 0), None);
    assert_eq!(AluBinOp::N32Rem.eval(5, 0), None);
    assert_eq!(AluBinOp::I32Div.eval(0x8000_0000, 0xFFFF_FFFF), None);
    assert_eq!(AluBinOp::I32Rem.eval(0x8000_0000, 0xFFFF_FFFF), None);
  }

  #[test]
  fn fused_program_evaluates_register_bytecode() {
    // R0 = input0, R1 = input1; ((R0 * 5 + R1) ^ 7) + 11
    let program = AluProgram {
      inputs: 2,
      out_reg: 4,
      instrs: vec![
        AluInstr { op: AluBinOp::N32Mul, a: AluOperand::Reg(0), b: AluOperand::Const(5), dst: 2 },
        AluInstr { op: AluBinOp::N32Add, a: AluOperand::Reg(2), b: AluOperand::Reg(1), dst: 3 },
        AluInstr { op: AluBinOp::N32Xor, a: AluOperand::Reg(3), b: AluOperand::Const(7), dst: 4 },
      ],
    };
    assert_eq!(program.eval(&[3, 4]), Some((3 * 5 + 4) ^ 7));
    assert_eq!(program.eval(&[0, 0]), Some(7));
  }
}
