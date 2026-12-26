#!/usr/bin/env python3
"""Compare librw NULL oracle JSON against the Vine librw-core dumper.

Compares `librw-oracle-dump/1` (testbench/librw/src/librw_dump.cpp) with
`vine-librw-dump/1` (vine_librw_dump.vi via run_vine_librw_dump.py).  Assets
are paired by job order (txds[], clumps[]).  Fields not yet emitted by the
Vine dumper are listed as known gaps/gaps in coverage, not hard failures.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

FNV_FIELDS = {
    "local_matrix_hash", "ltm_hash", "positions_hash", "normals_hash",
    "uvs_hash", "colors_hash", "tris_hash", "rgba_hash", "raw_hash",
    "indices_hash", "weights_hash", "used_bones_hash",
    "inverse_matrices_hash", "payload_hash",
}

COMP_MAP = {"DXT1": 1, "DXT2": 2, "DXT3": 3, "DXT4": 4, "DXT5": 5}
FILTER_MAP = {"NEAREST": 1, "LINEAR": 2, "MIPNEAREST": 3, "MIPLINEAR": 4,
              "LINEARMIPNEAREST": 5, "LINEARMIPLINEAR": 6}
ADDR_MAP = {"WRAP": 1, "MIRROR": 2, "CLAMP": 3, "BORDER": 4}


def hx(v) -> str:
    return str(v).lower()


def fclose(a, b, tol=1e-4) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)), abs(float(b)))


def v3close(a, b, tol=1e-4) -> bool:
    if not a or not b:
        return not a and not b
    return len(a) == len(b) and all(fclose(x, y, tol) for x, y in zip(a, b))


class AssetCheck:
    def __init__(self, label: str, kind: str):
        self.label = label
        self.kind = kind
        self.mismatches: list[dict] = []
        self.known_gaps: set[str] = set()
        self.checks = 0
        self.matched = 0

    def check(self, field: str, ok: bool, detail=None):
        self.checks += 1
        if ok:
            self.matched += 1
        else:
            if len(self.mismatches) < 80:
                self.mismatches.append({"field": field, "detail": detail})
            else:
                self.mismatches.append({"field": field, "detail": "..."})
        return ok

    def eq(self, field: str, a, b, transform=None):
        if transform:
            a = transform(a)
            b = transform(b)
        return self.check(field, a == b, {"vine": a, "oracle": b})

    def close(self, field: str, a, b, tol=1e-4):
        return self.check(field, fclose(a, b, tol), {"vine": a, "oracle": b})

    def vec3(self, field: str, a, b, tol=1e-4):
        return self.check(field, v3close(a, b, tol), {"vine": a, "oracle": b})


def compare_txd(v: dict, o: dict) -> AssetCheck:
    c = AssetCheck(v.get("source", o.get("source", "?")), "txd")
    for k in ("version", "build", "device"):
        c.eq(k, v.get(k), o.get(k))
    c.eq("header_num_textures", v.get("header_num_textures"), o.get("header_num_textures"))
    c.eq("file_size", v.get("file_size"), o.get("file_size"))
    c.eq("file_hash", v.get("file_hash"), o.get("file_hash"))
    vts = v.get("textures", [])
    ots = o.get("textures", [])
    # librw_dump --pair dumps the TexDictionary *after* DFF load; unresolved
    # material texture refs cause librw (createDummies) to append raster-less
    # dummy Texture entries to the current dictionary.  Accept those trailing
    # extras as an oracle pair-loading artifact, not a TXD mismatch.
    if len(ots) > len(vts):
        extras = ots[len(vts):]
        extras_ok = all(e.get("raster") is None for e in extras)
        c.check("pair_dummy_textures", extras_ok,
                {"oracle_extra": [e.get("name") for e in extras]})
        if extras_ok:
            c.known_gaps.add("txd.pair_dummy_textures")
            ots = ots[:len(vts)]
    c.eq("texture_count", v.get("texture_count"), len(ots))
    c.eq("texture_count_list", len(vts), len(ots))
    if len(vts) != len(ots):
        return c
    for i, (vt, ot) in enumerate(zip(vts, ots)):
        p = f"tex[{i}:{ot.get('name','')}]"
        c.eq(p + ".name", vt.get("name"), ot.get("name"))
        c.eq(p + ".mask", vt.get("mask"), ot.get("mask"))
        c.eq(p + ".filter_addressing", vt.get("filter_addressing"), ot.get("filter_addressing"))
        c.eq(p + ".filter_raw", vt.get("filter_raw"), ot.get("filter_raw"))
        vr = vt.get("raster") or {}
        orr = ot.get("raster") or {}
        if not orr:
            c.check(p + ".raster_present", False, {"vine": bool(vr), "oracle": False})
            continue
        for k in ("format", "width", "height", "depth"):
            c.eq(f"{p}.raster.{k}", vr.get(k), orr.get(k))
        c.eq(f"{p}.raster.platform", vr.get("platform"), orr.get("platform"))
        c.eq(f"{p}.raster.type", vr.get("tex_type"), orr.get("type"))
        c.eq(f"{p}.raster.format_has_alpha", vr.get("format_has_alpha"), orr.get("format_has_alpha"))
        # compression: oracle exposes D3D format name; Vine exposes RW compression code.
        oc = COMP_MAP.get(orr.get("d3d_format_name"), 0)
        c.eq(f"{p}.raster.compression", vr.get("compression"), oc)
        if orr.get("platform") == "D3D9":
            c.eq(f"{p}.raster.d3d_format", vr.get("d3d_format"), orr.get("d3d_format"))
        # d3d_has_alpha is oracle D3D ext hasAlpha; Vine has_alpha is parsed flag.
        if "d3d_has_alpha" in orr and orr["d3d_has_alpha"] is not None:
            c.eq(f"{p}.raster.has_alpha", bool(vr.get("has_alpha")), bool(orr["d3d_has_alpha"]))
        if "unique_rgba" in (orr.get("levels") or [{}])[0].get("decoded", {}):
            c.known_gaps.add("decoded.unique_rgba")
        # level0_rgba_hash is inside oracle raster (and Vine's too)
        c.eq(f"{p}.level0_rgba_hash", vt.get("raster", {}).get("level0_rgba_hash"),
             orr.get("level0_rgba_hash"))
        vls = vr.get("levels") or []
        ols = orr.get("levels") or []
        if not c.eq(f"{p}.num_levels", len(vls), len(ols)):
            continue
        for li, (vl, ol) in enumerate(zip(vls, ols)):
            lp = f"{p}.level[{li}]"
            c.eq(lp + ".width", vl.get("width"), ol.get("width"))
            c.eq(lp + ".height", vl.get("height"), ol.get("height"))
            c.eq(lp + ".raw_bytes", vl.get("raw_bytes"), ol.get("raw_bytes"))
            c.eq(lp + ".raw_hash", vl.get("raw_hash"), ol.get("raw_hash"))
            vd = vl.get("decoded") or {}
            od = ol.get("decoded") or {}
            if od:
                c.eq(lp + ".decoded.rgba_hash", vd.get("rgba_hash"), od.get("rgba_hash"))
                for k in ("alpha_min", "alpha_max", "alpha_zero_pixels",
                          "alpha_smooth_pixels", "alpha_kind", "width", "height"):
                    c.eq(f"{lp}.decoded.{k}", vd.get(k), od.get(k))
            c.known_gaps.add("texture.raw_stride")
            c.known_gaps.add("texture.ref_count")
            c.known_gaps.add("texture.user_data")
            c.known_gaps.add("texture.raw_extensions")
    return c


def compare_texture_ref(c: AssetCheck, p: str, vt, ot):
    """Compare a resolved RenderWare texture reference (material / MatFX)."""
    if ot is None:
        c.eq(p, vt, None)
        return
    if vt is None:
        c.check(p + "_present", False, {"vine": None, "oracle": ot.get("name")})
        return
    c.eq(p + ".name", vt.get("name"), ot.get("name"))
    c.eq(p + ".mask", vt.get("mask"), ot.get("mask"))
    c.eq(p + ".filter_addressing", vt.get("filter_addressing"), ot.get("filter_addressing"))
    if "filter_raw" in ot:
        c.eq(p + ".filter_raw", vt.get("filter_raw"), ot.get("filter_raw"))
    if "filter" in ot:
        c.eq(p + ".filter", vt.get("filter_raw"), FILTER_MAP.get(ot.get("filter")))
    if "address_u" in ot:
        c.eq(p + ".address_u", vt.get("address_u_raw"), ADDR_MAP.get(ot.get("address_u")))
    if "address_v" in ot:
        c.eq(p + ".address_v", vt.get("address_v_raw"), ADDR_MAP.get(ot.get("address_v")))
    c.eq(p + ".has_raster", vt.get("has_raster"), ot.get("has_raster"))
    if ot.get("has_raster"):
        for k in ("raster_format", "width", "height", "depth", "platform",
                  "raster_type", "format_has_alpha"):
            c.eq(f"{p}.{k}", vt.get(k), ot.get(k))


def compare_matfx(c: AssetCheck, p: str, vm, om):
    if om is None:
        c.eq(p + ".matfx", vm, None)
        return
    if vm is None:
        c.check(p + ".matfx_present", False, {"vine": None, "oracle": "present"})
        return
    c.eq(p + ".matfx.type", vm.get("type"), om.get("type"))
    vfx = vm.get("fx") or []
    ofx = om.get("fx") or []
    c.eq(p + ".matfx.fx_count", len(vfx), len(ofx))
    for i, (vf, of) in enumerate(zip(vfx, ofx)):
        c.eq(f"{p}.matfx.fx[{i}].type", vf.get("type"), of.get("type"))
        for k in ("coefficient", "fb_alpha", "src_blend", "dst_blend"):
            if k in of:
                if k == "coefficient":
                    c.close(f"{p}.matfx.fx[{i}].{k}", vf.get(k), of.get(k),
                            tol=1e-5)
                else:
                    c.eq(f"{p}.matfx.fx[{i}].{k}", vf.get(k), of.get(k))
        for key in ("texture", "bumped_texture"):
            if key in of or vf.get(key) is not None:
                compare_texture_ref(c, f"{p}.matfx.fx[{i}].{key}",
                                    vf.get(key), of.get(key))


def compare_hanim_hierarchy(c: AssetCheck, p: str, vh: dict, oh: dict):
    for k in ("index", "flags", "num_nodes", "has_matrices",
              "parent_frame", "parent_hierarchy"):
        c.eq(f"{p}.{k}", vh.get(k), oh.get(k))
    vi = vh.get("interpolator") or {}
    oi = oh.get("interpolator") or {}
    if oi is None:
        c.eq(p + ".interpolator", vi, None)
    else:
        for k in ("max_interp_keyframe_size", "current_interp_keyframe_size",
                  "current_anim_keyframe_size", "num_nodes"):
            c.eq(f"{p}.interpolator.{k}", vi.get(k), oi.get(k))
        c.close(f"{p}.interpolator.current_time",
                vi.get("current_time"), oi.get("current_time"), 1e-5)
        c.eq(f"{p}.interpolator.current_anim",
             vi.get("current_anim"), oi.get("current_anim"))
    vn = vh.get("node_info") or []
    on = oh.get("node_info") or []
    if c.eq(p + ".node_count", len(vn), len(on)):
        for j, (nx, ny) in enumerate(zip(vn, on)):
            for k in ("id", "index", "flags", "frame"):
                c.eq(f"{p}.node[{j}].{k}", nx.get(k), ny.get(k))


def compare_clump(v: dict, o: dict) -> AssetCheck:
    c = AssetCheck(v.get("source", o.get("source", "?")), "clump")
    for k in ("version", "build", "raw_struct_num_atomics", "raw_struct_num_lights",
              "raw_struct_num_cameras", "num_atomics", "num_lights", "num_cameras",
              "num_frames"):
        c.eq(k, v.get(k), o.get(k))
    c.eq("file_size", v.get("file_size"), o.get("file_size"))
    c.eq("file_hash", v.get("file_hash"), o.get("file_hash"))
    # frames
    vf = v.get("frames") or []
    of = o.get("frames") or []
    if c.eq("num_frames_list", len(vf), len(of)):
        for i, (a, b) in enumerate(zip(vf, of)):
            p = f"frame[{i}:{b.get('name','')}]"
            c.eq(p + ".name", a.get("name"), b.get("name"))
            c.eq(p + ".parent", a.get("parent"), b.get("parent"))
            c.eq(p + ".local_matrix_hash", a.get("local_matrix_hash"), b.get("local_matrix_hash"))
            c.eq(p + ".ltm_hash", a.get("ltm_hash"), b.get("ltm_hash"))
            ohan = b.get("hanim")
            vhan = a.get("hanim")
            if ohan is not None:
                if vhan is None:
                    # librw allocates a default HAnimData (id=-1, no hierarchy)
                    # for every frame even without a HANIM plugin chunk.
                    default_empty = (ohan.get("id") == -1 and
                                     not ohan.get("has_hierarchy"))
                    c.check(p + ".hanim_default", default_empty,
                            {"vine": None, "oracle": ohan})
                else:
                    c.eq(p + ".hanim.id", vhan.get("id"), ohan.get("id"))
                    c.eq(p + ".hanim.has_hierarchy", vhan.get("has_hierarchy"),
                         ohan.get("has_hierarchy"))
            c.known_gaps.add("frame.children_object_list")
            if b.get("user_data") is not None:
                c.known_gaps.add("frame.user_data")
            else:
                c.eq(p + ".user_data", a.get("user_data"), None)
    # hanim hierarchies (parsed from frame ID_HANIM plugin payloads)
    oh = o.get("hanim_hierarchies") or []
    vh = v.get("hanim_hierarchies") or []
    if c.eq("hanim_hierarchy_count", len(vh), len(oh)):
        for hi, (vhier, ohier) in enumerate(zip(vh, oh)):
            compare_hanim_hierarchy(c, f"hanim[{hi}]", vhier, ohier)
    # atomics
    va = v.get("atomics") or []
    oa = o.get("atomics") or []
    if c.eq("num_atomics_list", len(va), len(oa)):
        for i, (a, b) in enumerate(zip(va, oa)):
            p = f"atomic[{i}]"
            c.eq(p + ".frame", a.get("frame"), b.get("frame"))
            c.eq(p + ".geometry", a.get("geometry"), b.get("geometry"))
            c.eq(p + ".flags", a.get("flags"), b.get("flags"))
            c.eq(p + ".matfx_effects", a.get("matfx_effects"), b.get("matfx_effects"))
            if b.get("legacy_skin_hierarchy", -1) != -1:
                c.known_gaps.add("atomic.legacy_skin_hierarchy")
            else:
                c.eq(p + ".legacy_skin_hierarchy", a.get("legacy_skin_hierarchy"), -1)
            if b.get("pipeline") is not None:
                c.known_gaps.add("atomic.pipeline")
            else:
                c.eq(p + ".pipeline", a.get("pipeline"), None)
            c.known_gaps.add("atomic.bounding_spheres")
    # geometries
    vg = v.get("geometries") or []
    og = o.get("geometries") or []
    v_plugins_added = False
    if c.eq("num_geometries_list", len(vg), len(og)):
        for i, (a, b) in enumerate(zip(vg, og)):
            p = f"geom[{i}]"
            for k in ("flags", "num_vertices", "num_triangles", "num_morph_targets",
                      "num_texcoord_sets", "has_colors", "has_mesh_header", "native"):
                c.eq(f"{p}.{k}", a.get(k), b.get(k))
            vbs = a.get("bounding_sphere") or {}
            obs = b.get("bounding_sphere") or {}
            c.vec3(p + ".bounding_sphere.center", vbs.get("center"), obs.get("center"), 1e-4)
            c.close(p + ".bounding_sphere.radius", vbs.get("radius"), obs.get("radius"), 1e-5)
            vlb = a.get("local_bounds")
            olb = b.get("local_bounds")
            if olb is None:
                c.eq(p + ".local_bounds", vlb, None)
            elif vlb is None:
                c.check(p + ".local_bounds_present", False, {"vine": None, "oracle": olb})
            else:
                c.vec3(p + ".local_bounds.min", vlb.get("min"), olb.get("min"), 1e-4)
                c.vec3(p + ".local_bounds.max", vlb.get("max"), olb.get("max"), 1e-4)
            for k in ("positions", "normals", "colors"):
                vv = a.get(k)
                oo = b.get(k)
                if oo is None:
                    c.eq(f"{p}.{k}", vv, None)
                elif vv is None:
                    c.check(f"{p}.{k}_present", False, {"vine": None, "oracle": oo})
                else:
                    c.eq(f"{p}.{k}.count", vv.get("count"), oo.get("count"))
                    c.eq(f"{p}.{k}.hash", vv.get("hash"), oo.get("hash"))
            vuv = a.get("uv_sets") or []
            ouv = b.get("uv_sets") or []
            if c.eq(p + ".uv_set_count", len(vuv), len(ouv)):
                for si, (x, y) in enumerate(zip(vuv, ouv)):
                    c.eq(f"{p}.uv_sets[{si}].count", x.get("count"), y.get("count"))
                    c.eq(f"{p}.uv_sets[{si}].hash", x.get("hash"), y.get("hash"))
            vtri = a.get("triangles")
            otri = b.get("triangles")
            if otri is None:
                c.eq(p + ".triangles", vtri, None)
            elif vtri is None:
                c.check(p + ".triangles_present", False, {"vine": None, "oracle": otri})
            else:
                c.eq(p + ".triangles.count", vtri.get("count"), otri.get("count"))
                c.eq(p + ".triangles.present", vtri.get("present"), otri.get("present"))
                c.eq(p + ".triangles.hash", vtri.get("hash"), otri.get("hash"))
                if otri.get("material_counts") is not None:
                    c.eq(p + ".triangles.material_counts",
                         vtri.get("material_counts"), otri.get("material_counts"))
            vmh = a.get("mesh")
            omh = b.get("mesh")
            if omh is None:
                c.eq(p + ".mesh", vmh, None)
            elif vmh is None:
                c.check(p + ".mesh_present", False, {"vine": None, "oracle": omh})
            else:
                for k in ("flags", "tristrip", "num_meshes", "total_indices"):
                    c.eq(f"{p}.mesh.{k}", vmh.get(k), omh.get(k))
                # librw assigns MeshHeader::serialNum at runtime (buildMeshes),
                # not in the DFF stream; Vine core leaves it 0.
                c.known_gaps.add("geometry.mesh.serial_num")
                vms = vmh.get("meshes") or []
                oms = omh.get("meshes") or []
                if c.eq(p + ".mesh.mesh_count", len(vms), len(oms)):
                    for mi, (x, y) in enumerate(zip(vms, oms)):
                        c.eq(f"{p}.mesh[{mi}].num_indices", x.get("num_indices"), y.get("num_indices"))
                        c.eq(f"{p}.mesh[{mi}].material_index", x.get("material_index"), y.get("material_index"))
                        c.eq(f"{p}.mesh[{mi}].indices_hash", x.get("indices_hash"), y.get("indices_hash"))
            # skin
            vsk = a.get("skin")
            osk = b.get("skin")
            if osk is None:
                c.eq(p + ".skin", vsk, None)
            elif vsk is None:
                c.check(p + ".skin_present", False, {"vine": None, "oracle": osk.get("num_bones")})
            else:
                for k in ("num_bones", "num_used_bones", "num_weights", "legacy_type",
                          "bone_limit", "num_meshes", "rle_size"):
                    c.eq(f"{p}.skin.{k}", vsk.get(k), osk.get(k))
                for k in ("inverse_matrices_hash", "indices_hash", "weights_hash",
                          "used_bones_hash"):
                    c.eq(f"{p}.skin.{k}", vsk.get(k), osk.get(k))
                c.known_gaps.add("skin.rle_data")
            if b.get("user_data") is not None:
                c.known_gaps.add("geometry.user_data")
            else:
                c.eq(p + ".user_data", a.get("user_data"), None)
            # morph target hashes
            vmt = a.get("morph_targets") or []
            omt = b.get("morph_targets") or []
            if c.eq(p + ".morph_target_count", len(vmt), len(omt)):
                for mi, (x, y) in enumerate(zip(vmt, omt)):
                    c.eq(f"{p}.morph[{mi}].has_vertices", x.get("has_vertices"), y.get("has_vertices"))
                    c.eq(f"{p}.morph[{mi}].has_normals", x.get("has_normals"), y.get("has_normals"))
                    if y.get("vertices_hash") is not None:
                        c.eq(f"{p}.morph[{mi}].vertices_hash", x.get("vertices_hash"),
                             y.get("vertices_hash"))
                    if y.get("normals_hash") is not None:
                        c.eq(f"{p}.morph[{mi}].normals_hash", x.get("normals_hash"),
                             y.get("normals_hash"))
            # materials
            vmat = a.get("materials") or []
            omat = b.get("materials") or []
            if c.eq(p + ".material_count", len(vmat), len(omat)):
                for mi, (x, y) in enumerate(zip(vmat, omat)):
                    mp = f"{p}.mat[{mi}]"
                    c.eq(mp + ".color_word_le", x.get("color_word_le"), y.get("color_word_le"))
                    c.eq(mp + ".color_rgba", x.get("color_rgba"), y.get("color_rgba"))
                    for k in ("ambient", "specular", "diffuse"):
                        c.close(mp + ".surface_props." + k,
                                x.get("surface_props", {}).get(k),
                                y.get("surface_props", {}).get(k), 1e-5)
                    c.eq(mp + ".textured", x.get("textured"), y.get("textured"))
                    compare_texture_ref(c, mp + ".texture",
                                        x.get("texture"), y.get("texture"))
                    compare_matfx(c, mp, x.get("matfx"), y.get("matfx"))
                    for key in ("uvanim", "user_data", "pipeline"):
                        if y.get(key) is not None:
                            c.known_gaps.add("material." + key)
                        else:
                            c.eq(f"{mp}.{key}", x.get(key), None)
                    c.known_gaps.add("material.ref_count")
    # world bounds
    vwb = v.get("world_bounds") or {}
    owb = o.get("world_bounds") or {}
    if owb:
        for k in ("min", "max", "center"):
            c.vec3(f"world_bounds.{k}", vwb.get(k), owb.get(k), 2e-4)
        c.close("world_bounds.radius", vwb.get("radius"), owb.get("radius"), 2e-4)
    # totals
    vt = v.get("totals") or {}
    ot = o.get("totals") or {}
    if ot:
        for k in ("frames", "geometries", "atomics", "lights", "cameras",
                  "vertices", "triangles", "materials", "textured_materials",
                  "indices"):
            c.eq("totals." + k, vt.get(k), ot.get(k))
    # plugin inventory (available plugin chunks) vs oracle raw extension types.
    oexts = o.get("raw_extensions") or []
    vexts = v.get("raw_extensions") or []
    oc = Counter(e.get("type") for e in oexts)
    vc = Counter(int(x) for x in (v.get("plugin_ids") or []))
    # NODENAME names are parsed into frame names in Vine; still present in
    # core frame plugins.  Compare all plugin chunk IDs we observed.
    if oc or vc:
        if oc == vc:
            c.check("plugin_ids_inventory", True)
        else:
            c.check("plugin_ids_inventory", False,
                    {"vine": dict(sorted(vc.items())), "oracle": dict(sorted(oc.items()))})
    # Full plugin payload hashes/versions match the raw extension scan.
    if oexts:
        def ext_key(e):
            return (int(e.get("type")), int(e.get("length", 0)),
                    str(e.get("payload_hash", "")).lower(),
                    int(e.get("version", 0)), int(e.get("build", 0)))
        vtup = Counter(ext_key(e) for e in vexts)
        otup = Counter(ext_key(e) for e in oexts)
        c.check("raw_extensions_payloads", vtup == otup, {
            "vine_count": len(vexts), "oracle_count": len(oexts),
            "only_vine": list((vtup - otup).items())[:4],
            "only_oracle": list((otup - vtup).items())[:4],
        })
    else:
        c.eq("raw_extensions_empty", len(vexts), 0)
    ext_types = set(oc)
    if 0x0253F2F9 in ext_types:
        c.known_gaps.add("geometry.extra_colors")
    if ext_types & {0x0253F2F8, 0x0253F2FA}:
        c.known_gaps.add("geometry.2dfx_collision_raw_payloads")
    c.known_gaps.update(["lights", "cameras"])
    if (o.get("lights") or []) or (o.get("cameras") or []):
        c.known_gaps.add("clump.lights_cameras_objects")
    return c


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--oracle", required=True)
    ap.add_argument("--vine", required=True)
    ap.add_argument("--report", default=None)
    ap.add_argument("--allow-mismatch", action="store_true",
                    help="return 0 even when comparisons have failures")
    args = ap.parse_args()

    oracle = json.loads(Path(args.oracle).read_text())
    vine = json.loads(Path(args.vine).read_text())
    report = {
        "schema": "librw-vine-core-comparison/1",
        "oracle": args.oracle,
        "vine": args.vine,
        "txds": [],
        "clumps": [],
        "known_gaps": [],
    }
    all_gaps: set[str] = set()
    txd_checks = []
    if len(oracle.get("txds", [])) != len(vine.get("txds", [])):
        report["txd_count_mismatch"] = {
            "oracle": len(oracle.get("txds", [])),
            "vine": len(vine.get("txds", [])),
        }
    for i, (v, o) in enumerate(zip(vine.get("txds", []), oracle.get("txds", []))):
        c = compare_txd(v, o)
        txd_checks.append(c)
        all_gaps.update(c.known_gaps)
        report["txds"].append({
            "label": c.label, "ok": len(c.mismatches) == 0,
            "checks": c.checks, "matched": c.matched,
            "mismatches": c.mismatches[:20],
            "mismatch_count": len(c.mismatches),
        })
    clump_checks = []
    if len(oracle.get("clumps", [])) != len(vine.get("clumps", [])):
        report["clump_count_mismatch"] = {
            "oracle": len(oracle.get("clumps", [])),
            "vine": len(vine.get("clumps", [])),
        }
    for i, (v, o) in enumerate(zip(vine.get("clumps", []), oracle.get("clumps", []))):
        c = compare_clump(v, o)
        clump_checks.append(c)
        all_gaps.update(c.known_gaps)
        report["clumps"].append({
            "label": c.label, "ok": len(c.mismatches) == 0,
            "checks": c.checks, "matched": c.matched,
            "mismatches": c.mismatches[:30],
            "mismatch_count": len(c.mismatches),
        })
    report["known_gaps"] = sorted(all_gaps)
    total_fail = sum(1 for c in txd_checks + clump_checks if c.mismatches)
    total_checks = sum(c.checks for c in txd_checks + clump_checks)
    total_matched = sum(c.matched for c in txd_checks + clump_checks)
    report["summary"] = {
        "ok": total_fail == 0 and "txd_count_mismatch" not in report and "clump_count_mismatch" not in report,
        "assets": len(txd_checks) + len(clump_checks),
        "failed_assets": total_fail,
        "checks": total_checks,
        "matched": total_matched,
        "mismatch_count": total_checks - total_matched,
        "txd_count": len(txd_checks),
        "clump_count": len(clump_checks),
        "known_gap_count": len(all_gaps),
    }
    if args.report:
        Path(args.report).write_text(json.dumps(report, indent=2) + "\n")
    for entry in report["txds"]:
        print(f"txd {entry['label']}: {'ok' if entry['ok'] else 'MISMATCH'} "
              f"({entry['matched']}/{entry['checks']} checks, {entry['mismatch_count']} mismatches)")
        if not entry["ok"]:
            for m in entry["mismatches"][:5]:
                print("  ", m)
    for entry in report["clumps"]:
        print(f"clump {entry['label']}: {'ok' if entry['ok'] else 'MISMATCH'} "
              f"({entry['matched']}/{entry['checks']} checks, {entry['mismatch_count']} mismatches)")
        if not entry["ok"]:
            for m in entry["mismatches"][:8]:
                print("  ", m)
    print(f"summary: ok={report['summary']['ok']} checks={total_matched}/{total_checks} "
          f"failed_assets={total_fail} known_gaps={len(all_gaps)} -> {args.report}")
    return 0 if (report["summary"]["ok"] or args.allow_mismatch) else 1


if __name__ == "__main__":
    raise SystemExit(main())
