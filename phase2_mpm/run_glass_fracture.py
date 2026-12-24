"""Section 3.1 Glass Shattering runner: Non-local CD-MPM + Impact-Adaptive Voronoi Shards.

Usage:
    python -m phase2_mpm.run_glass_fracture --arch auto --frames 48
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
    eval_phase1_aircraft_pose,
)
from phase2_mpm.glass_fracture import (
    CDMPMGlassSolver,
    RigidGlassShardSystem,
    build_voronoi_curtain_wall,
)
from phase2_mpm.glass_visualize import (
    capture_shard_visual_snapshot,
    export_glass_shards_obj,
    render_crack_propagation_sheet,
    render_glass_metrics,
    render_glass_storyboard_and_gif,
    write_blender_glass_script,
)
from phase2_mpm.mpm_solver import init_taichi


def _save_cdmpm_ply(path: Path, state: dict[str, np.ndarray]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    x = state["x"]
    dmg = state["damage_c"]
    stress = np.clip(state["tensile_stress"] / 2.5e6, 0.0, 1.0)
    n = len(x)
    with path.open("w", encoding="utf-8") as f:
        f.write("ply\nformat ascii 1.0\n")
        f.write(f"element vertex {n}\n")
        f.write("property float x\nproperty float y\nproperty float z\n")
        f.write("property uchar red\nproperty uchar green\nproperty uchar blue\n")
        f.write("end_header\n")
        for i in range(n):
            d = float(np.clip(dmg[i], 0.0, 1.0))
            s = float(stress[i])
            r = int(np.clip(80 + 175 * max(d, s), 0, 255))
            g = int(np.clip(185 + 70 * d - 60 * s * (1.0 - d), 0, 255))
            b = int(np.clip(255 - 120 * s * (1.0 - d), 0, 255))
            f.write(f"{x[i, 0]:.5f} {x[i, 1]:.5f} {x[i, 2]:.5f} {r} {g} {b}\n")


def run_glass_fracture(
    arch: str = "auto",
    frames: int = 48,
    fps: int = 24,
    ds: float = 0.16,
    two_way: bool = True,
    out_dir: str | Path = Path(__file__).resolve().parent / "outputs" / "glass_fracture",
) -> dict:
    ti.reset()
    used_arch = init_taichi(arch)
    out_path = Path(out_dir)
    mesh_dir = out_path / "meshes"
    ply_dir = out_path / "ply"
    mesh_dir.mkdir(parents=True, exist_ok=True)
    ply_dir.mkdir(parents=True, exist_ok=True)

    wall = build_voronoi_curtain_wall(ds=ds)
    n_particles = len(wall["positions"])
    n_shards = len(wall["shards"])
    print(f"[CD-MPM Glass] Built {n_particles} particles across {n_shards} Voronoi shards on arch={used_arch}")

    t_start = 4.60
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

    solver = CDMPMGlassSolver(
        domain_min=wall["domain_min"],
        domain_max=wall["domain_max"],
        dx=wall["dx"],
        max_particles=n_particles + 512,
        rig=rig,
        two_way_coupling=two_way,
    )
    solver.load_particles(
        positions=wall["positions"],
        vol0=wall["vol0"],
        pinned=wall["pinned"],
        shard_id=wall["shard_id"],
    )
    shard_system = RigidGlassShardSystem(wall["shards"])

    frame_dt = 1.0 / float(fps)
    crack_capture_frames = {4, 6, 8, 12}
    ply_capture_frames = set(np.linspace(0, max(0, frames - 1), 6, dtype=int).tolist())

    metrics: list[dict] = []
    trajectory: list[dict] = []
    frame_records: list[dict] = []
    crack_frames: list[dict] = []

    t0 = time.perf_counter()
    for frame in range(frames):
        sim_t = t_start + frame * frame_dt
        if frame > 0:
            half_dt = frame_dt * 0.5
            for sub in range(2):
                sub_t = sim_t - frame_dt + (sub + 1) * half_dt
                solver.step(half_dt, substep_dt=2.0e-4)
                shard_system.sync_from_mpm(solver, sub_t)
                shard_system.step_rigid_shards(
                    half_dt,
                    rig.get_world_part_boxes(),
                    rig.rig_vel[None].to_numpy(),
                )
            stats = shard_system.sync_from_mpm(solver, sim_t)
        else:
            stats = shard_system.sync_from_mpm(solver, sim_t)

        state = solver.export_state()
        if not np.all(np.isfinite(state["x"])) or not np.all(np.isfinite(state["damage_c"])):
            raise RuntimeError(f"Non-finite state at frame {frame}")

        export_glass_shards_obj(mesh_dir / f"glass_shards_{frame:04d}.obj", shard_system)
        if frame in ply_capture_frames:
            _save_cdmpm_ply(ply_dir / f"glass_frame_{frame:04d}.ply", state)

        if frame in crack_capture_frames:
            crack_frames.append(
                {
                    "frame": frame,
                    "time": sim_t,
                    "x": state["x"],
                    "tensile_stress": state["tensile_stress"],
                    "damage_c": state["damage_c"],
                    "shard_states": [s.state for s in shard_system.shards],
                }
            )

        rig_pos = rig.rig_pos[None].to_numpy()
        rig_vel = rig.rig_vel[None].to_numpy()
        speed = float(np.linalg.norm(rig_vel))
        rig_boxes = rig.get_world_part_boxes()

        rec = {
            "frame": frame,
            "time": round(sim_t, 4),
            "speed": round(speed, 4),
            **{k: round(v, 4) if isinstance(v, float) else v for k, v in stats.items()},
        }
        metrics.append(rec)
        trajectory.append(
            {
                "frame": frame,
                "time": sim_t,
                "position": [float(v) for v in rig_pos],
                "velocity": [float(v) for v in rig_vel],
                "yaw": AIRCRAFT_YAW,
                "parts": rig_boxes,
            }
        )
        frame_records.append(
            {
                **rec,
                "rig_boxes": rig_boxes,
                "shard_vis": capture_shard_visual_snapshot(shard_system),
            }
        )

        if frame % 6 == 0 or frame == frames - 1:
            print(
                f"  frame {frame:02d}/{frames - 1} | t={sim_t:.2f}s | v={speed:.2f} m/s | "
                f"intact={stats['intact']} cracked={stats['cracked']} flying={stats['detached']}/{n_shards} | "
                f"σ_max={stats['max_stress_mpa']:.2f} MPa"
            )

    elapsed = time.perf_counter() - t0
    (out_path / "glass_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (out_path / "aircraft_trajectory.json").write_text(json.dumps(trajectory, indent=2), encoding="utf-8")
    blender_script = write_blender_glass_script(out_path, num_frames=frames, fps=fps)

    crack_png = render_crack_propagation_sheet(
        crack_frames, shard_system.shards, out_path / "glass_crack_propagation.png"
    )
    sb_png, gif_path = render_glass_storyboard_and_gif(
        frame_records,
        out_path / "glass_shatter_storyboard.png",
        out_path / "glass_shatter_preview.gif",
        fps=fps,
    )
    metrics_png = render_glass_metrics(metrics, out_path / "glass_metrics.png")

    summary = {
        "arch": used_arch,
        "frames": frames,
        "particles": n_particles,
        "shards": n_shards,
        "elapsed_sec": round(elapsed, 2),
        "initial_detached": metrics[0]["detached"],
        "final_intact": metrics[-1]["intact"],
        "final_cracked": metrics[-1]["cracked"],
        "final_detached": metrics[-1]["detached"],
        "peak_stress_mpa": round(max(m["max_stress_mpa"] for m in metrics), 3),
        "crack_png": str(crack_png),
        "storyboard_png": str(sb_png),
        "gif_path": str(gif_path),
        "metrics_png": str(metrics_png),
        "blender_script": str(blender_script),
    }
    print(f"[CD-MPM Glass] Done in {elapsed:.2f}s -> {summary}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Section 3.1 CD-MPM + Voronoi glass fracture.")
    parser.add_argument("--arch", default="auto", choices=["auto", "cuda", "vulkan", "metal", "cpu"])
    parser.add_argument("--frames", type=int, default=48)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--ds", type=float, default=0.16)
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent / "outputs" / "glass_fracture"),
    )
    args = parser.parse_args()

    run_glass_fracture(
        arch=args.arch,
        frames=args.frames,
        fps=args.fps,
        ds=args.ds,
        out_dir=args.output,
    )


if __name__ == "__main__":
    main()
