"""3D faceted polygonal glass renderer, stress/crack-field visualizer, GIF exporter,
and Blender Cycles glass OBJ/scene exporter for Section 3.1.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import PolyCollection
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from PIL import Image

from .glass_fracture import RigidGlassShardSystem, VoronoiShardData


def _shard_world_faces(shard: VoronoiShardData) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (front_poly, back_poly, world_normal) for a shard in world (x, y, z) space."""
    n_poly = len(shard.poly_2d)
    half_t = shard.thickness * 0.5
    loc_f = np.array([[p[0], p[1], half_t] for p in shard.poly_2d], dtype=np.float32)
    loc_b = np.array([[p[0], p[1], -half_t] for p in shard.poly_2d], dtype=np.float32)
    rot = shard.rot
    pos = shard.pos
    w_f = (loc_f @ rot.T) + pos[None, :]
    w_b = (loc_b @ rot.T) + pos[None, :]
    w_n = (rot @ np.array([0.0, 0.0, 1.0], dtype=np.float32)).astype(np.float32)
    return w_f, w_b, w_n


def export_glass_shards_obj(path: str | Path, shard_system: RigidGlassShardSystem) -> dict[str, int]:
    """Export all Voronoi shards as extruded 3D polygonal meshes with normals & materials."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    verts: list[np.ndarray] = []
    normals: list[np.ndarray] = []
    groups: list[tuple[str, str, int, list[tuple[int, ...]]]] = []
    v_cursor = 1
    n_cursor = 1

    counts = {0: 0, 1: 0, 2: 0}
    mat_names = {0: "Glass_Intact", 1: "Glass_Cracked", 2: "Glass_Flying"}

    for shard in shard_system.shards:
        counts[shard.state] += 1
        w_f, w_b, w_n = _shard_world_faces(shard)
        n_poly = len(shard.poly_2d)
        for v in w_f:
            verts.append(v)
        for v in w_b:
            verts.append(v)
        normals.append(w_n)
        normals.append(-w_n)
        n_front_idx = n_cursor
        n_back_idx = n_cursor + 1
        n_cursor += 2

        f_base = v_cursor
        b_base = v_cursor + n_poly
        faces: list[tuple[int, int, tuple[int, ...]]] = []
        # Front & back caps
        for j in range(1, n_poly - 1):
            faces.append((n_front_idx, (f_base, f_base + j, f_base + j + 1)))
            faces.append((n_back_idx, (b_base, b_base + j + 1, b_base + j)))
        # Side edges
        for j in range(n_poly):
            jn = (j + 1) % n_poly
            e_vec = w_f[jn] - w_f[j]
            s_n = np.cross(e_vec, w_n)
            s_norm = float(np.linalg.norm(s_n))
            s_n = (s_n / s_norm) if s_norm > 1e-6 else w_n
            normals.append(s_n.astype(np.float32))
            sn_idx = n_cursor
            n_cursor += 1
            faces.append((sn_idx, (f_base + j, b_base + j, b_base + jn, f_base + jn)))

        groups.append((f"shard_{shard.bay_key}_{shard.shard_id}", mat_names[shard.state], faces))
        v_cursor += 2 * n_poly

    with out_path.open("w", encoding="utf-8") as f:
        f.write("# Phase 2 Section 3.1 CD-MPM + Voronoi Tempered Glass Shards\n")
        for v in verts:
            f.write(f"v {v[0]:.5f} {v[1]:.5f} {v[2]:.5f}\n")
        for vn in normals:
            f.write(f"vn {vn[0]:.5f} {vn[1]:.5f} {vn[2]:.5f}\n")
        for g_name, mtl, faces in groups:
            f.write(f"o {g_name}\nusemtl {mtl}\n")
            for n_idx, face in faces:
                f.write("f " + " ".join(f"{vi}//{n_idx}" for vi in face) + "\n")

    return {"intact": counts[0], "cracked": counts[1], "flying": counts[2], "total": len(shard_system.shards)}


def write_blender_glass_script(output_dir: str | Path, num_frames: int, fps: int = 24) -> Path:
    """Generate standalone Blender Cycles scene importer for tempered glass rendering."""
    out_dir = Path(output_dir)
    script_path = out_dir / "import_glass_to_blender.py"
    script = f'''"""Blender Cycles Importer for Phase 2 Section 3.1 CD-MPM + Voronoi Glass Fracture.

Run with:
    blender --background --python {script_path.name}
"""

import json
from pathlib import Path
import bpy

ROOT = Path(__file__).resolve().parent
MESH_DIR = ROOT / "meshes"
TRAJ_PATH = ROOT / "aircraft_trajectory.json"
NUM_FRAMES = {num_frames}
FPS = {fps}


def make_glass_material(name, color, roughness, transmission=0.95):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["IOR"].default_value = 1.52
    if "Transmission Weight" in bsdf.inputs:
        bsdf.inputs["Transmission Weight"].default_value = transmission
    elif "Transmission" in bsdf.inputs:
        bsdf.inputs["Transmission"].default_value = transmission
    return mat


def setup_glass_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 128
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.transmission_bounces = 8
    scene.render.fps = FPS
    scene.frame_start = 0
    scene.frame_end = max(0, NUM_FRAMES - 1)

    # Wet dark tarmac ground
    bpy.ops.mesh.primitive_plane_add(size=120.0, location=(0.0, -20.0, 0.0))
    ground = bpy.context.active_object
    g_mat = bpy.data.materials.new("Wet_Tarmac")
    g_mat.use_nodes = True
    g_bsdf = g_mat.node_tree.nodes.get("Principled BSDF")
    g_bsdf.inputs["Base Color"].default_value = (0.03, 0.035, 0.045, 1.0)
    g_bsdf.inputs["Roughness"].default_value = 0.14
    ground.data.materials.append(g_mat)

    # Lighting: cool moonlight rim + warm hangar interior key
    bpy.ops.object.light_add(type="AREA", location=(14.0, -4.0, 18.0))
    key = bpy.context.active_object
    key.data.energy = 12000.0
    key.data.color = (0.65, 0.85, 1.0)
    key.data.size = 10.0

    bpy.ops.object.light_add(type="AREA", location=(-10.0, -32.0, 12.0))
    fill = bpy.context.active_object
    fill.data.energy = 9000.0
    fill.data.color = (1.0, 0.72, 0.42)
    fill.data.size = 8.0

    mat_intact = make_glass_material("Glass_Intact", (0.76, 0.90, 0.98, 1.0), roughness=0.02, transmission=0.95)
    mat_cracked = make_glass_material("Glass_Cracked", (0.90, 0.96, 1.0, 1.0), roughness=0.14, transmission=0.78)
    mat_flying = make_glass_material("Glass_Flying", (0.85, 0.96, 1.0, 1.0), roughness=0.03, transmission=0.92)

    mat_lookup = {{
        "Glass_Intact": mat_intact,
        "Glass_Cracked": mat_cracked,
        "Glass_Flying": mat_flying,
    }}

    for frame in range(NUM_FRAMES):
        obj_file = MESH_DIR / f"glass_shards_{{frame:04d}}.obj"
        if not obj_file.exists():
            continue
        bpy.ops.wm.obj_import(filepath=str(obj_file))
        for obj in bpy.context.selected_objects:
            for slot in obj.material_slots:
                base_name = slot.name.split(".")[0]
                if base_name in mat_lookup:
                    slot.material = mat_lookup[base_name]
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

    if TRAJ_PATH.exists():
        traj = json.loads(TRAJ_PATH.read_text())
        print(f"Loaded {{len(traj)}} 747 trajectory keyframes.")

    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "phase2_glass_cycles.blend"))
    print("Saved phase2_glass_cycles.blend")


if __name__ == "__main__":
    setup_glass_scene()
'''
    script_path.write_text(script, encoding="utf-8")
    return script_path


def render_crack_propagation_sheet(
    crack_frames: list[dict[str, Any]],
    shards: list[VoronoiShardData],
    out_path: str | Path,
) -> Path:
    """Render 2x4 front-elevation heatmaps: Rankine Tensile Stress Wave (top) & CD-MPM Phase-Field (bottom)."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n_cols = min(4, len(crack_frames))
    fig, axes = plt.subplots(2, n_cols, figsize=(4.6 * n_cols, 7.2), dpi=150, facecolor="#070b14")
    if n_cols == 1:
        axes = axes[:, None]

    for c_idx in range(n_cols):
        snap = crack_frames[c_idx]
        pos = snap["x"]
        stress_mpa = np.clip(snap["tensile_stress"] / 1e6, 0.0, 4.0)
        dmg = np.clip(snap["damage_c"], 0.0, 1.0)
        states = snap["shard_states"]

        # Top row: Rankine Tensile Stress Wave
        ax_top = axes[0, c_idx]
        ax_top.set_facecolor("#0b1220")
        sc1 = ax_top.scatter(pos[:, 0], pos[:, 1], c=stress_mpa, cmap="inferno", vmin=0.0, vmax=3.0, s=2.2)
        ax_top.set_xlim(-8.3, 8.3)
        ax_top.set_ylim(-0.2, 12.6)
        ax_top.set_aspect("equal")
        ax_top.tick_params(colors="#94a3b8", labelsize=7.5)
        ax_top.set_title(f"t={snap['time']:.3f}s | Peak σ_max={stress_mpa.max():.2f} MPa", color="#f8fafc", fontsize=9.5)
        if c_idx == 0:
            ax_top.set_ylabel("Rankine Stress (Y m)", color="#fbbf24", fontsize=9)

        # Bottom row: CD-MPM Phase-Field c(x,t) + Voronoi Shard Boundaries
        ax_bot = axes[1, c_idx]
        ax_bot.set_facecolor("#0b1220")
        sc2 = ax_bot.scatter(pos[:, 0], pos[:, 1], c=dmg, cmap="cool", vmin=0.0, vmax=1.0, s=2.0, alpha=0.85)

        poly_verts = []
        edge_colors = []
        lws = []
        for s_idx, shard in enumerate(shards):
            st = states[s_idx]
            rc = shard.rest_center
            verts_2d = np.array([[rc[0] + p[0], rc[1] + p[1]] for p in shard.poly_2d], dtype=np.float32)
            poly_verts.append(verts_2d)
            if st == 2:
                edge_colors.append("#ffffff")
                lws.append(1.1)
            elif st == 1:
                edge_colors.append("#38bdf8")
                lws.append(0.85)
            else:
                edge_colors.append("#1e293b")
                lws.append(0.45)

        pc = PolyCollection(poly_verts, facecolors="none", edgecolors=edge_colors, linewidths=lws)
        ax_bot.add_collection(pc)
        ax_bot.set_xlim(-8.3, 8.3)
        ax_bot.set_ylim(-0.2, 12.6)
        ax_bot.set_aspect("equal")
        ax_bot.tick_params(colors="#94a3b8", labelsize=7.5)
        ax_bot.set_xlabel("X (m)", color="#cbd5e1", fontsize=8.5)
        n_det = int(np.sum(np.array(states) == 2))
        ax_bot.set_title(f"CD-MPM Damage c(x) | Detached={n_det}/{len(shards)}", color="#e2e8f0", fontsize=9.5)
        if c_idx == 0:
            ax_bot.set_ylabel("Phase-Field c & Voronoi (Y m)", color="#38bdf8", fontsize=9)

    fig.colorbar(sc1, ax=axes[0, :], shrink=0.85, pad=0.02, label="σ_max (MPa)")
    fig.colorbar(sc2, ax=axes[1, :], shrink=0.85, pad=0.02, label="Damage c ∈ [0,1]")
    fig.suptitle(
        "Section 3.1 CD-MPM Non-Local Crack Propagation: Rankine Tensile Stress Wave & Voronoi Shard Shattering",
        color="#f8fafc",
        fontsize=12,
        y=0.98,
    )
    fig.savefig(path, dpi=150, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close(fig)
    return path


def _draw_obb_wireframe(ax: Any, box: dict[str, Any], color: str = "#38bdf8", lw: float = 0.85) -> None:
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
        ax.plot([p0[0], p1[0]], [p0[2], p1[2]], [p0[1], p1[1]], color=color, linewidth=lw, alpha=0.78)


def _render_3d_glass_into_axes(
    ax: Any,
    shard_snapshots: list[dict[str, Any]],
    rig_boxes: list[dict[str, Any]],
    title: str,
) -> None:
    """Render 3D faceted polygonal glass shards with Blinn-Phong specular shading."""
    ax.set_facecolor("#09101d")

    # Hangar tarmac grid & vertical steel mullions for depth context
    for gx in range(-12, 13, 4):
        ax.plot([gx, gx], [-34, -12], [0, 0], color="#172235", linewidth=0.6)
    for gz in range(-34, -11, 4):
        ax.plot([-12, 12], [gz, gz], [0, 0], color="#172235", linewidth=0.6)
    for mx in (-8.0, -4.0, 0.0, 4.0, 8.0):
        ax.plot([mx, mx], [-20.0, -20.0], [0.0, 12.6], color="#334155", linewidth=1.6, alpha=0.85)
    for ry in (0.0, 4.1, 8.2, 12.3):
        ax.plot([-8.0, 8.0], [-20.0, -20.0], [ry, ry], color="#334155", linewidth=1.0, alpha=0.65)

    light_dir = np.array([0.45, 0.65, 0.60], dtype=np.float32)
    light_dir /= np.linalg.norm(light_dir)
    view_dir = np.array([0.62, 0.30, 0.72], dtype=np.float32)
    view_dir /= np.linalg.norm(view_dir)
    half_vec = (light_dir + view_dir)
    half_vec /= np.linalg.norm(half_vec)

    polys_mpl: list[np.ndarray] = []
    face_colors: list[tuple[float, float, float, float]] = []
    edge_colors: list[tuple[float, float, float, float]] = []
    line_widths: list[float] = []

    for s in shard_snapshots:
        w_f = s["w_f"]
        w_n = s["w_n"]
        st = s["state"]
        # Map world (x, y, z) -> mpl (x, z, y)
        poly_mpl = np.stack([w_f[:, 0], w_f[:, 2], w_f[:, 1]], axis=1)
        polys_mpl.append(poly_mpl)

        ndotl = abs(float(np.dot(w_n, light_dir)))
        ndoth = abs(float(np.dot(w_n, half_vec)))
        spec = (ndoth ** 18) * 0.68
        fresnel = (1.0 - abs(float(np.dot(w_n, view_dir)))) ** 2 * 0.35

        if st == 0:
            # Intact curtain-wall glass: translucent icy cyan-blue
            r = np.clip(0.14 + 0.38 * spec + 0.15 * fresnel, 0.0, 1.0)
            g = np.clip(0.42 + 0.40 * spec + 0.22 * ndotl + 0.15 * fresnel, 0.0, 1.0)
            b = np.clip(0.68 + 0.30 * spec + 0.20 * ndotl, 0.0, 1.0)
            face_colors.append((r, g, b, 0.42))
            edge_colors.append((0.40, 0.78, 0.96, 0.45))
            line_widths.append(0.45)
        elif st == 1:
            # Cracked (bonded, spiderweb fracture lines glowing white)
            r = np.clip(0.32 + 0.45 * spec + 0.20 * fresnel, 0.0, 1.0)
            g = np.clip(0.65 + 0.32 * spec + 0.18 * ndotl, 0.0, 1.0)
            b = np.clip(0.86 + 0.14 * spec, 0.0, 1.0)
            face_colors.append((r, g, b, 0.56))
            edge_colors.append((0.95, 0.98, 1.0, 0.92))
            line_widths.append(0.95)
        else:
            # Detached flying shard: bright faceted crystal with sharp specular highlights
            r = np.clip(0.48 + 0.52 * spec + 0.25 * fresnel, 0.0, 1.0)
            g = np.clip(0.76 + 0.24 * spec + 0.16 * ndotl, 0.0, 1.0)
            b = np.clip(0.92 + 0.08 * spec, 0.0, 1.0)
            face_colors.append((r, g, b, 0.78))
            edge_colors.append((0.92, 0.98, 1.0, 0.95))
            line_widths.append(0.85)

    poly_coll = Poly3DCollection(
        polys_mpl,
        facecolors=face_colors,
        edgecolors=edge_colors,
        linewidths=line_widths,
    )
    ax.add_collection3d(poly_coll)

    for box in rig_boxes:
        _draw_obb_wireframe(ax, box, color="#38bdf8", lw=0.80)

    ax.set_xlim(-11.0, 11.0)
    ax.set_ylim(-34.0, -12.0)
    ax.set_zlim(0.0, 13.5)
    ax.set_box_aspect((22, 22, 13.5))
    ax.view_init(elev=16, azim=-48)
    ax.grid(False)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_zticks([])
    for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
        axis.pane.fill = False
        axis.pane.set_edgecolor("#1e293b")
    ax.set_title(title, color="#e2e8f0", fontsize=9.5, pad=4)


def capture_shard_visual_snapshot(shard_system: RigidGlassShardSystem) -> list[dict[str, Any]]:
    snaps = []
    for shard in shard_system.shards:
        w_f, _, w_n = _shard_world_faces(shard)
        snaps.append({"w_f": w_f, "w_n": w_n, "state": shard.state})
    return snaps


def render_glass_storyboard_and_gif(
    frame_records: list[dict[str, Any]],
    storyboard_path: str | Path,
    gif_path: str | Path,
    fps: int = 24,
) -> tuple[Path, Path]:
    """Render 6-panel 3D faceted storyboard PNG and 24 FPS animated GIF preview."""
    sb_path = Path(storyboard_path)
    g_path = Path(gif_path)
    sb_path.parent.mkdir(parents=True, exist_ok=True)
    g_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. 6-panel Storyboard PNG
    pick_indices = np.linspace(0, max(0, len(frame_records) - 1), 6, dtype=int).tolist()
    fig = plt.figure(figsize=(18, 10.2), dpi=150, facecolor="#060a12")
    for slot, idx in enumerate(pick_indices):
        rec = frame_records[idx]
        ax = fig.add_subplot(2, 3, slot + 1, projection="3d")
        title = (
            f"f{rec['frame']:02d} (t={rec['time']:.2f}s) | 747 v={rec['speed']:.2f} m/s\n"
            f"intact={rec['intact']} | cracked={rec['cracked']} | flying={rec['detached']}"
        )
        _render_3d_glass_into_axes(ax, rec["shard_vis"], rec["rig_boxes"], title)

    fig.suptitle(
        "Section 3.1 CD-MPM + Impact-Adaptive Voronoi Tempered Glass Shattering (3D Faceted Shards)",
        color="#f8fafc",
        fontsize=13,
        y=0.97,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(sb_path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)

    # 2. Animated GIF Preview (render every frame cleanly at 720x520)
    pil_frames: list[Image.Image] = []
    for rec in frame_records:
        f_gif = plt.figure(figsize=(7.2, 5.2), dpi=100, facecolor="#060a12")
        ax_g = f_gif.add_subplot(1, 1, 1, projection="3d")
        title = (
            f"CD-MPM + Voronoi Glass | f{rec['frame']:02d} (t={rec['time']:.2f}s) | "
            f"flying={rec['detached']}/{rec['total']}"
        )
        _render_3d_glass_into_axes(ax_g, rec["shard_vis"], rec["rig_boxes"], title)
        plt.tight_layout()
        buf = io.BytesIO()
        f_gif.savefig(buf, format="png", dpi=100, facecolor=f_gif.get_facecolor())
        plt.close(f_gif)
        buf.seek(0)
        pil_frames.append(Image.open(buf).convert("RGB"))

    if pil_frames:
        pil_frames[0].save(
            g_path,
            save_all=True,
            append_images=pil_frames[1:],
            duration=int(round(1000.0 / max(1, fps))),
            loop=0,
        )

    return sb_path, g_path


def render_glass_metrics(metrics: list[dict[str, Any]], out_path: str | Path) -> Path:
    """Plot Rankine tensile stress, CD-MPM phase-field damage, shard states, and kinetic energy."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    times = np.array([m["time"] for m in metrics])
    stress = np.array([m["max_stress_mpa"] for m in metrics])
    mean_dmg = np.array([m["mean_damage"] for m in metrics])
    max_dmg = np.array([m["max_damage"] for m in metrics])
    intact = np.array([m["intact"] for m in metrics])
    cracked = np.array([m["cracked"] for m in metrics])
    detached = np.array([m["detached"] for m in metrics])
    ke_kj = np.array([m["kinetic_energy"] / 1000.0 for m in metrics])

    fig, axes = plt.subplots(1, 3, figsize=(15.5, 4.4), dpi=150, facecolor="#0b111b")

    ax0 = axes[0]
    ax0.set_facecolor("#0f172a")
    ax0.plot(times, stress, color="#f97316", linewidth=2.0, label="Peak σ_max (MPa)")
    ax0_r = ax0.twinx()
    ax0_r.plot(times, max_dmg, color="#38bdf8", linewidth=1.8, linestyle="--", label="Max Damage c")
    ax0_r.plot(times, mean_dmg, color="#22d3ee", linewidth=1.8, label="Mean Damage c")
    ax0.set_title("Rankine Stress & CD-MPM Damage", color="#f8fafc", fontsize=10)
    ax0.set_xlabel("Time (s)", color="#cbd5e1", fontsize=9)
    ax0.set_ylabel("Stress (MPa)", color="#f97316", fontsize=9)
    ax0_r.set_ylabel("Phase-Field c", color="#38bdf8", fontsize=9)
    ax0.tick_params(colors="#94a3b8", labelsize=8)
    ax0_r.tick_params(colors="#38bdf8", labelsize=8)
    ax0.grid(True, color="#1e293b", linewidth=0.6)

    ax1 = axes[1]
    ax1.set_facecolor("#0f172a")
    ax1.plot(times, intact, color="#38bdf8", linewidth=2.0, label="Intact")
    ax1.plot(times, cracked, color="#facc15", linewidth=2.0, label="Cracked (Bonded)")
    ax1.plot(times, detached, color="#f43f5e", linewidth=2.2, label="Detached Flying")
    ax1.set_title("Voronoi Shard State Progression", color="#f8fafc", fontsize=10)
    ax1.set_xlabel("Time (s)", color="#cbd5e1", fontsize=9)
    ax1.set_ylabel("Shard Count", color="#cbd5e1", fontsize=9)
    ax1.tick_params(colors="#94a3b8", labelsize=8)
    ax1.grid(True, color="#1e293b", linewidth=0.6)
    ax1.legend(facecolor="#0b111b", edgecolor="#334155", labelcolor="#e2e8f0", fontsize=8)

    ax2 = axes[2]
    ax2.set_facecolor("#0f172a")
    ax2.plot(times, ke_kj, color="#22d3ee", linewidth=2.2)
    ax2.set_title("Detached Glass Shard Kinetic Energy", color="#f8fafc", fontsize=10)
    ax2.set_xlabel("Time (s)", color="#cbd5e1", fontsize=9)
    ax2.set_ylabel("Kinetic Energy (kJ)", color="#22d3ee", fontsize=9)
    ax2.tick_params(colors="#94a3b8", labelsize=8)
    ax2.grid(True, color="#1e293b", linewidth=0.6)

    plt.tight_layout()
    fig.savefig(path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path
