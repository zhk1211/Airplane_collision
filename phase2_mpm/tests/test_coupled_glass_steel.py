"""Verification tests for coupled brittle-glass vs. elastoplastic-steel physics & XPBD gravity falling."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
import taichi as ti

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from phase2_mpm.aircraft_sdf import (
    AIRCRAFT_SCALE,
    BOEING_747_PARTS,
    AircraftSDFRig,
    euler_xyz_matrix,
    eval_phase1_aircraft_pose,
)
from phase2_mpm.glass_fracture import (
    CDMPMGlassSolver,
    RigidGlassShardSystem,
    build_voronoi_curtain_wall,
)
from phase2_mpm.mpm_solver import MAT_GLASS, MAT_STEEL, MLSMpmSolver, MaterialParams, init_taichi
from phase2_mpm.xpbd_debris import XPBDFallingSteelBar, XPBDFallingSteelSystem, query_boxes_sdf_numpy


def test_steel_vs_glass_stiffness_and_fracture_sequence() -> None:
    ti.reset()
    init_taichi("auto")

    params = MaterialParams()
    assert params.steel_E / params.glass_E == pytest.approx(3.0, rel=1e-4)

    spacing = 0.25
    ys = np.arange(0.5, 4.51, spacing)
    zs = np.array([-0.125, 0.125], dtype=np.float32)

    # Glass strip on left (x in [-2.2, -1.0]) and matching steel strip on right (x in [1.0, 2.2])
    xs_g = np.arange(-2.2, -0.99, spacing)
    xs_s = np.arange(1.0, 2.21, spacing)
    g_pts = np.stack(np.meshgrid(xs_g, ys, zs, indexing="ij"), axis=-1).reshape(-1, 3).astype(np.float32)
    s_pts = np.stack(np.meshgrid(xs_s, ys, zs, indexing="ij"), axis=-1).reshape(-1, 3).astype(np.float32)

    pts = np.concatenate([g_pts, s_pts], axis=0)
    mats = np.concatenate(
        [
            np.full(len(g_pts), MAT_GLASS, dtype=np.int32),
            np.full(len(s_pts), MAT_STEEL, dtype=np.int32),
        ]
    )
    n = len(pts)
    pinned = np.where((pts[:, 1] <= 0.80) | (pts[:, 1] >= 4.20), 1, 0).astype(np.int32)

    # Wide rigid impactor hits both glass and steel simultaneously at -15 m/s
    rig = AircraftSDFRig.single_box((3.0, 0.65, 0.50), mass=100_000.0, constrain_ground=False)
    rig.set_pose(np.array([0.0, 2.5, 0.90], dtype=np.float32), np.array([0.0, 0.0, -15.0], dtype=np.float32))

    solver = MLSMpmSolver(
        domain_min=(-4.0, -0.5, -5.0),
        domain_max=(4.0, 6.0, 3.0),
        dx=0.45,
        max_particles=n + 32,
        rig=rig,
        params=params,
        two_way_coupling=False,
    )
    solver.load_particles(
        positions=pts,
        mat_ids=mats,
        vol0=np.full(n, spacing ** 3, dtype=np.float32),
        pinned=pinned,
    )

    first_glass_shatter_step = -1
    first_steel_snap_step = -1
    glass_m = mats == MAT_GLASS
    steel_m = mats == MAT_STEEL

    for step_idx in range(1, 14):
        solver.step(1.0 / 60.0, substep_dt=2.0e-4)
        st = solver.export_state()
        assert np.all(np.isfinite(st["x"]))
        if first_glass_shatter_step < 0 and float(np.mean(st["damage"][glass_m] > 0.5)) >= 0.20:
            first_glass_shatter_step = step_idx
        if first_steel_snap_step < 0 and float(st["damage"][steel_m].max()) >= 0.85:
            first_steel_snap_step = step_idx

    st_end = solver.export_state()
    assert first_glass_shatter_step > 0
    # Glass fractures purely brittle (0 plastic strain) before steel completes ductile failure
    assert float(st_end["plastic_strain"][glass_m].max()) == 0.0
    assert float(st_end["plastic_strain"][steel_m].max()) > 0.02
    assert float(st_end["damage"][glass_m].mean()) > float(st_end["damage"][steel_m].mean())
    if first_steel_snap_step > 0:
        assert first_glass_shatter_step <= first_steel_snap_step


def test_steel_frame_distortion_triggers_glass_fracture() -> None:
    ti.reset()
    init_taichi("auto")

    wall = build_voronoi_curtain_wall(ds=0.28, cols=2, rows=2, col_offset=4)
    solver = CDMPMGlassSolver(
        domain_min=wall["domain_min"],
        domain_max=wall["domain_max"],
        dx=wall["dx"],
        max_particles=len(wall["positions"]) + 64,
        rig=None,
    )
    solver.load_particles(
        positions=wall["positions"],
        vol0=wall["vol0"],
        pinned=wall["pinned"],
        shard_id=wall["shard_id"],
        bay_col=wall["bay_col"],
        bay_row=wall["bay_row"],
        is_edge=wall["is_edge"],
    )
    shards = RigidGlassShardSystem(wall["shards"])

    bay_motion = {
        "bay_4_1": {
            "disp_mag": 1.65,
            "rack_strain": 0.045,
            "vel": [0.2, -3.0, -1.4],
            "frac_released": 0.4,
            "collapsed": True,
        }
    }
    rig_vel = np.zeros(3, dtype=np.float32)
    dt = 1.0 / 24.0
    for f in range(12):
        solver.apply_steel_frame_coupling(bay_motion, dt)
        solver.step(dt, substep_dt=2.0e-4)
        shards.sync_from_mpm(solver, (f + 1) * dt, bay_frame_motion=bay_motion)
        shards.step_rigid_shards(dt, [], rig_vel)

    det_4_1 = [s for s in shards.shards if s.bay_key == "bay_4_1" and s.state == 2]
    assert len(det_4_1) >= 4
    avg_drop = float(np.mean([s.rest_center[1] - s.pos[1] for s in det_4_1]))
    assert avg_drop > 0.35


def test_xpbd_falling_steel_bar_gravity_and_floor_bounce() -> None:
    sys_xpbd = XPBDFallingSteelSystem()
    local_pts = np.array([[-1.4, -0.5, 0.0], [0.0, 0.2, 0.0], [1.4, -0.5, 0.0]], dtype=np.float32)
    mass = 180.0
    inv_inertia = np.diag([1.0 / 40.0, 1.0 / 120.0, 1.0 / 120.0]).astype(np.float32)
    bar = XPBDFallingSteelBar(
        bar_id=0,
        role="ring_beam",
        role_idx=3,
        radius=0.095,
        plastic_strain=0.18,
        detach_time=5.4,
        local_pts=local_pts,
        mass=mass,
        inv_mass=1.0 / mass,
        inv_inertia_body=inv_inertia,
        pos=np.array([0.0, 12.0, -2.0], dtype=np.float32),
        rot=np.eye(3, dtype=np.float32),
        vel=np.array([0.0, 0.0, -1.5], dtype=np.float32),
        omega=np.array([1.2, 0.4, -0.9], dtype=np.float32),
    )
    sys_xpbd.bars.append(bar)

    rig = AircraftSDFRig.single_box((4.0, 0.4, 1.5), mass=200_000.0, constrain_ground=False)
    rig.set_pose(np.array([0.0, 5.2, -2.2], dtype=np.float32), np.zeros(3, dtype=np.float32))
    rig_boxes = rig.get_world_part_boxes()
    zero_v = np.zeros(3, dtype=np.float32)

    min_vy = 0.0
    for _ in range(45):
        sys_xpbd.step(1.0 / 30.0, rig_boxes, zero_v)
        assert np.all(np.isfinite(bar.pos))
        assert np.all(np.isfinite(bar.vel))
        assert np.all(np.isfinite(bar.rot))
        min_vy = min(min_vy, float(bar.vel[1]))
        assert float(bar.world_pts()[:, 1].min()) >= -0.02

    assert min_vy < -4.0
    assert float(bar.pos[1]) < 9.0


def test_exported_replays_continuous_gravity_falling() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    glass_path = repo_root / "public" / "phase2_glass_replay.json"
    collapse_path = repo_root / "public" / "phase2_collapse_replay.json"
    if not glass_path.exists() or not collapse_path.exists():
        pytest.skip("Exported replays not present yet")

    g_data = json.loads(glass_path.read_text(encoding="utf-8"))
    c_data = json.loads(collapse_path.read_text(encoding="utf-8"))

    assert len(g_data["coveredBays"]) == 30
    assert len(g_data["frames"]) == len(c_data["frames"])
    fps = float(g_data["fps"])
    t0 = float(g_data["startTime"])

    # Check continuous active gravity falling across early, mid, and late crash windows
    late_glass_ys: list[float] = []
    early_glass_ys: list[float] = []
    early_steel_ys: list[float] = []
    late_steel_ys: list[float] = []

    first_glass_t = None
    first_steel_t = None
    max_det_glass = 0
    max_fall_steel = 0

    for f_idx, (gf, cf) in enumerate(zip(g_data["frames"], c_data["frames"])):
        sim_t = t0 + f_idx / fps
        det_g = [s[2] for s in gf if s[0] == 2]
        fall_s = [0.5 * (b[3] + b[6]) for b in cf.get("fallingBars", [])]
        max_det_glass = max(max_det_glass, len(det_g))
        max_fall_steel = max(max_fall_steel, len(fall_s))

        if first_glass_t is None and len(det_g) > 0:
            first_glass_t = sim_t
        if first_steel_t is None and len(fall_s) > 0:
            first_steel_t = sim_t

        if 5.2 <= sim_t <= 6.2 and det_g:
            early_glass_ys.append(float(np.mean(det_g)))
        if 9.5 <= sim_t <= 11.8 and det_g:
            late_glass_ys.append(float(np.mean(det_g)))
        if 5.5 <= sim_t <= 6.8 and fall_s:
            early_steel_ys.append(float(np.mean(fall_s)))
        if 9.5 <= sim_t <= 11.8 and fall_s:
            late_steel_ys.append(float(np.mean(fall_s)))

        for s in gf:
            assert np.all(np.isfinite(s))
        for b in cf.get("fallingBars", []):
            assert np.all(np.isfinite(b))

    assert max_det_glass >= 120
    assert max_fall_steel >= 25
    assert first_glass_t is not None and first_steel_t is not None
    assert first_glass_t <= first_steel_t
    assert early_glass_ys and late_glass_ys
    assert early_steel_ys and late_steel_ys
    # Net downward gravity fall from early to late window
    assert np.mean(late_glass_ys) < np.mean(early_glass_ys) - 0.5
    assert np.mean(late_steel_ys) < np.mean(early_steel_ys) - 0.5


def test_no_intact_steel_column_clips_aircraft_at_t10() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    collapse_path = repo_root / "public" / "phase2_collapse_replay.json"
    if not collapse_path.exists():
        pytest.skip("Exported collapse replay not present yet")

    c_data = json.loads(collapse_path.read_text(encoding="utf-8"))
    fps = float(c_data["fps"])
    t0 = float(c_data["startTime"])
    f_idx = int(round((10.0 - t0) * fps))
    segs = np.asarray(c_data["frames"][f_idx]["steelSegs"], dtype=np.float32)

    p, r, _ = eval_phase1_aircraft_pose(10.0, fps=24.0)
    boxes = []
    for part in BOEING_747_PARTS:
        c = p + r @ (np.array(part.local_center, np.float32) * AIRCRAFT_SCALE)
        h = np.array(part.local_half_extents, np.float32) * AIRCRAFT_SCALE
        rot_l = euler_xyz_matrix(*part.local_euler)
        boxes.append({"name": part.name, "center": c, "half_extents": h, "rotation": r @ rot_l})

    vert = segs[np.abs(segs[:, 5] - segs[:, 2]) > 0.45]
    # No ghost clear-span interior columns at z <= -25.0 below y = 10.0m
    rear_low = vert[(vert[:, 3] <= -25.0) & (np.minimum(vert[:, 2], vert[:, 5]) < 10.0)]
    assert len(rear_low) == 0

    # No intact vertical steel column segment may penetrate deeply inside the 747 OBBs
    min_sdf = 1e9
    for s in vert:
        mid = np.array([0.5 * (s[1] + s[4]), 0.5 * (s[2] + s[5]), 0.5 * (s[3] + s[6])], dtype=np.float32)
        sdf, _ = query_boxes_sdf_numpy(mid, boxes)
        min_sdf = min(min_sdf, float(sdf))
    assert min_sdf > -0.35
