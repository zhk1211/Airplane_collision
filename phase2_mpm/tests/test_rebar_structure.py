"""Automated verification tests for Section 3.2 Building Rebar Structure & Progressive Collapse."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import taichi as ti

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from phase2_mpm.aircraft_sdf import AircraftSDFRig
from phase2_mpm.exporter import export_swept_beams_obj
from phase2_mpm.geometry import _ParticleAccumulator
from phase2_mpm.mpm_solver import MAT_CONCRETE, MAT_STEEL, MLSMpmSolver, MaterialParams, init_taichi
from phase2_mpm.rebar_structure import RebarElementSpec, build_building_rebar_structure
from phase2_mpm.rebar_visualize import extract_deformed_centerlines


def test_rebar_blueprint_topology() -> None:
    sc = build_building_rebar_structure(dx=0.45)
    assert np.all(np.isfinite(sc["positions"]))
    assert np.all(np.isfinite(sc["vol0"]))
    assert np.any(sc["pinned"] == 1)
    assert np.any(sc["mat_ids"] == MAT_STEEL)
    assert np.any(sc["mat_ids"] == MAT_CONCRETE)

    roles = {spec.role for spec in sc["beam_specs"].values()}
    assert {
        "ibeam",
        "longitudinal_rebar",
        "stirrup",
        "ring_beam",
        "slab_rebar",
        "truss_chord",
        "truss_diag",
    }.issubset(roles)

    # Central roof & mezzanine span must remain unpinned so structural failure drives collapse
    pos = sc["positions"]
    central_upper = (np.abs(pos[:, 0]) < 7.0) & (pos[:, 1] > 12.0)
    assert np.any(central_upper)
    assert np.all(sc["pinned"][central_upper] == 0)


def test_progressive_roof_gravity_stability() -> None:
    ti.reset()
    init_taichi("auto")

    sc = build_building_rebar_structure(dx=0.45)
    params = MaterialParams(
        steel_sigma_y=3.0e6,
        steel_alpha_onset=0.11,
        steel_alpha_fail=0.30,
        conc_sigma_t=0.58e6,
    )
    solver = MLSMpmSolver(
        domain_min=sc["domain_min"],
        domain_max=sc["domain_max"],
        dx=sc["dx"],
        max_particles=len(sc["positions"]) + 128,
        rig=None,
        params=params,
    )
    solver.load_particles(
        positions=sc["positions"],
        mat_ids=sc["mat_ids"],
        vol0=sc["vol0"],
        pinned=sc["pinned"],
        group_id=sc["group_id"],
        seq_id=sc["seq_id"],
    )

    roof_mask = (np.abs(sc["positions"][:, 0]) <= 6.0) & (sc["positions"][:, 1] >= 18.4)
    y0_roof = float(sc["positions"][roof_mask, 1].mean())

    for _ in range(6):
        solver.step(1.0 / 24.0, substep_dt=2.5e-4)

    st = solver.export_state()
    assert np.all(np.isfinite(st["x"]))
    roof_drop = y0_roof - float(st["x"][roof_mask, 1].mean())
    _, snapped = extract_deformed_centerlines(
        st["x"], st["plastic_strain"], st["damage"], st["group_id"], st["seq_id"], sc["beam_specs"]
    )
    assert roof_drop < 0.45
    assert snapped == 0


def test_concrete_gravity_and_impact_spalling() -> None:
    ti.reset()
    init_taichi("auto")

    xs = np.arange(-0.6, 0.61, 0.25)
    ys = np.arange(0.25, 4.25, 0.25)
    zs = np.arange(-0.4, 0.41, 0.25)
    pts = np.stack(np.meshgrid(xs, ys, zs, indexing="ij"), axis=-1).reshape(-1, 3).astype(np.float32)
    n = len(pts)
    pinned = np.where((pts[:, 1] <= 0.6) | (pts[:, 1] >= 3.8), 1, 0).astype(np.int32)

    rig = AircraftSDFRig.single_box((0.9, 0.9, 0.9), mass=12_000.0)
    rig.set_pose(np.array([0.0, 2.2, 3.0], dtype=np.float32), np.array([0.0, 0.0, 0.0], dtype=np.float32))

    solver = MLSMpmSolver(
        domain_min=(-3.0, -0.5, -5.0),
        domain_max=(3.0, 5.5, 4.0),
        dx=0.40,
        max_particles=n + 32,
        rig=rig,
    )
    solver.load_particles(
        positions=pts,
        mat_ids=np.full(n, MAT_CONCRETE, dtype=np.int32),
        vol0=np.full(n, 0.25 ** 3, dtype=np.float32),
        pinned=pinned,
    )

    for _ in range(4):
        solver.step(1.0 / 24.0, substep_dt=2.0e-4)
    st_rest = solver.export_state()
    assert st_rest["damage"].max() < 0.10

    rig.set_pose(np.array([0.0, 2.2, 1.3], dtype=np.float32), np.array([0.0, 0.0, -18.0], dtype=np.float32))
    for _ in range(8):
        solver.step(1.0 / 24.0, substep_dt=2.0e-4)
    st_hit = solver.export_state()
    assert np.all(np.isfinite(st_hit["x"]))
    assert float(np.mean(st_hit["damage"] > 0.35)) > 0.35


def test_rebar_cage_plastic_bend_and_snap_export(tmp_path: Path) -> None:
    ti.reset()
    init_taichi("auto")

    acc = _ParticleAccumulator()
    specs: dict[int, RebarElementSpec] = {}
    gid = 0
    for sx in (-0.35, 0.35):
        for sz in (-0.35, 0.35):
            base = acc.add_rebar_rod((sx, 0.0, sz), (sx, 6.0, sz), ds=0.22, group_id=gid, name=f"r_{gid}")
            specs[gid] = RebarElementSpec(**{**base.__dict__, "role": "longitudinal_rebar"})
            gid += 1
    for y in np.arange(0.3, 5.7, 0.28):
        for ox in (-0.45, 0.45):
            for oz in (-0.45, 0.45):
                pin = 1 if (y <= 0.65 or y >= 5.35) else 0
                acc.add_point((ox, float(y), oz), MAT_CONCRETE, 0.28 ** 3, pin, 999, -1)

    arr = acc.to_arrays()
    rig = AircraftSDFRig.single_box((0.9, 0.8, 0.8), mass=15_000.0)
    rig.set_pose(np.array([0.0, 3.0, 1.3], dtype=np.float32), np.array([0.0, 0.0, -22.0], dtype=np.float32))

    solver = MLSMpmSolver(
        domain_min=(-3.5, -0.5, -6.5),
        domain_max=(3.5, 7.0, 4.0),
        dx=0.35,
        max_particles=len(arr["positions"]) + 32,
        rig=rig,
    )
    solver.load_particles(**arr)

    for _ in range(10):
        solver.step(1.0 / 24.0, substep_dt=2.0e-4)

    st = solver.export_state()
    assert np.all(np.isfinite(st["x"]))
    steel_m = st["mat"] == MAT_STEEL
    conc_m = st["mat"] == MAT_CONCRETE
    assert st["plastic_strain"][steel_m].max() > 0.15
    assert st["damage"][conc_m].max() > 0.50

    obj_path = tmp_path / "cage_test.obj"
    obj_stats = export_swept_beams_obj(obj_path, st["x"], st["damage"], st["group_id"], st["seq_id"], specs)
    assert obj_path.exists()
    assert obj_stats["total_segments"] > len(specs)
