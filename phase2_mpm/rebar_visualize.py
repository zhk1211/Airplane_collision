"""Blueprint visualizer, 3D deformed rebar collapse renderer, MP4 encoder, and Blender script."""

from __future__ import annotations

import io
import subprocess
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d.art3d import Line3DCollection
from PIL import Image

from .mpm_solver import MAT_CONCRETE
from .rebar_structure import RebarElementSpec

FFMPEG_EXE = "/opt/homebrew/bin/ffmpeg"

ROLE_COLORS = {
    "ibeam": "#60a5fa",
    "longitudinal_rebar": "#f97316",
    "stirrup": "#22d3ee",
    "ring_beam": "#facc15",
    "slab_rebar": "#a855f7",
    "truss_chord": "#34d399",
    "truss_diag": "#10b981",
}

ROLE_WIDTHS = {
    "ibeam": 2.4,
    "longitudinal_rebar": 1.4,
    "stirrup": 1.0,
    "ring_beam": 1.6,
    "slab_rebar": 1.3,
    "truss_chord": 1.8,
    "truss_diag": 1.2,
}


def render_rebar_blueprint(structure: dict[str, Any], out_path: str | Path) -> Path:
    """Render 3-panel engineering blueprint: 3D cutaway, front elevation, and zoomed RC pier detail."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    pos = structure["positions"]
    mat = structure["mat_ids"]
    endpoints = structure["element_endpoints"]
    conc_pos = pos[mat == MAT_CONCRETE]

    fig = plt.figure(figsize=(18, 6.2), dpi=150, facecolor="#070b14")

    # 1. Left: 3D Isometric Structural Cutaway
    ax1 = fig.add_subplot(1, 3, 1, projection="3d", facecolor="#0b1220")
    if len(conc_pos) > 0:
        step = max(1, len(conc_pos) // 1800)
        cp = conc_pos[::step]
        ax1.scatter(cp[:, 0], cp[:, 2], cp[:, 1], color="#94a3b8", s=2.5, alpha=0.22)

    for role in ("ibeam", "ring_beam", "slab_rebar", "truss_chord", "truss_diag", "longitudinal_rebar", "stirrup"):
        segs = [
            [[e["p0"][0], e["p0"][2], e["p0"][1]], [e["p1"][0], e["p1"][2], e["p1"][1]]]
            for e in endpoints
            if e["role"] == role
        ]
        if segs:
            lc = Line3DCollection(segs, colors=ROLE_COLORS[role], linewidths=ROLE_WIDTHS[role] * 0.85, alpha=0.92)
            ax1.add_collection3d(lc)

    ax1.set_xlim(-13.5, 13.5)
    ax1.set_ylim(-28.0, -18.0)
    ax1.set_zlim(0.0, 21.5)
    ax1.set_box_aspect((27, 10, 21.5))
    ax1.view_init(elev=18, azim=-52)
    ax1.grid(False)
    ax1.set_xticks([])
    ax1.set_yticks([])
    ax1.set_zticks([])
    for axis in (ax1.xaxis, ax1.yaxis, ax1.zaxis):
        axis.pane.fill = False
        axis.pane.set_edgecolor("#1e293b")
    ax1.set_title("3D Structural Frame Cutaway (24m x 20.5m x 6m)", color="#f8fafc", fontsize=10, pad=6)

    # 2. Middle: Front Elevation (X-Y) with incoming 747 impact envelope
    ax2 = fig.add_subplot(1, 3, 2, facecolor="#0b1220")
    if len(conc_pos) > 0:
        front_c = conc_pos[np.abs(conc_pos[:, 2] + 20.0) < 0.7]
        ax2.scatter(front_c[:, 0], front_c[:, 1], color="#64748b", s=4, alpha=0.35, label="Concrete Cover")
    for role, label in (
        ("ibeam", "H/I-Columns"),
        ("longitudinal_rebar", "Longitudinal Rebar"),
        ("stirrup", "Stirrups"),
        ("ring_beam", "Ring Beams"),
        ("slab_rebar", "2F Slab Rebar"),
        ("truss_chord", "Roof Warren Truss"),
        ("truss_diag", None),
    ):
        segs_2d = [e for e in endpoints if e["role"] == role and abs(e["p0"][2] + 20.0) < 1.0 and abs(e["p1"][2] + 20.0) < 1.0]
        for idx_s, e in enumerate(segs_2d):
            ax2.plot(
                [e["p0"][0], e["p1"][0]],
                [e["p0"][1], e["p1"][1]],
                color=ROLE_COLORS[role],
                linewidth=ROLE_WIDTHS[role] * 0.85,
                label=label if (idx_s == 0 and label is not None) else None,
            )

    # Incoming 747 nose & wing impact profile
    nose_circle = plt.Circle((0.0, 6.0), 3.4, fill=False, edgecolor="#38bdf8", linestyle="--", linewidth=1.4, label="747 Impact Zone")
    ax2.add_patch(nose_circle)
    ax2.plot([-12.5, 12.5], [5.4, 5.4], color="#38bdf8", linestyle="--", linewidth=1.1, alpha=0.75)

    ax2.set_xlim(-13.2, 13.2)
    ax2.set_ylim(-0.4, 21.6)
    ax2.set_aspect("equal")
    ax2.grid(True, color="#1e293b", linewidth=0.5)
    ax2.tick_params(colors="#94a3b8", labelsize=8)
    ax2.set_xlabel("X (m)", color="#cbd5e1", fontsize=9)
    ax2.set_ylabel("Y (m)", color="#cbd5e1", fontsize=9)
    ax2.set_title("Front Facade Elevation (z = -20.0 m)", color="#f8fafc", fontsize=10, pad=6)
    ax2.legend(loc="lower right", facecolor="#070b14", edgecolor="#334155", labelcolor="#e2e8f0", fontsize=7)

    # 3. Right: Zoomed 3D Cutaway of Flanking RC Pier Cage (x=-11, y in [0, 8])
    ax3 = fig.add_subplot(1, 3, 3, projection="3d", facecolor="#0b1220")
    if len(conc_pos) > 0:
        zoom_c = conc_pos[(conc_pos[:, 0] < -9.5) & (conc_pos[:, 1] <= 7.5)]
        ax3.scatter(zoom_c[:, 0], zoom_c[:, 2], zoom_c[:, 1], color="#94a3b8", s=6, alpha=0.22)

    for role in ("longitudinal_rebar", "stirrup", "ring_beam"):
        segs_z = [
            [
                [e["p0"][0], e["p0"][2], min(e["p0"][1], 8.2)],
                [e["p1"][0], e["p1"][2], min(e["p1"][1], 8.2)],
            ]
            for e in endpoints
            if e["role"] == role
            and min(e["p0"][0], e["p1"][0]) < -9.0
            and min(e["p0"][1], e["p1"][1]) <= 8.0
        ]
        if segs_z:
            lc_z = Line3DCollection(segs_z, colors=ROLE_COLORS[role], linewidths=ROLE_WIDTHS[role] * 1.25, alpha=0.95)
            ax3.add_collection3d(lc_z)

    ax3.set_xlim(-12.2, -9.6)
    ax3.set_ylim(-21.2, -18.8)
    ax3.set_zlim(0.0, 8.2)
    ax3.set_box_aspect((2.6, 2.4, 8.2))
    ax3.view_init(elev=16, azim=-40)
    ax3.grid(False)
    ax3.set_xticks([])
    ax3.set_yticks([])
    ax3.set_zticks([])
    for axis in (ax3.xaxis, ax3.yaxis, ax3.zaxis):
        axis.pane.fill = False
        axis.pane.set_edgecolor("#1e293b")
    ax3.set_title("RC Pier Detail (4 Main Rebars + Stirrups + Cover)", color="#f8fafc", fontsize=10, pad=6)

    fig.suptitle(
        "Section 3.2 Building Steel & Rebar Structural Modeling Blueprint (Oslo Freeport Hangar 04)",
        color="#f8fafc",
        fontsize=12.5,
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


def extract_deformed_centerlines(
    positions: np.ndarray,
    plastic_strain: np.ndarray,
    damage: np.ndarray,
    group_id: np.ndarray,
    seq_id: np.ndarray,
    beam_specs: dict[int, RebarElementSpec],
    damage_break_threshold: float = 0.85,
    gap_break_factor: float = 2.2,
    released: np.ndarray | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Extract deformed steel centerlines split cleanly at snapped ductile breaks."""
    segments_out: list[dict[str, Any]] = []
    snapped_count = 0

    for gid, spec in beam_specs.items():
        grp_mask = (group_id == gid) & (seq_id >= 0)
        if not np.any(grp_mask):
            continue
        has_released = bool(released is not None and np.any(released[grp_mask] != 0))
        mask = grp_mask if released is None else (grp_mask & (released == 0))
        if not np.any(mask):
            if has_released:
                snapped_count += 1
            continue
        p_sub = positions[mask]
        ps_sub = plastic_strain[mask]
        d_sub = damage[mask]
        s_sub = seq_id[mask]

        slices = np.unique(s_sub)
        slices.sort()
        centers = np.zeros((len(slices), 3), dtype=np.float32)
        slice_ps = np.zeros(len(slices), dtype=np.float32)
        slice_dmg = np.zeros(len(slices), dtype=np.float32)
        for i, sid in enumerate(slices):
            sm = s_sub == sid
            centers[i] = p_sub[sm].mean(axis=0)
            slice_ps[i] = float(ps_sub[sm].max())
            slice_dmg[i] = float(d_sub[sm].max())

        cur_start = 0
        max_gap = spec.rest_spacing * gap_break_factor
        pieces = 0
        for i in range(len(centers) - 1):
            dist = float(np.linalg.norm(centers[i + 1] - centers[i]))
            broken = (
                (slices[i + 1] - slices[i] > 1)
                or dist > max_gap
                or slice_dmg[i] >= damage_break_threshold
                or slice_dmg[i + 1] >= damage_break_threshold
            )
            if broken:
                if i + 1 - cur_start >= 2:
                    segments_out.append(
                        {
                            "pts": centers[cur_start : i + 1],
                            "ps": slice_ps[cur_start : i + 1],
                            "dmg": slice_dmg[cur_start : i + 1],
                            "role": spec.role,
                        }
                    )
                    pieces += 1
                cur_start = i + 1
        if len(centers) - cur_start >= 2:
            segments_out.append(
                {
                    "pts": centers[cur_start:],
                    "ps": slice_ps[cur_start:],
                    "dmg": slice_dmg[cur_start:],
                    "role": spec.role,
                }
            )
            pieces += 1

        if pieces >= 2 or float(slice_dmg.max()) >= damage_break_threshold or has_released:
            snapped_count += 1

    return segments_out, snapped_count


def _draw_obb_wireframe(ax: Any, box: dict[str, Any], color: str = "#38bdf8", lw: float = 0.8) -> None:
    c = np.asarray(box["center"], dtype=np.float32)
    h = np.asarray(box["half_extents"], dtype=np.float32)
    r = np.asarray(box["rotation"], dtype=np.float32)
    signs = np.array(
        [
            [-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
            [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1],
        ],
        dtype=np.float32,
    )
    corners = (signs * h[None, :]) @ r.T + c[None, :]
    edges = [
        (0, 1), (1, 2), (2, 3), (3, 0),
        (4, 5), (5, 6), (6, 7), (7, 4),
        (0, 4), (1, 5), (2, 6), (3, 7),
    ]
    for i, j in edges:
        p0, p1 = corners[i], corners[j]
        ax.plot([p0[0], p1[0]], [p0[2], p1[2]], [p0[1], p1[1]], color=color, linewidth=lw, alpha=0.72)


def _strain_to_rgba(ps: float, dmg: float) -> tuple[float, float, float, float]:
    """Map von Mises plastic strain & ductile damage to steel-slate -> amber -> crimson."""
    if dmg >= 0.70:
        return (0.98, 0.25, 0.20, 0.98)
    u = float(np.clip(ps / 0.25, 0.0, 1.0))
    r = 0.36 + 0.62 * u
    g = 0.48 + 0.16 * u - 0.32 * max(0.0, u - 0.5)
    b = 0.66 * (1.0 - u) + 0.08 * u
    return (float(np.clip(r, 0, 1)), float(np.clip(g, 0, 1)), float(np.clip(b, 0, 1)), 0.95)


def _render_collapse_frame_axes(ax: Any, rec: dict[str, Any], title: str) -> None:
    ax.set_facecolor("#0b1220")

    # Floor grid
    for gx in range(-14, 15, 4):
        ax.plot([gx, gx], [-34, -14], [0, 0], color="#172235", linewidth=0.55)
    for gz in range(-34, -13, 4):
        ax.plot([-14, 14], [gz, gz], [0, 0], color="#172235", linewidth=0.55)

    # Concrete particles (intact gray -> spalled warm orange-gray rubble)
    cp = rec["conc_pos"]
    cd = rec["conc_dmg"]
    if len(cp) > 0:
        c_rgba = np.zeros((len(cp), 4), dtype=np.float32)
        c_rgba[:, 0] = 0.52 + 0.40 * cd
        c_rgba[:, 1] = 0.56 + 0.06 * cd
        c_rgba[:, 2] = 0.62 * (1.0 - 0.65 * cd)
        c_rgba[:, 3] = 0.68
        ax.scatter(cp[:, 0], cp[:, 2], cp[:, 1], c=c_rgba, s=4.5, depthshade=False)

    # Deformed steel centerlines
    segs_mpl: list[list[list[float]]] = []
    colors_mpl: list[tuple[float, float, float, float]] = []
    widths_mpl: list[float] = []
    for seg in rec["steel_segs"]:
        pts = seg["pts"]
        ps = seg["ps"]
        dmg = seg["dmg"]
        w = ROLE_WIDTHS.get(seg["role"], 1.4)
        for i in range(len(pts) - 1):
            p0, p1 = pts[i], pts[i + 1]
            segs_mpl.append([[p0[0], p0[2], p0[1]], [p1[0], p1[2], p1[1]]])
            colors_mpl.append(_strain_to_rgba(float(max(ps[i], ps[i + 1])), float(max(dmg[i], dmg[i + 1]))))
            widths_mpl.append(w)

    if segs_mpl:
        lc = Line3DCollection(segs_mpl, colors=colors_mpl, linewidths=widths_mpl)
        ax.add_collection3d(lc)

    for box in rec["rig_boxes"]:
        _draw_obb_wireframe(ax, box, color="#38bdf8", lw=0.75)

    ax.set_xlim(-14.0, 14.0)
    ax.set_ylim(-33.0, -14.0)
    ax.set_zlim(0.0, 22.0)
    ax.set_box_aspect((28, 19, 22))
    ax.view_init(elev=17, azim=-48)
    ax.grid(False)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_zticks([])
    for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
        axis.pane.fill = False
        axis.pane.set_edgecolor("#1e293b")
    ax.set_title(title, color="#e2e8f0", fontsize=9.0, pad=4)


def render_rebar_collapse_storyboard_and_mp4(
    frame_records: list[dict[str, Any]],
    storyboard_path: str | Path,
    mp4_path: str | Path,
    fps: int = 24,
) -> tuple[Path, Path]:
    """Render 6-panel collapse storyboard PNG and encode 48-frame H.264 MP4 preview."""
    sb_path = Path(storyboard_path)
    vid_path = Path(mp4_path)
    sb_path.parent.mkdir(parents=True, exist_ok=True)
    vid_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. 6-panel Storyboard PNG
    picks = np.linspace(0, max(0, len(frame_records) - 1), 6, dtype=int).tolist()
    fig = plt.figure(figsize=(18, 10.5), dpi=150, facecolor="#060a12")
    for slot, idx in enumerate(picks):
        rec = frame_records[idx]
        ax = fig.add_subplot(2, 3, slot + 1, projection="3d")
        title = (
            f"f{rec['frame']:02d} (t={rec['time']:.2f}s) | 747 v={rec['speed']:.2f} m/s\n"
            f"snapped={rec['snapped_elements']} | ps_max={rec['max_steel_plastic_strain']:.2f} | "
            f"spall={rec['concrete_spall_pct']:.1f}%"
        )
        _render_collapse_frame_axes(ax, rec, title)

    fig.suptitle(
        "Section 3.2 Taichi 3D MLS-MPM: Elastoplastic Rebar Bending, Ductile Snapping & Concrete Spalling",
        color="#f8fafc",
        fontsize=12.5,
        y=0.97,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(sb_path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)

    # 2. Encode H.264 MP4 via ffmpeg stdin
    cmd = [
        FFMPEG_EXE,
        "-y",
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "-framerate",
        str(fps),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "17",
        "-preset",
        "medium",
        "-movflags",
        "+faststart",
        "-vf",
        "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        str(vid_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    try:
        for rec in frame_records:
            f_vid = plt.figure(figsize=(9.6, 6.4), dpi=100, facecolor="#060a12")
            ax_v = f_vid.add_subplot(1, 1, 1, projection="3d")
            title = (
                f"3D Building Rebar Collapse | f{rec['frame']:02d} (t={rec['time']:.2f}s) | "
                f"v={rec['speed']:.2f} m/s | snapped={rec['snapped_elements']}"
            )
            _render_collapse_frame_axes(ax_v, rec, title)
            plt.tight_layout()
            buf = io.BytesIO()
            f_vid.savefig(buf, format="png", dpi=100, facecolor=f_vid.get_facecolor())
            plt.close(f_vid)
            proc.stdin.write(buf.getvalue())
    finally:
        proc.stdin.close()
        proc.wait(timeout=60)

    if proc.returncode != 0:
        err = proc.stderr.read().decode(errors="ignore") if proc.stderr else ""
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {err}")

    return sb_path, vid_path


def render_rebar_metrics(metrics: list[dict[str, Any]], out_path: str | Path) -> Path:
    """Plot 747 deceleration, steel von Mises plastic strain/snapping, and concrete spalling."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    times = np.array([m["time"] for m in metrics])
    speeds = np.array([m["speed"] for m in metrics])
    ps_max = np.array([m["max_steel_plastic_strain"] for m in metrics])
    snapped = np.array([m["snapped_elements"] for m in metrics])
    spall = np.array([m["concrete_spall_pct"] for m in metrics])
    roof_drop = np.array([m.get("roof_drop_m", 0.0) for m in metrics])

    fig, axes = plt.subplots(1, 3, figsize=(15.5, 4.4), dpi=150, facecolor="#0b111b")

    ax0 = axes[0]
    ax0.set_facecolor("#0f172a")
    ax0.plot(times, speeds, color="#38bdf8", linewidth=2.0, label="747 Speed (m/s)")
    ax0_r = ax0.twinx()
    ax0_r.plot(times, roof_drop, color="#f43f5e", linewidth=2.2, label="Central Roof Drop (m)")
    ax0.set_title("747 Speed & Central Roof Collapse Drop", color="#f8fafc", fontsize=10)
    ax0.set_xlabel("Time (s)", color="#cbd5e1", fontsize=9)
    ax0.set_ylabel("747 Speed (m/s)", color="#38bdf8", fontsize=9)
    ax0_r.set_ylabel("Roof Vertical Drop (m)", color="#f43f5e", fontsize=9)
    ax0.tick_params(colors="#94a3b8", labelsize=8)
    ax0_r.tick_params(colors="#f43f5e", labelsize=8)
    ax0.grid(True, color="#1e293b", linewidth=0.6)

    ax1 = axes[1]
    ax1.set_facecolor("#0f172a")
    ax1.plot(times, snapped, color="#ef4444", linewidth=2.2, label="Snapped Elements")
    ax1_r = ax1.twinx()
    ax1_r.plot(times, ps_max, color="#facc15", linewidth=1.8, linestyle="--", label="Max Plastic Strain")
    ax1.set_title("Elastoplastic Steel Yielding & Snapping", color="#f8fafc", fontsize=10)
    ax1.set_xlabel("Time (s)", color="#cbd5e1", fontsize=9)
    ax1.set_ylabel("Snapped Count", color="#ef4444", fontsize=9)
    ax1_r.set_ylabel("Max von Mises Strain", color="#facc15", fontsize=9)
    ax1.tick_params(colors="#94a3b8", labelsize=8)
    ax1_r.tick_params(colors="#facc15", labelsize=8)
    ax1.grid(True, color="#1e293b", linewidth=0.6)

    ax2 = axes[2]
    ax2.set_facecolor("#0f172a")
    ax2.plot(times, spall, color="#fb923c", linewidth=2.2)
    ax2.set_title("Concrete Pier Cover Spalling Ratio", color="#f8fafc", fontsize=10)
    ax2.set_xlabel("Time (s)", color="#cbd5e1", fontsize=9)
    ax2.set_ylabel("Spalled Concrete (%)", color="#fb923c", fontsize=9)
    ax2.tick_params(colors="#94a3b8", labelsize=8)
    ax2.grid(True, color="#1e293b", linewidth=0.6)

    plt.tight_layout()
    fig.savefig(path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


def write_blender_rebar_script(output_dir: str | Path, num_frames: int, fps: int = 24) -> Path:
    """Generate standalone Blender Cycles import script for swept steel rebar & concrete."""
    out_dir = Path(output_dir)
    script_path = out_dir / "import_rebar_to_blender.py"
    script = f'''"""Blender Cycles Importer for Phase 2 Section 3.2 Building Steel & Rebar Collapse.

Run with:
    blender --background --python {script_path.name}
"""

from pathlib import Path
import bpy

ROOT = Path(__file__).resolve().parent
MESH_DIR = ROOT / "meshes"
NUM_FRAMES = {num_frames}
FPS = {fps}


def make_rebar_steel_mat():
    mat = bpy.data.materials.new("Phase2_Rebar_Steel")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.11, 0.13, 0.16, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.90
    bsdf.inputs["Roughness"].default_value = 0.34
    return mat


def setup_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 128
    scene.cycles.use_denoising = True
    scene.render.fps = FPS
    scene.frame_start = 0
    scene.frame_end = max(0, NUM_FRAMES - 1)

    steel_mat = make_rebar_steel_mat()
    for frame in range(NUM_FRAMES):
        obj_file = MESH_DIR / f"rebar_skeleton_{{frame:04d}}.obj"
        if not obj_file.exists():
            continue
        bpy.ops.wm.obj_import(filepath=str(obj_file))
        for obj in bpy.context.selected_objects:
            obj.data.materials.append(steel_mat)
            obj.hide_viewport = True
            obj.hide_render = True
            obj.keyframe_insert("hide_viewport", frame=max(0, frame - 1))
            obj.keyframe_insert("hide_render", frame=max(0, frame - 1))
            obj.hide_viewport = False
            obj.hide_render = False
            obj.keyframe_insert("hide_viewport", frame=frame)
            obj.keyframe_insert("hide_render", frame=frame)
            if frame + 1 < NUM_FRAMES:
                obj.hide_viewport = True
                obj.hide_render = True
                obj.keyframe_insert("hide_viewport", frame=frame + 1)
                obj.keyframe_insert("hide_render", frame=frame + 1)

    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "phase2_rebar_cycles.blend"))
    print("Saved phase2_rebar_cycles.blend")


if __name__ == "__main__":
    setup_scene()
'''
    script_path.write_text(script, encoding="utf-8")
    return script_path
