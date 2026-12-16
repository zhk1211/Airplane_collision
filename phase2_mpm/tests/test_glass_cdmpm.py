"""Automated verification tests for Section 3.1 CD-MPM + Voronoi glass fracture."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import taichi as ti

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from phase2_mpm.aircraft_sdf import AircraftSDFRig
from phase2_mpm.glass_fracture import (
    CDMPMGlassSolver,
    RigidGlassShardSystem,
    build_voronoi_curtain_wall,
)
from phase2_mpm.glass_visualize import export_glass_shards_obj, write_blender_glass_script
from phase2_mpm.mpm_solver import init_taichi


def test_glass_gravity_stability() -> None:
    ti.reset()
    init_taichi("auto")

    wall = build_voronoi_curtain_wall(ds=0.22)
    rig = AircraftSDFRig.single_box((1.0, 1.0, 1.0), mass=10_000.0)
    # Place impactor far away so curtain wall settles purely under gravity
    rig.set_pose(np.array([0.0, 6.0, -5.0], dtype=np.float32), np.array([0.0, 0.0, 0.0], dtype=np.float32))

    solver = CDMPMGlassSolver(
        domain_min=wall["domain_min"],
        domain_max=wall["domain_max"],
        dx=wall["dx"],
        max_particles=len(wall["positions"]) + 64,
        rig=rig,
    )
    solver.load_particles(
        positions=wall["positions"],
        vol0=wall["vol0"],
        pinned=wall["pinned"],
        shard_id=wall["shard_id"],
    )
    shards = RigidGlassShardSystem(wall["shards"])

    for t_step in range(5):
        solver.step(1.0 / 24.0, substep_dt=2.0e-4)
        stats = shards.sync_from_mpm(solver, (t_step + 1) / 24.0)

    st = solver.export_state()
    assert np.all(np.isfinite(st["x"]))
    assert np.all(np.isfinite(st["damage_c"]))
    assert stats["max_damage"] < 0.05
    assert stats["detached"] == 0


def test_cdmpm_nonlocal_crack_propagation() -> None:
    ti.reset()
    init_taichi("auto")

    wall = build_voronoi_curtain_wall(ds=0.20)
    rig = AircraftSDFRig.single_box((1.6, 1.6, 1.2), mass=80_000.0, constrain_ground=True)
    rig.set_pose(np.array([0.0, 6.0, -18.3], dtype=np.float32), np.array([0.0, 0.0, -16.0], dtype=np.float32))

    solver = CDMPMGlassSolver(
        domain_min=wall["domain_min"],
        domain_max=wall["domain_max"],
        dx=wall["dx"],
        max_particles=len(wall["positions"]) + 64,
        rig=rig,
    )
    solver.load_particles(
        positions=wall["positions"],
        vol0=wall["vol0"],
        pinned=wall["pinned"],
        shard_id=wall["shard_id"],
    )

    for _ in range(4):
        solver.step(1.0 / 24.0, substep_dt=2.0e-4)

    st = solver.export_state()
    assert np.all(np.isfinite(st["damage_c"]))
    assert np.all(np.isfinite(st["tensile_stress"]))
    assert float(st["tensile_stress"].max()) > 1.1e6
    # Non-local phase-field Laplacian spreads damage cleanly across multiple particles
    assert int(np.sum(st["damage_c"] > 0.35)) > 40


def test_voronoi_shard_detachment_and_floor_bounce() -> None:
    ti.reset()
    init_taichi("auto")

    wall = build_voronoi_curtain_wall(ds=0.20)
    rig = AircraftSDFRig.single_box((2.2, 2.0, 1.5), mass=120_000.0, constrain_ground=True)
    rig.set_pose(np.array([0.0, 5.5, -18.0], dtype=np.float32), np.array([0.0, 0.0, -18.0], dtype=np.float32))

    solver = CDMPMGlassSolver(
        domain_min=wall["domain_min"],
        domain_max=wall["domain_max"],
        dx=wall["dx"],
        max_particles=len(wall["positions"]) + 64,
        rig=rig,
    )
    solver.load_particles(
        positions=wall["positions"],
        vol0=wall["vol0"],
        pinned=wall["pinned"],
        shard_id=wall["shard_id"],
    )
    shards = RigidGlassShardSystem(wall["shards"])

    for f in range(18):
        dt = 1.0 / 24.0
        solver.step(dt, substep_dt=2.0e-4)
        stats = shards.sync_from_mpm(solver, (f + 1) * dt)
        shards.step_rigid_shards(dt, rig.get_world_part_boxes(), rig.rig_vel[None].to_numpy())

    assert stats["detached"] > 10
    assert stats["kinetic_energy"] > 0.0
    for s in shards.shards:
        assert np.all(np.isfinite(s.pos))
        assert np.all(np.isfinite(s.vel))
        assert s.pos[1] >= 0.05  # Floor constraint holds cleanly


def test_glass_obj_and_blender_export(tmp_path: Path) -> None:
    wall = build_voronoi_curtain_wall(ds=0.25)
    shards = RigidGlassShardSystem(wall["shards"])
    shards.shards[0].state = 1
    shards.shards[1].state = 2
    shards.shards[1].pos = shards.shards[1].pos + np.array([0.0, 0.0, -2.5], dtype=np.float32)

    obj_path = tmp_path / "glass_shards_0000.obj"
    counts = export_glass_shards_obj(obj_path, shards)
    assert obj_path.exists()
    assert counts["cracked"] == 1 and counts["flying"] == 1

    text = obj_path.read_text(encoding="utf-8")
    assert "\nv " in text and "\nvn " in text and "\nf " in text
    assert "usemtl Glass_Intact" in text
    assert "usemtl Glass_Cracked" in text
    assert "usemtl Glass_Flying" in text

    script_path = write_blender_glass_script(tmp_path, num_frames=4, fps=24)
    assert script_path.exists()
