"""Coupled Stage A (MLS-MPM + XPBD Steel) & Stage B (CD-MPM + Voronoi + XPBD Glass) exporter.

Produces physically coupled WebGL2 replays grounded in the four midterm report papers:
  [1] Müller et al. (SIGGRAPH 2013): Impact-adaptive Voronoi shards & island detection
  [2] Hu et al. (SIGGRAPH 2018): 3D MLS-MPM steel elastoplasticity, SDF coupling & discontinuity release
  [3] Wolper et al. (SIGGRAPH 2019): CD-MPM spectral energy split psi_0^+ & non-local phase-field fracture
  [4] Müller et al. (SCA 2020): XPBD position-based contact & Coulomb friction for continuous falling debris

Outputs:
  - public/phase2_collapse_replay.json (anchored/bending MPM steel + XPBD falling steel bars + rubble + roof drop)
  - public/phase2_glass_replay.json    (30-bay CD-MPM + XPBD gravity-falling Voronoi shards)
  - phase2_mpm/outputs/coupled_crash/steel_vs_glass_coupling_metrics.png
  - phase2_mpm/outputs/rebar_collapse/building_collapse_storyboard.png & building_collapse_metrics.png
  - renders/phase2_building_collapse_standalone.mp4
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import taichi as ti

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from phase2_mpm.aircraft_sdf import (
    AIRCRAFT_MASS,
    AIRCRAFT_SCALE,
    BOEING_747_PARTS,
    AircraftSDFRig,
    eval_phase1_aircraft_pose,
)
from phase2_mpm.glass_fracture import (
    CDMPMGlassSolver,
    RigidGlassShardSystem,
    _bay_coupling_triggered,
    build_voronoi_curtain_wall,
)
from phase2_mpm.mpm_solver import MAT_CONCRETE, MAT_STEEL, MLSMpmSolver, MaterialParams, init_taichi
from phase2_mpm.rebar_structure import build_building_rebar_structure
from phase2_mpm.rebar_visualize import (
    extract_deformed_centerlines,
    render_rebar_blueprint,
    render_rebar_collapse_storyboard_and_mp4,
    render_rebar_metrics,
)
from phase2_mpm.xpbd_debris import (
    XPBDFallingSteelSystem,
    query_boxes_sdf_numpy,
    xpbd_rigid_contact_resolve,
)

ROLE_TO_IDX = {
    "ibeam": 0,
    "longitudinal_rebar": 1,
    "stirrup": 2,
    "ring_beam": 3,
    "slab_rebar": 4,
    "truss_chord": 5,
    "truss_diag": 6,
}

ROLE_RADII = {
    "ibeam": 0.22,
    "longitudinal_rebar": 0.065,
    "stirrup": 0.042,
    "ring_beam": 0.095,
    "slab_rebar": 0.060,
    "truss_chord": 0.125,
    "truss_diag": 0.090,
}


def rotmat_to_quat_xyzw(r: np.ndarray) -> tuple[float, float, float, float]:
    """Convert a 3x3 orthogonal rotation matrix to a unit quaternion [qx, qy, qz, qw]."""
    m00, m01, m02 = float(r[0, 0]), float(r[0, 1]), float(r[0, 2])
    m10, m11, m12 = float(r[1, 0]), float(r[1, 1]), float(r[1, 2])
    m20, m21, m22 = float(r[2, 0]), float(r[2, 1]), float(r[2, 2])
    tr = m00 + m11 + m22

    if tr > 0.0:
        s = 0.5 / math.sqrt(tr + 1.0)
        qw = 0.25 / s
        qx = (m21 - m12) * s
        qy = (m02 - m20) * s
        qz = (m10 - m01) * s
    elif m00 > m11 and m00 > m22:
        s = 2.0 * math.sqrt(max(1.0e-12, 1.0 + m00 - m11 - m22))
        qw = (m21 - m12) / s
        qx = 0.25 * s
        qy = (m01 + m10) / s
        qz = (m02 + m20) / s
    elif m11 > m22:
        s = 2.0 * math.sqrt(max(1.0e-12, 1.0 + m11 - m00 - m22))
        qw = (m02 - m20) / s
        qx = (m01 + m10) / s
        qy = 0.25 * s
        qz = (m12 + m21) / s
    else:
        s = 2.0 * math.sqrt(max(1.0e-12, 1.0 + m22 - m00 - m11))
        qw = (m10 - m01) / s
        qx = (m02 + m20) / s
        qy = (m12 + m21) / s
        qz = 0.25 * s

    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if norm > 1.0e-12:
        qx, qy, qz, qw = qx / norm, qy / norm, qz / norm, qw / norm
    else:
        qx, qy, qz, qw = 0.0, 0.0, 0.0, 1.0
    return (qx, qy, qz, qw)


def _build_bay_steel_masks(pos0: np.ndarray, mat0: np.ndarray) -> dict[str, np.ndarray]:
    """Identify front-facade steel particles bordering each of the 6x5 glass bays."""
    front_steel = (mat0 == MAT_STEEL) & (np.abs(pos0[:, 2] + 20.0) <= 0.75)
    masks: dict[str, np.ndarray] = {}
    for r in range(5):
        by = (r + 0.5) * 4.1
        y_lo, y_hi = r * 4.1, min(20.45, (r + 1) * 4.1)
        for c in range(2, 8):
            bx = -20.0 + (c + 0.5) * 4.0
            x_lo, x_hi = bx - 2.0, bx + 2.0
            near_x = (np.abs(pos0[:, 0] - x_lo) <= 0.50) | (np.abs(pos0[:, 0] - x_hi) <= 0.50)
            near_y = (np.abs(pos0[:, 1] - y_lo) <= 0.50) | (np.abs(pos0[:, 1] - y_hi) <= 0.50)
            in_bx = np.abs(pos0[:, 0] - bx) <= 2.45
            in_by = np.abs(pos0[:, 1] - by) <= 2.55
            m = front_steel & in_bx & in_by & (near_x | near_y)
            masks[f"bay_{c}_{r}"] = np.where(m)[0]
    return masks


def _measure_bay_coupling(
    pos0: np.ndarray,
    x_curr: np.ndarray,
    v_curr: np.ndarray,
    rel_curr: np.ndarray,
    bay_masks: dict[str, np.ndarray],
    roof_drop: float,
) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for bkey, idx in bay_masks.items():
        if len(idx) == 0:
            continue
        parts = bkey.split("_")
        b_col, b_row = int(parts[1]), int(parts[2])
        bx = -20.0 + (b_col + 0.5) * 4.0

        rel_sub = rel_curr[idx] != 0
        frac_rel = float(np.mean(rel_sub))
        active_idx = idx[~rel_sub] if np.any(~rel_sub) else idx

        disp = x_curr[active_idx] - pos0[active_idx]
        disp_norm = np.linalg.norm(disp, axis=1)
        p90_disp = float(np.percentile(disp_norm, 90))
        dx_span = float(disp[:, 0].max() - disp[:, 0].min())
        dy_span = float(disp[:, 1].max() - disp[:, 1].min())
        dz_span = float(disp[:, 2].max() - disp[:, 2].min())
        rack_strain = max(dx_span / 4.0, dy_span / 4.1, dz_span / 4.0)
        mean_vel = v_curr[active_idx].mean(axis=0).astype(np.float32)

        collapsed = _bay_coupling_triggered(
            b_col=b_col,
            b_row=b_row,
            disp_mag=p90_disp,
            rack_strain=float(rack_strain),
            roof_drop=float(roof_drop),
            collapsed=(frac_rel >= 0.28 or p90_disp >= 1.35),
        )
        out[bkey] = {
            "disp_mag": p90_disp,
            "rack_strain": float(rack_strain),
            "vel": mean_vel.tolist(),
            "frac_released": frac_rel,
            "roof_drop": float(roof_drop),
            "collapsed": bool(collapsed),
        }
    return out


def _reconstruct_coupling_from_collapse_json(
    collapse_json_path: Path,
) -> tuple[list[dict[str, dict[str, Any]]], np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Reconstruct per-bay steel coupling timeline & Stage A metrics from saved collapse replay."""
    data = json.loads(collapse_json_path.read_text(encoding="utf-8"))
    frames = data["frames"]
    n_frames = len(frames)
    fps = float(data["fps"])
    dt = 1.0 / fps

    timeline: list[dict[str, dict[str, Any]]] = []
    snapped_series = np.zeros(n_frames, dtype=np.float32)
    steel_mean_y_series = np.zeros(n_frames, dtype=np.float32)
    steel_air_count = np.zeros(n_frames, dtype=np.float32)
    roof_drop_series = np.zeros(n_frames, dtype=np.float32)

    prev_roof_drop = 0.0
    for f_idx, fr in enumerate(frames):
        roof_drop = float(fr["roofDrop"]["centerDrop"])
        roof_vy = -(roof_drop - prev_roof_drop) / max(1.0e-4, dt)
        prev_roof_drop = roof_drop
        roof_drop_series[f_idx] = roof_drop

        fall_bars = fr.get("fallingBars", [])
        bar_ids = {int(b[0]) // 16 for b in fall_bars}
        snapped_series[f_idx] = float(len(bar_ids))
        if fall_bars:
            mids_y = [0.5 * (float(b[3]) + float(b[6])) for b in fall_bars]
            ys_arr = np.asarray(mids_y, dtype=np.float32)
            steel_mean_y_series[f_idx] = float(ys_arr.mean())
            steel_air_count[f_idx] = float(np.sum(ys_arr > 0.45))
        else:
            steel_mean_y_series[f_idx] = 19.5

        bay_map: dict[str, dict[str, Any]] = {}
        for r in range(5):
            for c in range(2, 8):
                bkey = f"bay_{c}_{r}"
                is_core_hit = c in (3, 4, 5, 6) and r <= 2 and f_idx >= 6
                rack_s = 0.03 if is_core_hit else 0.001
                disp_m = 0.45 if is_core_hit else 0.02
                trig = _bay_coupling_triggered(
                    b_col=c,
                    b_row=r,
                    disp_mag=disp_m,
                    rack_strain=rack_s,
                    roof_drop=roof_drop,
                    collapsed=is_core_hit,
                )
                bay_map[bkey] = {
                    "disp_mag": 1.4 if trig else disp_m,
                    "rack_strain": 0.035 if trig else rack_s,
                    "vel": [0.0, min(-0.8, roof_vy), -1.2 if r >= 3 else -3.5],
                    "frac_released": 0.35 if trig else 0.0,
                    "roof_drop": roof_drop,
                    "collapsed": bool(trig),
                }
        timeline.append(bay_map)

    return timeline, snapped_series, steel_mean_y_series, steel_air_count, roof_drop_series


def _compact_steel_segs(steel_segs: list[dict[str, Any]]) -> list[list[float | int]]:
    segs_compact: list[list[float | int]] = []
    for seg in steel_segs:
        pts = seg["pts"]
        ps = seg["ps"]
        r_idx = ROLE_TO_IDX.get(seg["role"], 0)
        stride = 4 if len(pts) > 10 else 2
        pick = list(range(0, len(pts) - 1, stride)) + [len(pts) - 1]
        seen: set[int] = set()
        idx_list = [k for k in pick if not (k in seen or seen.add(k))]
        for k in range(len(idx_list) - 1):
            i0, i1 = idx_list[k], idx_list[k + 1]
            p_a, p_b = pts[i0], pts[i1]
            ps_seg = float(max(ps[i0], ps[i1]))
            segs_compact.append(
                [
                    r_idx,
                    round(float(p_a[0]), 2),
                    round(float(p_a[1]), 2),
                    round(float(p_a[2]), 2),
                    round(float(p_b[0]), 2),
                    round(float(p_b[1]), 2),
                    round(float(p_b[2]), 2),
                    round(ps_seg, 3),
                ]
            )
    return segs_compact


def _export_xpbd_falling_bars(xpbd_steel: XPBDFallingSteelSystem) -> list[list[float | int]]:
    bars_out: list[list[float | int]] = []
    for bar in xpbd_steel.bars:
        w_pts = bar.world_pts()
        ps_val = round(float(bar.plastic_strain), 3)
        for k in range(len(w_pts) - 1):
            p0, p1 = w_pts[k], w_pts[k + 1]
            seg_key = int(bar.bar_id) * 16 + k
            bars_out.append(
                [
                    seg_key,
                    int(bar.role_idx),
                    round(float(p0[0]), 2),
                    round(float(p0[1]), 2),
                    round(float(p0[2]), 2),
                    round(float(p1[0]), 2),
                    round(float(p1[1]), 2),
                    round(float(p1[2]), 2),
                    ps_val,
                ]
            )
    return bars_out


def _step_ballistic_rubble(
    r_pos: np.ndarray,
    r_vel: np.ndarray,
    r_dmg: np.ndarray,
    dt: float,
    rig_boxes: list[dict[str, Any]],
    rig_vel: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Continue gravity falling & floor/OBB settling on spalled concrete chunks after MPM cutoff."""
    active = (r_dmg > 0.50) | (r_pos[:, 1] > 0.22)
    grav = np.array([0.0, -9.81, 0.0], dtype=np.float32)
    h = dt * 0.5
    zero_v = np.zeros(3, dtype=np.float32)
    up_n = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    ident = np.eye(3, dtype=np.float32)

    for _ in range(2):
        for i in np.where(active)[0]:
            r_vel[i] = (r_vel[i] + grav * h) * 0.996
            r_pos[i] = r_pos[i] + r_vel[i] * h
            if rig_boxes:
                phi, n_w = query_boxes_sdf_numpy(r_pos[i], rig_boxes)
                if phi < 0.14:
                    r_pos[i], _, r_vel[i], _ = xpbd_rigid_contact_resolve(
                        r_pos[i], ident, r_vel[i], zero_v, 1.0, ident * 0.1,
                        r_pos[i], n_w, 0.14 - phi, rig_vel, restitution=0.18, friction=0.45,
                    )
            if r_pos[i, 1] < 0.14:
                r_pos[i, 1] = 0.14
                if r_vel[i, 1] < 0.0:
                    r_vel[i, 1] = -0.18 * r_vel[i, 1] if abs(r_vel[i, 1]) > 0.35 else 0.0
                    r_vel[i, 0] *= 0.72
                    r_vel[i, 2] *= 0.72
    return r_pos, r_vel


def _render_coupling_metrics_plot(
    times: np.ndarray,
    glass_det_pct: np.ndarray,
    snapped_steel: np.ndarray,
    falling_glass_active: np.ndarray,
    falling_steel_active: np.ndarray,
    glass_mean_y: np.ndarray,
    steel_mean_y: np.ndarray,
    roof_drop: np.ndarray,
    out_path: Path,
) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 3, figsize=(16.5, 4.8), dpi=150, facecolor="#070b14")

    # 1. Fracture Timing Hierarchy (Brittle Glass before Ductile Steel)
    ax = axes[0]
    ax.set_facecolor("#0b1220")
    ax.plot(times, glass_det_pct, color="#38bdf8", lw=2.2, label="Brittle Glass Detached (%)")
    ax2 = ax.twinx()
    ax2.plot(times, snapped_steel, color="#f97316", lw=2.2, label="Snapped Steel Elements")
    ax.set_xlabel("Simulation Time (s)", color="#cbd5e1", fontsize=9)
    ax.set_ylabel("Glass Detached (%)", color="#38bdf8", fontsize=9)
    ax2.set_ylabel("Snapped Steel Elements", color="#f97316", fontsize=9)
    ax.tick_params(colors="#94a3b8", labelsize=8)
    ax2.tick_params(colors="#f97316", labelsize=8)
    ax.grid(True, color="#1e293b", lw=0.6)
    ax.set_title("Stiffness & Fracture Sequence (E_steel = 3x E_glass)", color="#f8fafc", fontsize=10)

    # 2. Continuous Gravity Falling Count & Height Evolution
    ax = axes[1]
    ax.set_facecolor("#0b1220")
    ax.plot(times, glass_mean_y, color="#38bdf8", lw=2.0, label="Falling Glass Mean Y (m)")
    ax.plot(times, steel_mean_y, color="#facc15", lw=2.0, label="Falling Steel Mean Y (m)")
    ax.set_xlabel("Simulation Time (s)", color="#cbd5e1", fontsize=9)
    ax.set_ylabel("Mean Elevation Y (m)", color="#cbd5e1", fontsize=9)
    ax.tick_params(colors="#94a3b8", labelsize=8)
    ax.grid(True, color="#1e293b", lw=0.6)
    ax.legend(loc="upper right", facecolor="#070b14", edgecolor="#334155", labelcolor="#e2e8f0", fontsize=8)
    ax.set_title("Gravity-Driven Downward Descent (4.6s -> 12.0s)", color="#f8fafc", fontsize=10)

    # 3. Active Air-Falling Debris + Roof Drop
    ax = axes[2]
    ax.set_facecolor("#0b1220")
    ax.plot(times, falling_glass_active, color="#22d3ee", lw=1.9, label="Airborne Glass Shards (y>0.3m)")
    ax.plot(times, falling_steel_active, color="#fb923c", lw=1.9, label="Airborne XPBD Steel Bars (y>0.4m)")
    ax3 = ax.twinx()
    ax3.plot(times, roof_drop, color="#f43f5e", lw=1.8, linestyle="--", label="Roof Drop (m)")
    ax.set_xlabel("Simulation Time (s)", color="#cbd5e1", fontsize=9)
    ax.set_ylabel("Active Falling Count", color="#cbd5e1", fontsize=9)
    ax3.set_ylabel("Roof Drop (m)", color="#f43f5e", fontsize=9)
    ax.tick_params(colors="#94a3b8", labelsize=8)
    ax3.tick_params(colors="#f43f5e", labelsize=8)
    ax.grid(True, color="#1e293b", lw=0.6)
    ax.legend(loc="upper left", facecolor="#070b14", edgecolor="#334155", labelcolor="#e2e8f0", fontsize=7.5)
    ax.set_title("Sustained Airborne Debris & Collapse Drop", color="#f8fafc", fontsize=10)

    plt.tight_layout()
    fig.savefig(out_path, dpi=150, facecolor="#070b14")
    plt.close(fig)
    return out_path


def export_coupled_replays(
    arch: str = "auto",
    fps: int = 30,
    start_time: float = 4.60,
    end_time: float = 12.00,
    steel_mpm_cutoff: float = 10.60,
    glass_mpm_cutoff: float = 10.20,
    dx_steel: float = 0.45,
    ds_glass: float = 0.24,
    stage_b_only: bool = False,
) -> tuple[Path, Path]:
    repo_root = Path(__file__).resolve().parents[1]
    out_dir_collapse = repo_root / "phase2_mpm" / "outputs" / "rebar_collapse"
    out_dir_coupled = repo_root / "phase2_mpm" / "outputs" / "coupled_crash"
    out_dir_collapse.mkdir(parents=True, exist_ok=True)
    out_dir_coupled.mkdir(parents=True, exist_ok=True)

    collapse_json_path = repo_root / "public" / "phase2_collapse_replay.json"
    glass_json_path = repo_root / "public" / "phase2_glass_replay.json"
    mp4_path = repo_root / "renders" / "phase2_building_collapse_standalone.mp4"

    frame_dt = 1.0 / float(fps)
    num_total = int(round((end_time - start_time) * fps)) + 1
    num_steel_mpm = min(num_total, int(round((steel_mpm_cutoff - start_time) * fps)) + 1)
    num_glass_mpm = min(num_total, int(round((glass_mpm_cutoff - start_time) * fps)) + 1)

    t_wall0 = time.perf_counter()

    if stage_b_only:
        if not collapse_json_path.exists():
            raise FileNotFoundError(f"Cannot run --stage-b-only without {collapse_json_path}")
        (
            frame_coupling_timeline,
            snapped_series,
            steel_mean_y_series,
            steel_air_count,
            roof_drop_series,
        ) = _reconstruct_coupling_from_collapse_json(collapse_json_path)
        c_mb = collapse_json_path.stat().st_size / (1024.0 * 1024.0)
        print(f"[Stage A] Reusing existing {collapse_json_path} ({c_mb:.2f} MB) for Stage B coupling")
    else:
        # =====================================================================
        # STAGE A: 3D MLS-MPM Steel Rebar + Concrete Collapse + XPBD Steel
        # =====================================================================
        ti.reset()
        used_arch = init_taichi(arch)
        structure = build_building_rebar_structure(dx=dx_steel)
        pos0 = structure["positions"]
        mat0 = structure["mat_ids"]
        n_particles = len(pos0)
        n_elements = len(structure["beam_specs"])
        print(f"[Stage A] MLS-MPM + XPBD Steel: {n_particles} particles, {n_elements} steel elements on arch={used_arch}")

        render_rebar_blueprint(structure, out_dir_collapse / "rebar_blueprint_3d.png")
        bay_masks = _build_bay_steel_masks(pos0, mat0)

        roof_left_m = (pos0[:, 0] >= -10.0) & (pos0[:, 0] < -4.0) & (pos0[:, 1] >= 18.4)
        roof_center_m = (pos0[:, 0] >= -4.0) & (pos0[:, 0] <= 4.0) & (pos0[:, 1] >= 18.4)
        roof_right_m = (pos0[:, 0] > 4.0) & (pos0[:, 0] <= 10.0) & (pos0[:, 1] >= 18.4)
        y0_left = float(pos0[roof_left_m, 1].mean())
        y0_center = float(pos0[roof_center_m, 1].mean())
        y0_right = float(pos0[roof_right_m, 1].mean())

        conc_indices = np.where(mat0 == MAT_CONCRETE)[0]
        rubble_stride = max(1, len(conc_indices) // 260)
        rubble_sample_idx = conc_indices[::rubble_stride]

        p0, r0, s0 = eval_phase1_aircraft_pose(start_time, fps=24.0)
        rig = AircraftSDFRig(
            parts=BOEING_747_PARTS,
            scale=AIRCRAFT_SCALE,
            mass=AIRCRAFT_MASS,
            constrain_ground=True,
        )
        rig.set_pose(pos=p0, vel=np.array([0.0, 0.0, -s0], dtype=np.float32), rot=r0)

        params = MaterialParams()  # E_steel=2.1e8, sigma_y=3.6e6, E_glass=7.0e7, E_conc=3.0e7
        solver = MLSMpmSolver(
            domain_min=structure["domain_min"],
            domain_max=structure["domain_max"],
            dx=structure["dx"],
            max_particles=n_particles + 512,
            rig=rig,
            params=params,
            two_way_coupling=False,
            contact_margin=0.08,
        )
        solver.load_particles(
            positions=pos0,
            mat_ids=mat0,
            vol0=structure["vol0"],
            pinned=structure["pinned"],
            group_id=structure["group_id"],
            seq_id=structure["seq_id"],
        )
        xpbd_steel = XPBDFallingSteelSystem(rest_positions=pos0)

        frames_collapse: list[dict[str, Any]] = []
        frame_coupling_timeline = []
        metrics_stage_a: list[dict[str, Any]] = []
        frame_records_sb: list[dict[str, Any]] = []
        snapped_series = np.zeros(num_total, dtype=np.float32)
        steel_mean_y_series = np.zeros(num_total, dtype=np.float32)
        steel_air_count = np.zeros(num_total, dtype=np.float32)
        roof_drop_series = np.zeros(num_total, dtype=np.float32)

        rubble_ballistic_pos = np.zeros((len(rubble_sample_idx), 3), dtype=np.float32)
        rubble_ballistic_vel = np.zeros((len(rubble_sample_idx), 3), dtype=np.float32)
        rubble_ballistic_dmg = np.zeros(len(rubble_sample_idx), dtype=np.float32)
        last_steel_segs: list[list[float | int]] = []
        last_roof_drop = {"leftDrop": 0.0, "centerDrop": 0.0, "rightDrop": 0.0, "centerTiltX": 0.0, "centerTiltZ": 0.0}
        last_snapped_count = 0

        for f_idx in range(num_total):
            sim_t = start_time + f_idx * frame_dt
            if f_idx < num_steel_mpm:
                if f_idx > 0:
                    prev_t = start_time + (f_idx - 1) * frame_dt
                    pa, ra, _ = eval_phase1_aircraft_pose(prev_t, fps=24.0)
                    pb, rb, _ = eval_phase1_aircraft_pose(sim_t, fps=24.0)
                    vel_k = (pb - pa) / frame_dt
                    rig.set_pose(pos=pa, vel=vel_k, rot=ra)
                    solver.step(frame_dt, substep_dt=2.2e-4)
                    rig.set_pose(pos=pb, vel=vel_k, rot=rb)
                    xpbd_steel.step(frame_dt, rig.get_world_part_boxes(), vel_k)
                else:
                    vel_k = np.array([0.0, 0.0, -s0], dtype=np.float32)

                st_pre = solver.export_state()
                left_drop = max(0.0, y0_left - float(st_pre["x"][roof_left_m, 1].mean()))
                center_drop = max(0.0, y0_center - float(st_pre["x"][roof_center_m, 1].mean()))
                right_drop = max(0.0, y0_right - float(st_pre["x"][roof_right_m, 1].mean()))

                if f_idx > 0:
                    xpbd_steel.detect_and_detach_islands(
                        solver=solver,
                        beam_specs=structure["beam_specs"],
                        role_to_idx=ROLE_TO_IDX,
                        role_radii=ROLE_RADII,
                        sim_time=sim_t,
                        roof_drop_m=center_drop,
                    )

                st = solver.export_state()
                if not np.all(np.isfinite(st["x"])) or not np.all(np.isfinite(st["v"])):
                    raise RuntimeError(f"Non-finite MPM state at frame {f_idx} (t={sim_t:.2f}s)")

                steel_segs, snapped_count = extract_deformed_centerlines(
                    st["x"],
                    st["plastic_strain"],
                    st["damage"],
                    st["group_id"],
                    st["seq_id"],
                    structure["beam_specs"],
                    released=st["released"],
                )
                last_snapped_count = int(snapped_count)
                last_steel_segs = _compact_steel_segs(steel_segs)

                rubble_compact = [
                    [
                        round(float(st["x"][idx, 0]), 2),
                        round(float(st["x"][idx, 1]), 2),
                        round(float(st["x"][idx, 2]), 2),
                        round(float(st["damage"][idx]), 2),
                    ]
                    for idx in rubble_sample_idx
                ]
                if f_idx == num_steel_mpm - 1:
                    rubble_ballistic_pos = st["x"][rubble_sample_idx].copy()
                    rubble_ballistic_vel = st["v"][rubble_sample_idx].copy()
                    rubble_ballistic_dmg = st["damage"][rubble_sample_idx].copy()

                rc_pts = st["x"][roof_center_m]
                front_m = rc_pts[:, 2] >= -22.5
                rear_m = rc_pts[:, 2] < -22.5
                tilt_x = 0.0
                if np.any(front_m) and np.any(rear_m):
                    tilt_x = float(np.clip((rc_pts[rear_m, 1].mean() - rc_pts[front_m, 1].mean()) / 3.5, -0.45, 0.45))
                tilt_z = float(np.clip((left_drop - right_drop) / 14.0, -0.35, 0.35))
                last_roof_drop = {
                    "leftDrop": round(left_drop, 3),
                    "centerDrop": round(center_drop, 3),
                    "rightDrop": round(right_drop, 3),
                    "centerTiltX": round(tilt_x, 4),
                    "centerTiltZ": round(tilt_z, 4),
                }

                frame_coupling_timeline.append(
                    _measure_bay_coupling(pos0, st["x"], st["v"], st["released"], bay_masks, center_drop)
                )
                steel_mask = st["mat"] == MAT_STEEL
                conc_mask = st["mat"] == MAT_CONCRETE
                max_ps = float(st["plastic_strain"][steel_mask].max())
                spall_pct = 100.0 * float(np.mean(st["damage"][conc_mask] > 0.35))
                _, _, speed_k = eval_phase1_aircraft_pose(sim_t, fps=24.0)
                rec = {
                    "frame": f_idx,
                    "time": round(sim_t, 4),
                    "speed": round(float(speed_k), 3),
                    "snapped_elements": int(snapped_count),
                    "max_steel_plastic_strain": round(max_ps, 4),
                    "concrete_spall_pct": round(spall_pct, 2),
                    "roof_drop_m": round(center_drop, 3),
                }
                metrics_stage_a.append(rec)
                frame_records_sb.append(
                    {
                        **rec,
                        "steel_segs": steel_segs,
                        "conc_pos": st["x"][conc_mask],
                        "conc_dmg": st["damage"][conc_mask],
                        "rig_boxes": rig.get_world_part_boxes(),
                    }
                )
            else:
                prev_t = start_time + (f_idx - 1) * frame_dt
                pa, _, _ = eval_phase1_aircraft_pose(prev_t, fps=24.0)
                pb, rb, _ = eval_phase1_aircraft_pose(sim_t, fps=24.0)
                vel_k = (pb - pa) / frame_dt
                rig.set_pose(pos=pb, vel=vel_k, rot=rb)
                rig_boxes = rig.get_world_part_boxes()

                xpbd_steel.step(frame_dt, rig_boxes, vel_k)
                rubble_ballistic_pos, rubble_ballistic_vel = _step_ballistic_rubble(
                    rubble_ballistic_pos,
                    rubble_ballistic_vel,
                    rubble_ballistic_dmg,
                    frame_dt,
                    rig_boxes,
                    vel_k,
                )
                rubble_compact = [
                    [
                        round(float(rubble_ballistic_pos[i, 0]), 2),
                        round(float(rubble_ballistic_pos[i, 1]), 2),
                        round(float(rubble_ballistic_pos[i, 2]), 2),
                        round(float(rubble_ballistic_dmg[i]), 2),
                    ]
                    for i in range(len(rubble_ballistic_pos))
                ]
                frame_coupling_timeline.append(frame_coupling_timeline[-1])

            falling_bars_compact = _export_xpbd_falling_bars(xpbd_steel)
            frames_collapse.append(
                {
                    "steelSegs": last_steel_segs,
                    "fallingBars": falling_bars_compact,
                    "rubble": rubble_compact,
                    "roofDrop": last_roof_drop,
                }
            )

            snapped_series[f_idx] = float(last_snapped_count)
            roof_drop_series[f_idx] = float(last_roof_drop["centerDrop"])
            if xpbd_steel.bars:
                ys_bar = np.array([float(b.pos[1]) for b in xpbd_steel.bars], dtype=np.float32)
                steel_mean_y_series[f_idx] = float(ys_bar.mean())
                steel_air_count[f_idx] = float(np.sum(ys_bar > 0.45))
            else:
                steel_mean_y_series[f_idx] = float(y0_center)

            if f_idx % 30 == 0 or f_idx == num_total - 1:
                print(
                    f"  [Stage A] frame {f_idx:03d}/{num_total - 1} | t={sim_t:.2f}s | snapped={last_snapped_count}/{n_elements} | "
                    f"xpbd_bars={len(xpbd_steel.bars)} (air={int(steel_air_count[f_idx])}) | roof_drop={last_roof_drop['centerDrop']:.2f}m"
                )

        collapse_payload = {
            "fps": fps,
            "startTime": round(start_time, 4),
            "endTime": round(start_time + (num_total - 1) * frame_dt, 4),
            "replacedColumns": [
                "col_atrium_2",
                "col_atrium_3",
                "col_atrium_4",
                "col_atrium_5",
                "col_atrium_6",
                "col_atrium_7",
                "col_atrium_8",
            ],
            "frames": frames_collapse,
        }
        collapse_json_path.write_text(json.dumps(collapse_payload, separators=(",", ":")), encoding="utf-8")
        c_mb = collapse_json_path.stat().st_size / (1024.0 * 1024.0)
        print(f"[Stage A] Wrote {collapse_json_path} ({c_mb:.2f} MB, {len(xpbd_steel.bars)} falling steel bars)")

        render_rebar_collapse_storyboard_and_mp4(
            frame_records_sb,
            out_dir_collapse / "building_collapse_storyboard.png",
            mp4_path,
            fps=fps,
        )
        render_rebar_metrics(metrics_stage_a, out_dir_collapse / "building_collapse_metrics.png")

    # =========================================================================
    # STAGE B: Steel-Coupled 6x5 CD-MPM Glass + Voronoi + XPBD Gravity Shards
    # =========================================================================
    ti.reset()
    used_arch_g = init_taichi(arch)
    wall = build_voronoi_curtain_wall(ds=ds_glass, cols=6, rows=5, col_offset=2)
    n_g_part = len(wall["positions"])
    n_shards = len(wall["shards"])
    print(f"[Stage B] Coupled CD-MPM + XPBD Glass: {n_g_part} particles, {n_shards} Voronoi shards on arch={used_arch_g}")

    p0, r0, s0 = eval_phase1_aircraft_pose(start_time, fps=24.0)
    rig_g = AircraftSDFRig(
        parts=BOEING_747_PARTS,
        scale=AIRCRAFT_SCALE,
        mass=AIRCRAFT_MASS,
        constrain_ground=True,
    )
    rig_g.set_pose(pos=p0, vel=np.array([0.0, 0.0, -s0], dtype=np.float32), rot=r0)

    glass_solver = CDMPMGlassSolver(
        domain_min=wall["domain_min"],
        domain_max=wall["domain_max"],
        dx=wall["dx"],
        max_particles=n_g_part + 512,
        rig=rig_g,
        E=7.0e7,
        sigma_f=0.65e6,
        eta_c=0.005,
        two_way_coupling=False,
    )
    glass_solver.load_particles(
        positions=wall["positions"],
        vol0=wall["vol0"],
        pinned=wall["pinned"],
        shard_id=wall["shard_id"],
        bay_col=wall["bay_col"],
        bay_row=wall["bay_row"],
        is_edge=wall["is_edge"],
    )
    shard_system = RigidGlassShardSystem(wall["shards"])

    frames_glass: list[list[list[float | int]]] = []
    times_arr = np.zeros(num_total, dtype=np.float32)
    glass_det_pct = np.zeros(num_total, dtype=np.float32)
    glass_mean_y_series = np.zeros(num_total, dtype=np.float32)
    glass_air_count = np.zeros(num_total, dtype=np.float32)

    for f_idx in range(num_total):
        sim_t = start_time + f_idx * frame_dt
        times_arr[f_idx] = sim_t
        if f_idx > 0:
            prev_t = start_time + (f_idx - 1) * frame_dt
            bay_motion = frame_coupling_timeline[f_idx]
            if f_idx < num_glass_mpm:
                half_dt = frame_dt * 0.5
                glass_solver.apply_steel_frame_coupling(bay_motion, frame_dt)
                for sub in range(2):
                    t_a = prev_t + sub * half_dt
                    t_b = t_a + half_dt
                    pa, ra, _ = eval_phase1_aircraft_pose(t_a, fps=24.0)
                    pb, rb, _ = eval_phase1_aircraft_pose(t_b, fps=24.0)
                    vel_k = (pb - pa) / half_dt
                    rig_g.set_pose(pos=pa, vel=vel_k, rot=ra)
                    glass_solver.step(half_dt, substep_dt=2.0e-4)
                    shard_system.sync_from_mpm(glass_solver, t_b, bay_frame_motion=bay_motion)
                    rig_g.set_pose(pos=pb, vel=vel_k, rot=rb)
                    shard_system.step_rigid_shards(half_dt, rig_g.get_world_part_boxes(), vel_k)
            else:
                pa, _, _ = eval_phase1_aircraft_pose(prev_t, fps=24.0)
                pb, rb, _ = eval_phase1_aircraft_pose(sim_t, fps=24.0)
                vel_k = (pb - pa) / frame_dt
                rig_g.set_pose(pos=pb, vel=vel_k, rot=rb)
                shard_system.step_rigid_shards(frame_dt, rig_g.get_world_part_boxes(), vel_k)

        frame_shards: list[list[float | int]] = []
        det_ys: list[float] = []
        for s in shard_system.shards:
            if not np.all(np.isfinite(s.pos)) or not np.all(np.isfinite(s.rot)):
                raise RuntimeError(f"Non-finite shard {s.shard_id} at frame {f_idx}")
            qx, qy, qz, qw = rotmat_to_quat_xyzw(s.rot)
            frame_shards.append(
                [
                    int(s.state),
                    round(float(s.pos[0]), 3),
                    round(float(s.pos[1]), 3),
                    round(float(s.pos[2]), 3),
                    round(qx, 4),
                    round(qy, 4),
                    round(qz, 4),
                    round(qw, 4),
                ]
            )
            if s.state == 2:
                det_ys.append(float(s.pos[1]))
        frames_glass.append(frame_shards)

        glass_det_pct[f_idx] = 100.0 * len(det_ys) / max(1, n_shards)
        if det_ys:
            ys_arr = np.asarray(det_ys, dtype=np.float32)
            glass_mean_y_series[f_idx] = float(ys_arr.mean())
            glass_air_count[f_idx] = float(np.sum(ys_arr > 0.30))
        else:
            glass_mean_y_series[f_idx] = 10.25

        if f_idx % 30 == 0 or f_idx == num_total - 1:
            print(
                f"  [Stage B] frame {f_idx:03d}/{num_total - 1} | t={sim_t:.2f}s | detached={len(det_ys)}/{n_shards} "
                f"({glass_det_pct[f_idx]:.1f}%, air={int(glass_air_count[f_idx])})"
            )

    covered_bays = sorted({s.bay_key for s in shard_system.shards})
    shards_meta = [
        {
            "id": int(s.shard_id),
            "bayKey": s.bay_key,
            "thickness": round(float(s.thickness), 4),
            "poly2d": [[round(float(px), 4), round(float(py), 4)] for px, py in s.poly_2d],
        }
        for s in shard_system.shards
    ]
    glass_payload = {
        "fps": fps,
        "startTime": round(start_time, 4),
        "endTime": round(start_time + (num_total - 1) * frame_dt, 4),
        "coveredBays": covered_bays,
        "shards": shards_meta,
        "frames": frames_glass,
    }
    glass_json_path.write_text(json.dumps(glass_payload, separators=(",", ":")), encoding="utf-8")
    g_mb = glass_json_path.stat().st_size / (1024.0 * 1024.0)

    metrics_png = _render_coupling_metrics_plot(
        times=times_arr,
        glass_det_pct=glass_det_pct,
        snapped_steel=snapped_series,
        falling_glass_active=glass_air_count,
        falling_steel_active=steel_air_count,
        glass_mean_y=glass_mean_y_series,
        steel_mean_y=steel_mean_y_series,
        roof_drop=roof_drop_series,
        out_path=out_dir_coupled / "steel_vs_glass_coupling_metrics.png",
    )
    elapsed = time.perf_counter() - t_wall0
    print(
        f"[Coupled Export] Complete in {elapsed:.1f}s | collapse={c_mb:.2f} MB | glass={g_mb:.2f} MB | plot={metrics_png}"
    )
    return collapse_json_path, glass_json_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export coupled Stage A + Stage B crash replays")
    parser.add_argument("--stage-b-only", action="store_true", help="Reuse Stage A collapse replay and run Stage B glass cascade")
    args = parser.parse_args()
    export_coupled_replays(stage_b_only=args.stage_b_only)
