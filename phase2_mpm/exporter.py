"""Exporters for Phase 2 MLS-MPM results: PLY particle clouds, swept I-beam/rebar OBJs,
Voronoi glass shard OBJs via Kabsch SVD, and Blender Cycles import scripts.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

import numpy as np

from .geometry import BeamSpec, GlassShardSpec
from .mpm_solver import MAT_GLASS, MAT_STEEL


def save_frame_ply(
    path: str | Path,
    positions: np.ndarray,
    mat: np.ndarray,
    damage: np.ndarray,
    plastic_strain: np.ndarray,
) -> None:
    """Write an ASCII PLY point cloud colored by material, plastic strain, and damage."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n = len(positions)
    colors = np.zeros((n, 3), dtype=np.uint8)

    for i in range(n):
        m = int(mat[i])
        d = float(np.clip(damage[i], 0.0, 1.0))
        ps = float(np.clip(plastic_strain[i] / 0.25, 0.0, 1.0))
        if m == MAT_STEEL:
            r = int(np.clip(70 + 185 * max(ps, d), 0, 255))
            g = int(np.clip(95 + 115 * d - 20 * ps, 0, 255))
            b = int(np.clip(130 * (1.0 - max(ps, d)), 0, 255))
        elif m == MAT_GLASS:
            r = int(np.clip(145 + 110 * d, 0, 255))
            g = int(np.clip(215 + 40 * d, 0, 255))
            b = 255
        else:
            r = int(np.clip(105 + 135 * d, 0, 255))
            g = int(np.clip(118 + 30 * d, 0, 255))
            b = int(np.clip(135 * (1.0 - 0.6 * d), 0, 255))
        colors[i] = (r, g, b)

    with out_path.open("w", encoding="utf-8") as f:
        f.write("ply\nformat ascii 1.0\n")
        f.write(f"element vertex {n}\n")
        f.write("property float x\nproperty float y\nproperty float z\n")
        f.write("property uchar red\nproperty uchar green\nproperty uchar blue\n")
        f.write("end_header\n")
        for i in range(n):
            x, y, z = positions[i]
            r, g, b = colors[i]
            f.write(f"{x:.5f} {y:.5f} {z:.5f} {r} {g} {b}\n")


def _ibeam_profile(flange_w: float, depth: float, thickness: float) -> np.ndarray:
    """12-vertex CCW I-beam cross-section in local (u, v) coordinates."""
    hw = flange_w * 0.5
    hd = depth * 0.5
    tf = min(thickness, depth * 0.35)
    tw = min(thickness * 0.5, flange_w * 0.35)
    return np.array(
        [
            [-hw, -hd],
            [hw, -hd],
            [hw, -hd + tf],
            [tw, -hd + tf],
            [tw, hd - tf],
            [hw, hd - tf],
            [hw, hd],
            [-hw, hd],
            [-hw, hd - tf],
            [-tw, hd - tf],
            [-tw, -hd + tf],
            [-hw, -hd + tf],
        ],
        dtype=np.float32,
    )


def _circle_profile(radius: float, sides: int = 8) -> np.ndarray:
    angles = np.linspace(0.0, 2.0 * np.pi, sides, endpoint=False)
    return np.stack([radius * np.cos(angles), radius * np.sin(angles)], axis=1).astype(np.float32)


def _sweep_polyline(
    pts: np.ndarray, profile: np.ndarray, vert_offset: int
) -> tuple[list[np.ndarray], list[tuple[int, ...]]]:
    """Sweep a 2D closed profile along a 3D polyline using a Bishop parallel-transport frame."""
    k_pts = len(pts)
    m_prof = len(profile)
    tangents = np.zeros_like(pts)
    for i in range(k_pts):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == k_pts - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        norm = float(np.linalg.norm(t))
        tangents[i] = t / norm if norm > 1e-6 else np.array([0.0, 1.0, 0.0], dtype=np.float32)

    # Initial normal perpendicular to tangent[0]
    t0 = tangents[0]
    ref = np.array([1.0, 0.0, 0.0], dtype=np.float32) if abs(t0[0]) < 0.85 else np.array([0.0, 0.0, 1.0], dtype=np.float32)
    n_vec = np.cross(ref, t0)
    n_norm = float(np.linalg.norm(n_vec))
    n_vec = n_vec / n_norm if n_norm > 1e-6 else np.array([0.0, 0.0, 1.0], dtype=np.float32)
    b_vec = np.cross(t0, n_vec)

    rings: list[np.ndarray] = []
    for i in range(k_pts):
        ti = tangents[i]
        # Parallel-transport previous normal onto plane perpendicular to ti
        n_proj = n_vec - float(np.dot(n_vec, ti)) * ti
        n_len = float(np.linalg.norm(n_proj))
        if n_len > 1e-6:
            n_vec = n_proj / n_len
        b_vec = np.cross(ti, n_vec)
        ring = pts[i][None, :] + profile[:, 0:1] * n_vec[None, :] + profile[:, 1:2] * b_vec[None, :]
        rings.append(ring)

    verts = [v for ring in rings for v in ring]
    faces: list[tuple[int, ...]] = []

    for i in range(k_pts - 1):
        base0 = vert_offset + i * m_prof
        base1 = vert_offset + (i + 1) * m_prof
        for j in range(m_prof):
            jn = (j + 1) % m_prof
            faces.append((base0 + j, base0 + jn, base1 + jn, base1 + j))

    # End caps (triangles fan from first vertex of ring)
    for j in range(1, m_prof - 1):
        faces.append((vert_offset, vert_offset + j + 1, vert_offset + j))
    top_base = vert_offset + (k_pts - 1) * m_prof
    for j in range(1, m_prof - 1):
        faces.append((top_base, top_base + j, top_base + j + 1))

    return verts, faces


def export_swept_beams_obj(
    path: str | Path,
    positions: np.ndarray,
    damage: np.ndarray,
    group_id: np.ndarray,
    seq_id: np.ndarray,
    beam_specs: Mapping[int, BeamSpec],
    damage_break_threshold: float = 0.85,
    gap_break_factor: float = 2.2,
) -> dict[str, int]:
    """Extract deformed beam/rebar centerlines, split at snapped breaks, and export swept .obj."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    all_verts: list[np.ndarray] = []
    obj_groups: list[tuple[str, list[tuple[int, ...]]]] = []
    vert_cursor = 1  # OBJ is 1-indexed
    total_segments = 0
    snapped_beams = 0

    for gid, spec in sorted(beam_specs.items()):
        mask = (group_id == gid) & (seq_id >= 0)
        if not np.any(mask):
            continue
        p_sub = positions[mask]
        d_sub = damage[mask]
        s_sub = seq_id[mask]

        unique_slices = np.unique(s_sub)
        unique_slices.sort()
        centers = np.zeros((len(unique_slices), 3), dtype=np.float32)
        slice_dmg = np.zeros(len(unique_slices), dtype=np.float32)
        for idx, sid in enumerate(unique_slices):
            sm = s_sub == sid
            centers[idx] = p_sub[sm].mean(axis=0)
            slice_dmg[idx] = float(d_sub[sm].max())

        # Split centerline at physical breaks (excessive stretch OR ductile damage >= threshold)
        segments: list[np.ndarray] = []
        cur_start = 0
        max_gap = spec.rest_spacing * gap_break_factor
        for idx in range(len(centers) - 1):
            dist = float(np.linalg.norm(centers[idx + 1] - centers[idx]))
            broken_here = (
                dist > max_gap
                or slice_dmg[idx] >= damage_break_threshold
                or slice_dmg[idx + 1] >= damage_break_threshold
            )
            if broken_here:
                if idx + 1 - cur_start >= 2:
                    segments.append(centers[cur_start : idx + 1])
                cur_start = idx + 1
        if len(centers) - cur_start >= 2:
            segments.append(centers[cur_start:])

        if len(segments) >= 2 or float(slice_dmg.max()) >= damage_break_threshold:
            snapped_beams += 1

        profile = (
            _ibeam_profile(spec.flange_w, spec.depth, spec.thickness)
            if spec.kind == "ibeam"
            else _circle_profile(spec.radius, sides=8)
        )

        for seg_idx, seg_pts in enumerate(segments):
            verts, faces = _sweep_polyline(seg_pts, profile, vert_cursor)
            all_verts.extend(verts)
            vert_cursor += len(verts)
            obj_groups.append((f"{spec.name}_seg{seg_idx}", faces))
            total_segments += 1

    with out_path.open("w", encoding="utf-8") as f:
        f.write("# Phase 2 MLS-MPM Swept Steel I-Beams & Rebar\n")
        for v in all_verts:
            f.write(f"v {v[0]:.5f} {v[1]:.5f} {v[2]:.5f}\n")
        for g_name, faces in obj_groups:
            f.write(f"o {g_name}\n")
            for face in faces:
                f.write("f " + " ".join(str(idx) for idx in face) + "\n")

    return {"total_segments": total_segments, "snapped_beams": snapped_beams}


def _kabsch_rotation(rest_local: np.ndarray, curr_local: np.ndarray) -> np.ndarray:
    """Best-fit 3D rotation matrix R minimizing ||R @ rest_local[i] - curr_local[i]||."""
    if len(rest_local) < 3:
        return np.eye(3, dtype=np.float32)
    h = curr_local.T @ rest_local
    u, _, vt = np.linalg.svd(h)
    r = u @ vt
    if np.linalg.det(r) < 0.0:
        u[:, -1] *= -1.0
        r = u @ vt
    return r.astype(np.float32)


def export_voronoi_glass_obj(
    path: str | Path,
    positions: np.ndarray,
    damage: np.ndarray,
    group_id: np.ndarray,
    shard_specs: Mapping[int, GlassShardSpec],
) -> dict[str, int]:
    """Export crisp extruded Voronoi glass shards tracked from MPM particles via Kabsch SVD."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    all_verts: list[np.ndarray] = []
    obj_groups: list[tuple[str, list[tuple[int, ...]]]] = []
    vert_cursor = 1
    fractured_shards = 0

    for gid, shard in sorted(shard_specs.items()):
        pts = positions[shard.rest_indices]
        dmg = damage[shard.rest_indices]
        curr_center = pts.mean(axis=0)
        mean_dmg = float(dmg.mean())
        if mean_dmg > 0.35 or float(np.linalg.norm(curr_center - shard.rest_center)) > 0.35:
            fractured_shards += 1

        rot = _kabsch_rotation(shard.rest_local_pts, pts - curr_center[None, :])

        n_poly = len(shard.poly_2d)
        half_t = shard.thickness * 0.5
        local_front = np.array([[p[0], p[1], half_t] for p in shard.poly_2d], dtype=np.float32)
        local_back = np.array([[p[0], p[1], -half_t] for p in shard.poly_2d], dtype=np.float32)

        w_front = (local_front @ rot.T) + curr_center[None, :]
        w_back = (local_back @ rot.T) + curr_center[None, :]
        for v in w_front:
            all_verts.append(v)
        for v in w_back:
            all_verts.append(v)

        f_base = vert_cursor
        b_base = vert_cursor + n_poly
        faces: list[tuple[int, ...]] = []
        # Front & back caps
        for j in range(1, n_poly - 1):
            faces.append((f_base, f_base + j, f_base + j + 1))
            faces.append((b_base, b_base + j + 1, b_base + j))
        # Side edges
        for j in range(n_poly):
            jn = (j + 1) % n_poly
            faces.append((f_base + j, b_base + j, b_base + jn, f_base + jn))

        obj_groups.append((f"glass_{shard.bay_key}_{gid}", faces))
        vert_cursor += 2 * n_poly

    with out_path.open("w", encoding="utf-8") as f:
        f.write("# Phase 2 MLS-MPM Voronoi Glass Shards\n")
        for v in all_verts:
            f.write(f"v {v[0]:.5f} {v[1]:.5f} {v[2]:.5f}\n")
        for g_name, faces in obj_groups:
            f.write(f"o {g_name}\n")
            for face in faces:
                f.write("f " + " ".join(str(idx) for idx in face) + "\n")

    return {"total_shards": len(shard_specs), "fractured_shards": fractured_shards}


def write_blender_import_script(output_dir: str | Path, num_frames: int, fps: int = 24) -> Path:
    """Generate a standalone Blender Cycles import & render setup script."""
    out_dir = Path(output_dir)
    script_path = out_dir / "import_phase2_to_blender.py"
    script = f'''"""Blender Cycles Phase 2 Importer (Swept Steel + Voronoi Glass + 747 Trajectory).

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


def make_steel_mat():
    mat = bpy.data.materials.new("Phase2_Steel")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.08, 0.10, 0.14, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.88
    bsdf.inputs["Roughness"].default_value = 0.36
    return mat


def make_glass_mat():
    mat = bpy.data.materials.new("Phase2_Glass")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.82, 0.93, 1.0, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.03
    bsdf.inputs["IOR"].default_value = 1.52
    if "Transmission Weight" in bsdf.inputs:
        bsdf.inputs["Transmission Weight"].default_value = 0.94
    elif "Transmission" in bsdf.inputs:
        bsdf.inputs["Transmission"].default_value = 0.94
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

    steel_mat = make_steel_mat()
    glass_mat = make_glass_mat()

    for frame in range(NUM_FRAMES):
        for kind, mat in (("steel", steel_mat), ("glass", glass_mat)):
            obj_file = MESH_DIR / f"{{kind}}_{{frame:04d}}.obj"
            if not obj_file.exists():
                continue
            bpy.ops.wm.obj_import(filepath=str(obj_file))
            for obj in bpy.context.selected_objects:
                obj.data.materials.append(mat)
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
        print(f"Loaded {{len(traj)}} aircraft trajectory frames from {{TRAJ_PATH}}")

    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "phase2_cycles_scene.blend"))
    print("Saved phase2_cycles_scene.blend")


if __name__ == "__main__":
    setup_scene()
'''
    script_path.write_text(script, encoding="utf-8")
    return script_path
