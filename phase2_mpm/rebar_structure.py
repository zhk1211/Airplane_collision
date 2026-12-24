"""Parametric 3D Building Steel & Rebar Skeleton Generator (Section 3.2 - Progressive Collapse).

Constructs the Oslo Freeport Hangar 04 Hero Structural Frame (`24m x 20.6m x 6m`):
- Front & rear steel H/I-beam columns (bottom-only foundation pins on central span)
- 5 composite rebar cages (4 longitudinal corner rebars + closed rectangular stirrups)
- Double-layer spandrel ring beams & 3D longitudinal depth tie-beams
- 2nd-floor mezzanine orthogonal rebar mesh + concrete floor slab
- Front & rear roof Warren steel trusses + overhead concrete roof slab & fascia
- Encasing concrete pier covers & spandrel beam (MAT_CONCRETE)

Crucially, the central 16m span (`x in [-10.5, 10.5], y > 0.75m`) is NOT artificially pinned
at the roof: columns carry gravity elastically before impact, and once sheared by the 747,
gravity drives a genuine progressive collapse of the roof truss, overhead slab, and mezzanine.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .geometry import BeamSpec, _ParticleAccumulator
from .mpm_solver import MAT_CONCRETE, MAT_STEEL


@dataclass
class RebarElementSpec(BeamSpec):
    role: str = "ibeam"  # ibeam | longitudinal_rebar | stirrup | ring_beam | slab_rebar | truss_chord | truss_diag


def _add_spec_rod(
    acc: _ParticleAccumulator,
    specs: dict[int, RebarElementSpec],
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    ds: float,
    gid: int,
    name: str,
    role: str,
    radius: float,
) -> int:
    base = acc.add_rebar_rod(
        p0=p0,
        p1=p1,
        ds=ds,
        group_id=gid,
        name=name,
        kind="rebar",
        radius=radius,
        anchor_dist=0.0,
        pin_ends=False,
    )
    specs[gid] = RebarElementSpec(
        group_id=base.group_id,
        name=base.name,
        kind=base.kind,
        rest_spacing=base.rest_spacing,
        flange_w=base.flange_w,
        depth=base.depth,
        thickness=base.thickness,
        radius=base.radius,
        role=role,
    )
    return gid + 1


def build_building_rebar_structure(dx: float = 0.45) -> dict[str, Any]:
    """Build the 3D Hangar 04 steel H-column, rebar cage, mezzanine, truss, and concrete frame."""
    ds = 0.28
    acc = _ParticleAccumulator()
    beam_specs: dict[int, RebarElementSpec] = {}
    element_endpoints: list[dict[str, Any]] = []
    next_gid = 0

    facade_z = -20.0
    rear_z = -26.0
    atrium_h = 20.4
    pier_h = 16.4
    mezz_y = 12.3

    # 1. Primary Clear-Span Front Facade Steel H/I-Beam Columns (7 front columns; no blocking rear interior columns)
    for cx in (-12.0, -8.0, -4.0, 0.0, 4.0, 8.0, 12.0):
        base = acc.add_ibeam_column(
            col_x=cx,
            col_z=facade_z,
            y_min=0.0,
            y_max=atrium_h,
            ds=ds,
            group_id=next_gid,
            flange_w=0.68,
            depth=0.84,
            thickness=0.22,
            anchor_margin=-1.0,  # Boundary conditions applied globally at the end
        )
        beam_specs[next_gid] = RebarElementSpec(
            group_id=base.group_id,
            name=f"front_ibeam_x{cx:+.0f}",
            kind="ibeam",
            rest_spacing=base.rest_spacing,
            flange_w=base.flange_w,
            depth=base.depth,
            thickness=base.thickness,
            role="ibeam",
        )
        element_endpoints.append({"gid": next_gid, "role": "ibeam", "p0": [cx, 0.0, facade_z], "p1": [cx, atrium_h, facade_z]})
        next_gid += 1

    # 2. Five Composite Rebar Cages (4 longitudinal main rebars + closed rectangular stirrups)
    cage_specs = [
        (-11.0, facade_z, pier_h),
        (-4.0, facade_z, atrium_h),
        (0.0, facade_z, atrium_h),
        (4.0, facade_z, atrium_h),
        (11.0, facade_z, pier_h),
    ]
    cage_half = 0.44
    for cx, cz, ch in cage_specs:
        for sx in (-1, 1):
            for sz in (-1, 1):
                rx = cx + sx * cage_half
                rz = cz + sz * cage_half
                p0 = (rx, 0.0, rz)
                p1 = (rx, ch, rz)
                element_endpoints.append({"gid": next_gid, "role": "longitudinal_rebar", "p0": list(p0), "p1": list(p1)})
                next_gid = _add_spec_rod(
                    acc,
                    beam_specs,
                    p0,
                    p1,
                    ds=ds,
                    gid=next_gid,
                    name=f"rebar_x{cx:+.0f}_{sx:+d}_{sz:+d}",
                    role="longitudinal_rebar",
                    radius=0.065,
                )

        hoop_ys = np.arange(1.6, ch - 0.5, 1.6)
        for hy in hoop_ys:
            y_val = float(hy)
            corners = [
                (cx - cage_half, y_val, cz - cage_half),
                (cx + cage_half, y_val, cz - cage_half),
                (cx + cage_half, y_val, cz + cage_half),
                (cx - cage_half, y_val, cz + cage_half),
            ]
            for e_idx in range(4):
                pa = corners[e_idx]
                pb = corners[(e_idx + 1) % 4]
                element_endpoints.append({"gid": next_gid, "role": "stirrup", "p0": list(pa), "p1": list(pb)})
                next_gid = _add_spec_rod(
                    acc,
                    beam_specs,
                    pa,
                    pb,
                    ds=0.25,
                    gid=next_gid,
                    name=f"stirrup_x{cx:+.0f}_y{y_val:.1f}_e{e_idx}",
                    role="stirrup",
                    radius=0.04,
                )

    # 3. Double-Layer Spandrel Ring Beams & 3D Depth Tie-Beams
    for ry in (4.1, 8.2, mezz_y, 16.4):
        for dy in (-0.22, 0.22):
            p0 = (-12.0, ry + dy, facade_z)
            p1 = (12.0, ry + dy, facade_z)
            element_endpoints.append({"gid": next_gid, "role": "ring_beam", "p0": list(p0), "p1": list(p1)})
            next_gid = _add_spec_rod(
                acc,
                beam_specs,
                p0,
                p1,
                ds=ds,
                gid=next_gid,
                name=f"ring_y{ry + dy:.2f}",
                role="ring_beam",
                radius=0.09,
            )

    for tx in (-8.0, -4.0, 0.0, 4.0, 8.0):
        for ty in (mezz_y, 18.6):
            p0 = (tx, ty, facade_z)
            p1 = (tx, ty, rear_z)
            element_endpoints.append({"gid": next_gid, "role": "ring_beam", "p0": list(p0), "p1": list(p1)})
            next_gid = _add_spec_rod(
                acc,
                beam_specs,
                p0,
                p1,
                ds=ds,
                gid=next_gid,
                name=f"tie_x{tx:+.0f}_y{ty:.1f}",
                role="ring_beam",
                radius=0.11,
            )

    # 4. 2nd-Floor Mezzanine Slab Orthogonal Rebar Mesh (y = 12.3 m)
    for mz in (-25.0, -23.0, -21.2):
        p0 = (-11.6, mezz_y, mz)
        p1 = (11.6, mezz_y, mz)
        element_endpoints.append({"gid": next_gid, "role": "slab_rebar", "p0": list(p0), "p1": list(p1)})
        next_gid = _add_spec_rod(
            acc,
            beam_specs,
            p0,
            p1,
            ds=0.35,
            gid=next_gid,
            name=f"mezz_xbar_z{mz:.1f}",
            role="slab_rebar",
            radius=0.055,
        )
    for mx in (-8.0, -4.0, 0.0, 4.0, 8.0):
        p0 = (mx, mezz_y, rear_z + 0.3)
        p1 = (mx, mezz_y, facade_z - 0.3)
        element_endpoints.append({"gid": next_gid, "role": "slab_rebar", "p0": list(p0), "p1": list(p1)})
        next_gid = _add_spec_rod(
            acc,
            beam_specs,
            p0,
            p1,
            ds=0.35,
            gid=next_gid,
            name=f"mezz_zbar_x{mx:+.0f}",
            role="slab_rebar",
            radius=0.055,
        )

    # 5. Front & Rear Roof Warren Steel Trusses (y_bot = 18.6, y_top = 20.4)
    y_bot, y_top = 18.6, 20.4
    for z_tag, tz in (("front", facade_z), ("rear", rear_z)):
        for y_tag, ty in (("bot", y_bot), ("top", y_top)):
            p0 = (-12.0, ty, tz)
            p1 = (12.0, ty, tz)
            element_endpoints.append({"gid": next_gid, "role": "truss_chord", "p0": list(p0), "p1": list(p1)})
            next_gid = _add_spec_rod(
                acc,
                beam_specs,
                p0,
                p1,
                ds=ds,
                gid=next_gid,
                name=f"truss_{z_tag}_{y_tag}",
                role="truss_chord",
                radius=0.12,
            )

        xs_nodes = [-12.0, -8.0, -4.0, 0.0, 4.0, 8.0, 12.0]
        for k in range(len(xs_nodes) - 1):
            x0, x1 = xs_nodes[k], xs_nodes[k + 1]
            y0, y1 = (y_bot, y_top) if k % 2 == 0 else (y_top, y_bot)
            p0 = (x0, y0, tz)
            p1 = (x1, y1, tz)
            element_endpoints.append({"gid": next_gid, "role": "truss_diag", "p0": list(p0), "p1": list(p1)})
            next_gid = _add_spec_rod(
                acc,
                beam_specs,
                p0,
                p1,
                ds=ds,
                gid=next_gid,
                name=f"truss_{z_tag}_diag_{k}",
                role="truss_diag",
                radius=0.085,
            )

    # 6. Concrete Pier Covers, Spandrel Beam, 2nd-Floor Mezzanine Slab & Overhead Roof Slab (MAT_CONCRETE)
    ds_c = 0.34
    vol_c = ds_c ** 3
    concrete_gid_base = 5000

    for p_idx, (cx, ch) in enumerate(((-11.0, pier_h), (-4.0, 12.2), (0.0, 12.2), (4.0, 12.2), (11.0, pier_h))):
        ys_c = np.arange(0.30, ch - 0.15, ds_c)
        offs = np.array([-0.54, 0.0, 0.54], dtype=np.float32) if abs(cx) < 8.0 else np.array([-0.58, -0.30, 0.0, 0.30, 0.58], dtype=np.float32)
        for wy in ys_c:
            for ox in offs:
                for oz in offs:
                    if abs(ox) >= 0.45 or abs(oz) >= 0.45:
                        acc.add_point((cx + float(ox), float(wy), facade_z + float(oz)), MAT_CONCRETE, vol_c, 0, concrete_gid_base + p_idx, -1)

    # Spandrel concrete beam at y = 8.2m
    for wx in np.arange(-7.6, 7.65, ds_c):
        for wy in (8.05, 8.38):
            for wz in (facade_z - 0.18, facade_z + 0.18):
                acc.add_point((float(wx), float(wy), float(wz)), MAT_CONCRETE, vol_c, 0, concrete_gid_base + 8, -1)

    # 2nd-floor mezzanine concrete slab (y = 12.3m)
    ds_slab = 0.48
    vol_slab = ds_slab ** 3
    for wx in np.arange(-10.5, 10.55, ds_slab):
        for wz in np.arange(rear_z + 0.4, facade_z - 0.2, ds_slab):
            acc.add_point((float(wx), mezz_y, float(wz)), MAT_CONCRETE, vol_slab, 0, concrete_gid_base + 12, -1)

    # Overhead concrete roof slab & front fascia beam (y = 20.4m)
    for wx in np.arange(-11.2, 11.25, ds_slab):
        for wz in np.arange(rear_z + 0.2, facade_z + 0.3, ds_slab):
            acc.add_point((float(wx), 20.4, float(wz)), MAT_CONCRETE, vol_slab, 0, concrete_gid_base + 15, -1)
    for wx in np.arange(-11.2, 11.25, ds_c):
        for wy in (19.6, 20.1, 20.6):
            acc.add_point((float(wx), float(wy), facade_z + 0.25), MAT_CONCRETE, vol_c, 0, concrete_gid_base + 16, -1)

    arrays = acc.to_arrays()
    pos_arr = arrays["positions"]

    # Boundary Conditions: Pin ONLY ground foundations & outer overhead roof/mezzanine brackets!
    # Never pin column shafts in the 747 wing/engine height zone (y in [0.75, 11.8]) so outer
    # columns x=+/-11,+/-12 physically bend, shear, and snap under engine/wing impact!
    pin_arr = np.zeros(len(pos_arr), dtype=np.int32)
    is_foundation = pos_arr[:, 1] <= 0.75
    is_outer_roof_anchor = (np.abs(pos_arr[:, 0]) >= 11.35) & (pos_arr[:, 1] >= 18.2)
    is_outer_mezz_anchor = (np.abs(pos_arr[:, 0]) >= 11.35) & (pos_arr[:, 1] >= 11.8) & (pos_arr[:, 1] <= 12.8)
    is_rear_roof_anchor = (pos_arr[:, 2] <= rear_z + 0.35) & (pos_arr[:, 1] >= 18.2) & (np.abs(pos_arr[:, 0]) >= 7.6)
    is_rear_mezz_anchor = (
        (pos_arr[:, 2] <= rear_z + 0.35)
        & (pos_arr[:, 1] >= 11.8)
        & (pos_arr[:, 1] <= 12.8)
        & (np.abs(pos_arr[:, 0]) >= 7.6)
    )
    pin_arr[
        is_foundation | is_outer_roof_anchor | is_outer_mezz_anchor | is_rear_roof_anchor | is_rear_mezz_anchor
    ] = 1
    arrays["pinned"] = pin_arr

    return {
        "domain_min": (-15.0, -1.0, -34.0),
        "domain_max": (15.0, 23.0, -10.0),
        "dx": dx,
        "beam_specs": beam_specs,
        "element_endpoints": element_endpoints,
        **arrays,
    }
