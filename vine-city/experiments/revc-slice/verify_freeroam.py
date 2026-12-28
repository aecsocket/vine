#!/usr/bin/env python3
"""Independent verification for the reVC free-roam vertical slice.

Checks the reVC-aligned library tree and purity boundary, all unit-suite logs,
full-city streaming residency/collision stats, on-foot/shooting/vehicle
gameplay timeline, HUD/free-roam rendered PPM frames, and writes
out/freeroam_verification.json.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "out"
GTVC = ROOT / "vine-city/references/gtavc"
LIB = ROOT / "vine-city/revc"
CLEAR_RGB = (0x9F, 0xC5, 0xE8)
# Measured free-roam scenario state hash. Previous values: 249653925 (pre
# car/ped/camera parity), 3887357173 (base f8bdfd02 + HUD wiring). Updated in
# round-2 vehicles parity because CAutomobile/CPhysical physics now uses
# reference ProcessControl order (gravity+ApplyAirResistance -> sequential
# spring/damper -> transmission -> biased ProcessWheel) and strict vertical
# wheel ground/surface casts, which deliberately changes the driven trajectory
# while preserving deterministic reproducibility.
# Round-3 vehicle multibody/contact fidelity: ProcessWheel suspension anti-dive
# separate turn force, exact per-wheel FIXED/SPINNING/SKIDDING state
# persistence, burst/sand wheel-ratio adjustments and wet-road/context hooks
# deliberately changed the driven trajectory again (still 37.3m, 4 wheels
# contact).  Previous values: 249653925, 3887357173, 1392906524.
# Gameplay-player runtime migration (R3 PlayerControlContext/WeaponRuntime/IK)
# intentionally preserved the deterministic freeroam trajectory/hash:
# 850149922 unchanged.
GOLDEN_FREEROAM_HASH = 850149922

EXPECTED_LAYOUT = [
    "revc.vi",
    "math/math.vi", "math/vector.vi", "math/matrix.vi", "math/placeable.vi",
    "core/core.vi", "core/timer.vi", "core/clock.vi", "core/pad.vi",
    "core/pools.vi", "core/world.vi", "core/camera.vi", "core/cam.vi",
    "core/streaming.vi",
    "control/control.vi", "control/script.vi",
    "vehicles/vehicles.vi", "vehicles/transmission.vi",
    "vehicles/handling_mgr.vi", "vehicles/vehicle.vi",
    "vehicles/automobile.vi",
    "collision/collision.vi", "collision/col_model.vi", "collision/col_store.vi",
    "peds/peds.vi", "peds/ped.vi", "peds/player_ped.vi",
    "weapons/weapons.vi", "weapons/weapon.vi", "weapons/weapon_info.vi",
    "renderer/renderer.vi", "renderer/hud.vi", "renderer/radar.vi",
    "renderer/font.vi", "renderer/draw.vi",
    "entities/entities.vi", "entities/entity.vi", "entities/physical.vi",
    "modelinfo/modelinfo.vi", "modelinfo/base_model_info.vi",
    "modelinfo/model_info.vi",
    "buildings/buildings.vi", "buildings/building.vi",
    "animation/animation.vi", "animation/animation_id.vi",
    "animation/anim_blend_list.vi", "animation/anim_blend_sequence.vi",
    "animation/anim_blend_node.vi", "animation/anim_blend_hierarchy.vi",
    "animation/anim_blend_clump_data.vi", "animation/anim_blend_association.vi",
    "animation/anim_blend_assoc_group.vi", "animation/rp_anim_blend.vi",
    "animation/frame_update.vi", "animation/anim_manager.vi",
    "animation/cutscene_mgr.vi", "animation/bones.vi",
]

UNIT_MARKERS = [
    ("tests_core", "ALL_REVC_CORE_TESTS ok=true"),
    ("tests_buffer", "ALL_REVC_BUFFER_TESTS ok=true"),
    ("tests_script", "ALL_REVC_SCRIPT_TESTS ok=true"),
    ("tests_vehicle", "ALL_REVC_VEHICLE_TESTS ok=true"),
    ("tests_collision", "ALL_REVC_COLLISION_TESTS ok=true"),
    ("tests_weapon", "ALL_REVC_WEAPON_TESTS ok=true"),
    ("tests_ped", "ALL_REVC_PED_TESTS ok=true"),
    ("tests_hud", "ALL_REVC_HUD_TESTS ok=true"),
    ("tests_camera", "ALL_REVC_CAMERA_TESTS ok=true"),
    ("tests_assets", "ALL_REVC_ASSET_TESTS ok=true"),
    ("tests_streaming", "ALL_REVC_STREAMING_TESTS ok=true"),
    ("tests_parity_modules", "ALL_REVC_PARITY_MODULE_TESTS ok=true"),
    ("tests_parity_animation", "ALL_REVC_PARITY_ANIMATION ok=true"),
    ("tests_runtime_integration", "ALL_REVC_RUNTIME_INTEGRATION ok=true"),
    ("freeroam", "ALL_REVC_FREEROAM ok=true"),
]


class Results:
    def __init__(self):
        self.checks: dict[str, bool] = {}
        self.details: dict[str, str] = {}

    def check(self, name: str, cond: bool, detail: str = ""):
        self.checks[name] = bool(cond)
        if detail:
            self.details[name] = detail
        print(("PASS " if cond else "FAIL ") + name + ((" :: " + detail) if detail else ""))


def read_ppm(path: Path):
    data = path.read_bytes()
    m = re.match(rb"P6\n(\d+) (\d+)\n255\n", data)
    if not m:
        raise ValueError(f"{path}: not P6 PPM")
    w, h = int(m.group(1)), int(m.group(2))
    pix = data[m.end():]
    if len(pix) != w * h * 3:
        raise ValueError(f"{path}: bad pixel count")
    return w, h, pix


def ppm_stats(img, clear=CLEAR_RGB):
    w, h, p = img
    non = 0
    colors = set()
    for i in range(0, len(p), 3):
        c = (p[i], p[i + 1], p[i + 2])
        if c != clear:
            non += 1
            if len(colors) < 65536:
                colors.add(c)
    return {
        "width": w, "height": h,
        "non_background_pixels": non,
        "unique_colors": len(colors),
    }


def check_boundary(r: Results):
    files = sorted(LIB.rglob("*.vi"))
    missing = [rel for rel in EXPECTED_LAYOUT if not (LIB / rel).exists()]
    stale = [p.name for p in LIB.glob("*.vi") if p.name != "revc.vi"]
    r.check("structure.revc_aligned_tree", not missing and not stale,
            f"missing={missing} stale_flat={stale}")
    bad_io, bad_file, bad_caps, bad_conc, placeholders = [], [], [], [], []
    for p in files:
        src = "\n".join(line.split("//", 1)[0] for line in p.read_text().splitlines())
        rel = str(p.relative_to(ROOT))
        if "&IO" in src:
            bad_io.append(rel)
        if re.search(r"(?<![A-Za-z0-9_])from_(?:file|path)\b", src):
            bad_file.append(rel)
        if "#hivm::caps" in src or re.search(r"\bAsset\b", src) or "#kernel" in src:
            bad_caps.append(rel)
        if re.search(r"\b(Arc|Mutex|RwLock|std::thread|thread|spawn)\b", src):
            bad_conc.append(rel)
        if "PLACEHOLDER" in src:
            placeholders.append(rel)
    r.check("boundary.no_raw_io_or_kernel_in_revc", not bad_io and not bad_caps,
            f"io={bad_io} caps={bad_caps}")
    r.check("boundary.no_host_file_reads_in_revc", not bad_file, f"files={bad_file}")
    r.check("boundary.no_shared_mutable_or_threads", not bad_conc, f"files={bad_conc}")
    r.check("boundary.no_placeholder_modules", not placeholders, f"files={placeholders}")


def check_runtime_wiring(r: Results, s: dict):
    exp = ROOT / "vine-city/experiments"
    freeroam = (exp / "revc-slice/freeroam.vi").read_text()
    play = (exp / "revc-play/play.vi").read_text()
    slice_src = (exp / "revc-slice/slice.vi").read_text()
    bridge = (exp / "revc-play/runtime_bridge.vi").read_text()
    r.check("runtime.no_static_frame0_pose",
            "rig_pose_from_ifp" not in freeroam
            and "rig_pose_from_ifp" not in play
            and "rig_pose_from_ifp" not in slice_src,
            "no rig_pose_from_ifp frame-0 pose in freeroam/play/slice")
    r.check("runtime.ported_anim_camera_vehicle_wired",
            all(tok in freeroam for tok in (
                "player_anim_runtime_update", "player_anim_runtime_apply",
                "player_camera_update_foot", "player_camera_update_vehicle",
                "automobile_process_control"))
            and all(tok in play for tok in (
                "player_anim_runtime_update", "player_anim_runtime_apply",
                "player_camera_update_foot", "player_camera_update_vehicle",
                "automobile_process_control"))
            and all(tok in bridge for tok in (
                "anim_manager_load_anim_files_with_rig",
                "anim_manager_blend_animation",
                "rp_anim_blend_clump_update_animations",
                "camera_rig_process_frame",
                "camera_rig_avoid_the_geometry_with_hit")),
            "ported AnimManager/CameraRig/Automobile adapters referenced")
    r.check("runtime.legacy_camera_bypassed_in_play_freeroam",
            "free_camera_" not in freeroam and "free_camera_" not in play,
            "play/freeroam no longer call legacy free_camera_*")
    r.check("runtime.slice_v0_fallback_documented",
            "vehicle_update_slice_pad" in slice_src
            and "PlayerPed" in slice_src
            and "compatibility fallback" in slice_src,
            "slice keeps frozen V0 fallback without player pose")
    r.check("runtime.freeroam_anim_camera_stats",
            s.get("runtime_anim_loaded") is True
            and int(s.get("runtime_anim_updates", 0)) >= 50
            and int(s.get("runtime_anim_switches", 0)) >= 1
            and int(s.get("runtime_camera_frames", 0)) == int(s.get("ticks", 0))
            and int(s.get("runtime_camera_avoid_hits", -1)) >= 0,
            f"anim_loaded={s.get('runtime_anim_loaded')} "
            f"anim_updates={s.get('runtime_anim_updates')} "
            f"anim_switches={s.get('runtime_anim_switches')} "
            f"camera_frames={s.get('runtime_camera_frames')} "
            f"avoid_hits={s.get('runtime_camera_avoid_hits')}")
    log = (OUT / "freeroam.log").read_text() if (OUT / "freeroam.log").exists() else ""
    r.check("runtime.freeroam_runtime_log_marker",
            "player_anim_runtime loaded=true" in log
            and "freeroam_runtime anim_loaded=true" in log,
            "freeroam runtime diagnostics present")
    r.check("runtime.hud_draw_ex_radar_tiles_icons_wired",
            all(tok in play for tok in (
                "hud_draw_ex", "radar_tiles_load_from_img",
                "hud_runtime_load_weapon_icons"))
            and all(tok in freeroam for tok in (
                "hud_draw_ex", "radar_tiles_load_from_img",
                "hud_runtime_load_weapon_icons"))
            and "hud_draw(" not in play and "hud_draw(" not in freeroam
            and all(tok in bridge for tok in (
                "hud_runtime_load_weapon_icon", "hud_assets_set_weapon_icon",
                "radar_range_for_speed")),
            "play/freeroam draw through hud_draw_ex with real radar tiles/icons")
    r.check("runtime.freeroam_hud_authentic_assets_log",
            "freeroam_hud radar_tiles=64 count=64" in log
            and "colt45_icon=true" in log
            and "hud_assets textures=" in log and "text=true" in log
            and "freeroam_hud_runtime tiles=64 tiles_count=64" in log
            and "colt45=true" in log,
            "freeroam HUD asset/runtime log markers present")
    r.check("runtime.script_blip_source_and_owned_runtime_wired",
            all(tok in play for tok in (
                "hud_runtime_sync_owned_script_blips",
                "hud_runtime_set_player_z",
                "hud_assets_load_text_gxt", "TEXT/american.gxt"))
            and all(tok in freeroam for tok in (
                "hud_runtime_sync_owned_script_blips",
                "hud_runtime_set_player_z",
                "hud_assets_load_text_gxt", "TEXT/american.gxt"))
            and all(tok in bridge for tok in (
                "script_runtime_new", "script: ScriptRuntime",
                "hud_runtime_sync_owned_script_blips",
                "hud_runtime_sync_script_blips_at",
                "radar_blip_from_script_at", "player_z",
                "radius", "source_handle")),
            "HudRuntime owns ScriptRuntime blip source and play/freeroam sync it per frame")
    r.check("runtime.freeroam_script_blips_empty_reference_consistent",
            "script_blips=0" in log,
            "default free-roam has no active script blips (no invented radar traces)")
    r.check("runtime.gameplay_process_control_ik_weapon_wired",
            all(tok in play for tok in (
                "gameplay_runtime_new", "gameplay_begin_tick",
                "gameplay_process_control", "gameplay_apply_shot",
                "gameplay_scan_aim", "gameplay_apply_vehicle_damage",
                "gameplay_vehicle_enter_weapons", "gameplay_vehicle_exit_weapons",
                "gameplay_vehicle_fire", "gameplay_inflict_damage",
                "gameplay_respawn", "player_anim_runtime_update_gameplay",
                "player_anim_runtime_set_look_ik", "player_anim_runtime_set_gun_ik"))
            and all(tok in freeroam for tok in (
                "gameplay_runtime_new", "gameplay_begin_tick",
                "gameplay_process_control", "gameplay_apply_shot",
                "gameplay_scan_aim", "player_anim_runtime_update_gameplay",
                "player_anim_runtime_set_look_ik",
                "player_anim_runtime_set_gun_ik"))
            and all(tok in bridge for tok in (
                "player_process_control", "weapon_runtime_fire",
                "ped_ik_apply_pose", "gameplay_apply_vehicle_damage",
                "vehicle_inflict_damage", "player_inflict_damage",
                "player_respawn", "gameplay_vehicle_enter_weapons",
                "gameplay_vehicle_exit_weapons", "gameplay_raycast_target"))
            and "freeroam_gameplay frames=216" in log
            and "shots=4 world_hits=4" in log
            and "ik_look=" in log and "ik_gun=" in log,
            "play/freeroam use faithful PlayerControlContext ProcessControl + "
            "WeaponRuntime + gameplay targets/IK hooks")

def check_unit_logs(r: Results):
    for name, marker in UNIT_MARKERS:
        p = OUT / f"{name}.log"
        text = p.read_text() if p.exists() else ""
        r.check(f"unit.{name}", marker in text, marker)
        if name.startswith("tests_"):
            r.check(f"unit.{name}_no_fail",
                    " ok=false" not in text and "FAIL" not in text and bool(text),
                    f"bytes={len(text)}")


def check_city_oracle(r: Results, s: dict):
    # Independent manifest counts from the real gta_vc.dat text.
    manifest = (GTVC / "data/gta_vc.dat").read_text(errors="ignore")
    ides = len(re.findall(r"(?m)^IDE\s+", manifest))
    ipls = len(re.findall(r"(?m)^IPL\s+", manifest))
    r.check("oracle.manifest_31_ide_36_ipl",
            ides == 31 and ipls == 36 and s.get("city_ides") == ides
            and s.get("city_ipls") == ipls,
            f"manifest={ides}/{ipls} stats={s.get('city_ides')}/{s.get('city_ipls')}")
    r.check("oracle.full_city_loaded",
            s.get("city_directives") == 71
            and s.get("city_ide_files") == 31
            and s.get("city_ipl_files") == 36
            and s.get("city_col_files") == 33
            and s.get("city_ide_models") == 4418
            and s.get("world_placements") == 9114
            and s.get("world_sectors") == 1755
            and s.get("collision_models") == 4245,
            f"directives={s.get('city_directives')} ide/i={s.get('city_ide_files')}/{s.get('city_ipl_files')} "
            f"cols={s.get('city_col_files')} ide_models={s.get('city_ide_models')} "
            f"placements={s.get('world_placements')} sectors={s.get('world_sectors')} "
            f"col_models={s.get('collision_models')}")


def check_streaming(r: Results, s: dict):
    r.check("streaming.initial_resident",
            int(s.get("streaming_initial_sectors", 0)) > 0
            and int(s.get("streaming_initial_placements", 0)) > 0
            and int(s.get("streaming_initial_col_active", 0)) > 0
            and int(s.get("streaming_initial_cache_models", 0)) > 0
            and int(s.get("streaming_initial_cache_txds", 0)) > 0,
            f"sectors={s.get('streaming_initial_sectors')} placements={s.get('streaming_initial_placements')} "
            f"col={s.get('streaming_initial_col_active')} models={s.get('streaming_initial_cache_models')} "
            f"txds={s.get('streaming_initial_cache_txds')}")
    init_ids = s.get("streaming_initial_sector_ids", [])
    final_ids = s.get("streaming_final_sector_ids", [])
    initial_sectors = int(s.get("streaming_initial_sectors", 0))
    loaded = int(s.get("streaming_sectors_loaded", 0))
    unloaded = int(s.get("streaming_sectors_unloaded", 0))
    r.check("streaming.movement_loads_new_sectors",
            loaded > initial_sectors and len(final_ids) > 0,
            f"loaded={loaded} initial={initial_sectors}")
    r.check("streaming.movement_unloads_old_sectors",
            unloaded > 0 and len(final_ids) < loaded,
            f"unloaded={unloaded} loaded={loaded} final={len(final_ids)}")
    r.check("streaming.active_sector_set_changes",
            set(init_ids) != set(final_ids) and len(set(final_ids)) == len(final_ids),
            f"initial={init_ids} final={final_ids}")
    r.check("streaming.active_counts_consistent",
            int(s.get("streaming_sectors_active", -1)) == len(final_ids)
            and int(s.get("streaming_collision_active", -1)) == int(s.get("streaming_collision_world_count", -2))
            and int(s.get("streaming_instances_active", 0)) > 0,
            f"active={s.get('streaming_sectors_active')} ids={len(final_ids)} "
            f"col={s.get('streaming_collision_active')}/{s.get('streaming_collision_world_count')} "
            f"inst={s.get('streaming_instances_active')}")
    r.check("streaming.collision_follows_sectors",
            int(s.get("streaming_collision_removed", 0)) > 0
            and int(s.get("streaming_collision_added", 0)) > int(s.get("streaming_initial_col_active", 0))
            and not s.get("streaming_collision_add_failed", 0),
            f"added={s.get('streaming_collision_added')} removed={s.get('streaming_collision_removed')} "
            f"active={s.get('streaming_collision_active')} failed={s.get('streaming_collision_add_failed')}")
    r.check("streaming.models_and_txds_loaded_reused",
            int(s.get("streaming_models_loaded", 0)) >= int(s.get("streaming_initial_cache_models", 0))
            and int(s.get("streaming_models_reused", 0)) > 0
            and int(s.get("streaming_txds_loaded", 0)) > 0
            and int(s.get("streaming_img_reads", 0)) > 0
            and int(s.get("streaming_img_bytes", 0)) > 0,
            f"models={s.get('streaming_models_loaded')} reused={s.get('streaming_models_reused')} "
            f"txds={s.get('streaming_txds_loaded')} img={s.get('streaming_img_reads')}/{s.get('streaming_img_bytes')}")
    max_m = int(s.get("streaming_max_models", 0))
    max_t = int(s.get("streaming_max_txds", 0))
    r.check("streaming.residency_bounded",
            int(s.get("streaming_cache_models", 0)) <= max_m
            and int(s.get("streaming_cache_txds", 0)) <= max_t
            and int(s.get("streaming_budget_overflows", 0)) == 0,
            f"cache_models={s.get('streaming_cache_models')}/{max_m} "
            f"cache_txds={s.get('streaming_cache_txds')}/{max_t} "
            f"overflows={s.get('streaming_budget_overflows')}")
    r.check("streaming.evicted_or_reused_cache",
            int(s.get("streaming_models_evicted", 0)) > 0
            or int(s.get("streaming_txds_evicted", 0)) > 0
            or int(s.get("streaming_models_reused", 0)) > 10,
            f"models_evicted={s.get('streaming_models_evicted')} "
            f"txds_evicted={s.get('streaming_txds_evicted')} reused={s.get('streaming_models_reused')}")


def check_gameplay(r: Results, s: dict):
    r.check("gameplay.schema", s.get("schema") == "revc-vslice-freeroam/2")
    r.check("gameplay.dims_ticks", s.get("width") == 320 and s.get("height") == 180 and s.get("ticks") == 216,
            f"{s.get('width')}x{s.get('height')} ticks={s.get('ticks')}")
    tl = s.get("timeline", [])
    r.check("gameplay.timeline", len(tl) == 4 and [t.get("tick") for t in tl] == [18, 48, 120, 215],
            f"ticks={[t.get('tick') for t in tl]}")
    if len(tl) == 4:
        t_shoot, t_run, t_drive, t_exit = tl
        spawn = s.get("player_spawn", [0, 0, 0])
        run_dist = math.dist(spawn, t_run["pos"])
        drive_dist = math.dist(t_run["pos"], t_drive["pos"])
        r.check("gameplay.on_foot_run_moves", run_dist > 1.5,
                f"dist={run_dist:.3f} pos={t_run['pos']}")
        r.check("gameplay.vehicle_drives", drive_dist > 8.0 and float(t_drive["speed"]) > 0.02,
                f"dist={drive_dist:.3f} speed={t_drive['speed']} pos={t_drive['pos']}")
        exit_car_dist = math.dist(s.get("vehicle_final_pos", [0, 0, 0]), t_exit["pos"])
        r.check("gameplay.exit_moves_on_foot",
                exit_car_dist < 4.0 and abs(float(t_exit["speed"])) < 0.5,
                f"pos={t_exit['pos']} car_dist={exit_car_dist:.3f} speed={t_exit['speed']}")
        r.check("gameplay.visual_culling_evolves",
                t_shoot.get("stream_sectors") != t_exit.get("stream_sectors")
                or t_drive.get("stream_col_active") != t_shoot.get("stream_col_active"),
                f"sector_counts={[t.get('stream_sectors') for t in tl]} "
                f"col_counts={[t.get('stream_col_active') for t in tl]}")
    r.check("gameplay.shooting",
            int(s.get("shots_fired", 0)) > 0
            and int(s.get("shots_hit", 0)) > 0
            and int(s.get("shots_hit", 0)) <= int(s.get("shots_fired", 0))
            and int(s.get("weapon_type", -1)) == 17
            and int(s.get("last_hit_model", -1)) >= 0
            and float(s.get("last_hit_distance", 0)) > 0.0,
            f"shots={s.get('shots_fired')}/{s.get('shots_hit')} weapon={s.get('weapon_type')} "
            f"model={s.get('last_hit_model')} dist={s.get('last_hit_distance')}")
    r.check("gameplay.enter_exit_vehicle",
            s.get("entered_vehicle") is True and s.get("exited_vehicle") is True
            and s.get("player_in_vehicle") is False
            and int(s.get("enter_tick", -1)) == 56 and int(s.get("exit_tick", -1)) == 211
            and s.get("vehicle_occupied") is False,
            f"enter={s.get('enter_tick')} exit={s.get('exit_tick')} "
            f"player_in={s.get('player_in_vehicle')} occupied={s.get('vehicle_occupied')}")
    r.check("gameplay.vehicle_ground_contact",
            s.get("vehicle_on_ground") is True
            and int(s.get("vehicle_contacts", 0)) >= 2
            and s.get("player_final_on_ground") is True
            and float(s.get("player_ground_z", -999)) > 5.0,
            f"on_ground={s.get('vehicle_on_ground')} contacts={s.get('vehicle_contacts')} "
            f"player_ground={s.get('player_ground_z')} player_on_ground={s.get('player_final_on_ground')}")
    r.check("gameplay.state_and_clock",
            int(s.get("state_hash", 0)) != 0
            and int(s.get("clock_seconds", 0)) > 0
            and int(s.get("ammo_clip", 0)) >= 0,
            f"hash={s.get('state_hash')} clock={s.get('clock_seconds')} ammo={s.get('ammo_clip')}/{s.get('ammo_reserve')}")
    if GOLDEN_FREEROAM_HASH:
        r.check("gameplay.golden_hash", int(s.get("state_hash", 0)) == GOLDEN_FREEROAM_HASH,
                f"obs={s.get('state_hash')} exp={GOLDEN_FREEROAM_HASH}")


def check_frames(r: Results, s: dict):
    frames = s.get("frames", [])
    r.check("frames.count", len(frames) == 4, f"count={len(frames)}")
    media = []
    hashes = []
    for i, fr in enumerate(frames):
        p = HERE / fr["file"]
        if not p.exists():
            r.check(f"frames.{i}_exists", False, str(p))
            continue
        img = read_ppm(p)
        st = ppm_stats(img)
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        hashes.append(h)
        media.append({"file": fr["file"], "sha256": h, **st})
        r.check(f"frames.{i}_nonblank",
                st["non_background_pixels"] > 1000 and st["unique_colors"] > 100,
                f"nonbg={st['non_background_pixels']} colors={st['unique_colors']}")
        r.check(f"frames.{i}_dims",
                st["width"] == s.get("width") and st["height"] == s.get("height"),
                f"{st['width']}x{st['height']}")
    r.check("frames.distinct", len(hashes) == 4 and len(set(hashes)) == 4,
            f"distinct={len(set(hashes))}/{len(hashes)}")
    sheet = OUT / "freeroam_contact_sheet.png"
    r.check("frames.contact_sheet_preview",
            (not (OUT / "freeroam_shoot.png").exists()) or (sheet.exists() and sheet.stat().st_size > 10000),
            f"sheet={sheet.exists()}")
    (OUT / "freeroam_media_hashes.json").write_text(json.dumps(media, indent=2) + "\n")
    return media


def main() -> int:
    r = Results()
    stats_path = OUT / "freeroam_stats.json"
    stats = json.loads(stats_path.read_text()) if stats_path.exists() else {}
    check_boundary(r)
    check_unit_logs(r)
    check_runtime_wiring(r, stats)
    if stats:
        check_city_oracle(r, stats)
        check_streaming(r, stats)
        check_gameplay(r, stats)
        check_frames(r, stats)
    else:
        r.check("freeroam.stats_present", False, str(stats_path))
    ok = all(r.checks.values())
    report = {"ok": ok, "checks": r.checks, "details": r.details}
    (OUT / "freeroam_verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"wrote {OUT / 'freeroam_verification.json'} ok={ok} ({sum(r.checks.values())}/{len(r.checks)})")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
