//! Compile-time fusion of strict pure arithmetic ext-node chains.
//!
//! Runs over IVM `FlatNet`s immediately before graft encoding.  It recognizes
//! linear chains of primitive arithmetic `ivm:ext:merge` nodes where each
//! node's output feeds the next node's input, and every remaining input is
//! either an external wire (at most two distinct dynamic inputs per fused
//! node) or a literal `ivm:n32`/`ivm:f32` constant.  Each chain is replaced by
//! one runtime intrinsic:
//!
//! - 1 dynamic input -> `ivm:ext:split` fused node (output + eraser aux),
//! - 2 dynamic inputs -> `ivm:ext:merge` fused node (second input + output).
//!
//! The intrinsic executes a compact register bytecode (`AluProgram`) in the
//! host runtime, eliminating intermediate ext nodes, interactions and heap
//! nodes.  Semantics are generic n32/f32/i32 arithmetic/bit/comparison ops,
//! with errors (division by zero, type mismatch) setting `flags.ext_generic`
//! and erasing the output just like the primitive nodes.

use alloc::{collections::BTreeSet, vec, vec::Vec};

use ivy::{
  name::{Name, Table},
  net::{FlatNet, FlatNode, Wire},
};
use vine_util::HashMap;

use crate::{
  alu::{ALU_MAX_REGS, AluBinOp, AluInstr, AluOperand, AluProgram, AluTy},
  host::Host,
  runtime::{
    Runtime,
    ext::{ExtTyId, ExtVal},
    port::Port,
    wire::Wire as IvmWire,
  },
  system::Guide,
};

#[derive(Clone, Copy)]
enum Endpoint {
  NodePri(usize),
  NodeAux(usize, usize),
  Free(usize),
}

#[derive(Clone, Copy)]
enum NodeKind {
  Alu { op: AluBinOp, swapped: bool },
  Const { ty: AluTy, value: u32 },
  Other,
}

#[derive(Clone, Copy)]
enum ArgKind {
  /// Wire fed by the previous ext node in the same chain.
  InternalPrev(Wire),
  Const {
    raw: u32,
    node: usize,
  },
  Dynamic(Wire),
}

#[derive(Clone, Copy)]
struct Entry {
  node: usize,
  op: AluBinOp,
  swapped: bool,
  out_wire: Wire,
  args: [(ArgKind, AluTy); 2],
}

struct Replacement {
  node: FlatNode,
  split: bool,
  remove_nodes: Vec<usize>,
  remove_consts: Vec<usize>,
}

fn resolve_ty<'ivm>(host: &Host<'ivm>, ty: AluTy) -> Option<ExtTyId<'ivm>> {
  match ty {
    AluTy::N32 => host.get_ext_ty::<u32>().map(|t| t.id()),
    AluTy::F32 => host.get_ext_ty::<f32>().map(|t| t.id()),
  }
}

pub(crate) fn fuse_net<'ivm>(
  host: &mut Host<'ivm>,
  table: &mut Table,
  guide: &Guide,
  net: &FlatNet,
  next_fused: &mut u32,
) -> Option<FlatNet> {
  if net.nodes.len() < 2 {
    return None;
  }

  let canon = |w: Wire| net.links.canonicalize_ref(w);
  let nodes: Vec<FlatNode> = net
    .nodes
    .iter()
    .map(|node| FlatNode {
      name: node.name.clone(),
      pri: canon(node.pri),
      aux: node.aux.iter().map(|&w| canon(w)).collect(),
    })
    .collect();

  let mut kinds = Vec::with_capacity(nodes.len());
  for node in &nodes {
    let kind = if node.aux.is_empty()
      && (node.name.path == guide.n32 || node.name.path == guide.f32)
      && let Some(value) = node.name.payload.as_u32()
    {
      let ty = if node.name.path == guide.n32 { AluTy::N32 } else { AluTy::F32 };
      NodeKind::Const { ty, value }
    } else if (node.name.path == guide.ext_merge || node.name.path == guide.ext_merge_swap)
      && node.aux.len() == 2
      && let Some(&fn_name) = node.name.children.first()
      && let Some(&ext_fn) = host.ext_merge_lookup.get(&fn_name)
      && let Some(op) = host.extrinsics.get_merge_alu(ext_fn)
    {
      NodeKind::Alu { op, swapped: node.name.path == guide.ext_merge_swap }
    } else {
      NodeKind::Other
    };
    kinds.push(kind);
  }
  if !kinds.iter().any(|k| matches!(k, NodeKind::Alu { .. })) {
    return None;
  }

  let mut endpoints: HashMap<Wire, Vec<Endpoint>> = HashMap::default();
  for (i, node) in nodes.iter().enumerate() {
    endpoints.entry(node.pri).or_default().push(Endpoint::NodePri(i));
    for (k, &w) in node.aux.iter().enumerate() {
      endpoints.entry(w).or_default().push(Endpoint::NodeAux(i, k));
    }
  }
  for (i, &w) in net.free.iter().enumerate() {
    endpoints.entry(canon(w)).or_default().push(Endpoint::Free(i));
  }

  let other_endpoint = |wire: Wire, self_ep: Endpoint| -> Option<Endpoint> {
    let eps = endpoints.get(&wire)?;
    if eps.len() != 2 {
      return None;
    }
    for &ep in eps {
      let same = match (ep, self_ep) {
        (Endpoint::NodePri(a), Endpoint::NodePri(b)) => a == b,
        (Endpoint::NodeAux(a, x), Endpoint::NodeAux(b, y)) => a == b && x == y,
        (Endpoint::Free(a), Endpoint::Free(b)) => a == b,
        _ => false,
      };
      if !same {
        return Some(ep);
      }
    }
    None
  };

  let semantic_wires = |i: usize, swapped: bool| -> (Wire, Wire) {
    if swapped { (nodes[i].aux[0], nodes[i].pri) } else { (nodes[i].pri, nodes[i].aux[0]) }
  };
  let arg_endpoint = |i: usize, swapped: bool, arg: usize| -> Endpoint {
    match (swapped, arg) {
      (false, 0) | (true, 1) => Endpoint::NodePri(i),
      _ => Endpoint::NodeAux(i, 0),
    }
  };

  // Linear successor links through ext-merge outputs feeding the next node's
  // input, type-compatible and single-consumer.
  let mut succ: Vec<Option<usize>> = vec![None; nodes.len()];
  let mut pred: Vec<Option<usize>> = vec![None; nodes.len()];
  for i in 0..nodes.len() {
    let NodeKind::Alu { op: prev_op, swapped: prev_swapped } = kinds[i] else { continue };
    let _ = prev_swapped;
    let out_wire = nodes[i].aux[1];
    let Some(other) = other_endpoint(out_wire, Endpoint::NodeAux(i, 1)) else { continue };
    let (j, next_arg) = match other {
      Endpoint::NodePri(j) => (j, 0usize),
      Endpoint::NodeAux(j, 0) => (j, 1usize),
      _ => continue,
    };
    if j == i || !matches!(kinds[j], NodeKind::Alu { .. }) {
      continue;
    }
    let NodeKind::Alu { op: next_op, swapped: next_swapped } = kinds[j] else { unreachable!() };
    let expected_arg = match (next_swapped, next_arg) {
      (false, 0) | (true, 1) => 0,
      _ => 1,
    };
    let (a_ty, b_ty, _) = next_op.signature();
    let arg_ty = if expected_arg == 0 { a_ty } else { b_ty };
    if prev_op.signature().2 != arg_ty || pred[j].is_some() || succ[i].is_some() {
      continue;
    }
    succ[i] = Some(j);
    pred[j] = Some(i);
  }

  let mut chains: Vec<Vec<usize>> = Vec::new();
  for i in 0..nodes.len() {
    if !matches!(kinds[i], NodeKind::Alu { .. }) || pred[i].is_some() {
      continue;
    }
    let mut chain = Vec::new();
    let mut cur = Some(i);
    let mut seen = BTreeSet::new();
    while let Some(idx) = cur {
      if !seen.insert(idx) {
        break;
      }
      chain.push(idx);
      cur = succ[idx];
    }
    if chain.len() >= 2 {
      chains.push(chain);
    }
  }
  if chains.is_empty() {
    return None;
  }

  let classify =
    |wire: Wire, self_ep: Endpoint, expected_ty: AluTy, prev_out: Option<Wire>| -> ArgKind {
      if prev_out == Some(wire) {
        return ArgKind::InternalPrev(wire);
      }
      if let Some(Endpoint::NodePri(k)) = other_endpoint(wire, self_ep)
        && let NodeKind::Const { ty, value } = kinds[k]
        && ty == expected_ty
      {
        return ArgKind::Const { raw: value, node: k };
      }
      ArgKind::Dynamic(wire)
    };

  let mut chain_entries: Vec<Vec<Entry>> = Vec::new();
  for chain in &chains {
    let mut entries = Vec::with_capacity(chain.len());
    for (pos, &idx) in chain.iter().enumerate() {
      let NodeKind::Alu { op, swapped } = kinds[idx] else { unreachable!() };
      let (a_ty, b_ty, _) = op.signature();
      let (a_wire, b_wire) = semantic_wires(idx, swapped);
      let prev_out = if pos > 0 { Some(nodes[chain[pos - 1]].aux[1]) } else { None };
      let a = classify(a_wire, arg_endpoint(idx, swapped, 0), a_ty, prev_out);
      let b = classify(b_wire, arg_endpoint(idx, swapped, 1), b_ty, prev_out);
      entries.push(Entry {
        node: idx,
        op,
        swapped,
        out_wire: nodes[idx].aux[1],
        args: [(a, a_ty), (b, b_ty)],
      });
    }
    chain_entries.push(entries);
  }

  let mut replacements: Vec<Replacement> = Vec::new();
  let mut next_fused_local = *next_fused;

  for entries in chain_entries {
    let mut seg_start = 0;
    while seg_start < entries.len() {
      let mut seg_end = seg_start;
      let mut dyn_wires: Vec<Wire> = Vec::new();
      let mut dyn_types: Vec<AluTy> = Vec::new();
      let mut seg_consts: Vec<usize> = Vec::new();
      while seg_end < entries.len() {
        let entry = &entries[seg_end];
        let prev_in_segment = seg_end > seg_start;
        let mut add_wires: Vec<(Wire, AluTy)> = Vec::new();
        let mut add_consts: Vec<usize> = Vec::new();
        let mut ok = true;
        for arg in 0..2 {
          let (kind, ty) = entry.args[arg];
          match kind {
            ArgKind::InternalPrev(wire) if prev_in_segment => {
              let _ = wire;
              // Sanity: argument type matches previous op output.
            }
            ArgKind::InternalPrev(wire) => {
              // Segment started mid-chain: predecessor output is an external input.
              add_wires.push((wire, ty));
            }
            ArgKind::Const { raw, node } => {
              let _ = raw;
              add_consts.push(node);
            }
            ArgKind::Dynamic(wire) => add_wires.push((wire, ty)),
          }
        }
        for (wire, ty) in &add_wires {
          if let Some(pos) = dyn_wires.iter().position(|w| w == wire) {
            if dyn_types[pos] != *ty {
              ok = false;
            }
          }
        }
        let extra = add_wires.iter().filter(|(w, _)| !dyn_wires.contains(w)).count();
        let cand_inputs = dyn_wires.len() + extra;
        let cand_nodes = seg_end - seg_start + 1;
        if !ok || cand_inputs > 2 || cand_inputs + cand_nodes > ALU_MAX_REGS {
          break;
        }
        for (wire, ty) in add_wires {
          if !dyn_wires.contains(&wire) {
            dyn_wires.push(wire);
            dyn_types.push(ty);
          }
        }
        for k in add_consts {
          if !seg_consts.contains(&k) {
            seg_consts.push(k);
          }
        }
        seg_end += 1;
      }

      if seg_end - seg_start >= 2 {
        let seg_entries = &entries[seg_start..seg_end];
        let n_inputs = dyn_wires.len();
        let out_ty = seg_entries.last().unwrap().op.signature().2;
        let mut built = None;
        let out_ty_id_opt = resolve_ty(host, out_ty);
        if (1..=2).contains(&n_inputs) && out_ty_id_opt.is_some() {
          let mut instrs = Vec::with_capacity(seg_entries.len());
          let mut prev_dst: Option<u8> = None;
          let mut prev_out_wire: Option<Wire> = None;
          let mut ok = true;
          for (local_i, entry) in seg_entries.iter().enumerate() {
            let (a_wire, b_wire) = semantic_wires(entry.node, entry.swapped);
            let make_operand = |arg: usize,
                                prev_dst: Option<u8>,
                                prev_out_wire: Option<Wire>|
             -> Option<AluOperand> {
              let (kind, ty) = entry.args[arg];
              let wire = if arg == 0 { a_wire } else { b_wire };
              let _ = ty;
              match kind {
                ArgKind::InternalPrev(_) if prev_dst.is_some() && prev_out_wire == Some(wire) => {
                  Some(AluOperand::Reg(prev_dst.unwrap()))
                }
                ArgKind::Const { raw, .. } => Some(AluOperand::Const(raw)),
                _ => {
                  let idx = dyn_wires.iter().position(|&w| w == wire)?;
                  Some(AluOperand::Reg(idx as u8))
                }
              }
            };
            let Some(a) = make_operand(0, prev_dst, prev_out_wire) else {
              ok = false;
              break;
            };
            let Some(b) = make_operand(1, prev_dst, prev_out_wire) else {
              ok = false;
              break;
            };
            let dst = (n_inputs + local_i) as u8;
            instrs.push(AluInstr { op: entry.op, a, b, dst });
            prev_dst = Some(dst);
            prev_out_wire = Some(entry.out_wire);
          }
          if ok {
            built = Some((instrs, prev_dst.unwrap(), seg_entries.last().unwrap().out_wire));
          }
        }
        if let (Some((instrs, out_reg, out_wire)), Some(out_ty_id)) = (built, out_ty_id_opt) {
          let program = AluProgram { instrs, inputs: n_inputs as u8, out_reg };
          let in0_ty = resolve_ty(host, dyn_types[0]);
          let in1_ty = dyn_types.get(1).copied().and_then(|t| resolve_ty(host, t));
          if let Some(in0_ty) = in0_ty
            && (n_inputs == 1 || in1_ty.is_some())
          {
            let fused_name_id = {
              let path = table.add_path("ivm:fused_alu");
              table.add_name(Name { path, payload: next_fused_local.into(), children: Vec::new() })
            };
            next_fused_local += 1;
            let out_bits = out_ty_id.bits();
            let remove_nodes = seg_entries.iter().map(|e| e.node).collect();
            let split = n_inputs == 1;
            if split {
              let in_bits = in0_ty.bits();
              let program = program.clone();
              let ext_fn = host.extrinsics.new_ext_fn_split(
                move |rt: &mut Runtime<'ivm, '_>,
                      arg: ExtVal<'ivm>,
                      out0: IvmWire<'ivm>,
                      out1: IvmWire<'ivm>| {
                  if arg.ty_id().bits() == in_bits {
                    if let Some(v) = program.eval(&[arg.payload_u32()]) {
                      rt.link_wire(out1, Port::ERASE);
                      rt.link_wire(out0, Port::new_ext_val(ExtVal::from_payload_u32(out_bits, v)));
                      return;
                    }
                  }
                  rt.link_wire(out0, Port::ERASE);
                  rt.link_wire(out1, Port::ERASE);
                  rt.flags.ext_generic = true;
                },
              );
              host.ext_split_lookup.insert(fused_name_id, ext_fn);
              replacements.push(Replacement {
                node: FlatNode {
                  name: Name {
                    path: guide.ext_split,
                    payload: 0u32.into(),
                    children: vec![fused_name_id],
                  },
                  pri: dyn_wires[0],
                  aux: vec![out_wire, Wire(usize::MAX)],
                },
                split: true,
                remove_nodes,
                remove_consts: seg_consts,
              });
            } else {
              let in0_bits = in0_ty.bits();
              let in1_bits = in1_ty.unwrap().bits();
              let program = program.clone();
              let ext_fn = host.extrinsics.new_ext_fn_merge(
                move |rt: &mut Runtime<'ivm, '_>,
                      a: ExtVal<'ivm>,
                      b: ExtVal<'ivm>,
                      out: IvmWire<'ivm>| {
                  if a.ty_id().bits() == in0_bits && b.ty_id().bits() == in1_bits {
                    if let Some(v) = program.eval(&[a.payload_u32(), b.payload_u32()]) {
                      rt.link_wire(out, Port::new_ext_val(ExtVal::from_payload_u32(out_bits, v)));
                      return;
                    }
                  }
                  rt.link_wire(out, Port::ERASE);
                  rt.flags.ext_generic = true;
                },
              );
              host.ext_merge_lookup.insert(fused_name_id, ext_fn);
              replacements.push(Replacement {
                node: FlatNode {
                  name: Name {
                    path: guide.ext_merge,
                    payload: 0u32.into(),
                    children: vec![fused_name_id],
                  },
                  pri: dyn_wires[0],
                  aux: vec![dyn_wires[1], out_wire],
                },
                split: false,
                remove_nodes,
                remove_consts: seg_consts,
              });
            }
          }
        }
        seg_start = seg_end.max(seg_start + 1);
      } else {
        seg_start = seg_end.max(seg_start + 1);
      }
    }
  }

  if replacements.is_empty() {
    return None;
  }

  let mut removed: BTreeSet<usize> = BTreeSet::new();
  for rep in &replacements {
    removed.extend(rep.remove_nodes.iter().copied());
    removed.extend(rep.remove_consts.iter().copied());
  }

  let mut final_nodes: Vec<FlatNode> = Vec::new();
  for (i, node) in nodes.iter().enumerate() {
    if !removed.contains(&i) {
      final_nodes.push(node.clone());
    }
  }
  let mut next_wire = net.wires;
  for rep in replacements {
    if rep.split {
      let erase_wire = next_wire.next();
      let mut node = rep.node;
      node.aux[1] = erase_wire;
      final_nodes.push(FlatNode {
        name: Name { path: guide.eraser, payload: 0u32.into(), children: Vec::new() },
        pri: erase_wire,
        aux: Vec::new(),
      });
      final_nodes.push(node);
    } else {
      final_nodes.push(rep.node);
    }
  }

  *next_fused = next_fused_local;
  Some(FlatNet {
    wires: next_wire,
    free: net.free.iter().map(|&w| canon(w)).collect(),
    nodes: final_nodes,
    links: Default::default(),
  })
}
