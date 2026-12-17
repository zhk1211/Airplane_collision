"""Section 3.2 Building Steel & Rebar Structure Collapse Simulation Runner.

Usage:
    python -m phase2_mpm.run_rebar_collapse --arch auto --frames 48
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
from phase2_mpm.exporter import export_swept_beams_obj, save_frame_ply
from phase2_mpm.mpm_solver import MAT_CONCRETE, MAT_STEEL, MLSMpmSolver, MaterialParams, init_taichi
from phase2_mpm.rebar_structure import build_building_rebar_structure
from phase2_mpm.rebar_visualize import (
    extract_deformed_centerlines,
    render_rebar_blueprint,
    render_rebar_collapse_storyboard_and_mp4,
    render_rebar_metrics,
    write_blender_rebar_script,
)


def run_rebar_collapse(
    arch: str = "auto",
    frames: int = 48,
    fps: int = 24,
    dx: float = 0.40,
    two_way: bool = True,
    out_dir: str | Path | None = None,
) -> dict:
    repo_root = Path(__file__).resolve().parents[1]
    out_path = Path(out_dir) if out_dir else (repo_root / "phase2_mpm" / "outputs" / "rebar_collapse")
    mesh_dir = out_path / "meshes"
    ply_dir = out_path / "ply"
    mesh_dir.mkdir(parents=True, exist_ok=True)
    ply_dir.mkdir(parents=True, exist_ok=True)
    mp4_path = repo_root / "renders" / "phase2_rebar_collapse.mp4"

    ti.reset()
    used_arch = init_taichi(arch)

    structure = build_building_rebar_structure(dx=dx)
    n_particles = len(structure["positions"])
    n_elements = len(structure["beam_specs"])
    print(f"[Rebar Collapse] Built {n_particles} particles across {n_elements} steel elements on arch={used_arch}")

    blueprint_png = render_rebar_blueprint(structure, out_path / "rebar_blueprint_3d.png")
    print(f"[Rebar Collapse] Saved structural blueprint -> {blueprint_png}")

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

    params = MaterialParams(
        steel_sigma_y=3.2e6,
        steel_alpha_onset=0.12,
        steel_alpha_fail=0.32,
        conc_sigma_t=0.40e6,
    )
    solver = MLSMpmSolver(
        domain_min=structure["domain_min"],
        domain_max=structure["domain_max"],
        dx=structure["dx"],
        max_particles=n_particles + 512,
        rig=rig,
        params=params,
        two_way_coupling=two_way,
        contact_margin=0.08,
    )
    solver.load_particles(
        positions=structure["positions"],
        mat_ids=structure["mat_ids"],
        vol0=structure["vol0"],
        pinned=structure["pinned"],
        group_id=structure["group_id"],
        seq_id=structure["seq_id"],
    )

    frame_dt = 1.0 / float(fps)
    ply_frames = set(np.linspace(0, max(0, frames - 1), 6, dtype=int).tolist())
    metrics: list[dict] = []
    trajectory: list[dict] = []
    frame_records: list[dict] = []

    t0 = time.perf_counter()
    for frame in range(frames):
        sim_t = t_start + frame * frame_dt
        if frame > 0:
            solver.step(frame_dt, substep_dt=2.0e-4)

        state = solver.export_state()
        if not np.all(np.isfinite(state["x"])) or not np.all(np.isfinite(state["v"])):
            raise RuntimeError(f"Non-finite state at frame {frame}")

        export_swept_beams_obj(
            mesh_dir / f"rebar_skeleton_{frame:04d}.obj",
            state["x"],
            state["damage"],
            state["group_id"],
            state["seq_id"],
            structure["beam_specs"],
        )

        if frame in ply_frames:
            save_frame_ply(
                ply_dir / f"rebar_frame_{frame:04d}.ply",
                state["x"],
                state["mat"],
                state["damage"],
                state["plastic_strain"],
            )

        steel_segs, snapped_elements = extract_deformed_centerlines(
            state["x"],
            state["plastic_strain"],
            state["damage"],
            state["group_id"],
            state["seq_id"],
            structure["beam_specs"],
        )

        steel_mask = state["mat"] == MAT_STEEL
        conc_mask = state["mat"] == MAT_CONCRETE
        max_ps = float(state["plastic_strain"][steel_mask].max()) if np.any(steel_mask) else 0.0
        mean_ps = float(state["plastic_strain"][steel_mask].mean()) if np.any(steel_mask) else 0.0
        spall_pct = 100.0 * float(np.mean(state["damage"][conc_mask] > 0.35)) if np.any(conc_mask) else 0.0

        rig_pos = rig.rig_pos[None].to_numpy()
        rig_vel = rig.rig_vel[None].to_numpy()
        speed = float(np.linalg.norm(rig_vel))
        rig_boxes = rig.get_world_part_boxes()

        rec = {
            "frame": frame,
            "time": round(sim_t, 4),
            "speed": round(speed, 4),
            "snapped_elements": int(snapped_elements),
            "total_elements": int(n_elements),
            "max_steel_plastic_strain": round(max_ps, 4),
            "mean_steel_plastic_strain": round(mean_ps, 4),
            "concrete_spall_pct": round(spall_pct, 2),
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
                "steel_segs": steel_segs,
                "conc_pos": state["x"][conc_mask],
                "conc_dmg": state["damage"][conc_mask],
                "rig_boxes": rig_boxes,
            }
        )

        if frame % 8 == 0 or frame == frames - 1:
            print(
                f"  frame {frame:02d}/{frames - 1} | t={sim_t:.2f}s | v={speed:.2f} m/s | "
                f"snapped={snapped_elements}/{n_elements} | ps_max={max_ps:.3f} | spall={spall_pct:.1f}%"
            )

    elapsed = time.perf_counter() - t0
    (out_path / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (out_path / "aircraft_trajectory.json").write_text(json.dumps(trajectory, indent=2), encoding="utf-8")
    blender_script = write_blender_rebar_script(out_path, num_frames=frames, fps=fps)

    sb_png, vid_out = render_rebar_collapse_storyboard_and_mp4(
        frame_records,
        out_path / "rebar_collapse_storyboard.png",
        mp4_path,
        fps=fps,
    )
    metrics_png = render_rebar_metrics(metrics, out_path / "rebar_collapse_metrics.png")

    summary = {
        "arch": used_arch,
        "frames": frames,
        "particles": n_particles,
        "steel_elements": n_elements,
        "elapsed_sec": round(elapsed, 2),
        "initial_speed": metrics[0]["speed"],
        "final_speed": metrics[-1]["speed"],
        "final_snapped": metrics[-1]["snapped_elements"],
        "final_spall_pct": metrics[-1]["concrete_spall_pct"],
        "blueprint_png": str(blueprint_png),
        "storyboard_png": str(sb_png),
        "metrics_png": str(metrics_png),
        "mp4_path": str(vid_out),
        "blender_script": str(blender_script),
    }
    print(f"[Rebar Collapse] Done in {elapsed:.2f}s -> {summary}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Section 3.2 Building Steel & Rebar collapse.")
    parser.add_argument("--arch", default="auto", choices=["auto", "cuda", "vulkan", "metal", "cpu"])
    parser.add_argument("--frames", type=int, default=48)
    parser.add_argument("--dx", type=float, default=0.40)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    run_rebar_collapse(arch=args.arch, frames=args.frames, dx=args.dx, out_dir=args.output)


if __name__ == "__main__":
    main()
