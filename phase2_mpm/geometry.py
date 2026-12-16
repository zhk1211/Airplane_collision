"""Procedural geometry & particle sampling for Phase 2 MLS-MPM benchmarks and Hero Impact Zone.

Mirrors the real-world dimensions and coordinates of Phase 1 ``HangarBuilder.ts``:
- Facade plane at ``z = -20.0 m``
- Atrium height ``20.5 m``, bay width ``4.0 m``, bay height ``4.1 m``
- True I-section steel columns, internal rebar rods, horizontal transoms,
  2D Voronoi-partitioned curtain-wall glass bays, and corrugated side wall panels.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .mpm_solver import MAT_GLASS, MAT_STEEL, MAT_WALL


@dataclass
class BeamSpec:
    group_id: int
    name: str
    kind: str  # "ibeam" | "rebar" | "transom"
    rest_spacing: float
    flange_w: float = 0.60
    depth: float = 0.75
    thickness: float = 0.16
    radius: float = 0.08


@dataclass
class GlassShardSpec:
    group_id: int
    bay_key: str
    poly_2d: list[tuple[float, float]]
    thickness: float
    rest_center: np.ndarray
    rest_indices: np.ndarray
    rest_local_pts: np.ndarray


def _point_in_poly(x: float, y: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _clip_poly(
    poly: list[tuple[float, float]], px: float, py: float, nx: float, ny: float
) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    n = len(poly)
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        da = (a[0] - px) * nx + (a[1] - py) * ny
        db = (b[0] - px) * nx + (b[1] - py) * ny
        if da <= 0.0:
            out.append(a)
            if db > 0.0:
                t = da / (da - db)
                out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        elif db <= 0.0:
            t = da / (da - db)
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
    return out


def _generate_bay_voronoi(
    col_idx: int, row_idx: int, inner_w: float, inner_h: float, num_sites: int = 7
) -> list[tuple[float, float, list[tuple[float, float]]]]:
    """Deterministic Voronoi shard layout matching ``HangarBuilder.ts``."""
    hw = inner_w * 0.5
    hh = inner_h * 0.5
    sites: list[tuple[float, float]] = []
    for i in range(num_sites):
        seed = col_idx * 31 + row_idx * 17 + i * 53 + 7
        rx = np.sin(seed * 12.9898) * 43758.5453
        ry = np.sin(seed * 78.233) * 43758.5453
        sx = ((rx - np.floor(rx)) * 0.88 + 0.06 - 0.5) * inner_w
        sy = ((ry - np.floor(ry)) * 0.88 + 0.06 - 0.5) * inner_h
        sites.append((float(sx), float(sy)))

    shards = []
    for i in range(num_sites):
        poly: list[tuple[float, float]] = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
        sx, sy = sites[i]
        for j in range(num_sites):
            if i == j:
                continue
            ox, oy = sites[j]
            poly = _clip_poly(poly, (sx + ox) * 0.5, (sy + oy) * 0.5, ox - sx, oy - sy)
            if len(poly) < 3:
                break
        if len(poly) < 3:
            continue
        cx = sum(p[0] for p in poly) / len(poly)
        cy = sum(p[1] for p in poly) / len(poly)
        local_poly = [((p[0] - cx) * 0.96, (p[1] - cy) * 0.96) for p in poly]
        shards.append((cx, cy, local_poly))
    return shards


class _ParticleAccumulator:
    def __init__(self) -> None:
        self.pos: list[list[float]] = []
        self.mat: list[int] = []
        self.vol: list[float] = []
        self.pin: list[int] = []
        self.grp: list[int] = []
        self.seq: list[int] = []

    def add_point(
        self, p: tuple[float, float, float], mat_id: int, vol: float, pinned: int, group_id: int, seq_id: int
    ) -> int:
        idx = len(self.pos)
        self.pos.append([float(p[0]), float(p[1]), float(p[2])])
        self.mat.append(int(mat_id))
        self.vol.append(float(vol))
        self.pin.append(int(pinned))
        self.grp.append(int(group_id))
        self.seq.append(int(seq_id))
        return idx

    def add_ibeam_column(
        self,
        col_x: float,
        col_z: float,
        y_min: float,
        y_max: float,
        ds: float,
        group_id: int,
        flange_w: float = 0.60,
        depth: float = 0.75,
        thickness: float = 0.16,
        anchor_margin: float = 0.55,
    ) -> BeamSpec:
        n_slices = max(4, int(round((y_max - y_min) / ds)) + 1)
        ys = np.linspace(y_min, y_max, n_slices)
        actual_ds = float((y_max - y_min) / max(1, n_slices - 1))

        # Build I-section local (dx, dz) points per slice
        nx_f = max(3, int(round(flange_w / ds)) + 1)
        xs_flange = np.linspace(-flange_w * 0.5 + thickness * 0.25, flange_w * 0.5 - thickness * 0.25, nx_f)
        z_front = depth * 0.5 - thickness * 0.5
        z_back = -depth * 0.5 + thickness * 0.5
        nz_web = max(1, int(round((depth - 2.0 * thickness) / ds)))
        zs_web = np.linspace(z_back + thickness, z_front - thickness, nz_web) if nz_web > 0 else np.array([0.0])

        section_pts: list[tuple[float, float]] = []
        for xf in xs_flange:
            section_pts.append((float(xf), float(z_front)))
            section_pts.append((float(xf), float(z_back)))
        for zw in zs_web:
            if abs(zw) < abs(z_front) - 0.05:
                section_pts.append((0.0, float(zw)))

        # Physical I-section area = 2 * flange_w * thickness + (depth - 2*thickness) * thickness
        area = 2.0 * flange_w * thickness + max(0.05, depth - 2.0 * thickness) * thickness
        vol_per_pt = (area * actual_ds) / max(1, len(section_pts))

        for s_idx, y in enumerate(ys):
            is_pin = 1 if (y <= y_min + anchor_margin or y >= y_max - anchor_margin) else 0
            for dx_p, dz_p in section_pts:
                self.add_point((col_x + dx_p, float(y), col_z + dz_p), MAT_STEEL, vol_per_pt, is_pin, group_id, s_idx)

        return BeamSpec(
            group_id=group_id,
            name=f"ibeam_{group_id}",
            kind="ibeam",
            rest_spacing=actual_ds,
            flange_w=flange_w,
            depth=depth,
            thickness=thickness,
        )

    def add_rebar_rod(
        self,
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        ds: float,
        group_id: int,
        name: str,
        kind: str = "rebar",
        radius: float = 0.09,
        anchor_dist: float = 0.55,
        pin_ends: bool = True,
    ) -> BeamSpec:
        a = np.asarray(p0, dtype=np.float32)
        b = np.asarray(p1, dtype=np.float32)
        length = float(np.linalg.norm(b - a))
        n_slices = max(4, int(round(length / ds)) + 1)
        actual_ds = length / max(1, n_slices - 1)
        area = max(np.pi * radius * radius, ds * ds * 0.45)
        vol_per_pt = area * actual_ds

        for s_idx in range(n_slices):
            t = s_idx / max(1, n_slices - 1)
            pt = a * (1.0 - t) + b * t
            dist_a = length * t
            dist_b = length * (1.0 - t)
            is_pin = 1 if (pin_ends and (dist_a <= anchor_dist or dist_b <= anchor_dist)) else 0
            self.add_point((float(pt[0]), float(pt[1]), float(pt[2])), MAT_STEEL, vol_per_pt, is_pin, group_id, s_idx)

        return BeamSpec(
            group_id=group_id,
            name=name,
            kind=kind,
            rest_spacing=actual_ds,
            radius=radius,
        )

    def to_arrays(self) -> dict[str, np.ndarray]:
        return {
            "positions": np.asarray(self.pos, dtype=np.float32),
            "mat_ids": np.asarray(self.mat, dtype=np.int32),
            "vol0": np.asarray(self.vol, dtype=np.float32),
            "pinned": np.asarray(self.pin, dtype=np.int32),
            "group_id": np.asarray(self.grp, dtype=np.int32),
            "seq_id": np.asarray(self.seq, dtype=np.int32),
        }


def build_single_beam_scene(dx: float = 0.25) -> dict[str, Any]:
    """Build an anchored steel I-beam + 4 internal rebar rods for the 3-regime benchmark."""
    ds = dx * 0.5
    acc = _ParticleAccumulator()
    beam_specs: dict[int, BeamSpec] = {}

    # Primary I-beam column (height 12m, centered at x=0, z=0)
    spec_main = acc.add_ibeam_column(
        col_x=0.0,
        col_z=0.0,
        y_min=0.0,
        y_max=12.0,
        ds=ds,
        group_id=0,
        flange_w=0.64,
        depth=0.76,
        thickness=0.16,
        anchor_margin=0.65,
    )
    beam_specs[0] = spec_main

    # 4 flanking vertical rebar rods embedded along the structural bay
    rebar_offsets = [(-0.46, -0.34), (0.46, -0.34), (-0.46, 0.34), (0.46, 0.34)]
    for idx, (rx, rz) in enumerate(rebar_offsets, start=1):
        beam_specs[idx] = acc.add_rebar_rod(
            p0=(rx, 0.0, rz),
            p1=(rx, 12.0, rz),
            ds=ds,
            group_id=idx,
            name=f"rebar_{idx}",
            kind="rebar",
            radius=0.075,
            anchor_dist=0.65,
        )

    arrays = acc.to_arrays()
    return {
        "domain_min": (-4.5, -1.0, -7.5),
        "domain_max": (4.5, 13.5, 6.5),
        "dx": dx,
        "beam_specs": beam_specs,
        "shard_specs": {},
        **arrays,
    }


def build_hero_impact_zone(dx: float = 0.50) -> dict[str, Any]:
    """Build the Oslo Freeport Hangar 04 hero impact zone (z = -20.0 m).

    Includes:
    - 7 vertical steel I-beam columns (x in {-12, -8, -4, 0, 4, 8, 12})
    - 10 vertical rebar rods flanking the central 5 hero columns
    - 3 horizontal steel transom beams spanning x in [-10, 10]
    - 4x3 = 12 Voronoi-partitioned curtain-wall glass bays (84 shards)
    - 2 corrugated steel wing-zone wall panels (x in [-12, -8] and [8, 12])
    """
    ds = dx * 0.5
    acc = _ParticleAccumulator()
    beam_specs: dict[int, BeamSpec] = {}
    shard_specs: dict[int, GlassShardSpec] = {}

    facade_z = -20.0
    atrium_h = 20.5
    next_gid = 0

    # 1. Seven vertical steel I-beam columns across the impact zone
    col_xs = [-12.0, -8.0, -4.0, 0.0, 4.0, 8.0, 12.0]
    for cx in col_xs:
        beam_specs[next_gid] = acc.add_ibeam_column(
            col_x=cx,
            col_z=facade_z,
            y_min=0.0,
            y_max=atrium_h,
            ds=ds,
            group_id=next_gid,
            flange_w=0.68,
            depth=0.84,
            thickness=0.22,
            anchor_margin=0.85,
        )
        next_gid += 1

    # 2. Internal vertical rebar rods flanking the 5 central hero columns
    for cx in [-8.0, -4.0, 0.0, 4.0, 8.0]:
        for rx_off in (-0.52, 0.52):
            beam_specs[next_gid] = acc.add_rebar_rod(
                p0=(cx + rx_off, 0.0, facade_z),
                p1=(cx + rx_off, atrium_h, facade_z),
                ds=ds,
                group_id=next_gid,
                name=f"rebar_col_{cx:+.0f}_{rx_off:+.2f}",
                kind="rebar",
                radius=0.085,
                anchor_dist=0.85,
            )
            next_gid += 1

    # 3. Horizontal steel transoms at rows y = 4.1, 8.2, 12.3 spanning x in [-10.0, 10.0]
    for ry in (4.1, 8.2, 12.3):
        beam_specs[next_gid] = acc.add_rebar_rod(
            p0=(-10.0, ry, facade_z),
            p1=(10.0, ry, facade_z),
            ds=ds,
            group_id=next_gid,
            name=f"transom_y{ry:.1f}",
            kind="transom",
            radius=0.14,
            anchor_dist=0.90,
            pin_ends=True,
        )
        next_gid += 1

    # 4. Central 4x3 glass curtain-wall bays (columns c=3,4,5,6 -> x in [-8, 8], rows r=0,1,2 -> y in [0, 12.3])
    bay_w = 4.0
    bay_h = 4.1
    glass_thickness = 0.36
    z_layers = [facade_z - 0.12, facade_z + 0.12]
    shard_gid_base = 1000
    shard_counter = 0

    for r in range(3):
        for c in range(4):
            bx = -8.0 + (c + 0.5) * bay_w
            by = (r + 0.5) * bay_h
            bay_key = f"bay_{c + 3}_{r}"
            voronoi_list = _generate_bay_voronoi(c + 3, r, bay_w - 0.24, bay_h - 0.24, num_sites=7)

            for cx_loc, cy_loc, local_poly in voronoi_list:
                gid = shard_gid_base + shard_counter
                shard_counter += 1

                xs_p = [p[0] for p in local_poly]
                ys_p = [p[1] for p in local_poly]
                min_x, max_x = min(xs_p), max(xs_p)
                min_y, max_y = min(ys_p), max(ys_p)

                nx_s = max(2, int(np.ceil((max_x - min_x) / ds)))
                ny_s = max(2, int(np.ceil((max_y - min_y) / ds)))
                cand_xs = np.linspace(min_x + 0.08, max_x - 0.08, nx_s)
                cand_ys = np.linspace(min_y + 0.08, max_y - 0.08, ny_s)

                pts_world: list[tuple[float, float, float]] = []
                for px_l in cand_xs:
                    for py_l in cand_ys:
                        if _point_in_poly(float(px_l), float(py_l), local_poly):
                            wx = bx + cx_loc + float(px_l)
                            wy = by + cy_loc + float(py_l)
                            for wz in z_layers:
                                pts_world.append((wx, wy, wz))

                if not pts_world:
                    for wz in z_layers:
                        pts_world.append((bx + cx_loc, by + cy_loc, wz))

                # Approximate shard polygon area * glass_thickness
                poly_area = 0.5 * abs(
                    sum(
                        local_poly[i][0] * local_poly[(i + 1) % len(local_poly)][1]
                        - local_poly[(i + 1) % len(local_poly)][0] * local_poly[i][1]
                        for i in range(len(local_poly))
                    )
                )
                vol_pt = max(ds ** 3 * 0.5, (poly_area * glass_thickness) / len(pts_world))

                indices: list[int] = []
                for wx, wy, wz in pts_world:
                    is_pin = 1 if (wy <= 0.45 or wy >= 12.05) else 0
                    idx = acc.add_point((wx, wy, wz), MAT_GLASS, vol_pt, is_pin, gid, -1)
                    indices.append(idx)

                rest_arr = np.asarray(pts_world, dtype=np.float32)
                rest_center = rest_arr.mean(axis=0)
                shard_specs[gid] = GlassShardSpec(
                    group_id=gid,
                    bay_key=bay_key,
                    poly_2d=local_poly,
                    thickness=0.05,
                    rest_center=rest_center,
                    rest_indices=np.asarray(indices, dtype=np.int32),
                    rest_local_pts=rest_arr - rest_center[None, :],
                )

    # 5. Wing-zone corrugated steel side-wall panels (x in [-12, -8] and [8, 12], y in [0.4, 12.3])
    wall_gid_base = 2000
    for w_idx, (x0, x1) in enumerate([(-11.8, -8.2), (8.2, 11.8)]):
        xs_w = np.arange(x0, x1 + 1e-4, ds)
        ys_w = np.arange(0.3, 12.3 + 1e-4, ds)
        vol_w = ds * ds * 0.35
        for wx in xs_w:
            for wy in ys_w:
                is_pin = 1 if (wy <= 0.65 or wy >= 11.85) else 0
                acc.add_point((float(wx), float(wy), facade_z), MAT_WALL, vol_w, is_pin, wall_gid_base + w_idx, -1)

    arrays = acc.to_arrays()
    return {
        "domain_min": (-18.0, -1.5, -42.0),
        "domain_max": (18.0, 23.0, 4.0),
        "dx": dx,
        "beam_specs": beam_specs,
        "shard_specs": shard_specs,
        **arrays,
    }
