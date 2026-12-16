"""Automated physics & geometry verification tests for Phase 2 Taichi MLS-MPM."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
import taichi as ti

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from phase2_mpm.aircraft_sdf import AircraftSDFRig
from phase2_mpm.exporter import export_swept_beams_obj, export_voronoi_glass_obj
from phase2_mpm.geometry import build_hero_impact_zone, build_single_beam_scene
from phase2_mpm.mpm_solver import MAT_GLASS, MAT_STEEL, MLSMpmSolver, init_taichi


def _make_cube_particles(
    center: tuple[float, float, float],
    half_extents: tuple[float, float, float],
    spacing: float,
    mat_id: int,
    group_id: int = 0,
) -> dict[str, np.ndarray]:
    xs = np.arange(center[0] - half_extents[0], center[0] + half_extents[0] + 1e-5, spacing)
    ys = np.arange(center[1] - half_extents[1], center[1] + half_extents[1] + 1e-5, spacing)
    zs = np.arange(center[2] - half_extents[2], center[2] + half_extents[2] + 1e-5, spacing)
    grid = np.stack(np.meshgrid(xs, ys, zs, indexing="ij"), axis=-1).reshape(-1, 3).astype(np.float32)
    n = len(grid)
    return {
        "positions": grid,
        "mat_ids": np.full(n, mat_id, dtype=np.int32),
        "vol0": np.full(n, spacing ** 3, dtype=np.float32),
        "pinned": np.zeros(n, dtype=np.int32),
        "group_id": np.full(n, group_id, dtype=np.int32),
        "seq_id": np.full(n, -1, dtype=np.int32),
    }


def test_freefall_and_ground_contact() -> None:
    ti.reset()
    init_taichi("auto")

    cube = _make_cube_particles((0.0, 2.5, 0.0), (0.5, 0.5, 0.5), spacing=0.25, mat_id=MAT_STEEL)
    solver = MLSMpmSolver(
        domain_min=(-3.0, -1.0, -3.0),
        domain_max=(3.0, 6.0, 3.0),
        dx=0.50,
        max_particles=len(cube["positions"]) + 32,
        rig=None,
    )
    solver.load_particles(**cube)

    for _ in range(25):
        solver.step(1.0 / 24.0, substep_dt=2.5e-4)

    st = solver.export_state()
    assert np.all(np.isfinite(st["x"]))
    assert np.all(np.isfinite(st["v"]))
    # Cube should have fallen from y=2.5 and come to rest near floor y >= 0
    assert st["x"][:, 1].mean() < 1.3
    assert st["x"][:, 1].min() >= -0.05
    assert st["damage"].max() < 0.05


def test_steel_elastic_vs_plastic_vs_snap() -> None:
    def _run_beam(v0: float) -> tuple[float, float]:
        ti.reset()
        init_taichi("auto")
        sc = build_single_beam_scene(dx=0.35)
        rig = AircraftSDFRig.single_box((1.0, 0.8, 0.8), mass=16_000.0, constrain_ground=False)
        rig.set_pose(np.array([0.0, 5.5, 1.6], dtype=np.float32), np.array([0.0, 0.0, -v0], dtype=np.float32))
        solver = MLSMpmSolver(
            domain_min=sc["domain_min"],
            domain_max=sc["domain_max"],
            dx=sc["dx"],
            max_particles=len(sc["positions"]) + 64,
            rig=rig,
            two_way_coupling=True,
        )
        solver.load_particles(
            positions=sc["positions"],
            mat_ids=sc["mat_ids"],
            vol0=sc["vol0"],
            pinned=sc["pinned"],
            group_id=sc["group_id"],
            seq_id=sc["seq_id"],
        )
        for _ in range(14):
            solver.step(1.0 / 24.0, substep_dt=2.0e-4)
        st = solver.export_state()
        assert np.all(np.isfinite(st["x"]))
        return float(st["plastic_strain"].max()), float(st["damage"].max())

    ps_low, dmg_low = _run_beam(2.5)
    ps_mid, dmg_mid = _run_beam(9.0)
    ps_high, dmg_high = _run_beam(22.0)

    assert ps_low < 0.06
    assert dmg_low < 0.05
    assert ps_mid > ps_low + 0.05
    assert dmg_high >= 0.85
    assert ps_high > ps_mid


def test_glass_rankine_brittle_fracture() -> None:
    ti.reset()
    init_taichi("auto")

    # Undamaged glass wall standing under gravity
    glass = _make_cube_particles((0.0, 3.0, 0.0), (1.5, 2.0, 0.2), spacing=0.25, mat_id=MAT_GLASS)
    # Pin bottom & top rows
    glass["pinned"][glass["positions"][:, 1] <= 1.25] = 1
    glass["pinned"][glass["positions"][:, 1] >= 4.75] = 1

    rig = AircraftSDFRig.single_box((0.9, 0.9, 0.9), mass=10_000.0)
    rig.set_pose(np.array([0.0, 3.0, 2.0], dtype=np.float32), np.array([0.0, 0.0, 0.0], dtype=np.float32))
    solver = MLSMpmSolver(
        domain_min=(-4.0, -1.0, -5.0),
        domain_max=(4.0, 7.0, 4.0),
        dx=0.50,
        max_particles=len(glass["positions"]) + 32,
        rig=rig,
    )
    solver.load_particles(**glass)

    # Settle briefly under gravity alone (no impact)
    for _ in range(4):
        solver.step(1.0 / 24.0, substep_dt=2.5e-4)
    st_rest = solver.export_state()
    assert st_rest["damage"].max() < 0.1

    # Now drive impactor at 18 m/s into glass wall
    rig.set_pose(np.array([0.0, 3.0, 1.4], dtype=np.float32), np.array([0.0, 0.0, -18.0], dtype=np.float32))
    for _ in range(8):
        solver.step(1.0 / 24.0, substep_dt=2.5e-4)
    st_hit = solver.export_state()
    assert np.all(np.isfinite(st_hit["x"]))
    assert st_hit["damage"].max() > 0.75


def test_two_way_rigid_sdf_coupling() -> None:
    ti.reset()
    init_taichi("auto")

    block = _make_cube_particles((0.0, 2.0, 0.0), (1.0, 1.2, 0.8), spacing=0.25, mat_id=MAT_STEEL)
    rig = AircraftSDFRig.single_box((1.0, 1.0, 1.0), mass=4000.0, constrain_ground=True)
    rig.set_pose(np.array([0.0, 2.0, 2.2], dtype=np.float32), np.array([0.0, 0.0, -12.0], dtype=np.float32))

    solver = MLSMpmSolver(
        domain_min=(-4.0, -1.0, -6.0),
        domain_max=(4.0, 6.0, 5.0),
        dx=0.50,
        max_particles=len(block["positions"]) + 32,
        rig=rig,
        two_way_coupling=True,
    )
    solver.load_particles(**block)

    total_imp = np.zeros(3, dtype=np.float32)
    for _ in range(8):
        total_imp += solver.step(1.0 / 24.0, substep_dt=2.5e-4)

    v_after = rig.rig_vel[None].to_numpy()
    assert abs(v_after[2]) < 12.0
    assert total_imp[2] > 100.0


def test_swept_beam_and_voronoi_obj_export(tmp_path: Path) -> None:
    sc = build_hero_impact_zone(dx=0.50)
    pos = sc["positions"].copy()
    grp = sc["group_id"]
    seq = sc["seq_id"]
    dmg = np.zeros(len(pos), dtype=np.float32)

    # Simulate a physical snap break in the middle of beam 0
    mid_mask = (grp == 0) & (seq == len(np.unique(seq[grp == 0])) // 2)
    dmg[mid_mask] = 1.0

    steel_obj = tmp_path / "steel_test.obj"
    steel_stats = export_swept_beams_obj(steel_obj, pos, dmg, grp, seq, sc["beam_specs"])
    assert steel_obj.exists()
    assert steel_stats["snapped_beams"] >= 1
    assert steel_stats["total_segments"] > len(sc["beam_specs"])
    text_s = steel_obj.read_text(encoding="utf-8")
    assert "\nv " in text_s and "\nf " in text_s

    glass_obj = tmp_path / "glass_test.obj"
    glass_stats = export_voronoi_glass_obj(glass_obj, pos, dmg, grp, sc["shard_specs"])
    assert glass_obj.exists()
    assert glass_stats["total_shards"] == len(sc["shard_specs"])
    text_g = glass_obj.read_text(encoding="utf-8")
    assert "\nv " in text_g and "\nf " in text_g
