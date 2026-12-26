//! Opt-in HIVM native software rasterizer prototype.
//!
//! This module is an explicit, isolated exception to the normal host-memory
//! rule: it implements render-state, sampling, depth/stencil/blend and
//! rasterization in native Rust behind a coarse command/extrinsic interface.
//! It is gated behind the `native-render` Cargo feature and is only invoked
//! by the experiment-side `native_backend` Vine adapter; the pure-Vine
//! `render::Device` path and `librw`/`revc` libraries never depend on it.
//!
//! Commands are streamed one-by-one from Vine (camera, state, clear,
//! mesh/texture upload, draw mesh, draw screen triangle, readback, stats).
//! Targets remain explicit linear `Buffer`s in Vine; this module keeps an
//! internal working framebuffer mirror and copies to/from those Buffers on
//! explicit readback/upload/ext commands.  No frame command blob is required.

use std::{
  collections::HashMap,
  sync::{Arc, Mutex},
};

use ivm::{
  host::{
    Host,
    ext::{ExtFn, ExtTyRegister, common::Nil},
  },
  runtime::{ext::ExtTyCastStatic, word::Word},
};
use vine_util::register::Register;

use crate::buffer::{BlobHandle, BufferHandle, BufferRuntime};

/// Linear native-backend session handle (COPY = false): every command consumes
/// and returns it so IVM interaction ordering cannot reorder commands.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct NativeSessionHandle(u32);

impl<'ivm> ExtTyRegister<'ivm> for NativeSessionHandle {
  type With<'x> = Self;
}

impl<'ivm> ExtTyCastStatic<'ivm> for NativeSessionHandle {
  const COPY: bool = false;
  fn into_payload_static(value: Self) -> Word {
    Word::from_bits((value.0 as u64) << 3)
  }
  unsafe fn from_payload_static(payload: Word) -> Self {
    Self((payload.bits() >> 3) as u32)
  }
}

// RenderWare enum values (mirror render.vi).
const RS_TEXTURERASTER: u32 = 0;
const RS_TEXTUREADDRESS: u32 = 1;
const RS_TEXTUREADDRESSU: u32 = 2;
const RS_TEXTUREADDRESSV: u32 = 3;
const RS_TEXTUREFILTER: u32 = 4;
const RS_VERTEXALPHA: u32 = 5;
const RS_SRCBLEND: u32 = 6;
const RS_DESTBLEND: u32 = 7;
const RS_ZTESTENABLE: u32 = 8;
const RS_ZWRITEENABLE: u32 = 9;
const RS_FOGENABLE: u32 = 10;
const RS_FOGCOLOR: u32 = 11;
const RS_CULLMODE: u32 = 12;
const RS_STENCILENABLE: u32 = 13;
const RS_STENCILFAIL: u32 = 14;
const RS_STENCILZFAIL: u32 = 15;
const RS_STENCILPASS: u32 = 16;
const RS_STENCILFUNCTION: u32 = 17;
const RS_STENCILFUNCTIONREF: u32 = 18;
const RS_STENCILFUNCTIONMASK: u32 = 19;
const RS_STENCILFUNCTIONWRITEMASK: u32 = 20;
const RS_ALPHATESTFUNC: u32 = 21;
const RS_ALPHATESTREF: u32 = 22;
const RS_GSALPHATEST: u32 = 23;
const RS_GSALPHATESTREF: u32 = 24;
const RS_DEPTHFUNC: u32 = 25;
const RS_ZBIAS: u32 = 26;
const RS_FOGDENSITY: u32 = 27;
const RS_FOGSTART: u32 = 28;
const RS_FOGEND: u32 = 29;
const RS_SHADEMODE: u32 = 30;
const RS_BLENDENABLE: u32 = 31;
const RS_ALPHATESTENABLE: u32 = 32;
const RS_FOGMODE: u32 = 33;
const RS_SPECULARENABLE: u32 = 34;
const RS_SPECULARPOWER: u32 = 35;

const ALPHA_ALWAYS: u32 = 0;
const ALPHA_GREATEREQUAL: u32 = 1;
const ALPHA_LESS: u32 = 2;

const STENCIL_KEEP: u32 = 1;
const STENCIL_ZERO: u32 = 2;
const STENCIL_REPLACE: u32 = 3;
const STENCIL_INCSAT: u32 = 4;
const STENCIL_DECSAT: u32 = 5;
const STENCIL_INVERT: u32 = 6;
const STENCIL_INC: u32 = 7;
const STENCIL_DEC: u32 = 8;

const STENCIL_NEVER: u32 = 1;
const STENCIL_LESS: u32 = 2;
const STENCIL_EQUAL: u32 = 3;
const STENCIL_LESSEQUAL: u32 = 4;
const STENCIL_GREATER: u32 = 5;
const STENCIL_NOTEQUAL: u32 = 6;
const STENCIL_GREATEREQUAL: u32 = 7;
const STENCIL_ALWAYS: u32 = 8;

const CULL_NONE: u32 = 1;
const CULL_BACK: u32 = 2;
const CULL_FRONT: u32 = 3;

const BLEND_ZERO: u32 = 1;
const BLEND_ONE: u32 = 2;
const BLEND_SRCCOLOR: u32 = 3;
const BLEND_INVSRCCOLOR: u32 = 4;
const BLEND_SRCALPHA: u32 = 5;
const BLEND_INVSRCALPHA: u32 = 6;
const BLEND_DESTALPHA: u32 = 7;
const BLEND_INVDESTALPHA: u32 = 8;
const BLEND_DESTCOLOR: u32 = 9;
const BLEND_INVDESTCOLOR: u32 = 10;
const BLEND_SRCALPHASAT: u32 = 11;

const ADDRESS_WRAP: u32 = 1;
const ADDRESS_MIRROR: u32 = 2;
const ADDRESS_CLAMP: u32 = 3;
const ADDRESS_BORDER: u32 = 4;

const FILTER_NEAREST: u32 = 1;
const FILTER_LINEAR: u32 = 2;
const FILTER_MIPNEAREST: u32 = 3;
const FILTER_MIPLINEAR: u32 = 4;
const FILTER_LINEARMIPNEAREST: u32 = 5;
const FILTER_LINEARMIPLINEAR: u32 = 6;

const DEPTH_NEVER: u32 = 0;
const DEPTH_LESS: u32 = 1;
const DEPTH_LEQUAL: u32 = 2;
const DEPTH_EQUAL: u32 = 3;
const DEPTH_GREATER: u32 = 4;
const DEPTH_GEQUAL: u32 = 5;
const DEPTH_NOTEQUAL: u32 = 6;
const DEPTH_ALWAYS: u32 = 7;

const SHADE_SMOOTH: u32 = 1;
const SHADE_FLAT: u32 = 2;

const FOG_LINEAR: u32 = 0;
const FOG_EXP: u32 = 1;
const FOG_EXP2: u32 = 2;

const CLEAR_IMAGE: u32 = 1;
const CLEAR_Z: u32 = 2;
const CLEAR_STENCIL: u32 = 4;

const GEOM_POSITIONS: u32 = 0x02;
const GEOM_TEXTURED: u32 = 0x04;
const GEOM_PRELIT: u32 = 0x08;
const GEOM_NORMALS: u32 = 0x10;
const GEOM_LIGHT: u32 = 0x20;
const GEOM_MODULATE: u32 = 0x40;

const LIGHT_DIRECTIONAL: u32 = 1;
const LIGHT_AMBIENT: u32 = 2;
const LIGHT_POINT: u32 = 0x80;
const LIGHT_SPOT: u32 = 0x81;
const LIGHT_SOFTSPOT: u32 = 0x82;

const PIPELINE_DEFAULT: u32 = 0;
const PIPELINE_SKIN: u32 = 1;
const PIPELINE_MATFX: u32 = 2;

const PASS_OPAQUE: u32 = 0;
const PASS_BLEND: u32 = 1;
const PASS_ALL: u32 = 2;

const RGBA_WHITE: u32 = 0xFFFF_FFFF;

fn rgba(r: u32, g: u32, b: u32, a: u32) -> u32 {
  (r & 0xFF) | ((g & 0xFF) << 8) | ((b & 0xFF) << 16) | ((a & 0xFF) << 24)
}
fn rgba_r(c: u32) -> u32 { c & 0xFF }
fn rgba_g(c: u32) -> u32 { (c >> 8) & 0xFF }
fn rgba_b(c: u32) -> u32 { (c >> 16) & 0xFF }
fn rgba_a(c: u32) -> u32 { (c >> 24) & 0xFF }
fn rgba_to_rgb888(c: u32) -> u32 {
  (rgba_r(c) << 16) | (rgba_g(c) << 8) | rgba_b(c)
}
fn pack_rgb888(r: u32, g: u32, b: u32) -> u32 {
  ((r & 0xFF) << 16) | ((g & 0xFF) << 8) | (b & 0xFF)
}

#[derive(Clone, Copy, Default, Debug)]
struct V2 { x: f32, y: f32 }
#[derive(Clone, Copy, Default, Debug)]
struct V3 { x: f32, y: f32, z: f32 }
#[derive(Clone, Copy, Default, Debug)]
struct V4 { x: f32, y: f32, z: f32, w: f32 }
#[derive(Clone, Copy, Default, Debug)]
struct M4 { c0: V4, c1: V4, c2: V4, c3: V4 }

impl V3 {
  fn zero() -> V3 { V3 { x: 0.0, y: 0.0, z: 0.0 } }
  fn add(a: V3, b: V3) -> V3 { V3 { x: a.x + b.x, y: a.y + b.y, z: a.z + b.z } }
  fn sub(a: V3, b: V3) -> V3 { V3 { x: a.x - b.x, y: a.y - b.y, z: a.z - b.z } }
  fn scale(a: V3, s: f32) -> V3 { V3 { x: a.x * s, y: a.y * s, z: a.z * s } }
  fn dot(a: V3, b: V3) -> f32 { a.x * b.x + a.y * b.y + a.z * b.z }
  fn cross(a: V3, b: V3) -> V3 {
    V3 {
      x: a.y * b.z - a.z * b.y,
      y: a.z * b.x - a.x * b.z,
      z: a.x * b.y - a.y * b.x,
    }
  }
  fn length(a: V3) -> f32 { (a.x * a.x + a.y * a.y + a.z * a.z).sqrt() }
  fn normalize(a: V3) -> V3 {
    let l = V3::length(a);
    if l == 0.0 { V3::zero() } else { V3::scale(a, 1.0 / l) }
  }
}

impl V4 {
  fn new(x: f32, y: f32, z: f32, w: f32) -> V4 { V4 { x, y, z, w } }
}

impl M4 {
  fn mul_vec4(m: M4, v: V4) -> V4 {
    let M4 { c0, c1, c2, c3 } = m;
    V4 {
      x: c0.x * v.x + c1.x * v.y + c2.x * v.z + c3.x * v.w,
      y: c0.y * v.x + c1.y * v.y + c2.y * v.z + c3.y * v.w,
      z: c0.z * v.x + c1.z * v.y + c2.z * v.z + c3.z * v.w,
      w: c0.w * v.x + c1.w * v.y + c2.w * v.z + c3.w * v.w,
    }
  }
  fn mul_vec3(m: M4, p: V3) -> V3 {
    let r = M4::mul_vec4(m, V4::new(p.x, p.y, p.z, 1.0));
    V3 { x: r.x, y: r.y, z: r.z }
  }
  fn mul_dir(m: M4, p: V3) -> V3 {
    let r = M4::mul_vec4(m, V4::new(p.x, p.y, p.z, 0.0));
    V3 { x: r.x, y: r.y, z: r.z }
  }
  fn mul(a: M4, b: M4) -> M4 {
    M4 {
      c0: M4::mul_vec4(a, b.c0),
      c1: M4::mul_vec4(a, b.c1),
      c2: M4::mul_vec4(a, b.c2),
      c3: M4::mul_vec4(a, b.c3),
    }
  }
}

fn floor_i32(x: f32) -> i32 {
  let n = x as i32;
  if (n as f32) > x { n - 1 } else { n }
}
fn ceil_i32(x: f32) -> i32 {
  let n = floor_i32(x);
  if (n as f32) < x { n + 1 } else { n }
}
fn clamp_u8_f32(v: f32) -> u32 {
  if v <= 0.0 { 0 } else if v >= 255.0 { 255 } else { (v + 0.5) as u32 }
}
fn clamp_f32(v: f32, lo: f32, hi: f32) -> f32 {
  if v < lo { lo } else if v > hi { hi } else { v }
}
fn min_f32(a: f32, b: f32) -> f32 { if a < b { a } else { b } }
fn max_f32(a: f32, b: f32) -> f32 { if a > b { a } else { b } }
fn abs_f32(a: f32) -> f32 { if a < 0.0 { -a } else { a } }
fn min_n32(a: u32, b: u32) -> u32 { if a < b { a } else { b } }
fn min_i32(a: i32, b: i32) -> i32 { if a < b { a } else { b } }
fn max_n32(a: u32, b: u32) -> u32 { if a > b { a } else { b } }

// Exact ports of root/numeric/F32/{ln,exp}.vi so mip LOD/fog bits match Vine.
fn vine_ln(mut f: f32) -> f32 {
  const LN2_HI: f32 = 6.9313812256e-01;
  const LN2_LO: f32 = 9.0580006145e-06;
  const LG1: f32 = 0.66666662693;
  const LG2: f32 = 0.40000972152;
  const LG3: f32 = 0.28498786688;
  const LG4: f32 = 0.24279078841;
  let x1p25 = f32::from_bits(0x4c000000);
  let mut bits = f.to_bits();
  let mut k: i32 = 0;
  if bits < 0x00800000 || (bits >> 31) != 0 {
    if bits << 1 == 0 {
      return -1.0 / (f * f);
    }
    if (bits as i32) < 0 {
      return f32::NAN;
    }
    k -= 25;
    f *= x1p25;
    bits = f.to_bits();
  } else if bits >= 0x7f800000 {
    return f;
  } else if bits == 0x3f800000 {
    return 0.0;
  }
  bits = bits.wrapping_add(0x3f800000 - 0x3f3504f3);
  k += ((bits >> 23) as i32) - 0x7f;
  bits = (bits & 0x007fffff) + 0x3f3504f3;
  f = f32::from_bits(bits);
  f -= 1.0;
  let s = f / (2.0 + f);
  let z = s * s;
  let w = z * z;
  let t1 = w * (LG2 + w * LG4);
  let t2 = z * (LG1 + w * LG3);
  let r = t2 + t1;
  let hfsq = 0.5 * f * f;
  let dk = k as f32;
  s * (hfsq + r) + dk * LN2_LO - hfsq + f + dk * LN2_HI
}

fn vine_apply_exponent(mut frac: f32, mut exp: i32) -> f32 {
  const NUM_MANTISSA_BITS: u32 = 23;
  const MAX_EXPONENT: i32 = 127;
  const EXP_MASK: u32 = 0xff;
  if frac == 0.0 || frac == f32::INFINITY || frac == f32::NEG_INFINITY || frac.is_nan() {
    return frac;
  }
  let x0 = frac.to_bits();
  if x0 & (EXP_MASK << NUM_MANTISSA_BITS) == 0 {
    frac *= (1u32 << NUM_MANTISSA_BITS) as f32;
    exp -= NUM_MANTISSA_BITS as i32;
  }
  let mut x = frac.to_bits();
  exp += (((x >> NUM_MANTISSA_BITS) & EXP_MASK) as i32) - MAX_EXPONENT;
  if exp < -149 {
    return if frac < 0.0 { -0.0 } else { 0.0 };
  }
  if exp > 127 {
    return if frac < 0.0 { f32::NEG_INFINITY } else { f32::INFINITY };
  }
  let mut m = 1.0;
  if exp < -126 {
    exp += 24;
    m = 1.0 / ((1u32 << 24) as f32);
  }
  x &= !(EXP_MASK << NUM_MANTISSA_BITS);
  x |= ((exp + MAX_EXPONENT) as u32) << NUM_MANTISSA_BITS;
  m * f32::from_bits(x)
}

fn vine_exp_poly(f: f32, hi: f32, lo: f32, k: i32) -> f32 {
  const P1: f32 = 1.6666625440e-1;
  const P2: f32 = -2.7667332906e-3;
  let ff = f * f;
  let c = f - ff * (P1 + ff * P2);
  let y = 1.0 + (f * c / (2.0 - c) - lo + hi);
  if k == 0 { y } else { vine_apply_exponent(y, k) }
}

fn vine_exp(mut f: f32) -> f32 {
  const LN2_HI: f32 = 6.9314575195e-01;
  const LN2_LO: f32 = 1.4286067653e-06;
  const INV_LN2: f32 = 1.4426950216e+00;
  const OVERFLOW: f32 = 88.7228394;
  const UNDERFLOW: f32 = -103.972084;
  if f.is_nan() { return f; }
  if f >= OVERFLOW { return f32::INFINITY; }
  if f <= UNDERFLOW { return 0.0; }
  let hf0 = f.to_bits();
  let is_negative = (hf0 >> 31) == 1;
  let hf = hf0 & 0x7fffffff;
  if hf > 0x3eb17218 {
    let k = if hf > 0x3f851592 {
      if is_negative {
        (INV_LN2 * f - 0.5) as i32
      } else {
        (INV_LN2 * f + 0.5) as i32
      }
    } else if is_negative { -1 } else { 1 };
    let kf = k as f32;
    let hi = f - kf * LN2_HI;
    let lo = kf * LN2_LO;
    f = hi - lo;
    vine_exp_poly(f, hi, lo, k)
  } else if hf > 0x39000000 {
    vine_exp_poly(f, f, 0.0, 0)
  } else {
    1.0 + f
  }
}

// ---------------------------------------------------------------------------
// Textures (native copies of immutable RGBA8 Blobs + sampling metadata)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug)]
struct Texture {
  width: u32,
  height: u32,
  levels: u32,
  words: Vec<u32>,
  offsets: Vec<u32>,
  widths: Vec<u32>,
  heights: Vec<u32>,
  has_alpha: bool,
  alpha_kind: u32,
  filter: u32,
  address_u: u32,
  address_v: u32,
  kind: u32,
  depth: u32,
  border_color: u32,
  anisotropy: u32,
  pending_levels: u32,
}

impl Texture {
  fn level_dims(&self, level: u32) -> (u32, u32) {
    let l = min_n32(level, self.levels.saturating_sub(1));
    let w = self.widths.get(l as usize).copied().unwrap_or(self.width);
    let h = self.heights.get(l as usize).copied().unwrap_or(self.height);
    (w, h)
  }

  fn fetch_texel(&self, level: u32, x: i32, y: i32, au: u32, av: u32) -> u32 {
    let (w, h) = self.level_dims(level);
    let ix = addr_index(x, w, au);
    let iy = addr_index(y, h, av);
    if ix < 0 || iy < 0 || ix >= w as i32 || iy >= h as i32 {
      return self.border_color;
    }
    let l = min_n32(level, self.levels.saturating_sub(1));
    let off = self.offsets.get(l as usize).copied().unwrap_or(0)
      + (iy as u32) * w
      + (ix as u32);
    self.words.get(off as usize).copied().unwrap_or(0)
  }

  fn sample_level(&self, level: u32, u: f32, v: f32, linear: bool, au: u32, av: u32) -> u32 {
    let (w, h) = self.level_dims(level);
    let wf = w as f32;
    let hf = h as f32;
    if !linear {
      let ix = floor_i32(u * wf);
      let iy = floor_i32(v * hf);
      self.fetch_texel(level, ix, iy, au, av)
    } else {
      let fx = u * wf - 0.5;
      let fy = v * hf - 0.5;
      let ix0 = floor_i32(fx);
      let iy0 = floor_i32(fy);
      let fxr = fx - (ix0 as f32);
      let fyr = fy - (iy0 as f32);
      let wx = clamp_u8_f32(fxr * 256.0);
      let wy = clamp_u8_f32(fyr * 256.0);
      let c00 = self.fetch_texel(level, ix0, iy0, au, av);
      let c10 = self.fetch_texel(level, ix0 + 1, iy0, au, av);
      let c01 = self.fetch_texel(level, ix0, iy0 + 1, au, av);
      let c11 = self.fetch_texel(level, ix0 + 1, iy0 + 1, au, av);
      let r = ((rgba_r(c00) * (256 - wx) + rgba_r(c10) * wx) * (256 - wy)
        + (rgba_r(c01) * (256 - wx) + rgba_r(c11) * wx) * wy) >> 16;
      let g = ((rgba_g(c00) * (256 - wx) + rgba_g(c10) * wx) * (256 - wy)
        + (rgba_g(c01) * (256 - wx) + rgba_g(c11) * wx) * wy) >> 16;
      let b = ((rgba_b(c00) * (256 - wx) + rgba_b(c10) * wx) * (256 - wy)
        + (rgba_b(c01) * (256 - wx) + rgba_b(c11) * wx) * wy) >> 16;
      let a = ((rgba_a(c00) * (256 - wx) + rgba_a(c10) * wx) * (256 - wy)
        + (rgba_a(c01) * (256 - wx) + rgba_a(c11) * wx) * wy) >> 16;
      rgba(r, g, b, a)
    }
  }

  fn sample(&self, u: f32, v: f32, filter: u32, au: u32, av: u32, lod: f32) -> u32 {
    let levels = self.levels;
    let linear = filter == FILTER_LINEAR
      || filter == FILTER_MIPLINEAR
      || filter == FILTER_LINEARMIPLINEAR;
    let mip = filter >= FILTER_MIPNEAREST && levels > 1;
    if !mip {
      return self.sample_level(0, u, v, linear, au, av);
    }
    let l = clamp_lod(lod, levels);
    if filter == FILTER_MIPNEAREST || filter == FILTER_MIPLINEAR {
      let lf = select_mip_level(l, levels);
      self.sample_level(lf, u, v, linear, au, av)
    } else {
      let l0 = floor_i32(l) as u32;
      let l1 = min_n32(l0 + 1, levels - 1);
      let frac = l - (l0 as f32);
      let w1 = clamp_u8_f32(frac * 256.0);
      let w0 = 256 - w1;
      let c0 = self.sample_level(l0, u, v, linear, au, av);
      let c1 = self.sample_level(l1, u, v, linear, au, av);
      let r = (rgba_r(c0) * w0 + rgba_r(c1) * w1) >> 8;
      let g = (rgba_g(c0) * w0 + rgba_g(c1) * w1) >> 8;
      let b = (rgba_b(c0) * w0 + rgba_b(c1) * w1) >> 8;
      let a = (rgba_a(c0) * w0 + rgba_a(c1) * w1) >> 8;
      rgba(r, g, b, a)
    }
  }

  fn sample_derivs(
    &self, u: f32, v: f32, filter: u32, au: u32, av: u32,
    du_dx: f32, dv_dx: f32, du_dy: f32, dv_dy: f32,
  ) -> u32 {
    let tw = self.width as f32;
    let th = self.height as f32;
    let tdx_u = du_dx * tw;
    let tdx_v = dv_dx * th;
    let tdy_u = du_dy * tw;
    let tdy_v = dv_dy * th;
    let rx = tdx_u * tdx_u + tdx_v * tdx_v;
    let ry = tdy_u * tdy_u + tdy_v * tdy_v;
    let long2 = max_f32(rx, ry);
    let short2 = min_f32(rx, ry);
    let long_len = max_f32(long2, 1.0e-12).sqrt();
    let short_len = max_f32(short2, 1.0e-12).sqrt();
    let an_n = if self.anisotropy < 1 { 1 } else { self.anisotropy };
    let maxa = an_n as f32;
    let ratio = long_len / short_len;
    let aniso = clamp_f32(ratio, 1.0, maxa);
    if aniso <= 1.0001 {
      let lod = compute_lod(du_dx, dv_dx, du_dy, dv_dy, tw, th);
      return self.sample(u, v, filter, au, av, lod);
    }
    let tap_floor = floor_i32(aniso);
    let tap_ceil = if (tap_floor as f32) < aniso { tap_floor + 1 } else { tap_floor };
    let taps_i = if tap_ceil < 2 { 2 } else { tap_ceil };
    let taps_n = taps_i as u32;
    let (mut_major_u, mut_major_v) = if rx >= ry { (tdx_u, tdx_v) } else { (tdy_u, tdy_v) };
    let major_len = max_f32((mut_major_u * mut_major_u + mut_major_v * mut_major_v).sqrt(), 1.0e-12);
    let dir_u = mut_major_u / major_len;
    let dir_v = mut_major_v / major_len;
    let lod = clamp_lod(vine_ln(max_f32(long_len / aniso, short_len) as f32) * 1.4426950408889634, self.levels);
    let (mut sr, mut sg, mut sb, mut sa) = (0u32, 0u32, 0u32, 0u32);
    let mut i = 0u32;
    while i < taps_n {
      let off = (((i as f32) + 0.5) / (taps_n as f32) - 0.5) * major_len;
      let su = u + (dir_u * off) / tw;
      let sv = v + (dir_v * off) / th;
      let c = self.sample(su, sv, filter, au, av, lod);
      sr += rgba_r(c);
      sg += rgba_g(c);
      sb += rgba_b(c);
      sa += rgba_a(c);
      i += 1;
    }
    let half = taps_n / 2;
    rgba((sr + half) / taps_n, (sg + half) / taps_n, (sb + half) / taps_n, (sa + half) / taps_n)
  }
}

fn addr_index(i: i32, size: u32, mode: u32) -> i32 {
  let n = size as i32;
  let zero: i32 = 0;
  let one: i32 = 1;
  let two: i32 = 2;
  if n <= zero {
    zero
  } else if mode == ADDRESS_CLAMP {
    if i < zero { zero } else if i >= n { n - one } else { i }
  } else if mode == ADDRESS_BORDER {
    if i < zero || i >= n { -one } else { i }
  } else if mode == ADDRESS_MIRROR {
    let period = n * two;
    let m = i % period;
    let mm = if m < zero { m + period } else { m };
    if mm >= n { period - one - mm } else { mm }
  } else {
    let m = i % n;
    if m < zero { m + n } else { m }
  }
}

fn compute_lod(du_dx: f32, dv_dx: f32, du_dy: f32, dv_dy: f32, tex_width: f32, tex_height: f32) -> f32 {
  let tdx_u = du_dx * tex_width;
  let tdx_v = dv_dx * tex_height;
  let tdy_u = du_dy * tex_width;
  let tdy_v = dv_dy * tex_height;
  let rx = tdx_u * tdx_u + tdx_v * tdx_v;
  let ry = tdy_u * tdy_u + tdy_v * tdy_v;
  let r2 = max_f32(max_f32(rx, ry), 1.0e-12);
  vine_ln(r2.sqrt()) * 1.4426950408889634
}

fn clamp_lod(lod: f32, levels: u32) -> f32 {
  let maxl = if levels > 1 { (levels - 1) as f32 } else { 0.0 };
  clamp_f32(lod, 0.0, maxl)
}

fn select_mip_level(lod: f32, levels: u32) -> u32 {
  if levels <= 1 {
    return 0;
  }
  let l = clamp_lod(lod, levels);
  let lf = floor_i32(l + 0.5);
  let idx = if lf < 0 { 0 } else { lf as u32 };
  min_n32(idx, levels - 1)
}

fn sample_bound(
  textures: &HashMap<u32, Texture>, tex_key: Option<u32>,
  u: f32, v: f32, filter: u32, au: u32, av: u32, lod: f32,
) -> u32 {
  match tex_key.and_then(|k| textures.get(&k)) {
    Some(t) => t.sample(u, v, filter, au, av, lod),
    None => RGBA_WHITE,
  }
}

fn sample_env_opt(
  textures: &HashMap<u32, Texture>, tex_key: Option<u32>,
  u: f32, v: f32, du_dx: f32, dv_dx: f32, du_dy: f32, dv_dy: f32,
) -> u32 {
  match tex_key.and_then(|k| textures.get(&k)) {
    Some(t) => {
      let f = t.filter;
      let au = t.address_u;
      let av = t.address_v;
      let an = t.anisotropy;
      if an > 1 {
        t.sample_derivs(u, v, f, au, av, du_dx, dv_dx, du_dy, dv_dy)
      } else {
        let lod = compute_lod(du_dx, dv_dx, du_dy, dv_dy, t.width as f32, t.height as f32);
        t.sample(u, v, f, au, av, lod)
      }
    }
    None => RGBA_WHITE,
  }
}

// ---------------------------------------------------------------------------
// Render state / scene objects
// ---------------------------------------------------------------------------

#[derive(Clone, Debug)]
struct RenderState {
  texture_key: u32,
  texture_alpha: bool,
  texture_address_u: u32,
  texture_address_v: u32,
  texture_filter: u32,
  vertex_alpha: bool,
  blend_enable: bool,
  src_blend: u32,
  dest_blend: u32,
  ztest_enable: bool,
  depth_func: u32,
  zwrite_enable: bool,
  z_bias: f32,
  fog_enable: bool,
  fog_color: u32,
  fog_density: f32,
  fog_start: f32,
  fog_end: f32,
  fog_mode: u32,
  cull_mode: u32,
  stencil_enable: bool,
  stencil_fail: u32,
  stencil_zfail: u32,
  stencil_pass: u32,
  stencil_func: u32,
  stencil_ref: u32,
  stencil_mask: u32,
  stencil_write_mask: u32,
  alpha_test_enable: bool,
  alpha_test_func: u32,
  alpha_test_ref: u32,
  gs_alpha: bool,
  gs_alpha_ref: u32,
  shade_mode: u32,
  specular_enable: bool,
  specular_power: f32,
}

impl RenderState {
  fn new() -> RenderState {
    RenderState {
      texture_key: 0,
      texture_alpha: false,
      texture_address_u: ADDRESS_WRAP,
      texture_address_v: ADDRESS_WRAP,
      texture_filter: FILTER_NEAREST,
      vertex_alpha: false,
      blend_enable: false,
      src_blend: BLEND_SRCALPHA,
      dest_blend: BLEND_INVSRCALPHA,
      ztest_enable: true,
      depth_func: DEPTH_LEQUAL,
      zwrite_enable: true,
      z_bias: 0.0,
      fog_enable: false,
      fog_color: RGBA_WHITE,
      fog_density: 0.0,
      fog_start: 0.0,
      fog_end: 0.0,
      fog_mode: FOG_LINEAR,
      cull_mode: CULL_NONE,
      stencil_enable: false,
      stencil_fail: STENCIL_KEEP,
      stencil_zfail: STENCIL_KEEP,
      stencil_pass: STENCIL_KEEP,
      stencil_func: STENCIL_ALWAYS,
      stencil_ref: 0,
      stencil_mask: 0xFFFF_FFFF,
      stencil_write_mask: 0xFFFF_FFFF,
      alpha_test_enable: false,
      alpha_test_func: ALPHA_GREATEREQUAL,
      alpha_test_ref: 10,
      gs_alpha: false,
      gs_alpha_ref: 128,
      shade_mode: SHADE_SMOOTH,
      specular_enable: false,
      specular_power: 8.0,
    }
  }

  fn set(&mut self, state: u32, value: u32) -> u32 {
    let bool_n = value != 0;
    let mut status = 0;
    match state {
      RS_TEXTUREADDRESS => {
        self.texture_address_u = value;
        self.texture_address_v = value;
      }
      RS_TEXTUREADDRESSU => self.texture_address_u = value,
      RS_TEXTUREADDRESSV => self.texture_address_v = value,
      RS_TEXTUREFILTER => self.texture_filter = value,
      RS_VERTEXALPHA => {
        if bool_n != self.vertex_alpha {
          if !self.texture_alpha {
            self.blend_enable = bool_n;
            self.alpha_test_enable = bool_n;
          }
          self.vertex_alpha = bool_n;
        }
      }
      RS_SRCBLEND => self.src_blend = value,
      RS_DESTBLEND => self.dest_blend = value,
      RS_ZTESTENABLE => self.ztest_enable = bool_n,
      RS_ZWRITEENABLE => self.zwrite_enable = bool_n,
      RS_FOGENABLE => self.fog_enable = bool_n,
      RS_FOGCOLOR => self.fog_color = value,
      RS_CULLMODE => {
        if value == CULL_NONE || value == CULL_BACK || value == CULL_FRONT {
          self.cull_mode = value;
        } else {
          status = 1;
        }
      }
      RS_STENCILENABLE => self.stencil_enable = bool_n,
      RS_STENCILFAIL => self.stencil_fail = value,
      RS_STENCILZFAIL => self.stencil_zfail = value,
      RS_STENCILPASS => self.stencil_pass = value,
      RS_STENCILFUNCTION => self.stencil_func = value,
      RS_STENCILFUNCTIONREF => self.stencil_ref = value,
      RS_STENCILFUNCTIONMASK => self.stencil_mask = value,
      RS_STENCILFUNCTIONWRITEMASK => self.stencil_write_mask = value,
      RS_ALPHATESTFUNC => self.alpha_test_func = value,
      RS_ALPHATESTREF => self.alpha_test_ref = value,
      RS_GSALPHATEST => self.gs_alpha = bool_n,
      RS_GSALPHATESTREF => self.gs_alpha_ref = value,
      RS_DEPTHFUNC => self.depth_func = value,
      RS_ZBIAS => self.z_bias = f32::from_bits(value),
      RS_FOGDENSITY => self.fog_density = f32::from_bits(value),
      RS_FOGSTART => self.fog_start = f32::from_bits(value),
      RS_FOGEND => self.fog_end = f32::from_bits(value),
      RS_SHADEMODE => self.shade_mode = value,
      RS_BLENDENABLE => self.blend_enable = bool_n,
      RS_ALPHATESTENABLE => self.alpha_test_enable = bool_n,
      RS_FOGMODE => self.fog_mode = value,
      RS_SPECULARENABLE => self.specular_enable = bool_n,
      RS_SPECULARPOWER => self.specular_power = f32::from_bits(value),
      RS_TEXTURERASTER => status = 1,
      _ => status = 1,
    }
    status
  }

  fn bind_texture_meta(&mut self, key: u32, has_alpha: bool, filter: u32, au: u32, av: u32) {
    if has_alpha != self.texture_alpha {
      self.texture_alpha = has_alpha;
      if !self.vertex_alpha {
        self.blend_enable = has_alpha;
        self.alpha_test_enable = has_alpha;
      }
    }
    if key != 0 {
      self.texture_filter = filter;
      self.texture_address_u = au;
      self.texture_address_v = av;
      self.texture_key = key;
    } else {
      self.texture_key = 0;
    }
  }

  fn set_raw_field(&mut self, field: u32, value: u32) {
    match field {
      0 => self.texture_alpha = value != 0,
      1 => self.texture_address_u = value,
      2 => self.texture_address_v = value,
      3 => self.texture_filter = value,
      4 => self.vertex_alpha = value != 0,
      5 => self.blend_enable = value != 0,
      6 => self.src_blend = value,
      7 => self.dest_blend = value,
      8 => self.ztest_enable = value != 0,
      9 => self.depth_func = value,
      10 => self.zwrite_enable = value != 0,
      11 => self.z_bias = f32::from_bits(value),
      12 => self.fog_enable = value != 0,
      13 => self.fog_color = value,
      14 => self.fog_density = f32::from_bits(value),
      15 => self.fog_start = f32::from_bits(value),
      16 => self.fog_end = f32::from_bits(value),
      17 => self.fog_mode = value,
      18 => self.cull_mode = value,
      19 => self.stencil_enable = value != 0,
      20 => self.stencil_fail = value,
      21 => self.stencil_zfail = value,
      22 => self.stencil_pass = value,
      23 => self.stencil_func = value,
      24 => self.stencil_ref = value,
      25 => self.stencil_mask = value,
      26 => self.stencil_write_mask = value,
      27 => self.alpha_test_enable = value != 0,
      28 => self.alpha_test_func = value,
      29 => self.alpha_test_ref = value,
      30 => self.gs_alpha = value != 0,
      31 => self.gs_alpha_ref = value,
      32 => self.shade_mode = value,
      33 => self.specular_enable = value != 0,
      34 => self.specular_power = f32::from_bits(value),
      35 => self.texture_key = value,
      _ => {}
    }
  }
}

#[derive(Clone, Copy, Debug)]
struct Camera {
  view: M4,
  proj: M4,
  viewport_x: u32,
  viewport_y: u32,
  viewport_w: u32,
  viewport_h: u32,
  scissor_x: u32,
  scissor_y: u32,
  scissor_w: u32,
  scissor_h: u32,
  fog_start: f32,
  fog_end: f32,
}

impl Camera {
  fn new(width: u32, height: u32) -> Camera {
    let id = M4 {
      c0: V4::new(1.0, 0.0, 0.0, 0.0),
      c1: V4::new(0.0, 1.0, 0.0, 0.0),
      c2: V4::new(0.0, 0.0, 1.0, 0.0),
      c3: V4::new(0.0, 0.0, 0.0, 1.0),
    };
    Camera {
      view: id,
      proj: id,
      viewport_x: 0, viewport_y: 0, viewport_w: width, viewport_h: height,
      scissor_x: 0, scissor_y: 0, scissor_w: width, scissor_h: height,
      fog_start: 0.0, fog_end: 0.0,
    }
  }
  fn eye(&self) -> V3 {
    let M4 { c0, c1, c2, c3 } = self.view;
    V3 {
      x: -(c0.x * c3.x + c0.y * c3.y + c0.z * c3.z),
      y: -(c1.x * c3.x + c1.y * c3.y + c1.z * c3.z),
      z: -(c2.x * c3.x + c2.y * c3.y + c2.z * c3.z),
    }
  }
}

#[derive(Clone, Copy, Debug)]
struct Light { kind: u32, position: V3, direction: V3, color: V3, radius: f32, minus_cos_angle: f32 }
#[derive(Clone, Default, Debug)]
struct LightSet { ambient: V3, lights: Vec<Light> }

#[derive(Clone, Copy, Debug)]
struct Vertex {
  pos: V3, normal: V3, color: u32, u: f32, v: f32, u2: f32, v2: f32,
  skin_weights: u32, skin_indices: u32,
}
#[derive(Clone, Copy, Debug)]
struct Tri { a: u32, b: u32, c: u32, mat: u32 }

fn ident_m4() -> M4 {
  M4 {
    c0: V4::new(1.0, 0.0, 0.0, 0.0),
    c1: V4::new(0.0, 1.0, 0.0, 0.0),
    c2: V4::new(0.0, 0.0, 1.0, 0.0),
    c3: V4::new(0.0, 0.0, 0.0, 1.0),
  }
}

fn matfx_none() -> MatFX {
  MatFX {
    env_tex: 0,
    env_color: RGBA_WHITE,
    coefficient: 0.0,
    fb_alpha: true,
    apply_light: true,
    use_mat_color: true,
    env_matrix: M4 {
      c0: V4::new(0.5, 0.0, 0.0, 0.0),
      c1: V4::new(0.0, -0.5, 0.0, 0.0),
      c2: V4::new(0.0, 0.0, 1.0, 0.0),
      c3: V4::new(0.5, 0.5, 0.0, 1.0),
    },
    dual_tex: 0,
    dual_src_blend: BLEND_SRCALPHA,
    dual_dst_blend: BLEND_INVSRCALPHA,
    uv_transform: false,
    uv_base: ident_m4(),
    uv_dual: ident_m4(),
  }
}

#[derive(Clone, Debug)]
struct MatFX {
  env_tex: u32,
  env_color: u32,
  coefficient: f32,
  fb_alpha: bool,
  apply_light: bool,
  use_mat_color: bool,
  env_matrix: M4,
  dual_tex: u32,
  dual_src_blend: u32,
  dual_dst_blend: u32,
  uv_transform: bool,
  uv_base: M4,
  uv_dual: M4,
}

#[derive(Clone, Debug)]
struct Material {
  color: u32,
  ambient: f32,
  specular: f32,
  diffuse: f32,
  tex: u32,
  env_tex: u32,
  matfx: Option<MatFX>,
  pipeline_override: Option<u32>,
}

#[derive(Clone, Debug)]
struct Mesh {
  flags: u32,
  vertices: Vec<Vertex>,
  triangles: Vec<Tri>,
  materials: Vec<Material>,
}

#[derive(Clone, Debug)]
struct Skin { bones: Vec<M4> }

#[derive(Clone, Copy, Default)]
struct RenderStats {
  triangles: u32,
  triangles_clipped: u32,
  triangles_culled: u32,
  triangles_rejected: u32,
  fragments: u32,
  fragments_passed: u32,
  fragments_depth_failed: u32,
  fragments_alpha_failed: u32,
  fragments_stencil_failed: u32,
  pixels_written: u32,
  blend_fragments: u32,
}

impl RenderStats {
  fn to_vec(&self) -> Vec<u32> {
    vec![
      self.triangles, self.triangles_clipped, self.triangles_culled,
      self.triangles_rejected, self.fragments, self.fragments_passed,
      self.fragments_depth_failed, self.fragments_alpha_failed,
      self.fragments_stencil_failed, self.pixels_written, self.blend_fragments,
    ]
  }
}

// ---------------------------------------------------------------------------
// Fog / lighting helpers
// ---------------------------------------------------------------------------

fn fog_visibility(state: &RenderState, w: f32) -> f32 {
  if !state.fog_enable {
    return 1.0;
  }
  if state.fog_mode == FOG_EXP {
    let d = state.fog_density * w;
    if d <= 0.0 { 1.0 } else { vine_exp(-d) }
  } else if state.fog_mode == FOG_EXP2 {
    let d = state.fog_density * w;
    let d2 = d * d;
    if d2 <= 0.0 { 1.0 } else { vine_exp(-d2) }
  } else {
    let range = state.fog_start - state.fog_end;
    if range == 0.0 {
      if w <= state.fog_start { 1.0 } else { 0.0 }
    } else {
      clamp_f32((w - state.fog_end) / range, 0.0, 1.0)
    }
  }
}

#[derive(Clone, Copy, Default)]
struct ShadedColor { r: f32, g: f32, b: f32, a: f32, pr: f32, pg: f32, pb: f32 }

fn spec_pow(base: f32, exp: f32) -> f32 {
  if base <= 0.0 {
    0.0
  } else if exp == 8.0 {
    let b2 = base * base;
    let b4 = b2 * b2;
    b4 * b4
  } else if exp == 16.0 {
    let b2 = base * base;
    let b4 = b2 * b2;
    let b8 = b4 * b4;
    b8 * b8
  } else if exp == 2.0 {
    base * base
  } else if exp == 4.0 {
    let b2 = base * base;
    b2 * b2
  } else {
    vine_exp(exp * vine_ln(base))
  }
}

fn shade_vertex(
  state: &RenderState, geom_flags: u32, material: &Material, v: &Vertex,
  world_pos: V3, world_normal: V3, lights: &LightSet, eye: V3,
) -> ShadedColor {
  let lit = (geom_flags & GEOM_LIGHT) != 0;
  let prelit = (geom_flags & GEOM_PRELIT) != 0;
  let base_r = if prelit { rgba_r(v.color) as f32 } else if lit { 0.0 } else { 255.0 };
  let base_g = if prelit { rgba_g(v.color) as f32 } else if lit { 0.0 } else { 255.0 };
  let base_b = if prelit { rgba_b(v.color) as f32 } else if lit { 0.0 } else { 255.0 };
  let base_a = if prelit { rgba_a(v.color) as f32 } else { 255.0 };
  let (br, bg, bb, ba) = (base_r, base_g, base_b, base_a);
  let mut lit_r = br;
  let mut lit_g = bg;
  let mut lit_b = bb;
  if (geom_flags & GEOM_LIGHT) != 0 {
    let n = V3::normalize(world_normal);
    let amb_r = lights.ambient.x * material.ambient * 255.0;
    let amb_g = lights.ambient.y * material.ambient * 255.0;
    let amb_b = lights.ambient.z * material.ambient * 255.0;
    let (mut dyn_r, mut dyn_g, mut dyn_b) = (0.0f32, 0.0f32, 0.0f32);
    let (mut spec_r, mut spec_g, mut spec_b) = (0.0f32, 0.0f32, 0.0f32);
    for l in &lights.lights {
      let mut lr = 0.0f32;
      let mut atten = 1.0f32;
      let mut spec_dir = V3::zero();
      let mut spec_valid = true;
      if l.kind == LIGHT_DIRECTIONAL {
        let ndl = V3::dot(n, V3::scale(l.direction, -1.0));
        lr = if ndl > 0.0 { ndl } else { 0.0 };
        spec_dir = V3::scale(l.direction, -1.0);
      } else if l.kind == LIGHT_POINT || l.kind == LIGHT_SPOT || l.kind == LIGHT_SOFTSPOT {
        let d = V3::sub(world_pos, l.position);
        let dist = V3::length(d);
        if l.radius > 0.0 {
          atten = max_f32(0.0, 1.0 - dist / l.radius);
        }
        if dist > 0.000001 {
          let dirn = V3::scale(d, 1.0 / dist);
          let ndl = V3::dot(n, V3::scale(dirn, -1.0));
          lr = if ndl > 0.0 { ndl } else { 0.0 };
          spec_dir = V3::scale(dirn, -1.0);
          if l.kind == LIGHT_SPOT || l.kind == LIGHT_SOFTSPOT {
            let pcos = V3::dot(dirn, l.direction);
            let ccos = -l.minus_cos_angle;
            let denom = 1.0 - ccos;
            let mut falloff = 1.0f32;
            if denom != 0.0 {
              falloff = (pcos - ccos) / denom;
            }
            if falloff < 0.0 {
              lr = 0.0;
            }
            let omin = if l.kind == LIGHT_SPOT { 1.0 } else { 0.0 };
            lr = lr * max_f32(falloff, omin);
          }
        } else {
          lr = 0.0;
        }
      } else {
        spec_valid = false;
      }
      if l.kind != LIGHT_DIRECTIONAL && l.kind != LIGHT_POINT
        && l.kind != LIGHT_SPOT && l.kind != LIGHT_SOFTSPOT
      {
        spec_valid = false;
      }
      if lr > 0.0 {
        lr = lr * atten;
        dyn_r += lr * l.color.x;
        dyn_g += lr * l.color.y;
        dyn_b += lr * l.color.z;
        if state.specular_enable && material.specular > 0.0 && spec_valid {
          let viewv = V3::normalize(V3::sub(eye, world_pos));
          let h = V3::normalize(V3::add(spec_dir, viewv));
          let ndh = V3::dot(n, h);
          if ndh > 0.0 {
            let sp = spec_pow(ndh, state.specular_power) * material.specular * atten;
            spec_r += sp * l.color.x;
            spec_g += sp * l.color.y;
            spec_b += sp * l.color.z;
          }
        }
      }
    }
    lit_r = br + amb_r + dyn_r * material.diffuse * 255.0 + spec_r * 255.0;
    lit_g = bg + amb_g + dyn_g * material.diffuse * 255.0 + spec_g * 255.0;
    lit_b = bb + amb_b + dyn_b * material.diffuse * 255.0 + spec_b * 255.0;
  }
  lit_r = clamp_f32(lit_r, 0.0, 255.0);
  lit_g = clamp_f32(lit_g, 0.0, 255.0);
  lit_b = clamp_f32(lit_b, 0.0, 255.0);
  let (pr, pg, pb) = (lit_r, lit_g, lit_b);
  let m = if (geom_flags & GEOM_MODULATE) != 0 { material.color } else { RGBA_WHITE };
  let mr = rgba_r(m) as f32;
  let mg = rgba_g(m) as f32;
  let mb = rgba_b(m) as f32;
  let ma = rgba_a(m) as f32;
  ShadedColor {
    r: lit_r * mr / 255.0,
    g: lit_g * mg / 255.0,
    b: lit_b * mb / 255.0,
    a: ba * ma / 255.0,
    pr, pg, pb,
  }
}

// ---------------------------------------------------------------------------
// Clipping / projection / rasterizer (line-for-line port of render.vi)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Default)]
struct ClipVertex {
  clip: V4,
  u: f32, v: f32,
  r: f32, g: f32, b: f32, a: f32,
  fog: f32,
  eu: f32, ev: f32,
  er: f32, eg: f32, eb: f32,
}

fn clip_lerp(a: ClipVertex, b: ClipVertex, t: f32) -> ClipVertex {
  let it = 1.0 - t;
  ClipVertex {
    clip: V4 {
      x: a.clip.x * it + b.clip.x * t,
      y: a.clip.y * it + b.clip.y * t,
      z: a.clip.z * it + b.clip.z * t,
      w: a.clip.w * it + b.clip.w * t,
    },
    u: a.u * it + b.u * t,
    v: a.v * it + b.v * t,
    r: a.r * it + b.r * t,
    g: a.g * it + b.g * t,
    b: a.b * it + b.b * t,
    a: a.a * it + b.a * t,
    fog: a.fog * it + b.fog * t,
    eu: a.eu * it + b.eu * t,
    ev: a.ev * it + b.ev * t,
    er: a.er * it + b.er * t,
    eg: a.eg * it + b.eg * t,
    eb: a.eb * it + b.eb * t,
  }
}

fn plane_dist(c: &ClipVertex, plane: u32) -> f32 {
  match plane {
    0 => c.clip.x + c.clip.w,
    1 => c.clip.w - c.clip.x,
    2 => c.clip.y + c.clip.w,
    3 => c.clip.w - c.clip.y,
    4 => c.clip.z + c.clip.w,
    _ => c.clip.w - c.clip.z,
  }
}

fn clip_poly_plane(poly: &Vec<ClipVertex>, plane: u32) -> Vec<ClipVertex> {
  let mut out = Vec::new();
  let n = poly.len();
  if n == 0 {
    return out;
  }
  let mut prev = poly[n - 1];
  let mut prev_d = plane_dist(&prev, plane);
  let mut prev_in = prev_d >= 0.0;
  for i in 0..n {
    let cur = poly[i];
    let cur_d = plane_dist(&cur, plane);
    let cur_in = cur_d >= 0.0;
    if cur_in {
      if !prev_in {
        let t = prev_d / (prev_d - cur_d);
        out.push(clip_lerp(prev, cur, t));
      }
      out.push(cur);
    } else if prev_in {
      let t = prev_d / (prev_d - cur_d);
      out.push(clip_lerp(prev, cur, t));
    }
    prev = cur;
    prev_d = cur_d;
    prev_in = cur_in;
  }
  out
}

#[derive(Clone, Copy, Default)]
struct ScreenVert {
  x: f32, y: f32, z: f32,
  iw: f32,
  uw: f32, vw: f32,
  rw: f32, gw: f32, bw: f32, aw: f32,
  fogw: f32,
  euw: f32, evw: f32,
  erw: f32, egw: f32, ebw: f32,
}

fn project_clip(c: ClipVertex, vp_x_f: f32, vp_y_f: f32, vp_w_f: f32, vp_h_f: f32) -> ScreenVert {
  let invw = 1.0 / c.clip.w;
  let ndcx = c.clip.x * invw;
  let ndcy = c.clip.y * invw;
  let ndcz = c.clip.z * invw;
  let sx = vp_x_f + (ndcx * 0.5 + 0.5) * vp_w_f;
  let sy = vp_y_f + (0.5 - ndcy * 0.5) * vp_h_f;
  let sz = ndcz * 0.5 + 0.5;
  ScreenVert {
    x: sx, y: sy, z: sz, iw: invw,
    uw: c.u * invw, vw: c.v * invw,
    rw: c.r * invw, gw: c.g * invw, bw: c.b * invw, aw: c.a * invw,
    fogw: c.fog * invw,
    euw: c.eu * invw, evw: c.ev * invw,
    erw: c.er * invw, egw: c.eg * invw, ebw: c.eb * invw,
  }
}

struct PassSetup {
  state: RenderState,
  width: u32,
  height: u32,
  vp_x_f: f32, vp_y_f: f32, vp_w_f: f32, vp_h_f: f32,
  sc_x0: u32, sc_y0: u32, sc_x1: u32, sc_y1: u32,
  has_tex: bool,
  rgba_target: bool,
  matfx_active: bool,
  fx_coeff: f32,
  fx_fb_alpha: bool,
  env_tex: u32,
  fx_dual_active: bool,
  dual_tex: u32,
  dual_src_blend: u32,
  dual_dst_blend: u32,
  fx_uv_enable: bool,
  fx_uv_base: M4,
  fx_uv_dual: M4,
  fog_r: f32, fog_g: f32, fog_b: f32,
}

fn grad_dx(a0: f32, a1: f32, a2: f32, y0: f32, y1: f32, y2: f32, invdet: f32) -> f32 {
  ((a1 - a0) * (y2 - y0) - (a2 - a0) * (y1 - y0)) * invdet
}
fn grad_dy(a0: f32, a1: f32, a2: f32, x0: f32, x1: f32, x2: f32, invdet: f32) -> f32 {
  ((x1 - x0) * (a2 - a0) - (x2 - x0) * (a1 - a0)) * invdet
}

fn depth_compare(old: u32, new: u32, func: u32) -> bool {
  match func {
    DEPTH_LESS => new < old,
    DEPTH_LEQUAL => new <= old,
    DEPTH_EQUAL => new == old,
    DEPTH_GREATER => new > old,
    DEPTH_GEQUAL => new >= old,
    DEPTH_NOTEQUAL => new != old,
    DEPTH_NEVER => false,
    _ => true,
  }
}

fn stencil_test(value: u32, reference: u32, mask: u32, func: u32) -> bool {
  let v = value & mask;
  let r = reference & mask;
  match func {
    STENCIL_NEVER => false,
    STENCIL_LESS => v < r,
    STENCIL_EQUAL => v == r,
    STENCIL_LESSEQUAL => v <= r,
    STENCIL_GREATER => v > r,
    STENCIL_NOTEQUAL => v != r,
    STENCIL_GREATEREQUAL => v >= r,
    _ => true,
  }
}

fn stencil_apply(old: u32, op: u32, reference: u32) -> u32 {
  let v = old & 0xFF;
  match op {
    STENCIL_ZERO => 0,
    STENCIL_REPLACE => reference & 0xFF,
    STENCIL_INCSAT => if v == 255 { 255 } else { v + 1 },
    STENCIL_DECSAT => if v == 0 { 0 } else { v - 1 },
    STENCIL_INVERT => (255 - v) & 0xFF,
    STENCIL_INC => (v + 1) & 0xFF,
    STENCIL_DEC => (v + 255) & 0xFF,
    _ => v,
  }
}

fn blend_factor(factor: u32, src_c: f32, dst_c: f32, src_a: f32, dst_a: f32) -> f32 {
  match factor {
    BLEND_ZERO => 0.0,
    BLEND_ONE => 1.0,
    BLEND_SRCCOLOR => src_c / 255.0,
    BLEND_INVSRCCOLOR => 1.0 - src_c / 255.0,
    BLEND_SRCALPHA => src_a / 255.0,
    BLEND_INVSRCALPHA => 1.0 - src_a / 255.0,
    BLEND_DESTALPHA => dst_a / 255.0,
    BLEND_INVDESTALPHA => 1.0 - dst_a / 255.0,
    BLEND_DESTCOLOR => dst_c / 255.0,
    BLEND_INVDESTCOLOR => 1.0 - dst_c / 255.0,
    BLEND_SRCALPHASAT => {
      let v = min_f32(src_a, 255.0 - dst_a);
      v / 255.0
    }
    _ => 0.0,
  }
}

fn blend_factor_alpha(factor: u32, src_a: f32, dst_a: f32) -> f32 {
  match factor {
    BLEND_SRCCOLOR => src_a / 255.0,
    BLEND_INVSRCCOLOR => 1.0 - src_a / 255.0,
    BLEND_DESTCOLOR => dst_a / 255.0,
    BLEND_INVDESTCOLOR => 1.0 - dst_a / 255.0,
    _ => blend_factor(factor, src_a, dst_a, src_a, dst_a),
  }
}

#[allow(clippy::too_many_arguments)]
fn rasterize_screen_triangle(
  pass: &PassSetup,
  textures: &HashMap<u32, Texture>,
  color: &mut [u32],
  depth: &mut [u32],
  stencil: &mut [u32],
  va: ScreenVert, vb: ScreenVert, vc: ScreenVert,
  const_r: f32, const_g: f32, const_b: f32, const_a: f32,
  varying_color: bool,
  stats: &mut RenderStats,
) {
  let area = (vb.x - va.x) * (vc.y - va.y) - (vc.x - va.x) * (vb.y - va.y);
  if area > -1.0e-12 && area < 1.0e-12 {
    stats.triangles_rejected += 1;
    return;
  }
  let cull = pass.state.cull_mode;
  if (cull == CULL_BACK && area > 0.0) || (cull == CULL_FRONT && area < 0.0) {
    stats.triangles_culled += 1;
    return;
  }
  let (mut p0, mut p1, mut p2) = (va, vb, vc);
  if p1.y < p0.y { std::mem::swap(&mut p0, &mut p1); }
  if p2.y < p1.y { std::mem::swap(&mut p1, &mut p2); }
  if p1.y < p0.y { std::mem::swap(&mut p0, &mut p1); }

  let py_raw0 = ceil_i32(p0.y - 0.5);
  let py_raw1 = floor_i32(p2.y - 0.5);
  if py_raw1 < 0 {
    return;
  }
  let py0_n = if py_raw0 < 0 { 0 } else { py_raw0 as u32 };
  let py0 = max_n32(pass.sc_y0, py0_n);
  let py_last = min_i32(pass.sc_y1 as i32 - 1, py_raw1);
  if py_last < 0 {
    return;
  }
  let py_end = (py_last as u32) + 1;
  if py_end <= py0 {
    return;
  }

  let det = (p1.x - p0.x) * (p2.y - p0.y) - (p2.x - p0.x) * (p1.y - p0.y);
  if det > -1.0e-12 && det < 1.0e-12 {
    return;
  }
  let invdet = 1.0 / det;

  let z_dx = grad_dx(p0.z, p1.z, p2.z, p0.y, p1.y, p2.y, invdet);
  let z_dy = grad_dy(p0.z, p1.z, p2.z, p0.x, p1.x, p2.x, invdet);

  let st = &pass.state;
  let has_tex = pass.has_tex;
  let fx = pass.matfx_active;
  let dual = pass.fx_dual_active;
  let uvx = pass.fx_uv_enable;
  let rgba_target = pass.rgba_target;
  let fog_on = st.fog_enable;
  let alpha_test = st.alpha_test_enable;
  let blend_on = st.blend_enable;
  let stencil_on = st.stencil_enable;
  let ztest_on = st.ztest_enable;
  let zwrite_on = st.zwrite_enable;
  let gs_alpha = st.gs_alpha && blend_on;
  let alpha_func = st.alpha_test_func;
  let alpha_ref = st.alpha_test_ref;
  let gs_ref = st.gs_alpha_ref;
  let z_bias = st.z_bias;
  let depth_func = st.depth_func;
  let use_attrs = has_tex || fx || dual || varying_color || fog_on;
  let need_deriv = has_tex && st.texture_filter >= FILTER_MIPNEAREST;

  let mut iw_dx = 0.0; let mut iw_dy = 0.0;
  let mut uw_dx = 0.0; let mut uw_dy = 0.0;
  let mut vw_dx = 0.0; let mut vw_dy = 0.0;
  let mut rw_dx = 0.0; let mut rw_dy = 0.0;
  let mut gw_dx = 0.0; let mut gw_dy = 0.0;
  let mut bw_dx = 0.0; let mut bw_dy = 0.0;
  let mut aw_dx = 0.0; let mut aw_dy = 0.0;
  let mut fog_dx = 0.0; let mut fog_dy = 0.0;
  let mut euw_dx = 0.0; let mut euw_dy = 0.0;
  let mut evw_dx = 0.0; let mut evw_dy = 0.0;
  let mut erw_dx = 0.0; let mut erw_dy = 0.0;
  let mut egw_dx = 0.0; let mut egw_dy = 0.0;
  let mut ebw_dx = 0.0; let mut ebw_dy = 0.0;
  if use_attrs {
    iw_dx = grad_dx(p0.iw, p1.iw, p2.iw, p0.y, p1.y, p2.y, invdet);
    iw_dy = grad_dy(p0.iw, p1.iw, p2.iw, p0.x, p1.x, p2.x, invdet);
    if has_tex || fx || dual {
      uw_dx = grad_dx(p0.uw, p1.uw, p2.uw, p0.y, p1.y, p2.y, invdet);
      uw_dy = grad_dy(p0.uw, p1.uw, p2.uw, p0.x, p1.x, p2.x, invdet);
      vw_dx = grad_dx(p0.vw, p1.vw, p2.vw, p0.y, p1.y, p2.y, invdet);
      vw_dy = grad_dy(p0.vw, p1.vw, p2.vw, p0.x, p1.x, p2.x, invdet);
    }
    if varying_color {
      rw_dx = grad_dx(p0.rw, p1.rw, p2.rw, p0.y, p1.y, p2.y, invdet);
      rw_dy = grad_dy(p0.rw, p1.rw, p2.rw, p0.x, p1.x, p2.x, invdet);
      gw_dx = grad_dx(p0.gw, p1.gw, p2.gw, p0.y, p1.y, p2.y, invdet);
      gw_dy = grad_dy(p0.gw, p1.gw, p2.gw, p0.x, p1.x, p2.x, invdet);
      bw_dx = grad_dx(p0.bw, p1.bw, p2.bw, p0.y, p1.y, p2.y, invdet);
      bw_dy = grad_dy(p0.bw, p1.bw, p2.bw, p0.x, p1.x, p2.x, invdet);
      aw_dx = grad_dx(p0.aw, p1.aw, p2.aw, p0.y, p1.y, p2.y, invdet);
      aw_dy = grad_dy(p0.aw, p1.aw, p2.aw, p0.x, p1.x, p2.x, invdet);
    }
    if fog_on {
      fog_dx = grad_dx(p0.fogw, p1.fogw, p2.fogw, p0.y, p1.y, p2.y, invdet);
      fog_dy = grad_dy(p0.fogw, p1.fogw, p2.fogw, p0.x, p1.x, p2.x, invdet);
    }
    if fx {
      euw_dx = grad_dx(p0.euw, p1.euw, p2.euw, p0.y, p1.y, p2.y, invdet);
      euw_dy = grad_dy(p0.euw, p1.euw, p2.euw, p0.x, p1.x, p2.x, invdet);
      evw_dx = grad_dx(p0.evw, p1.evw, p2.evw, p0.y, p1.y, p2.y, invdet);
      evw_dy = grad_dy(p0.evw, p1.evw, p2.evw, p0.x, p1.x, p2.x, invdet);
      erw_dx = grad_dx(p0.erw, p1.erw, p2.erw, p0.y, p1.y, p2.y, invdet);
      erw_dy = grad_dy(p0.erw, p1.erw, p2.erw, p0.x, p1.x, p2.x, invdet);
      egw_dx = grad_dx(p0.egw, p1.egw, p2.egw, p0.y, p1.y, p2.y, invdet);
      egw_dy = grad_dy(p0.egw, p1.egw, p2.egw, p0.x, p1.x, p2.x, invdet);
      ebw_dx = grad_dx(p0.ebw, p1.ebw, p2.ebw, p0.y, p1.y, p2.y, invdet);
      ebw_dy = grad_dy(p0.ebw, p1.ebw, p2.ebw, p0.x, p1.x, p2.x, invdet);
    }
  }

  let (tw_f, th_f) = match textures.get(&st.texture_key) {
    Some(t) => (t.width as f32, t.height as f32),
    None => (1.0, 1.0),
  };
  let tex_filter = st.texture_filter;
  let tex_au = st.texture_address_u;
  let tex_av = st.texture_address_v;
  let tex_aniso = match textures.get(&st.texture_key) {
    Some(t) => t.anisotropy,
    None => 1,
  };
  let fog_r = pass.fog_r;
  let fog_g = pass.fog_g;
  let fog_b = pass.fog_b;
  let fx_coeff = pass.fx_coeff;
  let fx_fba = if pass.fx_fb_alpha { 0.0 } else { 1.0 };
  let has_tex_key = if st.texture_key != 0 { Some(st.texture_key) } else { None };
  let env_key = if pass.env_tex != 0 { Some(pass.env_tex) } else { None };
  let dual_key = if pass.dual_tex != 0 { Some(pass.dual_tex) } else { None };
  let tex_ref = textures.get(&st.texture_key);
  let dual_ref = textures.get(&pass.dual_tex);

  let mut total_frags = 0u32;
  let mut passed_frags = 0u32;
  let mut depth_fails = 0u32;
  let mut alpha_fails = 0u32;
  let mut stencil_fails = 0u32;
  let mut written = 0u32;
  let mut blend_count = 0u32;

  let mut py = py0;
  while py < py_end {
    let cy = py as f32 + 0.5;
    if p2.y - p0.y > 1.0e-12 {
      let x_main = p0.x + (p2.x - p0.x) * ((cy - p0.y) / (p2.y - p0.y));
      let x_other = if cy < p1.y {
        if p1.y - p0.y > 1.0e-12 {
          p0.x + (p1.x - p0.x) * ((cy - p0.y) / (p1.y - p0.y))
        } else { p1.x }
      } else if p2.y - p1.y > 1.0e-12 {
        p1.x + (p2.x - p1.x) * ((cy - p1.y) / (p2.y - p1.y))
      } else { p1.x };
      let xl = min_f32(x_main, x_other);
      let xr = max_f32(x_main, x_other);
      if xr > pass.sc_x0 as f32 && xl < pass.sc_x1 as f32 {
        let raw_first = ceil_i32(xl - 0.5);
        let raw_last = floor_i32(xr - 0.5);
        let first_n = if raw_first < 0 { 0 } else { raw_first as u32 };
        let px0 = max_n32(pass.sc_x0, first_n);
        let px_last = min_i32(pass.sc_x1 as i32 - 1, raw_last);
        if px_last >= 0 {
          let px_end = (px_last as u32) + 1;
          if px_end > px0 {
            let cx0 = px0 as f32 + 0.5;
            let bdx = cx0 - p0.x;
            let bdy = cy - p0.y;
            let mut zc = p0.z + z_dx * bdx + z_dy * bdy;
            let mut rwc = 0.0; let mut gwc = 0.0; let mut bwc = 0.0; let mut awc = 0.0;
            let mut iwc = 0.0; let mut uwc = 0.0; let mut vwc = 0.0;
            let mut fogc = 0.0;
            let mut euwc = 0.0; let mut evwc = 0.0;
            let mut erwc = 0.0; let mut egwc = 0.0; let mut ebwc = 0.0;
            if use_attrs {
              iwc = p0.iw + iw_dx * bdx + iw_dy * bdy;
              if has_tex || fx || dual {
                uwc = p0.uw + uw_dx * bdx + uw_dy * bdy;
                vwc = p0.vw + vw_dx * bdx + vw_dy * bdy;
              }
              if varying_color {
                rwc = p0.rw + rw_dx * bdx + rw_dy * bdy;
                gwc = p0.gw + gw_dx * bdx + gw_dy * bdy;
                bwc = p0.bw + bw_dx * bdx + bw_dy * bdy;
                awc = p0.aw + aw_dx * bdx + aw_dy * bdy;
              }
              if fog_on {
                fogc = p0.fogw + fog_dx * bdx + fog_dy * bdy;
              }
              if fx {
                euwc = p0.euw + euw_dx * bdx + euw_dy * bdy;
                evwc = p0.evw + evw_dx * bdx + evw_dy * bdy;
                erwc = p0.erw + erw_dx * bdx + erw_dy * bdy;
                egwc = p0.egw + egw_dx * bdx + egw_dy * bdy;
                ebwc = p0.ebw + ebw_dx * bdx + ebw_dy * bdy;
              }
            }
            let mut px = px0;
            let row_base = py * pass.width;
            while px < px_end {
              let idx = (row_base + px) as usize;
              if idx >= color.len() || idx >= depth.len() || idx >= stencil.len() {
                px += 1;
                continue;
              }
              total_frags += 1;
              let mut vr = const_r; let mut vg = const_g; let mut vb = const_b; let mut va = const_a;
              if varying_color {
                let invw_c = 1.0 / iwc;
                vr = rwc * invw_c;
                vg = gwc * invw_c;
                vb = bwc * invw_c;
                va = awc * invw_c;
              }
              let raw_u = if use_attrs { uwc / iwc } else { 0.0 };
              let raw_v = if use_attrs { vwc / iwc } else { 0.0 };
              let mut sr = vr; let mut sg = vg; let mut sb = vb; let mut sa = va;
              if has_tex {
                let invw_t = 1.0 / iwc;
                let mut mut_u = raw_u;
                let mut mut_v = raw_v;
                let mut mut_du_dx = 0.0; let mut mut_dv_dx = 0.0;
                let mut mut_du_dy = 0.0; let mut mut_dv_dy = 0.0;
                let mut mut_lod = 0.0;
                if need_deriv || tex_aniso > 1 {
                  mut_du_dx = (uw_dx - raw_u * iw_dx) * invw_t;
                  mut_dv_dx = (vw_dx - raw_v * iw_dx) * invw_t;
                  mut_du_dy = (uw_dy - raw_u * iw_dy) * invw_t;
                  mut_dv_dy = (vw_dy - raw_v * iw_dy) * invw_t;
                }
                if uvx {
                  let qt = M4::mul_vec4(pass.fx_uv_base, V4::new(mut_u, mut_v, 0.0, 1.0));
                  mut_u = qt.x; mut_v = qt.y;
                  let qdx = M4::mul_vec4(pass.fx_uv_base, V4::new(mut_du_dx, mut_dv_dx, 0.0, 0.0));
                  let qdy = M4::mul_vec4(pass.fx_uv_base, V4::new(mut_du_dy, mut_dv_dy, 0.0, 0.0));
                  mut_du_dx = qdx.x; mut_dv_dx = qdx.y;
                  mut_du_dy = qdy.x; mut_dv_dy = qdy.y;
                }
                if need_deriv {
                  mut_lod = compute_lod(mut_du_dx, mut_dv_dx, mut_du_dy, mut_dv_dy, tw_f, th_f);
                }
                let tp = if tex_aniso > 1 && (need_deriv || tex_aniso > 1) {
                  match tex_ref {
                    Some(t) => t.sample_derivs(
                      mut_u, mut_v, tex_filter, tex_au, tex_av,
                      mut_du_dx, mut_dv_dx, mut_du_dy, mut_dv_dy,
                    ),
                    None => RGBA_WHITE,
                  }
                } else {
                  sample_bound(textures, has_tex_key, mut_u, mut_v, tex_filter, tex_au, tex_av, mut_lod)
                };
                sr = vr * (rgba_r(tp) as f32) / 255.0;
                sg = vg * (rgba_g(tp) as f32) / 255.0;
                sb = vb * (rgba_b(tp) as f32) / 255.0;
                sa = va * (rgba_a(tp) as f32) / 255.0;
              }
              let out_a = sa;
              if fx {
                let invw_f = 1.0 / iwc;
                let eu = euwc * invw_f;
                let ev = evwc * invw_f;
                let er = erwc * invw_f;
                let eg = egwc * invw_f;
                let eb = ebwc * invw_f;
                let env_du_dx = (euw_dx - eu * iw_dx) * invw_f;
                let env_dv_dx = (evw_dx - ev * iw_dx) * invw_f;
                let env_du_dy = (euw_dy - eu * iw_dy) * invw_f;
                let env_dv_dy = (evw_dy - ev * iw_dy) * invw_f;
                let ep = sample_env_opt(textures, env_key, eu, ev, env_du_dx, env_dv_dx, env_du_dy, env_dv_dy);
                let pass2r = er * fx_coeff * (rgba_r(ep) as f32) / 255.0;
                let pass2g = eg * fx_coeff * (rgba_g(ep) as f32) / 255.0;
                let pass2b = eb * fx_coeff * (rgba_b(ep) as f32) / 255.0;
                let mut p1r = sr; let mut p1g = sg; let mut p1b = sb;
                let mut p2r = pass2r; let mut p2g = pass2g; let mut p2b = pass2b;
                if fog_on {
                  let vis = clamp_f32(if use_attrs { fogc / iwc } else { 1.0 }, 0.0, 1.0);
                  let inv = 1.0 - vis;
                  p1r = fog_r * inv + p1r * vis;
                  p1g = fog_g * inv + p1g * vis;
                  p1b = fog_b * inv + p1b * vis;
                  p2r = p2r * vis;
                  p2g = p2g * vis;
                  p2b = p2b * vis;
                }
                let a1 = sa / 255.0;
                let fba = max_f32(a1, fx_fba);
                sr = p1r * a1 + p2r * fba;
                sg = p1g * a1 + p2g * fba;
                sb = p1b * a1 + p2b * fba;
              } else if fog_on {
                let vis = clamp_f32(if use_attrs { fogc / iwc } else { 1.0 }, 0.0, 1.0);
                let inv = 1.0 - vis;
                sr = fog_r * inv + sr * vis;
                sg = fog_g * inv + sg * vis;
                sb = fog_b * inv + sb * vis;
              }
              if dual {
                let invw_d = 1.0 / iwc;
                let raw_du = uwc * invw_d;
                let raw_dv = vwc * invw_d;
                let mut mut_ddu = raw_du; let mut mut_ddv = raw_dv;
                if uvx {
                  let qd = M4::mul_vec4(pass.fx_uv_dual, V4::new(raw_du, raw_dv, 0.0, 1.0));
                  mut_ddu = qd.x; mut_ddv = qd.y;
                }
                let dc = match dual_ref {
                  Some(t) => t.sample(mut_ddu, mut_ddv, t.filter, t.address_u, t.address_v, 0.0),
                  None => RGBA_WHITE,
                };
                let dcr = rgba_r(dc) as f32; let dcg = rgba_g(dc) as f32;
                let dcb = rgba_b(dc) as f32; let dca = rgba_a(dc) as f32;
                let base_a = clamp_u8_f32(out_a) as f32;
                let sfr = blend_factor(pass.dual_src_blend, dcr, sr, dca, base_a);
                let sfg = blend_factor(pass.dual_src_blend, dcg, sg, dca, base_a);
                let sfb = blend_factor(pass.dual_src_blend, dcb, sb, dca, base_a);
                let dfr = blend_factor(pass.dual_dst_blend, dcr, sr, dca, base_a);
                let dfg = blend_factor(pass.dual_dst_blend, dcg, sg, dca, base_a);
                let dfb = blend_factor(pass.dual_dst_blend, dcb, sb, dca, base_a);
                sr = clamp_f32(dcr * sfr + sr * dfr, 0.0, 255.0);
                sg = clamp_f32(dcg * sfg + sg * dfg, 0.0, 255.0);
                sb = clamp_f32(dcb * sfb + sb * dfb, 0.0, 255.0);
              }
              let a8 = clamp_u8_f32(out_a);
              let mut done = false;
              if alpha_test && !gs_alpha {
                let pass_a = if alpha_func == ALPHA_GREATEREQUAL {
                  a8 >= alpha_ref
                } else if alpha_func == ALPHA_LESS {
                  a8 < alpha_ref
                } else { true };
                if !pass_a {
                  alpha_fails += 1;
                  done = true;
                }
              }
              let mut st_old = 0u32;
              if !done && stencil_on {
                st_old = stencil[idx] & 0xFF;
                let st_pass = stencil_test(st_old, st.stencil_ref, st.stencil_mask, st.stencil_func);
                if !st_pass {
                  stencil_fails += 1;
                  let nv = stencil_apply(st_old, st.stencil_fail, st.stencil_ref);
                  let merged = (st_old & ((st.stencil_write_mask & 0xFF) ^ 0xFF))
                    | (nv & st.stencil_write_mask);
                  if merged != st_old {
                    stencil[idx] = merged & 0xFF;
                  }
                  done = true;
                }
              }
              let mut zq = 0u32;
              if !done {
                let z_eff = clamp_f32(if z_bias != 0.0 { zc + z_bias } else { zc }, 0.0, 1.0);
                zq = (z_eff * 16777215.0) as u32;
                let old_z = depth[idx];
                let zpass = if !ztest_on { true } else { depth_compare(old_z, zq, depth_func) };
                if !zpass {
                  depth_fails += 1;
                  if stencil_on {
                    let nv = stencil_apply(st_old, st.stencil_zfail, st.stencil_ref);
                    let keep_mask = (st.stencil_write_mask & 0xFF) ^ 0xFF;
                    let merged = (st_old & keep_mask) | (nv & st.stencil_write_mask);
                    if merged != st_old {
                      stencil[idx] = merged & 0xFF;
                    }
                  }
                  done = true;
                }
              }
              if !done {
                passed_frags += 1;
                let r8 = clamp_u8_f32(sr);
                let g8 = clamp_u8_f32(sg);
                let b8 = clamp_u8_f32(sb);
                let mut mut_out = if rgba_target {
                  rgba(r8, g8, b8, a8)
                } else {
                  pack_rgb888(r8, g8, b8)
                };
                if blend_on {
                  let dst = color[idx];
                  let (mut_dr, mut_dg, mut_db, mut_da) = if rgba_target {
                    (rgba_r(dst) as f32, rgba_g(dst) as f32, rgba_b(dst) as f32, rgba_a(dst) as f32)
                  } else {
                    (((dst >> 16) & 0xFF) as f32, ((dst >> 8) & 0xFF) as f32,
                     (dst & 0xFF) as f32, 255.0)
                  };
                  let dr = mut_dr; let dg = mut_dg; let db = mut_db; let da = mut_da;
                  let af = a8 as f32;
                  let sf_r = blend_factor(st.src_blend, r8 as f32, dr, af, da);
                  let sf_g = blend_factor(st.src_blend, g8 as f32, dg, af, da);
                  let sf_b = blend_factor(st.src_blend, b8 as f32, db, af, da);
                  let df_r = blend_factor(st.dest_blend, r8 as f32, dr, af, da);
                  let df_g = blend_factor(st.dest_blend, g8 as f32, dg, af, da);
                  let df_b = blend_factor(st.dest_blend, b8 as f32, db, af, da);
                  let br = clamp_u8_f32((r8 as f32) * sf_r + dr * df_r);
                  let bg = clamp_u8_f32((g8 as f32) * sf_g + dg * df_g);
                  let bb = clamp_u8_f32((b8 as f32) * sf_b + db * df_b);
                  if rgba_target {
                    let sf_a = blend_factor_alpha(st.src_blend, af, da);
                    let df_a = blend_factor_alpha(st.dest_blend, af, da);
                    let ba = clamp_u8_f32(af * sf_a + da * df_a);
                    mut_out = rgba(br, bg, bb, ba);
                  } else {
                    mut_out = pack_rgb888(br, bg, bb);
                  }
                  blend_count += 1;
                }
                color[idx] = mut_out;
                written += 1;
                let gs_suppress = gs_alpha && a8 < gs_ref;
                if zwrite_on && !gs_suppress {
                  depth[idx] = zq;
                }
                if stencil_on {
                  let nv = stencil_apply(st_old, st.stencil_pass, st.stencil_ref);
                  let keep_mask = (st.stencil_write_mask & 0xFF) ^ 0xFF;
                  let merged = (st_old & keep_mask) | (nv & st.stencil_write_mask);
                  if merged != st_old {
                    stencil[idx] = merged & 0xFF;
                  }
                }
              }
              if use_attrs {
                zc += z_dx;
                iwc += iw_dx;
                if has_tex || fx {
                  uwc += uw_dx;
                  vwc += vw_dx;
                }
                if varying_color {
                  rwc += rw_dx;
                  gwc += gw_dx;
                  bwc += bw_dx;
                  awc += aw_dx;
                }
                if fog_on {
                  fogc += fog_dx;
                }
                if fx {
                  euwc += euw_dx;
                  evwc += evw_dx;
                  erwc += erw_dx;
                  egwc += egw_dx;
                  ebwc += ebw_dx;
                }
              } else {
                zc += z_dx;
              }
              px += 1;
            }
          }
        }
      }
    }
    py += 1;
  }
  stats.fragments += total_frags;
  stats.fragments_passed += passed_frags;
  stats.fragments_depth_failed += depth_fails;
  stats.fragments_alpha_failed += alpha_fails;
  stats.fragments_stencil_failed += stencil_fails;
  stats.pixels_written += written;
  stats.blend_fragments += blend_count;
}

fn skin_vertex(v: Vertex, skin: &Skin) -> Vertex {
  let nb = skin.bones.len();
  if nb == 0 {
    return v;
  }
  let mut p = V3::zero();
  let mut n = V3::zero();
  let mut total = 0.0f32;
  for k in 0..4 {
    let w8 = (v.skin_weights >> (k * 8)) & 0xFF;
    if w8 != 0 {
      let bi = ((v.skin_indices >> (k * 8)) & 0xFF) as usize;
      if bi < nb {
        let w = (w8 as f32) / 255.0;
        let bone = skin.bones[bi];
        p = V3::add(p, V3::scale(M4::mul_vec3(bone, v.pos), w));
        n = V3::add(n, V3::scale(M4::mul_dir(bone, v.normal), w));
        total += w;
      }
    }
  }
  if total == 0.0 {
    return v;
  }
  Vertex {
    pos: p,
    normal: n,
    color: v.color,
    u: v.u, v: v.v, u2: v.u2, v2: v.v2,
    skin_weights: v.skin_weights, skin_indices: v.skin_indices,
  }
}

fn clip_vertex_plane_in(c: &ClipVertex, plane: u32) -> bool {
  plane_dist(c, plane) >= 0.0
}

#[allow(clippy::too_many_arguments)]
fn draw_into_setup_triangle(
  pass: &PassSetup,
  textures: &HashMap<u32, Texture>,
  color: &mut [u32], depth: &mut [u32], stencil: &mut [u32],
  c0: ClipVertex, c1: ClipVertex, c2: ClipVertex,
  const_r: f32, const_g: f32, const_b: f32, const_a: f32,
  varying_color: bool,
  stats: &mut RenderStats,
) {
  let mut all_in = true;
  let mut reject = false;
  for planes in 0..6 {
    let i0 = clip_vertex_plane_in(&c0, planes);
    let i1 = clip_vertex_plane_in(&c1, planes);
    let i2 = clip_vertex_plane_in(&c2, planes);
    if !i0 || !i1 || !i2 {
      all_in = false;
      if !i0 && !i1 && !i2 {
        reject = true;
      }
    }
  }
  if reject {
    return;
  }
  if all_in {
    let s0 = project_clip(c0, pass.vp_x_f, pass.vp_y_f, pass.vp_w_f, pass.vp_h_f);
    let s1 = project_clip(c1, pass.vp_x_f, pass.vp_y_f, pass.vp_w_f, pass.vp_h_f);
    let s2 = project_clip(c2, pass.vp_x_f, pass.vp_y_f, pass.vp_w_f, pass.vp_h_f);
    rasterize_screen_triangle(pass, textures, color, depth, stencil, s0, s1, s2,
      const_r, const_g, const_b, const_a, varying_color, stats);
    return;
  }
  let mut poly = vec![c0, c1, c2];
  for plane in 0..6 {
    poly = clip_poly_plane(&poly, plane);
    if poly.len() < 3 {
      return;
    }
  }
  let n = poly.len();
  let s0 = project_clip(poly[0], pass.vp_x_f, pass.vp_y_f, pass.vp_w_f, pass.vp_h_f);
  let mut k = 1;
  while k + 1 < n {
    let s1 = project_clip(poly[k], pass.vp_x_f, pass.vp_y_f, pass.vp_w_f, pass.vp_h_f);
    let s2 = project_clip(poly[k + 1], pass.vp_x_f, pass.vp_y_f, pass.vp_w_f, pass.vp_h_f);
    rasterize_screen_triangle(pass, textures, color, depth, stencil, s0, s1, s2,
      const_r, const_g, const_b, const_a, varying_color, stats);
    k += 1;
  }
}

fn render_copy_matfx(m: &MatFX) -> MatFX {
  m.clone()
}

#[allow(clippy::too_many_arguments)]
fn draw_geometry_into(
  state: &RenderState,
  camera: &Camera,
  width: u32, height: u32,
  vp_x: u32, vp_y: u32, vp_w: u32, vp_h: u32,
  scissor_x: u32, scissor_y: u32, scissor_w: u32, scissor_h: u32,
  target_rgba: bool,
  mesh: &Mesh,
  world: M4,
  lights: &LightSet,
  pass_filter: u32,
  pipeline: u32,
  skin: &Skin,
  matfx: &MatFX,
  textures: &HashMap<u32, Texture>,
  color: &mut [u32], depth: &mut [u32], stencil: &mut [u32],
  stats: &mut RenderStats,
) {
  let sc_x0 = min_n32(scissor_x, width);
  let sc_y0 = min_n32(scissor_y, height);
  let sc_x1 = min_n32(scissor_x + scissor_w, width);
  let sc_y1 = min_n32(scissor_y + scissor_h, height);
  if sc_x1 <= sc_x0 || sc_y1 <= sc_y0 {
    return;
  }
  let mvp = M4::mul(camera.proj, M4::mul(camera.view, world));
  let eye = camera.eye();
  let nverts = mesh.vertices.len() as u32;
  let ntris = mesh.triangles.len() as u32;
  let nmats = mesh.materials.len() as u32;
  if ntris == 0 || nverts == 0 {
    return;
  }
  let flags = mesh.flags;
  let mut geom_vertex_alpha = false;
  if (flags & GEOM_PRELIT) != 0 {
    for v in &mesh.vertices {
      if rgba_a(v.color) != 255 {
        geom_vertex_alpha = true;
        break;
      }
    }
  }
  let nbatches = if nmats == 0 { 1 } else { nmats };
  for bi in 0..nbatches {
    let white_mat: Material;
    let mat: &Material = if nmats == 0 {
      white_mat = Material {
        color: RGBA_WHITE, ambient: 1.0, specular: 1.0, diffuse: 1.0,
        tex: 0, env_tex: 0, matfx: None, pipeline_override: None,
      };
      &white_mat
    } else {
      &mesh.materials[bi as usize]
    };
    let mat_a8 = rgba_a(mat.color);
    let mut local = state.clone();
    let mat_tex = textures.get(&mat.tex);
    let new_tex_alpha = match mat.tex != 0 {
      true => mat_tex.map(|t| t.has_alpha).unwrap_or(false),
      false => false,
    };
    if new_tex_alpha != local.texture_alpha {
      local.texture_alpha = new_tex_alpha;
      if !local.vertex_alpha {
        local.blend_enable = new_tex_alpha;
        local.alpha_test_enable = new_tex_alpha;
      }
    }
    if mat.tex != 0 {
      if let Some(t) = mat_tex {
        local.texture_key = mat.tex;
        local.texture_filter = t.filter;
        local.texture_address_u = t.address_u;
        local.texture_address_v = t.address_v;
      } else {
        local.texture_key = mat.tex;
      }
    } else {
      local.texture_key = 0;
    }
    let vertex_alpha_val = geom_vertex_alpha || mat_a8 != 255;
    if vertex_alpha_val != local.vertex_alpha {
      if !local.texture_alpha {
        local.blend_enable = vertex_alpha_val;
        local.alpha_test_enable = vertex_alpha_val;
      }
      local.vertex_alpha = vertex_alpha_val;
    }
    if pass_filter == PASS_BLEND {
      local.zwrite_enable = false;
    }
    let has_tex = local.texture_key != 0;
    let eff_kind = match mat.pipeline_override {
      Some(k) => k,
      None => pipeline,
    };
    let has_mfx_override = mat.matfx.is_some();
    let eff_mfx = match &mat.matfx {
      Some(m) => render_copy_matfx(m),
      None => render_copy_matfx(matfx),
    };
    let fx_tex = if eff_mfx.env_tex != 0 { eff_mfx.env_tex } else { mat.env_tex };
    let mfx_gate = eff_kind == PIPELINE_MATFX
      || (eff_kind == PIPELINE_SKIN && has_mfx_override);
    let fx_active = mfx_gate && fx_tex != 0 && eff_mfx.coefficient != 0.0;
    let dual_active = mfx_gate && eff_mfx.dual_tex != 0;
    let uv_enable = mfx_gate && eff_mfx.uv_transform;
    let skin_active = (pipeline == PIPELINE_SKIN || eff_kind == PIPELINE_SKIN)
      && !skin.bones.is_empty();
    let fog_col = local.fog_color;
    let pass = PassSetup {
      state: local,
      width, height,
      vp_x_f: vp_x as f32, vp_y_f: vp_y as f32,
      vp_w_f: vp_w as f32, vp_h_f: vp_h as f32,
      sc_x0, sc_y0, sc_x1, sc_y1,
      has_tex,
      rgba_target: target_rgba,
      matfx_active: fx_active,
      fx_coeff: eff_mfx.coefficient,
      fx_fb_alpha: eff_mfx.fb_alpha,
      env_tex: fx_tex,
      fx_dual_active: dual_active,
      dual_tex: eff_mfx.dual_tex,
      dual_src_blend: eff_mfx.dual_src_blend,
      dual_dst_blend: eff_mfx.dual_dst_blend,
      fx_uv_enable: uv_enable,
      fx_uv_base: eff_mfx.uv_base,
      fx_uv_dual: eff_mfx.uv_dual,
      fog_r: rgba_r(fog_col) as f32,
      fog_g: rgba_g(fog_col) as f32,
      fog_b: rgba_b(fog_col) as f32,
    };
    let tex_kind = textures.get(&mat.tex).map(|t| t.alpha_kind).unwrap_or(0);
    let matfx_use_col = eff_mfx.use_mat_color;
    let matfx_env_color = eff_mfx.env_color;
    let matfx_apply_light = eff_mfx.apply_light;
    let env_matrix = eff_mfx.env_matrix;
    let flat_mode = state.shade_mode == SHADE_FLAT;

    for ti in 0..ntris {
      let tri = mesh.triangles[ti as usize];
      let in_batch = if nmats <= 1 { true } else { tri.mat == bi };
      if in_batch && tri.a < nverts && tri.b < nverts && tri.c < nverts {
        let va = mesh.vertices[tri.a as usize];
        let vb = mesh.vertices[tri.b as usize];
        let vc = mesh.vertices[tri.c as usize];
        let mut tri_blend = mat_a8 < 250 || tex_kind == 2;
        if (flags & GEOM_PRELIT) != 0 && !tri_blend {
          if rgba_a(va.color) < 250 || rgba_a(vb.color) < 250 || rgba_a(vc.color) < 250 {
            tri_blend = true;
          }
        }
        let pass_ok = pass_filter == PASS_ALL
          || (pass_filter == PASS_OPAQUE && !tri_blend)
          || (pass_filter == PASS_BLEND && tri_blend);
        if pass_ok {
          stats.triangles += 1;
          let mut sa = va;
          let mut sb = vb;
          let mut sc = vc;
          if skin_active {
            sa = skin_vertex(va, skin);
            sb = skin_vertex(vb, skin);
            sc = skin_vertex(vc, skin);
          }
          let wp0 = M4::mul_vec3(world, sa.pos);
          let wp1 = M4::mul_vec3(world, sb.pos);
          let wp2 = M4::mul_vec3(world, sc.pos);
          let face_n_raw = V3::cross(V3::sub(wp1, wp0), V3::sub(wp2, wp0));
          let face_n = V3::normalize(face_n_raw);
          let n0 = if (flags & GEOM_NORMALS) != 0 { V3::normalize(M4::mul_dir(world, sa.normal)) } else { face_n };
          let n1 = if (flags & GEOM_NORMALS) != 0 { V3::normalize(M4::mul_dir(world, sb.normal)) } else { face_n };
          let n2 = if (flags & GEOM_NORMALS) != 0 { V3::normalize(M4::mul_dir(world, sc.normal)) } else { face_n };
          let sh_flat = if flat_mode {
            shade_vertex(&pass.state, flags, mat, &sa, wp0, face_n, lights, eye)
          } else {
            shade_vertex(&pass.state, flags, mat, &sa, wp0, n0, lights, eye)
          };
          let sh0 = sh_flat;
          let sh1 = if flat_mode { sh_flat } else { shade_vertex(&pass.state, flags, mat, &sb, wp1, n1, lights, eye) };
          let sh2 = if flat_mode { sh_flat } else { shade_vertex(&pass.state, flags, mat, &sc, wp2, n2, lights, eye) };
          let mut cr = 0.0; let mut cg = 0.0; let mut cb = 0.0; let mut ca = 0.0;
          let mut varying_color = false;
          let mut sr0 = sh0.r; let mut sg0 = sh0.g; let mut sb0 = sh0.b; let mut sa0 = sh0.a;
          let mut sr1 = sh1.r; let mut sg1 = sh1.g; let mut sb1 = sh1.b; let mut sa1 = sh1.a;
          let mut sr2 = sh2.r; let mut sg2 = sh2.g; let mut sb2 = sh2.b; let mut sa2 = sh2.a;
          if flat_mode {
            let b0 = clamp_u8_f32(sh0.r);
            let b1 = clamp_u8_f32(sh0.g);
            let b2 = clamp_u8_f32(sh0.b);
            let b3 = clamp_u8_f32(sh0.a);
            cr = b0 as f32; cg = b1 as f32; cb = b2 as f32; ca = b3 as f32;
            sr0 = cr; sg0 = cg; sb0 = cb; sa0 = ca;
            sr1 = cr; sg1 = cg; sb1 = cb; sa1 = ca;
            sr2 = cr; sg2 = cg; sb2 = cb; sa2 = ca;
          } else {
            let r0 = clamp_u8_f32(sh0.r); let g0 = clamp_u8_f32(sh0.g);
            let b0 = clamp_u8_f32(sh0.b); let a0 = clamp_u8_f32(sh0.a);
            let r1 = clamp_u8_f32(sh1.r); let g1 = clamp_u8_f32(sh1.g);
            let b1 = clamp_u8_f32(sh1.b); let a1 = clamp_u8_f32(sh1.a);
            let r2 = clamp_u8_f32(sh2.r); let g2 = clamp_u8_f32(sh2.g);
            let b2 = clamp_u8_f32(sh2.b); let a2 = clamp_u8_f32(sh2.a);
            if r0 == r1 && r0 == r2 && g0 == g1 && g0 == g2
              && b0 == b1 && b0 == b2 && a0 == a1 && a0 == a2
            {
              cr = r0 as f32; cg = g0 as f32; cb = b0 as f32; ca = a0 as f32;
            } else {
              varying_color = true;
            }
          }
          let cp0 = M4::mul_vec4(mvp, V4::new(sa.pos.x, sa.pos.y, sa.pos.z, 1.0));
          let cp1 = M4::mul_vec4(mvp, V4::new(sb.pos.x, sb.pos.y, sb.pos.z, 1.0));
          let cp2 = M4::mul_vec4(mvp, V4::new(sc.pos.x, sc.pos.y, sc.pos.z, 1.0));
          let fog0 = fog_visibility(&pass.state, cp0.w);
          let fog1 = fog_visibility(&pass.state, cp1.w);
          let fog2 = fog_visibility(&pass.state, cp2.w);
          let (mut eu0, mut ev0) = (0.0, 0.0);
          let (mut eu1, mut ev1) = (0.0, 0.0);
          let (mut eu2, mut ev2) = (0.0, 0.0);
          let (mut er0, mut eg0, mut eb0) = (0.0, 0.0, 0.0);
          let (mut er1, mut eg1, mut eb1) = (0.0, 0.0, 0.0);
          let (mut er2, mut eg2, mut eb2) = (0.0, 0.0, 0.0);
          if fx_active {
            let envcol = if matfx_use_col { mat.color } else { matfx_env_color };
            let clampmin = if matfx_apply_light { 0.0 } else { 255.0 };
            let ecr = rgba_r(envcol) as f32;
            let ecg = rgba_g(envcol) as f32;
            let ecb = rgba_b(envcol) as f32;
            let e0 = M4::mul_vec4(env_matrix, V4::new(n0.x, n0.y, n0.z, 1.0));
            let e1 = M4::mul_vec4(env_matrix, V4::new(n1.x, n1.y, n1.z, 1.0));
            let e2 = M4::mul_vec4(env_matrix, V4::new(n2.x, n2.y, n2.z, 1.0));
            eu0 = e0.x; ev0 = e0.y; eu1 = e1.x; ev1 = e1.y; eu2 = e2.x; ev2 = e2.y;
            er0 = max_f32(sh0.pr, clampmin) * ecr / 255.0;
            eg0 = max_f32(sh0.pg, clampmin) * ecg / 255.0;
            eb0 = max_f32(sh0.pb, clampmin) * ecb / 255.0;
            er1 = max_f32(sh1.pr, clampmin) * ecr / 255.0;
            eg1 = max_f32(sh1.pg, clampmin) * ecg / 255.0;
            eb1 = max_f32(sh1.pb, clampmin) * ecb / 255.0;
            er2 = max_f32(sh2.pr, clampmin) * ecr / 255.0;
            eg2 = max_f32(sh2.pg, clampmin) * ecg / 255.0;
            eb2 = max_f32(sh2.pb, clampmin) * ecb / 255.0;
          }
          let cv0 = ClipVertex {
            clip: cp0, u: sa.u, v: sa.v,
            r: sr0, g: sg0, b: sb0, a: sa0, fog: fog0,
            eu: eu0, ev: ev0, er: er0, eg: eg0, eb: eb0,
          };
          let cv1 = ClipVertex {
            clip: cp1, u: sb.u, v: sb.v,
            r: sr1, g: sg1, b: sb1, a: sa1, fog: fog1,
            eu: eu1, ev: ev1, er: er1, eg: eg1, eb: eb1,
          };
          let cv2 = ClipVertex {
            clip: cp2, u: sc.u, v: sc.v,
            r: sr2, g: sg2, b: sb2, a: sa2, fog: fog2,
            eu: eu2, ev: ev2, er: er2, eg: eg2, eb: eb2,
          };
          let allin = clip_vertex_plane_in(&cv0, 0) && clip_vertex_plane_in(&cv0, 1)
            && clip_vertex_plane_in(&cv0, 2) && clip_vertex_plane_in(&cv0, 3)
            && clip_vertex_plane_in(&cv0, 4) && clip_vertex_plane_in(&cv0, 5)
            && clip_vertex_plane_in(&cv1, 0) && clip_vertex_plane_in(&cv1, 1)
            && clip_vertex_plane_in(&cv1, 2) && clip_vertex_plane_in(&cv1, 3)
            && clip_vertex_plane_in(&cv1, 4) && clip_vertex_plane_in(&cv1, 5)
            && clip_vertex_plane_in(&cv2, 0) && clip_vertex_plane_in(&cv2, 1)
            && clip_vertex_plane_in(&cv2, 2) && clip_vertex_plane_in(&cv2, 3)
            && clip_vertex_plane_in(&cv2, 4) && clip_vertex_plane_in(&cv2, 5);
          if allin {
            let s0 = project_clip(cv0, pass.vp_x_f, pass.vp_y_f, pass.vp_w_f, pass.vp_h_f);
            let s1 = project_clip(cv1, pass.vp_x_f, pass.vp_y_f, pass.vp_w_f, pass.vp_h_f);
            let s2 = project_clip(cv2, pass.vp_x_f, pass.vp_y_f, pass.vp_w_f, pass.vp_h_f);
            rasterize_screen_triangle(&pass, textures, color, depth, stencil, s0, s1, s2,
              cr, cg, cb, ca, varying_color, stats);
          } else {
            stats.triangles_clipped += 1;
            draw_into_setup_triangle(&pass, textures, color, depth, stencil,
              cv0, cv1, cv2, cr, cg, cb, ca, varying_color, stats);
          }
        }
      }
    }
  }
}

fn screen_vert_from_tri(v: &ScreenTriVertex) -> ScreenVert {
  ScreenVert {
    x: v.x, y: v.y, z: v.z, iw: 1.0,
    uw: v.u, vw: v.v,
    rw: rgba_r(v.color) as f32,
    gw: rgba_g(v.color) as f32,
    bw: rgba_b(v.color) as f32,
    aw: rgba_a(v.color) as f32,
    fogw: v.fog,
    euw: 0.0, evw: 0.0, erw: 0.0, egw: 0.0, ebw: 0.0,
  }
}

#[derive(Clone, Copy, Debug)]
struct ScreenTriVertex {
  x: f32, y: f32, z: f32,
  color: u32,
  u: f32, v: f32,
  fog: f32,
}

fn make_screen_pass(
  state: RenderState,
  width: u32, height: u32,
  vp_x: u32, vp_y: u32, vp_w: u32, vp_h: u32,
  scissor_x: u32, scissor_y: u32, scissor_w: u32, scissor_h: u32,
  target_rgba: bool,
) -> PassSetup {
  let sc_x0 = min_n32(scissor_x, width);
  let sc_y0 = min_n32(scissor_y, height);
  let sc_x1 = min_n32(scissor_x + scissor_w, width);
  let sc_y1 = min_n32(scissor_y + scissor_h, height);
  let has_tex = state.texture_key != 0;
  let fc = state.fog_color;
  PassSetup {
    state,
    width, height,
    vp_x_f: vp_x as f32, vp_y_f: vp_y as f32, vp_w_f: vp_w as f32, vp_h_f: vp_h as f32,
    sc_x0, sc_y0, sc_x1, sc_y1,
    has_tex,
    rgba_target: target_rgba,
    matfx_active: false,
    fx_coeff: 0.0,
    fx_fb_alpha: true,
    env_tex: 0,
    fx_dual_active: false,
    dual_tex: 0,
    dual_src_blend: BLEND_SRCALPHA,
    dual_dst_blend: BLEND_INVSRCALPHA,
    fx_uv_enable: false,
    fx_uv_base: ident_m4(),
    fx_uv_dual: ident_m4(),
    fog_r: rgba_r(fc) as f32,
    fog_g: rgba_g(fc) as f32,
    fog_b: rgba_b(fc) as f32,
  }
}

// ---------------------------------------------------------------------------
// Native renderer session
// ---------------------------------------------------------------------------

fn read_m4(words: &[u32], off: usize) -> M4 {
  let f = |i: usize| f32::from_bits(words[off + i]);
  M4 {
    c0: V4::new(f(0), f(1), f(2), f(3)),
    c1: V4::new(f(4), f(5), f(6), f(7)),
    c2: V4::new(f(8), f(9), f(10), f(11)),
    c3: V4::new(f(12), f(13), f(14), f(15)),
  }
}

fn words_to_v3(words: &[u32], off: usize) -> V3 {
  V3 {
    x: f32::from_bits(words[off]),
    y: f32::from_bits(words[off + 1]),
    z: f32::from_bits(words[off + 2]),
  }
}

struct Renderer {
  width: u32,
  height: u32,
  state: RenderState,
  camera: Camera,
  active: bool,
  target_rgba: bool,
  vp_x: u32, vp_y: u32, vp_w: u32, vp_h: u32,
  sc_x: u32, sc_y: u32, sc_w: u32, sc_h: u32,
  color: Vec<u32>,
  depth: Vec<u32>,
  stencil: Vec<u32>,
  textures: HashMap<u32, Texture>,
  meshes: HashMap<u32, Mesh>,
  pending_lights: LightSet,
  pending_skin: Skin,
  pending_matfx: MatFX,
  stats: RenderStats,
}

impl Renderer {
  fn new(width: u32, height: u32) -> Renderer {
    let n = (width as usize).saturating_mul(height as usize);
    Renderer {
      width, height,
      state: RenderState::new(),
      camera: Camera::new(width, height),
      active: false,
      target_rgba: false,
      vp_x: 0, vp_y: 0, vp_w: width, vp_h: height,
      sc_x: 0, sc_y: 0, sc_w: width, sc_h: height,
      color: vec![0; n],
      depth: vec![0; n],
      stencil: vec![0; n],
      textures: HashMap::new(),
      meshes: HashMap::new(),
      pending_lights: LightSet::default(),
      pending_skin: Skin { bones: Vec::new() },
      pending_matfx: matfx_none(),
      stats: RenderStats::default(),
    }
  }

  fn begin_camera_window(
    &mut self,
    vx: u32, vy: u32, vw: u32, vh: u32,
    sx: u32, sy: u32, sw: u32, sh: u32,
    fog_start: f32, fog_end: f32,
  ) {
    self.active = true;
    self.vp_x = vx; self.vp_y = vy; self.vp_w = vw; self.vp_h = vh;
    self.sc_x = sx; self.sc_y = sy; self.sc_w = sw; self.sc_h = sh;
    self.camera.viewport_x = vx; self.camera.viewport_y = vy;
    self.camera.viewport_w = vw; self.camera.viewport_h = vh;
    self.camera.scissor_x = sx; self.camera.scissor_y = sy;
    self.camera.scissor_w = sw; self.camera.scissor_h = sh;
    self.state.fog_start = fog_start;
    self.state.fog_end = fog_end;
  }

  fn clear(&mut self, color_rgba: u32, mode: u32) {
    let sx0 = min_n32(self.sc_x, self.width);
    let sy0 = min_n32(self.sc_y, self.height);
    let sx1 = min_n32(self.sc_x + self.sc_w, self.width);
    let sy1 = min_n32(self.sc_y + self.sc_h, self.height);
    if sx1 <= sx0 || sy1 <= sy0 {
      return;
    }
    let cw = sx1 - sx0;
    let cc = if self.target_rgba { color_rgba } else { rgba_to_rgb888(color_rgba) };
    for y in sy0..sy1 {
      let base = (y * self.width + sx0) as usize;
      let end = base + cw as usize;
      if (mode & CLEAR_IMAGE) != 0 {
        self.color[base..end].fill(cc);
      }
      if (mode & CLEAR_Z) != 0 {
        self.depth[base..end].fill(0xFFFF_FFFF);
      }
      if (mode & CLEAR_STENCIL) != 0 {
        self.stencil[base..end].fill(0);
      }
    }
  }

  fn bind_texture_key(&mut self, key: u32) {
    if key == 0 {
      self.state.bind_texture_meta(0, false, self.state.texture_filter,
        self.state.texture_address_u, self.state.texture_address_v);
    } else if let Some(t) = self.textures.get(&key) {
      let has_alpha = t.has_alpha;
      let filter = t.filter;
      let au = t.address_u;
      let av = t.address_v;
      self.state.bind_texture_meta(key, has_alpha, filter, au, av);
    } else {
      self.state.texture_key = key;
    }
  }

  fn upload_mesh_packed(&mut self, key: u32, words: &[u32]) -> Result<(), u32> {
    if words.len() < 4 {
      return Err(1);
    }
    let flags = words[0];
    let nverts = words[1] as usize;
    let ntris = words[2] as usize;
    let nmats = words[3] as usize;
    let need = 4usize
      .checked_add(nverts.checked_mul(13).ok_or(1u32)?).ok_or(1u32)?
      .checked_add(ntris.checked_mul(4).ok_or(1u32)?).ok_or(1u32)?
      .checked_add(nmats.checked_mul(68).ok_or(1u32)?).ok_or(1u32)?;
    if words.len() < need {
      return Err(1);
    }
    let mut off = 4usize;
    let mut vertices = Vec::with_capacity(nverts);
    for _ in 0..nverts {
      let pos = V3 {
        x: f32::from_bits(words[off]),
        y: f32::from_bits(words[off + 1]),
        z: f32::from_bits(words[off + 2]),
      };
      let normal = V3 {
        x: f32::from_bits(words[off + 3]),
        y: f32::from_bits(words[off + 4]),
        z: f32::from_bits(words[off + 5]),
      };
      vertices.push(Vertex {
        pos, normal,
        color: words[off + 6],
        u: f32::from_bits(words[off + 7]),
        v: f32::from_bits(words[off + 8]),
        u2: f32::from_bits(words[off + 9]),
        v2: f32::from_bits(words[off + 10]),
        skin_weights: words[off + 11],
        skin_indices: words[off + 12],
      });
      off += 13;
    }
    let mut triangles = Vec::with_capacity(ntris);
    for _ in 0..ntris {
      triangles.push(Tri {
        a: words[off], b: words[off + 1], c: words[off + 2], mat: words[off + 3],
      });
      off += 4;
    }
    let mut materials = Vec::with_capacity(nmats);
    for _ in 0..nmats {
      let m = &words[off..off + 68];
      let matfx = if m[9] != 0 {
        Some(MatFX {
          env_tex: m[10],
          env_color: m[11],
          coefficient: f32::from_bits(m[12]),
          fb_alpha: m[13] != 0,
          apply_light: m[14] != 0,
          use_mat_color: m[15] != 0,
          env_matrix: read_m4(m, 16),
          dual_tex: m[32],
          dual_src_blend: m[33],
          dual_dst_blend: m[34],
          uv_transform: m[35] != 0,
          uv_base: read_m4(m, 36),
          uv_dual: read_m4(m, 52),
        })
      } else { None };
      materials.push(Material {
        color: m[0],
        ambient: f32::from_bits(m[1]),
        specular: f32::from_bits(m[2]),
        diffuse: f32::from_bits(m[3]),
        tex: m[5],
        env_tex: m[6],
        matfx,
        pipeline_override: if m[7] != 0 { Some(m[8]) } else { None },
      });
      off += 68;
    }
    self.meshes.insert(key, Mesh { flags, vertices, triangles, materials });
    Ok(())
  }

  fn upload_lights_packed(&mut self, words: &[u32]) -> Result<(), u32> {
    if words.len() < 4 {
      return Err(1);
    }
    let ambient = V3 {
      x: f32::from_bits(words[0]),
      y: f32::from_bits(words[1]),
      z: f32::from_bits(words[2]),
    };
    let count = words[3] as usize;
    if words.len() < 4 + count * 12 {
      return Err(1);
    }
    let mut lights = Vec::with_capacity(count);
    let mut off = 4usize;
    for _ in 0..count {
      lights.push(Light {
        kind: words[off],
        position: words_to_v3(words, off + 1),
        direction: words_to_v3(words, off + 4),
        color: words_to_v3(words, off + 7),
        radius: f32::from_bits(words[off + 10]),
        minus_cos_angle: f32::from_bits(words[off + 11]),
      });
      off += 12;
    }
    self.pending_lights = LightSet { ambient, lights };
    Ok(())
  }

  fn upload_skin_packed(&mut self, words: &[u32]) -> Result<(), u32> {
    if words.is_empty() {
      return Err(1);
    }
    let nb = words[0] as usize;
    if words.len() < 1 + nb * 16 {
      return Err(1);
    }
    let mut bones = Vec::with_capacity(nb);
    for i in 0..nb {
      bones.push(read_m4(words, 1 + i * 16));
    }
    self.pending_skin = Skin { bones };
    Ok(())
  }

  fn upload_matfx_packed(&mut self, words: &[u32]) -> Result<(), u32> {
    if words.len() < 58 {
      return Err(1);
    }
    self.pending_matfx = MatFX {
      env_tex: words[0],
      env_color: words[1],
      coefficient: f32::from_bits(words[2]),
      fb_alpha: words[3] != 0,
      apply_light: words[4] != 0,
      use_mat_color: words[5] != 0,
      env_matrix: read_m4(words, 6),
      dual_tex: words[22],
      dual_src_blend: words[23],
      dual_dst_blend: words[24],
      uv_transform: words[25] != 0,
      uv_base: read_m4(words, 26),
      uv_dual: read_m4(words, 42),
    };
    Ok(())
  }

  fn draw_mesh(&mut self, mesh_key: u32, pass_filter: u32, pipeline: u32, world: M4) -> u32 {
    let Some(mesh) = self.meshes.remove(&mesh_key) else { return 1 };
    {
      let width = self.width;
      let height = self.height;
      let vp_x = self.vp_x;
      let vp_y = self.vp_y;
      let vp_w = self.vp_w;
      let vp_h = self.vp_h;
      let sc_x = self.sc_x;
      let sc_y = self.sc_y;
      let sc_w = self.sc_w;
      let sc_h = self.sc_h;
      let target_rgba = self.target_rgba;
      let Renderer {
        state, camera, textures, color, depth, stencil, stats,
        pending_lights, pending_skin, pending_matfx, ..
      } = self;
      draw_geometry_into(
        state, camera, width, height, vp_x, vp_y, vp_w, vp_h,
        sc_x, sc_y, sc_w, sc_h, target_rgba,
        &mesh, world, pending_lights, pass_filter, pipeline,
        pending_skin, pending_matfx, textures,
        color, depth, stencil, stats,
      );
    }
    self.meshes.insert(mesh_key, mesh);
    0
  }

  #[allow(clippy::too_many_arguments)]
  fn draw_screen_triangle(
    &mut self,
    a: ScreenTriVertex, b: ScreenTriVertex, c: ScreenTriVertex,
  ) -> u32 {
    let state = self.state.clone();
    let pass = make_screen_pass(
      state, self.width, self.height,
      self.vp_x, self.vp_y, self.vp_w, self.vp_h,
      self.sc_x, self.sc_y, self.sc_w, self.sc_h,
      self.target_rgba,
    );
    let va = screen_vert_from_tri(&a);
    let vb = screen_vert_from_tri(&b);
    let vc = screen_vert_from_tri(&c);
    let same_color = rgba_r(a.color) == rgba_r(b.color) && rgba_r(a.color) == rgba_r(c.color)
      && rgba_g(a.color) == rgba_g(b.color) && rgba_g(a.color) == rgba_g(c.color)
      && rgba_b(a.color) == rgba_b(b.color) && rgba_b(a.color) == rgba_b(c.color)
      && rgba_a(a.color) == rgba_a(b.color) && rgba_a(a.color) == rgba_a(c.color);
    let varying = !same_color;
    let cr = rgba_r(a.color) as f32;
    let cg = rgba_g(a.color) as f32;
    let cb = rgba_b(a.color) as f32;
    let ca = rgba_a(a.color) as f32;
    self.stats.triangles += 1;
    let Renderer { textures, color, depth, stencil, stats, .. } = self;
    rasterize_screen_triangle(&pass, textures, color, depth, stencil, va, vb, vc,
      cr, cg, cb, ca, varying, stats);
    0
  }
}

fn session_map() -> Arc<Mutex<HashMap<u32, Renderer>>> {
  Arc::new(Mutex::new(HashMap::new()))
}

pub fn extrinsics<'ivm>(buffers: &'ivm BufferRuntime) -> impl Register<Host<'ivm>> {
  let sessions = session_map();
  let next_id = Arc::new(Mutex::new(1u32));
  let s_create = sessions.clone();
  let s_destroy = sessions.clone();
  let s_rgba = sessions.clone();
  let s_cam_view = sessions.clone();
  let s_cam_proj = sessions.clone();
  let s_cam_window = sessions.clone();
  let s_end_cam = sessions.clone();
  let s_viewport = sessions.clone();
  let s_scissor = sessions.clone();
  let s_clear = sessions.clone();
  let s_set_state = sessions.clone();
  let s_set_raw = sessions.clone();
  let s_bind_tex = sessions.clone();
  let s_tex_lookup = sessions.clone();
  let s_tex_pixels = sessions.clone();
  let s_tex_meta = sessions.clone();
  let s_tex_level = sessions.clone();
  let s_mesh_lookup = sessions.clone();
  let s_mesh_upload = sessions.clone();
  let s_set_lights = sessions.clone();
  let s_set_skin = sessions.clone();
  let s_clear_skin = sessions.clone();
  let s_set_matfx = sessions.clone();
  let s_clear_matfx = sessions.clone();
  let s_draw_mesh = sessions.clone();
  let s_draw_tri = sessions.clone();
  let s_reset_stats = sessions.clone();
  let s_stats = sessions.clone();
  let s_rb_color = sessions.clone();
  let s_rb_depth = sessions.clone();
  let s_rb_stencil = sessions.clone();

  (
    ExtFn("hivm:native:create", move |(width, height): (u32, u32)| -> Result<NativeSessionHandle, u32> {
      if width == 0 || height == 0 || width > 4096 || height > 4096 {
        return Err(4);
      }
      let mut n = next_id.lock().unwrap();
      let id = *n;
      *n = n.wrapping_add(1).max(1);
      s_create.lock().unwrap().insert(id, Renderer::new(width, height));
      Ok(NativeSessionHandle(id))
    }),
    ExtFn("hivm:native:destroy", move |h: NativeSessionHandle| -> u32 {
      s_destroy.lock().unwrap().remove(&h.0);
      0
    }),
    ExtFn("hivm:native:set_rgba_target", move |(h, enabled): (NativeSessionHandle, u32)| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_rgba.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => { r.target_rgba = enabled != 0; 0 }, None => 1 } };
      (r, h)
    }),
    ExtFn(
      "hivm:native:begin_camera_view",
      move |(h,
        m00,m01,m02,m03,m10,m11,m12,m13,m20,m21,m22,m23,m30,m31,m32,m33): (
        NativeSessionHandle, f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32
      )| -> (u32, NativeSessionHandle) {
        let r = { let mut g = s_cam_view.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => {
          r.camera.view = M4 {
            c0: V4::new(m00,m01,m02,m03), c1: V4::new(m10,m11,m12,m13),
            c2: V4::new(m20,m21,m22,m23), c3: V4::new(m30,m31,m32,m33),
          }; 0
        }, None => 1 } };
        (r, h)
      },
    ),
    ExtFn(
      "hivm:native:begin_camera_proj",
      move |(h,
        m00,m01,m02,m03,m10,m11,m12,m13,m20,m21,m22,m23,m30,m31,m32,m33): (
        NativeSessionHandle, f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32
      )| -> (u32, NativeSessionHandle) {
        let r = { let mut g = s_cam_proj.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => {
          r.camera.proj = M4 {
            c0: V4::new(m00,m01,m02,m03), c1: V4::new(m10,m11,m12,m13),
            c2: V4::new(m20,m21,m22,m23), c3: V4::new(m30,m31,m32,m33),
          }; 0
        }, None => 1 } };
        (r, h)
      },
    ),
    ExtFn(
      "hivm:native:begin_camera_window",
      move |(h, vx, vy, vw, vh, sx, sy, sw, sh, fog_start, fog_end): (
        NativeSessionHandle, u32, u32, u32, u32, u32, u32, u32, u32, f32, f32
      )| -> (u32, NativeSessionHandle) {
        let r = { let mut g = s_cam_window.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => {
          r.begin_camera_window(vx, vy, vw, vh, sx, sy, sw, sh, fog_start, fog_end); 0
        }, None => 1 } };
        (r, h)
      },
    ),
    ExtFn("hivm:native:end_camera", move |h: NativeSessionHandle| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_end_cam.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => { r.active = false; 0 }, None => 1 } };
      (r, h)
    }),
    ExtFn("hivm:native:set_viewport", move |(h, x, y, w, hgt): (NativeSessionHandle, u32, u32, u32, u32)| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_viewport.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => { r.vp_x = x; r.vp_y = y; r.vp_w = w; r.vp_h = hgt; 0 }, None => 1 } };
      (r, h)
    }),
    ExtFn("hivm:native:set_scissor", move |(h, x, y, w, hgt): (NativeSessionHandle, u32, u32, u32, u32)| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_scissor.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => { r.sc_x = x; r.sc_y = y; r.sc_w = w; r.sc_h = hgt; 0 }, None => 1 } };
      (r, h)
    }),
    ExtFn("hivm:native:clear", move |(h, rgba, mode): (NativeSessionHandle, u32, u32)| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_clear.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => { r.clear(rgba, mode); 0 }, None => 1 } };
      (r, h)
    }),
    ExtFn("hivm:native:set_state", move |(h, state, value): (NativeSessionHandle, u32, u32)| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_set_state.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => r.state.set(state, value), None => 1 } };
      (r, h)
    }),
    ExtFn("hivm:native:set_raw_field", move |(h, field, value): (NativeSessionHandle, u32, u32)| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_set_raw.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => { r.state.set_raw_field(field, value); 0 }, None => 1 } };
      (r, h)
    }),
    ExtFn("hivm:native:bind_texture", move |(h, key): (NativeSessionHandle, u32)| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_bind_tex.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => { r.bind_texture_key(key); 0 }, None => 1 } };
      (r, h)
    }),
    ExtFn("hivm:native:tex_lookup", move |(h, key): (NativeSessionHandle, u32)| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_tex_lookup.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => if r.textures.contains_key(&key) { 1 } else { 0 }, None => 0 } };
      (r, h)
    }),
    ExtFn(
      "hivm:native:tex_upload_pixels",
      move |(h, blob, key): (NativeSessionHandle, BlobHandle, u32)| -> (Result<Nil, u32>, NativeSessionHandle, BlobHandle) {
        let result = match buffers.blob_words_clone(blob) {
          Ok(words) => {
            let r = { let mut g = s_tex_pixels.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => {
              let t = r.textures.entry(key).or_insert_with(|| Texture {
                width: 1, height: 1, levels: 1, words: Vec::new(),
                offsets: vec![0], widths: vec![1], heights: vec![1],
                has_alpha: false, alpha_kind: 0, filter: FILTER_NEAREST,
                address_u: ADDRESS_WRAP, address_v: ADDRESS_WRAP,
                kind: 0, depth: 1, border_color: 0, anisotropy: 1,
                pending_levels: 0,
              });
              t.words = words;
              t.offsets = vec![0];
              t.widths = vec![t.width];
              t.heights = vec![t.height];
              Ok(())
            }, None => Err(1) } };
            r
          }
          Err(e) => Err(e),
        };
        (result.map(|()| Nil), h, blob)
      },
    ),
    ExtFn(
      "hivm:native:tex_meta",
      move |(h, key, width, height, levels, has_alpha, alpha_kind, filter, address_u, address_v, kind, depth, border_color, anisotropy): (
        NativeSessionHandle, u32, u32, u32, u32, u32, u32, u32, u32, u32, u32, u32, u32, u32
      )| -> (u32, NativeSessionHandle) {
        let r = { let mut g = s_tex_meta.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => {
          if let Some(t) = r.textures.get_mut(&key) {
            t.width = width; t.height = height; t.levels = levels.max(1);
            t.has_alpha = has_alpha != 0;
            t.alpha_kind = alpha_kind;
            t.filter = filter;
            t.address_u = address_u;
            t.address_v = address_v;
            t.kind = kind;
            t.depth = depth;
            t.border_color = border_color;
            t.anisotropy = anisotropy;
            t.pending_levels = levels;
            t.offsets = vec![0; levels.max(1) as usize];
            t.widths = vec![width; levels.max(1) as usize];
            t.heights = vec![height; levels.max(1) as usize];
            0
          } else { 1 }
        }, None => 1 } };
        (r, h)
      },
    ),
    ExtFn(
      "hivm:native:tex_level",
      move |(h, key, index, offset, width, height): (NativeSessionHandle, u32, u32, u32, u32, u32)| -> (u32, NativeSessionHandle) {
        let r = { let mut g = s_tex_level.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => {
          if let Some(t) = r.textures.get_mut(&key) {
            let i = index as usize;
            if i < t.offsets.len() {
              t.offsets[i] = offset;
              t.widths[i] = width;
              t.heights[i] = height;
              0
            } else { 1 }
          } else { 1 }
        }, None => 1 } };
        (r, h)
      },
    ),
    ExtFn("hivm:native:mesh_lookup", move |(h, key): (NativeSessionHandle, u32)| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_mesh_lookup.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => if r.meshes.contains_key(&key) { 1 } else { 0 }, None => 0 } };
      (r, h)
    }),
    ExtFn(
      "hivm:native:mesh_upload",
      move |(h, buf, key): (NativeSessionHandle, BufferHandle, u32)| -> (Result<Nil, u32>, NativeSessionHandle, BufferHandle) {
        let result = match buffers.buffer_words_clone(buf) {
          Ok(words) => {
            let r = { let mut g = s_mesh_upload.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => r.upload_mesh_packed(key, &words), None => Err(1) } };
            r
          }
          Err(e) => Err(e),
        };
        (result.map(|()| Nil), h, buf)
      },
    ),
    ExtFn(
      "hivm:native:set_lights",
      move |(h, buf): (NativeSessionHandle, BufferHandle)| -> (Result<Nil, u32>, NativeSessionHandle, BufferHandle) {
        let result = match buffers.buffer_words_clone(buf) {
          Ok(words) => {
            let r = { let mut g = s_set_lights.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => r.upload_lights_packed(&words), None => Err(1) } };
            r
          }
          Err(e) => Err(e),
        };
        (result.map(|()| Nil), h, buf)
      },
    ),
    ExtFn(
      "hivm:native:set_skin",
      move |(h, buf): (NativeSessionHandle, BufferHandle)| -> (Result<Nil, u32>, NativeSessionHandle, BufferHandle) {
        let result = match buffers.buffer_words_clone(buf) {
          Ok(words) => {
            let r = { let mut g = s_set_skin.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => r.upload_skin_packed(&words), None => Err(1) } };
            r
          }
          Err(e) => Err(e),
        };
        (result.map(|()| Nil), h, buf)
      },
    ),
    ExtFn("hivm:native:clear_skin", move |h: NativeSessionHandle| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_clear_skin.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => { r.pending_skin.bones.clear(); 0 }, None => 1 } };
      (r, h)
    }),
    ExtFn(
      "hivm:native:set_matfx",
      move |(h, buf): (NativeSessionHandle, BufferHandle)| -> (Result<Nil, u32>, NativeSessionHandle, BufferHandle) {
        let result = match buffers.buffer_words_clone(buf) {
          Ok(words) => {
            let r = { let mut g = s_set_matfx.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => r.upload_matfx_packed(&words), None => Err(1) } };
            r
          }
          Err(e) => Err(e),
        };
        (result.map(|()| Nil), h, buf)
      },
    ),
    ExtFn("hivm:native:clear_matfx", move |h: NativeSessionHandle| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_clear_matfx.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => { r.pending_matfx = matfx_none(); 0 }, None => 1 } };
      (r, h)
    }),
    ExtFn(
      "hivm:native:draw_mesh",
      move |(h, mesh_key, pass_filter, pipeline,
        m00,m01,m02,m03,m10,m11,m12,m13,m20,m21,m22,m23,m30,m31,m32,m33): (
        NativeSessionHandle, u32, u32, u32,
        f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32,f32
      )| -> (u32, NativeSessionHandle) {
        let world = M4 {
          c0: V4::new(m00,m01,m02,m03), c1: V4::new(m10,m11,m12,m13),
          c2: V4::new(m20,m21,m22,m23), c3: V4::new(m30,m31,m32,m33),
        };
        let r = { let mut g = s_draw_mesh.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => r.draw_mesh(mesh_key, pass_filter, pipeline, world), None => 1 } };
        (r, h)
      },
    ),
    ExtFn(
      "hivm:native:draw_screen_triangle",
      move |(h,
        ax,ay,az,acolor,au,av,afog,
        bx,by,bz,bcolor,bu,bv,bfog,
        cx,cy,cz,ccolor,cu,cv,cfog): (
        NativeSessionHandle,
        f32,f32,f32,u32,f32,f32,f32,
        f32,f32,f32,u32,f32,f32,f32,
        f32,f32,f32,u32,f32,f32,f32
      )| -> (u32, NativeSessionHandle) {
        let a = ScreenTriVertex { x: ax, y: ay, z: az, color: acolor, u: au, v: av, fog: afog };
        let b = ScreenTriVertex { x: bx, y: by, z: bz, color: bcolor, u: bu, v: bv, fog: bfog };
        let c = ScreenTriVertex { x: cx, y: cy, z: cz, color: ccolor, u: cu, v: cv, fog: cfog };
        let r = { let mut g = s_draw_tri.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => r.draw_screen_triangle(a, b, c), None => 1 } };
        (r, h)
      },
    ),
    ExtFn("hivm:native:reset_stats", move |h: NativeSessionHandle| -> (u32, NativeSessionHandle) {
      let r = { let mut g = s_reset_stats.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => { r.stats = RenderStats::default(); 0 }, None => 1 } };
      (r, h)
    }),
    ExtFn("hivm:native:stats", move |h: NativeSessionHandle| -> (Vec<u32>, NativeSessionHandle) {
      let v = { let mut g = s_stats.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => r.stats.to_vec(), None => vec![0; 11] } };
      (v, h)
    }),
    ExtFn(
      "hivm:native:readback_color",
      move |(h, buf): (NativeSessionHandle, BufferHandle)| -> (Result<Nil, u32>, NativeSessionHandle, BufferHandle) {
        let words = { let mut g = s_rb_color.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => r.color.clone(), None => Vec::new() } };
        let result = buffers.buffer_words_write(buf, &words).map(|()| Nil);
        (result, h, buf)
      },
    ),
    ExtFn(
      "hivm:native:readback_depth",
      move |(h, buf): (NativeSessionHandle, BufferHandle)| -> (Result<Nil, u32>, NativeSessionHandle, BufferHandle) {
        let words = { let mut g = s_rb_depth.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => r.depth.clone(), None => Vec::new() } };
        let result = buffers.buffer_words_write(buf, &words).map(|()| Nil);
        (result, h, buf)
      },
    ),
    ExtFn(
      "hivm:native:readback_stencil",
      move |(h, buf): (NativeSessionHandle, BufferHandle)| -> (Result<Nil, u32>, NativeSessionHandle, BufferHandle) {
        let words = { let mut g = s_rb_stencil.lock().unwrap(); match g.get_mut(&h.0) { Some(r) => r.stencil.clone(), None => Vec::new() } };
        let result = buffers.buffer_words_write(buf, &words).map(|()| Nil);
        (result, h, buf)
      },
    ),
  )
}

#[cfg(test)]
mod tests {
  use super::*;

  #[test]
  fn clear_and_screen_triangle_basic() {
    let mut r = Renderer::new(8, 8);
    r.clear(rgba(10, 20, 30, 255), CLEAR_IMAGE | CLEAR_Z | CLEAR_STENCIL);
    assert_eq!(r.color[0], pack_rgb888(10, 20, 30));
    assert_eq!(r.depth[0], 0xFFFF_FFFF);
    let a = ScreenTriVertex { x: 1.0, y: 1.0, z: 0.5, color: rgba(255, 0, 0, 255), u: 0.0, v: 0.0, fog: 1.0 };
    let b = ScreenTriVertex { x: 6.0, y: 1.0, z: 0.5, color: rgba(255, 0, 0, 255), u: 0.0, v: 0.0, fog: 1.0 };
    let c = ScreenTriVertex { x: 1.0, y: 6.0, z: 0.5, color: rgba(255, 0, 0, 255), u: 0.0, v: 0.0, fog: 1.0 };
    r.draw_screen_triangle(a, b, c);
    assert_eq!(r.stats.triangles, 1);
    assert_eq!(r.stats.pixels_written, 15);
    assert_eq!(r.color[1 * 8 + 1], pack_rgb888(255, 0, 0));
  }

  #[test]
  fn state_semantics_match_device() {
    let mut s = RenderState::new();
    assert_eq!(s.set(RS_CULLMODE, CULL_BACK), 0);
    assert_eq!(s.set(RS_CULLMODE, 99), 1);
    assert_eq!(s.cull_mode, CULL_BACK);
    s.set(RS_VERTEXALPHA, 1);
    assert!(s.blend_enable);
    s.bind_texture_meta(7, true, FILTER_LINEAR, ADDRESS_CLAMP, ADDRESS_CLAMP);
    assert_eq!(s.texture_key, 7);
    assert_eq!(s.texture_filter, FILTER_LINEAR);
    s.bind_texture_meta(0, false, FILTER_LINEAR, ADDRESS_CLAMP, ADDRESS_CLAMP);
    assert_eq!(s.texture_key, 0);
  }
}
