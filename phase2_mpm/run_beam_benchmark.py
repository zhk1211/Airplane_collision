"""Single-beam 3-regime benchmark: Elastic vs. Permanent Plastic Bend vs. Ductile Snap.

Usage:
    python -m phase2_mpm.run_beam_benchmark --arch auto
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

from phase2_mpm.aircraft_sdf import AircraftSDFRig
from phase2_mpm.exporter import export_swept_beams_obj, save_frame_ply
from phase2_mpm.geometry import build_single_beam_scene
from phase2_mpm.mpm_solver import MLSMpmSolver, init_taichi
from phase2_mpm.visualize import render_beam_benchmark_comparison


def run_single_regime(
    arch: str,
    label: str,
    short_label: str,
    v0: float,
    out_dir: Path,
    duration: float = 0.65,
    dx: float = 0.25,
) -> dict:
    ti.reset()
    used_arch = init_taichi(arch)

    scene = build_single_beam_scene(dx=dx)
    rig = AircraftSDFRig.single_box(half_extents=(1.1, 0.9, 0.9), mass=18_000.0, constrain_ground=False)
    rig.set_pose(
        pos=np.array([0.0, 5.5, 1.8], dtype=np.float32),
        vel=np.array([0.0, 0.0, -v0], dtype=np.float32),
    )

    solver = MLSMpmSolver(
        domain_min=scene["domain_min"],
        domain_max=scene["domain_max"],
        dx=scene["dx"],
        max_particles=len(scene["positions"]) + 256,
        rig=rig,
        two_way_coupling=True,
        contact_margin=0.06,
    )
    solver.load_particles(
        positions=scene["positions"],
        mat_ids=scene["mat_ids"],
        vol0=scene["vol0"],
        pinned=scene["pinned"],
        group_id=scene["group_id"],
        seq_id=scene["seq_id"],
    )

    fps = 24.0
    frame_dt = 1.0 / fps
    n_frames = max(1, int(round(duration * fps)))
    t0 = time.perf_counter()

    for _ in range(n_frames):
        solver.step(frame_dt, substep_dt=1.5e-4)

    elapsed = time.perf_counter() - t0
    state = solver.export_state()

    if not np.all(np.isfinite(state["x"])) or not np.all(np.isfinite(state["v"])):
        raise RuntimeError(f"Non-finite state encountered in regime {short_label}")

    obj_path = out_dir / f"beam_{short_label.lower()}.obj"
    ply_path = out_dir / f"beam_{short_label.lower()}.ply"
    obj_stats = export_swept_beams_obj(
        obj_path,
        state["x"],
        state["damage"],
        state["group_id"],
        state["seq_id"],
        scene["beam_specs"],
    )
    save_frame_ply(ply_path, state["x"], state["mat"], state["damage"], state["plastic_strain"])

    max_ps = float(state["plastic_strain"].max())
    max_dmg = float(state["damage"].max())
    # Deflection along -Z
    max_defl_z = float(-state["x"][:, 2].min())
    final_speed = float(np.linalg.norm(rig.rig_vel[None].to_numpy()))

    return {
        "arch": used_arch,
        "label": label,
        "short_label": short_label,
        "v0": float(v0),
        "final_speed": final_speed,
        "max_plastic_strain": max_ps,
        "max_damage": max_dmg,
        "max_deflection_z": max_defl_z,
        "obj_segments": obj_stats["total_segments"],
        "snapped_beams": obj_stats["snapped_beams"],
        "elapsed_sec": elapsed,
        "obj_path": str(obj_path),
        "ply_path": str(ply_path),
        "final_snapshot": state,
        "final_box": rig.get_world_part_boxes()[0],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 3-regime MLS-MPM steel I-beam & rebar benchmark.")
    parser.add_argument("--arch", default="auto", choices=["auto", "cuda", "vulkan", "metal", "cpu"])
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent / "outputs" / "beam_benchmark"),
        help="Output directory for meshes, metrics, and comparison PNG",
    )
    args = parser.parse_args()

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)

    regimes = [
        ("Elastic Impact", "Elastic", 3.0),
        ("Plastic Bend", "Plastic", 8.0),
        ("Ductile Snap", "Snap", 22.0),
    ]

    results = []
    for label, short_label, v0 in regimes:
        print(f"[Beam Benchmark] Running {label} (v0={v0:.1f} m/s)...")
        res = run_single_regime(args.arch, label, short_label, v0, out_dir)
        print(
            f"  -> arch={res['arch']}, ps_max={res['max_plastic_strain']:.3f}, "
            f"dmg_max={res['max_damage']:.3f}, defl_z={res['max_deflection_z']:.2f}m, "
            f"segments={res['obj_segments']}, snapped={res['snapped_beams']} ({res['elapsed_sec']:.2f}s)"
        )
        results.append(res)

    png_path = render_beam_benchmark_comparison(results, out_dir / "beam_benchmark_comparison.png")

    serializable = []
    for r in results:
        copy_r = {k: v for k, v in r.items() if k not in ("final_snapshot", "final_box")}
        serializable.append(copy_r)

    metrics_path = out_dir / "beam_benchmark_metrics.json"
    metrics_path.write_text(json.dumps(serializable, indent=2), encoding="utf-8")
    print(f"Saved metrics to {metrics_path}")
    print(f"Saved comparison figure to {png_path}")


if __name__ == "__main__":
    main()
