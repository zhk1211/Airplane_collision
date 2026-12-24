"""Diagnostic Matplotlib/Pillow visualizers for Phase 2 MLS-MPM simulations."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .mpm_solver import MAT_GLASS, MAT_STEEL, MAT_WALL


def _draw_obb_wireframe(ax: Any, box: dict[str, Any], color: str = "#38bdf8", lw: float = 0.9) -> None:
    """Draw a 3D world-space OBB wireframe using Matplotlib axes (X, Z, Y -> X, Y_depth, Z_up)."""
    c = np.asarray(box["center"], dtype=np.float32)
    h = np.asarray(box["half_extents"], dtype=np.float32)
    r = np.asarray(box["rotation"], dtype=np.float32)

    signs = np.array(
        [
            [-1, -1, -1],
            [1, -1, -1],
            [1, 1, -1],
            [-1, 1, -1],
            [-1, -1, 1],
            [1, -1, 1],
            [1, 1, 1],
            [-1, 1, 1],
        ],
        dtype=np.float32,
    )
    corners = (signs * h[None, :]) @ r.T + c[None, :]
    edges = [
        (0, 1), (1, 2), (2, 3), (3, 0),
        (4, 5), (5, 6), (6, 7), (7, 4),
        (0, 4), (1, 5), (2, 6), (3, 7),
    ]
    # Map world (x, y, z) -> matplotlib (x, z, y) so Y is vertical up
    for i, j in edges:
        p0, p1 = corners[i], corners[j]
        ax.plot([p0[0], p1[0]], [p0[2], p1[2]], [p0[1], p1[1]], color=color, linewidth=lw, alpha=0.85)


def _particle_colors(mat: np.ndarray, damage: np.ndarray, plastic: np.ndarray) -> np.ndarray:
    n = len(mat)
    rgba = np.zeros((n, 4), dtype=np.float32)
    for i in range(n):
        m = int(mat[i])
        d = float(np.clip(damage[i], 0.0, 1.0))
        ps = float(np.clip(plastic[i] / 0.25, 0.0, 1.0))
        if m == MAT_STEEL:
            val = max(ps, d)
            rgba[i] = [0.24 + 0.74 * val, 0.38 + 0.42 * d - 0.14 * ps, 0.60 * (1.0 - val), 0.95]
        elif m == MAT_GLASS:
            rgba[i] = [0.42 + 0.56 * d, 0.80 + 0.18 * d, 0.98, 0.55 + 0.35 * d]
        else:
            rgba[i] = [0.45 + 0.48 * d, 0.50 + 0.18 * d, 0.58 * (1.0 - 0.5 * d), 0.85]
    return np.clip(rgba, 0.0, 1.0)


def render_beam_benchmark_comparison(results: list[dict[str, Any]], out_path: str | Path) -> Path:
    """Render side-view & metrics comparison across Elastic / Plastic Bend / Ductile Snap regimes."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    fig = plt.figure(figsize=(18, 5.2), dpi=150, facecolor="#0b111b")

    for idx, res in enumerate(results):
        ax = fig.add_subplot(1, 4, idx + 1, facecolor="#0f172a")
        snap = res["final_snapshot"]
        pos = snap["x"]
        colors = _particle_colors(snap["mat"], snap["damage"], snap["plastic_strain"])

        # Side elevation: Z horizontal, Y vertical
        ax.scatter(pos[:, 2], pos[:, 1], c=colors, s=8, edgecolors="none")

        # Draw impactor box projection in Z-Y
        box = res["final_box"]
        cz, cy = box["center"][2], box["center"][1]
        hz, hy = box["half_extents"][2], box["half_extents"][1]
        rect = plt.Rectangle(
            (cz - hz, cy - hy),
            2.0 * hz,
            2.0 * hy,
            fill=True,
            facecolor="#38bdf8",
            alpha=0.20,
            edgecolor="#38bdf8",
            linewidth=1.5,
        )
        ax.add_patch(rect)

        ax.set_xlim(-6.5, 4.5)
        ax.set_ylim(-0.3, 12.6)
        ax.set_aspect("equal")
        ax.grid(True, color="#1e293b", linewidth=0.6)
        ax.tick_params(colors="#94a3b8", labelsize=8)
        ax.set_xlabel("Z (m, impact along -Z)", color="#cbd5e1", fontsize=8.5)
        ax.set_ylabel("Y (m)", color="#cbd5e1", fontsize=8.5)
        ax.set_title(
            f"{res['label']}\nv0={res['v0']:.1f} m/s | ps_max={res['max_plastic_strain']:.2f} | "
            f"dmg_max={res['max_damage']:.2f}\nsegments={res['obj_segments']} (snapped={res['snapped_beams']})",
            color="#f8fafc",
            fontsize=9.5,
            pad=8,
        )

    # Panel 4: Speed & Plastic/Damage metrics
    ax4 = fig.add_subplot(1, 4, 4, facecolor="#0f172a")
    labels = [r["short_label"] for r in results]
    x_pos = np.arange(len(labels))
    max_ps = [r["max_plastic_strain"] for r in results]
    max_dmg = [r["max_damage"] for r in results]
    defl = [r["max_deflection_z"] for r in results]

    w = 0.26
    ax4.bar(x_pos - w, max_ps, width=w, color="#f97316", label="Max Plastic Strain")
    ax4.bar(x_pos, max_dmg, width=w, color="#ef4444", label="Max Ductile Damage")
    ax4.bar(x_pos + w, np.clip(np.array(defl) / 3.0, 0, 1.5), width=w, color="#38bdf8", label="Deflection / 3m")
    ax4.set_xticks(x_pos)
    ax4.set_xticklabels(labels, color="#e2e8f0", fontsize=8.5)
    ax4.tick_params(colors="#94a3b8", labelsize=8)
    ax4.grid(True, axis="y", color="#1e293b", linewidth=0.6)
    ax4.set_title("Regime Separation Metrics", color="#f8fafc", fontsize=10, pad=8)
    ax4.legend(facecolor="#0b111b", edgecolor="#334155", labelcolor="#e2e8f0", fontsize=7.5)

    fig.suptitle(
        "Phase 2 Taichi 3D MLS-MPM: Elastoplastic I-Beam & Rebar Impact Benchmark (3 Velocity Regimes)",
        color="#f8fafc",
        fontsize=12,
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


def render_hero_crash_storyboard(snapshots: list[dict[str, Any]], out_path: str | Path) -> Path:
    """Render a 6-panel 3D storyboard of the 747 crashing through the Oslo Freeport hero impact zone."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    fig = plt.figure(figsize=(18, 10.5), dpi=150, facecolor="#070b14")
    n_panels = min(6, len(snapshots))

    for i in range(n_panels):
        snap = snapshots[i]
        ax = fig.add_subplot(2, 3, i + 1, projection="3d", facecolor="#0b1220")
        pos = snap["x"]
        colors = _particle_colors(snap["mat"], snap["damage"], snap["plastic_strain"])

        # Subsample slightly if huge for crisp Matplotlib plotting
        step = max(1, len(pos) // 9000)
        p_sub = pos[::step]
        c_sub = colors[::step]
        ax.scatter(p_sub[:, 0], p_sub[:, 2], p_sub[:, 1], c=c_sub, s=3.2, depthshade=False)

        for box in snap["rig_boxes"]:
            _draw_obb_wireframe(ax, box, color="#38bdf8", lw=0.85)

        ax.set_xlim(-16, 16)
        ax.set_ylim(-35, 10)
        ax.set_zlim(0, 22)
        ax.set_box_aspect((32, 45, 22))
        ax.view_init(elev=17, azim=-46)
        ax.grid(False)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_zticks([])
        for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
            axis.pane.fill = False
            axis.pane.set_edgecolor("#1e293b")

        ax.set_title(
            f"f{snap['frame']:02d} (t={snap['time']:.2f}s) | v={snap['speed']:.2f} m/s\n"
            f"glass_frac={snap['fractured_shards']}/{snap['total_shards']} | snapped_beams={snap['snapped_beams']}",
            color="#e2e8f0",
            fontsize=9.5,
            pad=4,
        )

    fig.suptitle(
        "Phase 2 Taichi 3D MLS-MPM Hero Impact Zone: 747 Multi-OBB SDF + Glass Fracture + Elastoplastic Steel Collapse",
        color="#f8fafc",
        fontsize=13,
        y=0.97,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


def render_hero_crash_metrics(metrics: list[dict[str, Any]], out_path: str | Path) -> Path:
    """Plot 747 two-way deceleration, glass fracture progression, and steel beam snapping over time."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    times = np.array([m["time"] for m in metrics])
    speeds = np.array([m["speed"] for m in metrics])
    glass_pct = np.array([100.0 * m["fractured_shards"] / max(1, m["total_shards"]) for m in metrics])
    snapped = np.array([m["snapped_beams"] for m in metrics])
    max_ps = np.array([m["max_steel_plastic_strain"] for m in metrics])

    fig, axes = plt.subplots(1, 3, figsize=(15.5, 4.4), dpi=150, facecolor="#0b111b")

    titles = [
        ("747 Forward Speed (Two-Way SDF Coupling)", "Speed (m/s)", speeds, "#38bdf8"),
        ("Voronoi Glass Bay Fracture Ratio", "Fractured Shards (%)", glass_pct, "#22d3ee"),
        ("Steel Snapped Elements & Max Plastic Strain", "Snapped Count", snapped, "#f97316"),
    ]
    for idx, (title, ylabel, series, color) in enumerate(titles):
        ax = axes[idx]
        ax.set_facecolor("#0f172a")
        ax.plot(times, series, color=color, linewidth=2.2, label=ylabel)
        if idx == 2:
            ax2 = ax.twinx()
            ax2.plot(times, max_ps, color="#facc15", linewidth=1.6, linestyle="--", label="Max Plastic Strain")
            ax2.set_ylabel("Plastic Strain", color="#facc15", fontsize=9)
            ax2.tick_params(colors="#facc15", labelsize=8)
        ax.set_title(title, color="#f8fafc", fontsize=10, pad=8)
        ax.set_xlabel("Time (s)", color="#cbd5e1", fontsize=9)
        ax.set_ylabel(ylabel, color=color, fontsize=9)
        ax.tick_params(colors="#94a3b8", labelsize=8)
        ax.grid(True, color="#1e293b", linewidth=0.6)

    plt.tight_layout()
    fig.savefig(path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path
