"""Hero Impact Zone simulation: Boeing 747 8-OBB SDF crashing into Oslo Freeport Hangar 04.

Usage:
    python -m phase2_mpm.run_hero_crash --arch auto --frames 48
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import taichi as ti

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from phase2_mpm.aircraft_sdf import (
    AIRCRAFT_MASS,
    AIRCRAFT_SCALE,
    AIRCRAFT_YAW,
    BOEING_747_PARTS,
    AircraftSDFRig,
    euler_yxz_matrix,
    eval_phase1_aircraft_pose,
)
from phase2_mpm.exporter import (
    export_swept_beams_obj,
    export_voronoi_glass_obj,
    save_frame_ply,
    write_blender_import_script,
)
from phase2_mpm.geometry import build_hero_impact_zone
from phase2_mpm.mpm_solver import MAT_GLASS, MAT_STEEL, MLSMpmSolver, init_taichi
from phase2_mpm.visualize import render_hero_crash_metrics, render_hero_crash_storyboard


def run_hero_crash(
    arch: str = "auto",
    frames: int = 48,
    fps: int = 24,
    dx: float = 0.50,
    two_way: bool = True,
    out_dir: str | Path = Path(__file__).resolve().parent / "outputs" / "hero_crash",
) -> dict:
    ti.reset()
    used_arch = init_taichi(arch)
    out_path = Path(out_dir)
    mesh_dir = out_path / "meshes"
    ply_dir = out_path / "ply"
    mesh_dir.mkdir(parents=True, exist_ok=True)
    ply_dir.mkdir(parents=True, exist_ok=True)

    scene = build_hero_impact_zone(dx=dx)
    n_particles = len(scene["positions"])
    print(f"[Hero Crash] Built {n_particles} particles (dx={dx}m) on arch={used_arch}")

    # Start just before nose contact (t = 4.55 s -> nose tip at z = -16.3 m, facade at z = -20.0 m)
    t_start = 4.55
    start_pos, start_rot, start_speed = eval_phase1_aircraft_pose(t_start, fps=float(fps))
    rig = AircraftSDFRig(
        parts=BOEING_747_PARTS,
        scale=AIRCRAFT_SCALE,
        mass=AIRCRAFT_MASS,
        constrain_ground=True,
    )
    rig.set_pose(
        pos=start_pos,
        vel=np.array([0.0, 0.0, -start_speed], dtype=np.float32),
        rot=start_rot,
    )

    solver = MLSMpmSolver(
        domain_min=scene["domain_min"],
        domain_max=scene["domain_max"],
        dx=scene["dx"],
        max_particles=n_particles + 1024,
        rig=rig,
        two_way_coupling=two_way,
        contact_margin=0.10,
    )
    solver.load_particles(
        positions=scene["positions"],
        mat_ids=scene["mat_ids"],
        vol0=scene["vol0"],
        pinned=scene["pinned"],
        group_id=scene["group_id"],
        seq_id=scene["seq_id"],
    )

    frame_dt = 1.0 / float(fps)
    keyframe_indices = set(np.linspace(0, max(0, frames - 1), 6, dtype=int).tolist())

    metrics: list[dict] = []
    trajectory: list[dict] = []
    storyboard_snaps: list[dict] = []

    t0 = time.perf_counter()
    for frame in range(frames):
        sim_t = t_start + frame * frame_dt
        if frame > 0:
            if not two_way:
                k_pos, k_rot, k_spd = eval_phase1_aircraft_pose(sim_t, fps=float(fps))
                rig.set_pose(
                    pos=k_pos,
                    vel=np.array([0.0, 0.0, -k_spd], dtype=np.float32),
                    rot=k_rot,
                )
            solver.step(frame_dt, substep_dt=2.5e-4)

        state = solver.export_state()
        if not np.all(np.isfinite(state["x"])) or not np.all(np.isfinite(state["v"])):
            raise RuntimeError(f"Non-finite particle state at frame {frame}")

        steel_mask = state["mat"] == MAT_STEEL
        glass_mask = state["mat"] == MAT_GLASS

        steel_obj_stats = export_swept_beams_obj(
            mesh_dir / f"steel_{frame:04d}.obj",
            state["x"],
            state["damage"],
            state["group_id"],
            state["seq_id"],
            scene["beam_specs"],
        )
        glass_obj_stats = export_voronoi_glass_obj(
            mesh_dir / f"glass_{frame:04d}.obj",
            state["x"],
            state["damage"],
            state["group_id"],
            scene["shard_specs"],
        )

        if frame in keyframe_indices:
            save_frame_ply(
                ply_dir / f"frame_{frame:04d}.ply",
                state["x"],
                state["mat"],
                state["damage"],
                state["plastic_strain"],
            )

        rig_pos = rig.rig_pos[None].to_numpy()
        rig_vel = rig.rig_vel[None].to_numpy()
        speed = float(np.linalg.norm(rig_vel))
        max_steel_ps = float(state["plastic_strain"][steel_mask].max()) if np.any(steel_mask) else 0.0
        max_steel_dmg = float(state["damage"][steel_mask].max()) if np.any(steel_mask) else 0.0
        broken_glass_pct = (
            100.0 * float(np.mean(state["damage"][glass_mask] > 0.5)) if np.any(glass_mask) else 0.0
        )

        rec = {
            "frame": frame,
            "time": round(sim_t, 4),
            "speed": round(speed, 4),
            "rig_pos": [round(float(v), 4) for v in rig_pos],
            "rig_vel": [round(float(v), 4) for v in rig_vel],
            "fractured_shards": int(glass_obj_stats["fractured_shards"]),
            "total_shards": int(glass_obj_stats["total_shards"]),
            "broken_glass_particle_pct": round(broken_glass_pct, 2),
            "snapped_beams": int(steel_obj_stats["snapped_beams"]),
            "steel_segments": int(steel_obj_stats["total_segments"]),
            "max_steel_plastic_strain": round(max_steel_ps, 4),
            "max_steel_damage": round(max_steel_dmg, 4),
        }
        metrics.append(rec)
        trajectory.append(
            {
                "frame": frame,
                "time": sim_t,
                "position": [float(v) for v in rig_pos],
                "velocity": [float(v) for v in rig_vel],
                "yaw": AIRCRAFT_YAW,
                "parts": rig.get_world_part_boxes(),
            }
        )

        if frame in keyframe_indices:
            storyboard_snaps.append(
                {
                    "frame": frame,
                    "time": sim_t,
                    "speed": speed,
                    "x": state["x"],
                    "mat": state["mat"],
                    "damage": state["damage"],
                    "plastic_strain": state["plastic_strain"],
                    "rig_boxes": rig.get_world_part_boxes(),
                    "fractured_shards": glass_obj_stats["fractured_shards"],
                    "total_shards": glass_obj_stats["total_shards"],
                    "snapped_beams": steel_obj_stats["snapped_beams"],
                }
            )

        if frame % 8 == 0 or frame == frames - 1:
            print(
                f"  frame {frame:02d}/{frames - 1} | t={sim_t:.2f}s | v={speed:.2f} m/s | "
                f"shards={glass_obj_stats['fractured_shards']}/{glass_obj_stats['total_shards']} | "
                f"snapped={steel_obj_stats['snapped_beams']}"
            )

    elapsed = time.perf_counter() - t0
    (out_path / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (out_path / "aircraft_trajectory.json").write_text(json.dumps(trajectory, indent=2), encoding="utf-8")
    blender_script = write_blender_import_script(out_path, num_frames=frames, fps=fps)
    storyboard_png = render_hero_crash_storyboard(storyboard_snaps, out_path / "hero_crash_storyboard.png")
    metrics_png = render_hero_crash_metrics(metrics, out_path / "hero_crash_metrics.png")

    summary = {
        "arch": used_arch,
        "frames": frames,
        "particles": n_particles,
        "two_way": two_way,
        "elapsed_sec": round(elapsed, 2),
        "initial_speed": metrics[0]["speed"],
        "final_speed": metrics[-1]["speed"],
        "final_fractured_shards": metrics[-1]["fractured_shards"],
        "total_shards": metrics[-1]["total_shards"],
        "final_snapped_beams": metrics[-1]["snapped_beams"],
        "blender_script": str(blender_script),
        "storyboard_png": str(storyboard_png),
        "metrics_png": str(metrics_png),
    }
    print(f"[Hero Crash] Done in {elapsed:.2f}s -> {summary}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase 2 3D MLS-MPM Oslo Freeport Hero Impact Zone crash.")
    parser.add_argument("--arch", default="auto", choices=["auto", "cuda", "vulkan", "metal", "cpu"])
    parser.add_argument("--frames", type=int, default=48)
    parser.add_argument("--dx", type=float, default=0.50)
    parser.add_argument("--kinematic", action="store_true", help="Disable two-way rigid SDF coupling")
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent / "outputs" / "hero_crash"),
    )
    args = parser.parse_args()

    run_hero_crash(
        arch=args.arch,
        frames=args.frames,
        dx=args.dx,
        two_way=not args.kinematic,
        out_dir=args.output,
    )


if __name__ == "__main__":
    main()
