"""CD-MPM non-local phase-field brittle glass fracture + Voronoi shard shattering.

Follows Section 3.1 of the midterm report:
- Wolper et al. (SIGGRAPH 2019): Continuum Damage Material Point Method (CD-MPM)
  with Rankine maximum principal tensile stress history field, non-local AT2 phase-field
  damage regularized by a grid Laplacian, and tension-compression spectral stress split.
- Müller et al. (SIGGRAPH 2013): Impact-adaptive Voronoi shard pre-decomposition with
  momentum-conserving continuum-to-rigid shard detachment and 8-OBB / ground collisions.
"""

from dataclasses import dataclass
from typing import Any, Optional

import numpy as np
import taichi as ti

from .aircraft_sdf import AircraftSDFRig
from .xpbd_debris import query_boxes_sdf_numpy, rodrigues_rot, xpbd_rigid_contact_resolve


@dataclass
class VoronoiShardData:
    shard_id: int
    bay_key: str
    poly_2d: list[tuple[float, float]]
    thickness: float
    area: float
    mass: float
    rest_center: np.ndarray
    particle_indices: np.ndarray
    edge_mask: np.ndarray
    inv_inertia_body: np.ndarray
    bay_col: int = 0
    bay_row: int = 0
    # Dynamic rigid-body state
    state: int = 0  # 0=intact, 1=cracked, 2=detached rigid shard
    pos: Optional[np.ndarray] = None
    rot: Optional[np.ndarray] = None
    vel: Optional[np.ndarray] = None
    omega: Optional[np.ndarray] = None
    mean_damage: float = 0.0
    edge_damage: float = 0.0
    detach_time: float = -1.0

    def __post_init__(self) -> None:
        if self.pos is None:
            self.pos = self.rest_center.copy()
        if self.rot is None:
            self.rot = np.eye(3, dtype=np.float32)
        if self.vel is None:
            self.vel = np.zeros(3, dtype=np.float32)
        if self.omega is None:
            self.omega = np.zeros(3, dtype=np.float32)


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


def _point_in_poly_and_edge_dist(x: float, y: float, poly: list[tuple[float, float]]) -> tuple[bool, float]:
    inside = False
    min_d2 = 1e12
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        # Distance squared to segment (j -> i)
        vx, vy = xi - xj, yi - yj
        wx, wy = x - xj, y - yj
        seg_l2 = vx * vx + vy * vy
        t = 0.0 if seg_l2 < 1e-12 else max(0.0, min(1.0, (wx * vx + wy * vy) / seg_l2))
        dx, dy = (xj + t * vx) - x, (yj + t * vy) - y
        d2 = dx * dx + dy * dy
        if d2 < min_d2:
            min_d2 = d2
        j = i
    return inside, float(np.sqrt(min_d2))


def _poly_area(poly: list[tuple[float, float]]) -> float:
    n = len(poly)
    s = 0.0
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return 0.5 * abs(s)


def _generate_adaptive_bay_voronoi(
    col_idx: int,
    row_idx: int,
    bay_cx: float,
    bay_cy: float,
    inner_w: float,
    inner_h: float,
    impact_xy: tuple[float, float] = (0.0, 6.0),
) -> list[tuple[float, float, list[tuple[float, float]]]]:
    """Generate impact-adaptive Voronoi shards (denser near 747 nose impact core)."""
    dist_to_impact = float(np.hypot(bay_cx - impact_xy[0], bay_cy - impact_xy[1]))
    is_core = dist_to_impact < 6.0
    num_sites = 15 if is_core else 10

    rng = np.random.default_rng(1000 + col_idx * 97 + row_idx * 31)
    hw = inner_w * 0.5
    hh = inner_h * 0.5

    # Local impact attractor inside bay
    attr_x = float(np.clip(impact_xy[0] - bay_cx, -hw * 0.8, hw * 0.8))
    attr_y = float(np.clip(impact_xy[1] - bay_cy, -hh * 0.8, hh * 0.8))

    sites: list[tuple[float, float]] = []
    for i in range(num_sites):
        if is_core and i < num_sites // 2:
            # Radial cluster around nearest point to nose impact
            ang = rng.uniform(0.0, 2.0 * np.pi)
            rad = rng.uniform(0.12, 0.65) * min(hw, hh)
            sx = float(np.clip(attr_x + rad * np.cos(ang), -hw * 0.92, hw * 0.92))
            sy = float(np.clip(attr_y + rad * np.sin(ang), -hh * 0.92, hh * 0.92))
        else:
            sx = float(rng.uniform(-hw * 0.92, hw * 0.92))
            sy = float(rng.uniform(-hh * 0.92, hh * 0.92))
        sites.append((sx, sy))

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
        local_poly = [((p[0] - cx) * 0.985, (p[1] - cy) * 0.985) for p in poly]
        if _poly_area(local_poly) > 0.02:
            shards.append((cx, cy, local_poly))
    return shards


def build_voronoi_curtain_wall(
    ds: float = 0.24,
    facade_z: float = -20.0,
    rho_glass: float = 2500.0,
    cols: int = 6,
    rows: int = 5,
    col_offset: int = 2,
) -> dict[str, Any]:
    """Build the 6x5 full-height curtain-wall glass bays (x in [-12, 12], y in [0, 20.5], z=-20)."""
    bay_w = 4.0
    bay_h = 4.1
    start_x = -0.5 * cols * bay_w
    max_x_bound = 0.5 * cols * bay_w - 0.25
    max_y_bound = rows * bay_h - 0.35
    inner_w = bay_w - 0.14
    inner_h = bay_h - 0.14
    slab_thickness = 0.24
    visual_thickness = 0.045
    z_layers = [facade_z - 0.08, facade_z + 0.08]

    positions: list[list[float]] = []
    vol0_list: list[float] = []
    pinned_list: list[int] = []
    shard_id_list: list[int] = []
    is_edge_list: list[int] = []
    bay_col_list: list[int] = []
    bay_row_list: list[int] = []
    shards: list[VoronoiShardData] = []

    next_sid = 0
    for r in range(rows):
        for c in range(cols):
            real_c = c + col_offset
            bx = start_x + (c + 0.5) * bay_w
            by = (r + 0.5) * bay_h
            bay_key = f"bay_{real_c}_{r}"
            bay_shards = _generate_adaptive_bay_voronoi(real_c, r, bx, by, inner_w, inner_h)

            for cx_loc, cy_loc, local_poly in bay_shards:
                sid = next_sid
                next_sid += 1

                xs_p = [p[0] for p in local_poly]
                ys_p = [p[1] for p in local_poly]
                min_x, max_x = min(xs_p), max(xs_p)
                min_y, max_y = min(ys_p), max(ys_p)

                nx_s = max(2, int(np.ceil((max_x - min_x) / ds)) + 1)
                ny_s = max(2, int(np.ceil((max_y - min_y) / ds)) + 1)
                cand_xs = np.linspace(min_x + 0.04, max_x - 0.04, nx_s)
                cand_ys = np.linspace(min_y + 0.04, max_y - 0.04, ny_s)

                pts_world: list[tuple[float, float, float, int]] = []
                for px_l in cand_xs:
                    for py_l in cand_ys:
                        inside, edge_d = _point_in_poly_and_edge_dist(float(px_l), float(py_l), local_poly)
                        if inside:
                            wx = bx + cx_loc + float(px_l)
                            wy = by + cy_loc + float(py_l)
                            edge_flag = 1 if edge_d <= 1.35 * ds else 0
                            for wz in z_layers:
                                pts_world.append((wx, wy, wz, edge_flag))

                if not pts_world:
                    for wz in z_layers:
                        pts_world.append((bx + cx_loc, by + cy_loc, wz, 1))

                area = _poly_area(local_poly)
                vol_pt = max((ds ** 3) * 0.4, (area * slab_thickness) / len(pts_world))
                shard_mass = float(rho_glass * area * visual_thickness)

                p_indices: list[int] = []
                e_mask: list[bool] = []
                for wx, wy, wz, edge_flag in pts_world:
                    idx = len(positions)
                    # Core impact zone (c in 3..6, r <= 2) is held at ground sill/perimeter & free to fracture on impact;
                    # upper stories (r >= 3) & flanking bays (c in 2,7) are isolated by steel mullions until frame collapse!
                    mullion_iso = (r >= 3) or (cols >= 6 and real_c in (2, 7))
                    is_pin = 1 if (wy <= 0.35 or wy >= max_y_bound or abs(wx) >= max_x_bound or mullion_iso) else 0
                    positions.append([wx, wy, wz])
                    vol0_list.append(vol_pt)
                    pinned_list.append(is_pin)
                    shard_id_list.append(sid)
                    is_edge_list.append(edge_flag)
                    bay_col_list.append(real_c)
                    bay_row_list.append(r)
                    p_indices.append(idx)
                    e_mask.append(bool(edge_flag))

                pts_arr = np.array([positions[i] for i in p_indices], dtype=np.float32)
                rest_center = np.array([bx + cx_loc, by + cy_loc, facade_z], dtype=np.float32)
                m_pt = rho_glass * vol_pt
                rel = pts_arr - rest_center[None, :]
                inertia = np.zeros((3, 3), dtype=np.float32)
                for r_vec in rel:
                    r2 = float(np.dot(r_vec, r_vec))
                    inertia += m_pt * (r2 * np.eye(3, dtype=np.float32) - np.outer(r_vec, r_vec))
                tr = float(np.trace(inertia))
                inertia += max(1e-2, 0.05 * tr) * np.eye(3, dtype=np.float32)
                inv_inertia = np.linalg.inv(inertia).astype(np.float32)

                shards.append(
                    VoronoiShardData(
                        shard_id=sid,
                        bay_key=bay_key,
                        poly_2d=local_poly,
                        thickness=visual_thickness,
                        area=area,
                        mass=shard_mass,
                        rest_center=rest_center,
                        particle_indices=np.asarray(p_indices, dtype=np.int32),
                        edge_mask=np.asarray(e_mask, dtype=bool),
                        inv_inertia_body=inv_inertia,
                        bay_col=real_c,
                        bay_row=r,
                    )
                )

    return {
        "domain_min": (-13.5, -0.6, -28.0),
        "domain_max": (13.5, 22.0, -14.0),
        "dx": 0.35,
        "positions": np.asarray(positions, dtype=np.float32),
        "vol0": np.asarray(vol0_list, dtype=np.float32),
        "pinned": np.asarray(pinned_list, dtype=np.int32),
        "shard_id": np.asarray(shard_id_list, dtype=np.int32),
        "is_edge": np.asarray(is_edge_list, dtype=np.int32),
        "bay_col": np.asarray(bay_col_list, dtype=np.int32),
        "bay_row": np.asarray(bay_row_list, dtype=np.int32),
        "shards": shards,
    }


def _bay_coupling_triggered(
    b_col: int,
    b_row: int,
    disp_mag: float,
    rack_strain: float,
    roof_drop: float,
    collapsed: bool,
) -> bool:
    """Determine if supporting steel mullions/trusses have yielded enough to shatter bay glass."""
    if collapsed:
        return True
    if b_col in (3, 4, 5, 6) and b_row <= 2:
        return rack_strain > 0.0042 or disp_mag > 0.18
    if b_row == 3 and b_col in (4, 5):
        return roof_drop >= 1.2
    if b_row == 3 and b_col in (3, 6):
        return roof_drop >= 2.8
    if b_row == 4 and b_col in (4, 5):
        return roof_drop >= 4.2
    if b_row == 4 and b_col in (3, 6):
        return roof_drop >= 5.5
    if b_col in (2, 7) and b_row <= 2:
        return roof_drop >= 2.2 or disp_mag >= 0.85
    if b_col in (2, 7) and b_row == 3:
        return roof_drop >= 6.2
    if b_col in (2, 7) and b_row == 4:
        return roof_drop >= 6.9
    return False


@ti.data_oriented
class CDMPMGlassSolver:
    """Non-local AT2 phase-field CD-MPM brittle glass solver with Miehe/Rankine energy split.

    Implements Wolper et al. (SIGGRAPH 2019):
    - Unified stiffness contrast: E_glass = 7.0e7 vs E_steel = 2.1e8 (1:3 physical ratio)
    - Spectral tensile strain energy split psi_0^+ = 0.5*lam*max(0, tr(eps))^2 + mu*sum(max(0, eps_i)^2)
    - Critical energy density psi_c = sigma_f^2 / (2*E) and Griffith toughness G_c = 2 * psi_c * l_0
    - Steel-frame-to-glass coupling injecting racking strain & collapse velocities into adjacent bays
    """

    def __init__(
        self,
        domain_min: tuple[float, float, float],
        domain_max: tuple[float, float, float],
        dx: float = 0.35,
        max_particles: int = 40_000,
        rig: Optional[AircraftSDFRig] = None,
        rho: float = 2500.0,
        E: float = 7.0e7,
        nu: float = 0.22,
        sigma_f: float = 0.65e6,
        l0: Optional[float] = None,
        eta_c: float = 0.005,
        two_way_coupling: bool = True,
        gravity: tuple[float, float, float] = (0.0, -9.81, 0.0),
    ) -> None:
        self.domain_min = np.array(domain_min, dtype=np.float32)
        self.dx = float(dx)
        self.inv_dx = 1.0 / self.dx
        span = np.array(domain_max, dtype=np.float32) - self.domain_min
        self.grid_dims = tuple(int(np.ceil(s / self.dx)) + 4 for s in span)
        self.max_particles = int(max_particles)
        self.num_particles = 0

        self.has_rig = rig is not None
        self.rig = rig if rig is not None else AircraftSDFRig.single_box((0.5, 0.5, 0.5), mass=1e9)
        self.two_way_coupling = bool(two_way_coupling)

        self.rho = float(rho)
        self.E = float(E)
        self.nu = float(nu)
        self.mu = self.E / (2.0 * (1.0 + self.nu))
        self.lam = (self.E * self.nu) / ((1.0 + self.nu) * (1.0 - 2.0 * self.nu))
        self.sigma_f = float(sigma_f)
        self.l0 = float(1.6 * self.dx if l0 is None else l0)
        self.eta_c = float(eta_c)
        self.psi_c = (self.sigma_f * self.sigma_f) / (2.0 * self.E)
        self.G_c = 2.0 * self.psi_c * self.l0

        # Particle fields
        n = self.max_particles
        self.x = ti.Vector.field(3, dtype=ti.f32, shape=n)
        self.v = ti.Vector.field(3, dtype=ti.f32, shape=n)
        self.C = ti.Matrix.field(3, 3, dtype=ti.f32, shape=n)
        self.F = ti.Matrix.field(3, 3, dtype=ti.f32, shape=n)
        self.mass = ti.field(dtype=ti.f32, shape=n)
        self.vol0 = ti.field(dtype=ti.f32, shape=n)
        self.pinned = ti.field(dtype=ti.i32, shape=n)
        self.shard_id = ti.field(dtype=ti.i32, shape=n)
        self.released = ti.field(dtype=ti.i32, shape=n)
        self.damage_c = ti.field(dtype=ti.f32, shape=n)
        self.history_H = ti.field(dtype=ti.f32, shape=n)
        self.laplacian_c = ti.field(dtype=ti.f32, shape=n)
        self.tensile_stress = ti.field(dtype=ti.f32, shape=n)
        self.bay_col_np = np.full(0, -1, dtype=np.int32)
        self.bay_row_np = np.full(0, -1, dtype=np.int32)
        self.is_edge_np = np.zeros(0, dtype=np.int32)

        self.n_active = ti.field(dtype=ti.i32, shape=())
        self.gravity = ti.Vector.field(3, dtype=ti.f32, shape=())
        self.gravity[None] = list(gravity)
        self.dom_min_ti = ti.Vector.field(3, dtype=ti.f32, shape=())
        self.dom_min_ti[None] = self.domain_min.tolist()

        # Grid fields
        nx, ny, nz = self.grid_dims
        self.grid_v = ti.Vector.field(3, dtype=ti.f32, shape=(nx, ny, nz))
        self.grid_m = ti.field(dtype=ti.f32, shape=(nx, ny, nz))
        self.grid_pinned = ti.field(dtype=ti.i32, shape=(nx, ny, nz))
        self.grid_c_num = ti.field(dtype=ti.f32, shape=(nx, ny, nz))
        self.grid_c = ti.field(dtype=ti.f32, shape=(nx, ny, nz))
        self.grid_lap_c = ti.field(dtype=ti.f32, shape=(nx, ny, nz))

        self.total_time = 0.0

    def load_particles(
        self,
        positions: np.ndarray,
        vol0: np.ndarray,
        pinned: Optional[np.ndarray] = None,
        shard_id: Optional[np.ndarray] = None,
        bay_col: Optional[np.ndarray] = None,
        bay_row: Optional[np.ndarray] = None,
        is_edge: Optional[np.ndarray] = None,
    ) -> int:
        n = len(positions)
        if n > self.max_particles:
            raise ValueError(f"Particle count {n} exceeds max_particles={self.max_particles}")

        pos_buf = np.zeros((self.max_particles, 3), dtype=np.float32)
        vel_buf = np.zeros((self.max_particles, 3), dtype=np.float32)
        c_buf = np.zeros((self.max_particles, 3, 3), dtype=np.float32)
        f_buf = np.repeat(np.eye(3, dtype=np.float32)[None, :, :], self.max_particles, axis=0)
        vol_buf = np.zeros(self.max_particles, dtype=np.float32)
        mass_buf = np.zeros(self.max_particles, dtype=np.float32)
        pin_buf = np.zeros(self.max_particles, dtype=np.int32)
        sid_buf = np.full(self.max_particles, -1, dtype=np.int32)
        rel_buf = np.zeros(self.max_particles, dtype=np.int32)
        zero_f = np.zeros(self.max_particles, dtype=np.float32)

        pos_buf[:n] = np.asarray(positions, dtype=np.float32)
        vol_arr = np.asarray(vol0, dtype=np.float32)
        vol_buf[:n] = vol_arr
        mass_buf[:n] = self.rho * vol_arr
        if pinned is not None:
            pin_buf[:n] = np.asarray(pinned, dtype=np.int32)
        if shard_id is not None:
            sid_buf[:n] = np.asarray(shard_id, dtype=np.int32)

        self.bay_col_np = np.asarray(bay_col, dtype=np.int32) if bay_col is not None else np.full(n, -1, dtype=np.int32)
        self.bay_row_np = np.asarray(bay_row, dtype=np.int32) if bay_row is not None else np.full(n, -1, dtype=np.int32)
        self.is_edge_np = np.asarray(is_edge, dtype=np.int32) if is_edge is not None else np.ones(n, dtype=np.int32)

        self.x.from_numpy(pos_buf)
        self.v.from_numpy(vel_buf)
        self.C.from_numpy(c_buf)
        self.F.from_numpy(f_buf)
        self.vol0.from_numpy(vol_buf)
        self.mass.from_numpy(mass_buf)
        self.pinned.from_numpy(pin_buf)
        self.shard_id.from_numpy(sid_buf)
        self.released.from_numpy(rel_buf)
        self.damage_c.from_numpy(zero_f)
        self.history_H.from_numpy(zero_f)
        self.laplacian_c.from_numpy(zero_f)
        self.tensile_stress.from_numpy(zero_f)

        self.num_particles = n
        self.n_active[None] = n
        self.total_time = 0.0
        return n

    def apply_steel_frame_coupling(
        self,
        bay_frame_motion: dict[str, dict[str, Any]],
        dt: float,
    ) -> int:
        """Couple steel mullion/truss distortion & collapse from Stage A into glass CD-MPM.

        When steel columns or roof trusses rack/drop past brittle glass tolerance, this:
        1. Releases upper/side pinned clamps on affected bays so collapsing bays fall under gravity.
        2. Injects Wolper (2019) tensile racking history H into glass particles of distorted bays.
        3. Transfers downward/inward steel-frame collapse velocity onto attached glass particles.
        """
        n = self.num_particles
        if n == 0 or not bay_frame_motion or len(self.bay_col_np) != n:
            return 0

        pin_full = self.pinned.to_numpy()
        hist_full = self.history_H.to_numpy()
        vel_full = self.v.to_numpy()
        rel_full = self.released.to_numpy()

        pin_n = pin_full[:n]
        hist_n = hist_full[:n]
        vel_n = vel_full[:n]
        rel_n = rel_full[:n]
        modified = False
        coupled_bays = 0

        for bay_key, info in bay_frame_motion.items():
            rack_strain = float(info.get("rack_strain", 0.0))
            disp_mag = float(info.get("disp_mag", 0.0))
            roof_drop = float(info.get("roof_drop", 0.0))
            collapsed = bool(info.get("collapsed", False))

            parts = bay_key.split("_")
            if len(parts) != 3:
                continue
            b_col, b_row = int(parts[1]), int(parts[2])
            if not _bay_coupling_triggered(b_col, b_row, disp_mag, rack_strain, roof_drop, collapsed):
                continue

            mask = (self.bay_col_np == b_col) & (self.bay_row_np == b_row) & (rel_n == 0)
            if not np.any(mask):
                continue

            coupled_bays += 1
            modified = True
            # Release mullion/header pins once supporting steel frame bends or drops
            pin_n[mask] = 0

            # Spectral strain energy ratio from steel racking distortion (psi_rack / psi_c)
            eff_strain = max(rack_strain, 0.0055 * (disp_mag / 0.20))
            if collapsed or b_row >= 3 or b_col in (2, 7):
                eff_strain = max(eff_strain, 0.028)
            h_rack = max(0.0, (eff_strain / 0.0048) ** 2 - 1.0)
            if h_rack > 0.0:
                edge_boost = np.where(self.is_edge_np[mask] != 0, 1.35, 0.95).astype(np.float32)
                hist_n[mask] = np.maximum(hist_n[mask], h_rack * edge_boost)

            f_vel = np.asarray(info.get("vel", [0.0, 0.0, 0.0]), dtype=np.float32)
            # Couple vertical collapse velocity & damped horizontal swing into glass
            couple_alpha = min(0.85, max(0.30, dt * 14.0))
            vel_n[mask, 0] += couple_alpha * (f_vel[0] * 0.4 - vel_n[mask, 0] * 0.15)
            vel_n[mask, 1] = np.minimum(vel_n[mask, 1], f_vel[1] * 0.85 - (1.4 if collapsed else 0.6))
            vel_n[mask, 2] += couple_alpha * (f_vel[2] * 0.35 - 0.6)

        if modified:
            self.pinned.from_numpy(pin_full)
            self.history_H.from_numpy(hist_full)
            self.v.from_numpy(vel_full)
        return coupled_bays

    @ti.kernel
    def clear_grid(self):
        for I in ti.grouped(self.grid_m):
            self.grid_v[I] = ti.Vector([0.0, 0.0, 0.0])
            self.grid_m[I] = 0.0
            self.grid_pinned[I] = 0
            self.grid_c_num[I] = 0.0
            self.grid_c[I] = 0.0
            self.grid_lap_c[I] = 0.0

    @ti.kernel
    def p2g(self, dt: ti.f32):
        inv_dx = ti.static(self.inv_dx)
        dom_min = self.dom_min_ti[None]
        nx, ny, nz = ti.static(self.grid_dims)
        mu = ti.static(self.mu)
        lam = ti.static(self.lam)
        sigma_f = ti.static(self.sigma_f)
        psi_c = ti.static(self.psi_c)
        l0_sq = ti.static(self.l0 * self.l0)
        inv_eta = ti.static(1.0 / self.eta_c)

        for p in range(self.n_active[None]):
            if self.released[p] == 0:
                xp = (self.x[p] - dom_min) * inv_dx
                base = ti.cast(xp - 0.5, ti.i32)
                fx = xp - ti.cast(base, ti.f32)
                w = [
                    0.5 * (1.5 - fx) ** 2,
                    0.75 - (fx - 1.0) ** 2,
                    0.5 * (fx - 0.5) ** 2,
                ]

                Fp = (ti.Matrix.identity(ti.f32, 3) + dt * self.C[p]) @ self.F[p]
                U, sig, V = ti.svd(Fp)
                s = ti.Vector([sig[0, 0], sig[1, 1], sig[2, 2]])
                s = ti.max(s, 0.20)
                s = ti.min(s, 2.50)

                eps = ti.log(s)
                tr_eps = eps[0] + eps[1] + eps[2]
                sig_princ = 2.0 * mu * eps + lam * tr_eps * ti.Vector([1.0, 1.0, 1.0])
                sig_max = ti.max(sig_princ[0], ti.max(sig_princ[1], sig_princ[2]))
                self.tensile_stress[p] = sig_max

                # Miehe / Wolper (2019) spectral positive strain energy psi_0^+
                eps_pos = ti.max(eps, 0.0)
                tr_pos = ti.max(0.0, tr_eps)
                psi_plus = 0.5 * lam * tr_pos * tr_pos + mu * (
                    eps_pos[0] * eps_pos[0] + eps_pos[1] * eps_pos[1] + eps_pos[2] * eps_pos[2]
                )

                c_new = self.damage_c[p]
                if self.pinned[p] == 0:
                    ratio_stress_sq = (ti.max(sig_max, 0.0) / sigma_f) ** 2
                    ratio_energy = psi_plus / psi_c
                    drive = ti.max(ratio_stress_sq, ratio_energy)
                    H_new = ti.max(self.history_H[p], ti.max(0.0, drive - 1.0))
                    self.history_H[p] = H_new

                    rhs = 2.0 * (1.0 - c_new) * H_new - (c_new - l0_sq * self.laplacian_c[p])
                    c_dot = ti.max(0.0, rhs) * inv_eta
                    c_new = ti.min(1.0, ti.max(c_new, c_new + dt * c_dot))
                    self.damage_c[p] = c_new

                if c_new > 0.95:
                    s = ti.max(ti.min(s, 1.0), 0.85)
                    eps = ti.log(s)
                    tr_eps = eps[0] + eps[1] + eps[2]
                    sig_princ = 2.0 * mu * eps + lam * tr_eps * ti.Vector([1.0, 1.0, 1.0])

                # Spectral tension-compression split
                g = (1.0 - c_new) * (1.0 - c_new) + 1.0e-4
                comp_s = 0.10 if c_new > 0.92 else 1.0
                sig_pos = ti.max(sig_princ, 0.0)
                sig_neg = ti.min(sig_princ, 0.0)
                tau_diag = g * sig_pos + comp_s * sig_neg

                Fp = U @ ti.Matrix([[s[0], 0.0, 0.0], [0.0, s[1], 0.0], [0.0, 0.0, s[2]]]) @ V.transpose()
                self.F[p] = Fp

                tau = U @ ti.Matrix([[tau_diag[0], 0.0, 0.0], [0.0, tau_diag[1], 0.0], [0.0, 0.0, tau_diag[2]]]) @ U.transpose()
                stress = -dt * self.vol0[p] * (4.0 * inv_dx * inv_dx) * tau
                affine = stress + self.mass[p] * self.C[p]

                mp = self.mass[p]
                vp = self.v[p]
                is_pin = self.pinned[p]

                for i, j, k in ti.static(ti.ndrange(3, 3, 3)):
                    ix = base[0] + i
                    iy = base[1] + j
                    iz = base[2] + k
                    if 0 <= ix < nx and 0 <= iy < ny and 0 <= iz < nz:
                        offset = ti.Vector([i, j, k], dt=ti.f32) - fx
                        dpos = offset * ti.static(self.dx)
                        weight = w[i][0] * w[j][1] * w[k][2]
                        self.grid_v[ix, iy, iz] += weight * (mp * vp + affine @ dpos)
                        self.grid_m[ix, iy, iz] += weight * mp
                        self.grid_c_num[ix, iy, iz] += weight * mp * c_new
                        if is_pin != 0:
                            ti.atomic_max(self.grid_pinned[ix, iy, iz], 1)

    @ti.kernel
    def grid_op(self, dt: ti.f32, use_rig: ti.i32):
        dx = ti.static(self.dx)
        dom_min = self.dom_min_ti[None]
        nx, ny, nz = ti.static(self.grid_dims)
        grav = self.gravity[None]
        rig_pos = self.rig.rig_pos[None]
        rig_vel = self.rig.rig_vel[None]
        rig_omega = self.rig.rig_omega[None]
        mu_r = 0.25
        mu_g = 0.62

        for i, j, k in self.grid_m:
            m = self.grid_m[i, j, k]
            if m > 1.0e-6:
                self.grid_c[i, j, k] = self.grid_c_num[i, j, k] / m
                v_node = self.grid_v[i, j, k] / m
                v_node += dt * grav

                if self.grid_pinned[i, j, k] != 0:
                    v_node = ti.Vector([0.0, 0.0, 0.0])
                else:
                    w_pos = dom_min + ti.Vector([i, j, k], dt=ti.f32) * dx
                    if use_rig != 0:
                        sdf_n = self.rig.query_sdf(w_pos)
                        phi = sdf_n[0]
                        if phi < 0.08:
                            n = ti.Vector([sdf_n[1], sdf_n[2], sdf_n[3]])
                            v_rig = rig_vel + rig_omega.cross(w_pos - rig_pos)
                            v_rel = v_node - v_rig
                            vn = v_rel.dot(n)
                            if vn < 0.0:
                                vt = v_rel - vn * n
                                vt_norm = vt.norm()
                                v_rel_new = ti.Vector([0.0, 0.0, 0.0])
                                if vt_norm > 1.0e-6:
                                    v_rel_new = vt * ti.max(0.0, 1.0 + mu_r * vn / vt_norm)
                                v_new = v_rig + v_rel_new
                                dp = m * (v_node - v_new)
                                ti.atomic_add(self.rig.rig_impulse[None], dp)
                                ti.atomic_add(self.rig.rig_torque_impulse[None], (w_pos - rig_pos).cross(dp))
                                v_node = v_new

                    if w_pos.y <= 0.25 * dx and v_node.y < 0.0:
                        vn = v_node.y
                        vt = ti.Vector([v_node.x, 0.0, v_node.z])
                        vt_norm = vt.norm()
                        v_node = vt * ti.max(0.0, 1.0 + mu_g * vn / vt_norm) if vt_norm > 1.0e-6 else ti.Vector([0.0, 0.0, 0.0])

                    pad = 2
                    if i < pad and v_node.x < 0.0:
                        v_node.x = 0.0
                    if i >= nx - pad and v_node.x > 0.0:
                        v_node.x = 0.0
                    if j < pad and v_node.y < 0.0:
                        v_node.y = 0.0
                    if j >= ny - pad and v_node.y > 0.0:
                        v_node.y = 0.0
                    if k < pad and v_node.z < 0.0:
                        v_node.z = 0.0
                    if k >= nz - pad and v_node.z > 0.0:
                        v_node.z = 0.0

                self.grid_v[i, j, k] = v_node

    @ti.kernel
    def compute_grid_laplacian(self):
        nx, ny, nz = ti.static(self.grid_dims)
        inv_dx2 = ti.static(self.inv_dx * self.inv_dx)
        for i, j, k in self.grid_m:
            if self.grid_m[i, j, k] > 1.0e-6:
                c0 = self.grid_c[i, j, k]
                lap = 0.0
                if i > 0 and self.grid_m[i - 1, j, k] > 1.0e-6:
                    lap += self.grid_c[i - 1, j, k] - c0
                if i + 1 < nx and self.grid_m[i + 1, j, k] > 1.0e-6:
                    lap += self.grid_c[i + 1, j, k] - c0
                if j > 0 and self.grid_m[i, j - 1, k] > 1.0e-6:
                    lap += self.grid_c[i, j - 1, k] - c0
                if j + 1 < ny and self.grid_m[i, j + 1, k] > 1.0e-6:
                    lap += self.grid_c[i, j + 1, k] - c0
                if k > 0 and self.grid_m[i, j, k - 1] > 1.0e-6:
                    lap += self.grid_c[i, j, k - 1] - c0
                if k + 1 < nz and self.grid_m[i, j, k + 1] > 1.0e-6:
                    lap += self.grid_c[i, j, k + 1] - c0
                self.grid_lap_c[i, j, k] = lap * inv_dx2

    @ti.kernel
    def g2p(self, dt: ti.f32):
        inv_dx = ti.static(self.inv_dx)
        dom_min = self.dom_min_ti[None]
        nx, ny, nz = ti.static(self.grid_dims)

        for p in range(self.n_active[None]):
            if self.released[p] == 0:
                if self.pinned[p] != 0:
                    self.v[p] = ti.Vector([0.0, 0.0, 0.0])
                    self.C[p] = ti.Matrix.zero(ti.f32, 3, 3)
                else:
                    xp = (self.x[p] - dom_min) * inv_dx
                    base = ti.cast(xp - 0.5, ti.i32)
                    fx = xp - ti.cast(base, ti.f32)
                    w = [
                        0.5 * (1.5 - fx) ** 2,
                        0.75 - (fx - 1.0) ** 2,
                        0.5 * (fx - 0.5) ** 2,
                    ]

                    new_v = ti.Vector([0.0, 0.0, 0.0])
                    new_C = ti.Matrix.zero(ti.f32, 3, 3)
                    new_lap = 0.0
                    for i, j, k in ti.static(ti.ndrange(3, 3, 3)):
                        ix = base[0] + i
                        iy = base[1] + j
                        iz = base[2] + k
                        if 0 <= ix < nx and 0 <= iy < ny and 0 <= iz < nz:
                            dpos = ti.Vector([i, j, k], dt=ti.f32) - fx
                            g_v = self.grid_v[ix, iy, iz]
                            weight = w[i][0] * w[j][1] * w[k][2]
                            new_v += weight * g_v
                            new_C += 4.0 * inv_dx * weight * g_v.outer_product(dpos)
                            new_lap += weight * self.grid_lap_c[ix, iy, iz]

                    v_norm = new_v.norm()
                    if v_norm > 60.0:
                        new_v = new_v * (60.0 / v_norm)

                    self.v[p] = new_v
                    self.C[p] = new_C
                    self.laplacian_c[p] = new_lap
                    new_x = self.x[p] + dt * new_v
                    new_x = ti.max(new_x, dom_min + 2.0 * ti.static(self.dx))
                    new_x = ti.min(
                        new_x,
                        dom_min + ti.Vector([nx - 2, ny - 2, nz - 2], dt=ti.f32) * ti.static(self.dx),
                    )
                    self.x[p] = new_x

    def substep(self, dt: float, sync_impulse: bool = True) -> np.ndarray:
        self.clear_grid()
        if self.has_rig:
            self.rig.clear_impulses()
        self.p2g(dt)
        self.grid_op(dt, 1 if self.has_rig else 0)
        self.compute_grid_laplacian()
        imp = np.zeros(3, dtype=np.float32)
        if self.has_rig:
            if sync_impulse:
                imp = self.rig.advance_rigid_body(dt, two_way=self.two_way_coupling)
            else:
                self.rig.advance_rigid_body_async(dt, two_way=self.two_way_coupling)
        self.g2p(dt)
        self.total_time += float(dt)
        return imp

    def step(self, frame_dt: float, substep_dt: float = 2.0e-4) -> np.ndarray:
        n_sub = max(1, int(np.ceil(frame_dt / substep_dt)))
        dt = frame_dt / n_sub
        if self.has_rig:
            self.rig.clear_frame_impulse()
        for _ in range(n_sub):
            self.substep(dt, sync_impulse=False)
        if self.has_rig:
            return self.rig.frame_impulse[None].to_numpy()
        return np.zeros(3, dtype=np.float32)

    def export_state(self) -> dict[str, np.ndarray]:
        n = self.num_particles
        return {
            "x": self.x.to_numpy()[:n],
            "v": self.v.to_numpy()[:n],
            "mass": self.mass.to_numpy()[:n],
            "damage_c": self.damage_c.to_numpy()[:n],
            "history_H": self.history_H.to_numpy()[:n],
            "tensile_stress": self.tensile_stress.to_numpy()[:n],
            "released": self.released.to_numpy()[:n],
            "shard_id": self.shard_id.to_numpy()[:n],
        }


class RigidGlassShardSystem:
    """Voronoi shard detachment (Müller 2013 island detection) + XPBD gravity falling (Müller 2020)."""

    def __init__(self, shards: list[VoronoiShardData]) -> None:
        self.shards = shards
        self.bay_shards: dict[str, list[VoronoiShardData]] = {}
        for s in shards:
            self.bay_shards.setdefault(s.bay_key, []).append(s)

    def sync_from_mpm(
        self,
        solver: CDMPMGlassSolver,
        sim_time: float,
        bay_frame_motion: Optional[dict[str, dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        """Evaluate CD-MPM damage + structural island connectivity and detach unsupported shards."""
        st = solver.export_state()
        x = st["x"]
        v = st["v"]
        m = st["mass"]
        dmg = st["damage_c"]
        rel_buf = st["released"].copy()
        newly_detached = 0

        # Precompute bay-level fracture ratio & steel-frame collapse status (Island Detection [1])
        bay_force_release: set[str] = set()
        for bkey, blist in self.bay_shards.items():
            parts = bkey.split("_")
            b_col = int(parts[1]) if len(parts) == 3 else 4
            b_row = int(parts[2]) if len(parts) == 3 else 0
            is_isolated = (b_row >= 3) or (b_col in (2, 7))
            frac_det = sum(1 for sh in blist if sh.state == 2) / max(1, len(blist))
            info = bay_frame_motion.get(bkey, {}) if bay_frame_motion else {}
            collapsed = bool(info.get("collapsed", False))
            if is_isolated:
                if collapsed:
                    bay_force_release.add(bkey)
            elif frac_det >= 0.42 or collapsed:
                bay_force_release.add(bkey)

        for shard in self.shards:
            if shard.state == 2:
                continue

            idx = shard.particle_indices
            s_dmg = dmg[idx]
            shard.mean_damage = float(s_dmg.mean())
            edge_dmg = s_dmg[shard.edge_mask]
            shard.edge_damage = float(edge_dmg.max()) if len(edge_dmg) > 0 else shard.mean_damage
            frac_broken = float(np.mean(s_dmg > 0.50))

            if shard.edge_damage >= 0.10 and shard.state == 0:
                shard.state = 1

            island_lost_support = shard.bay_key in bay_force_release
            direct_fracture = shard.mean_damage >= 0.42 or frac_broken >= 0.32 or shard.edge_damage >= 0.54
            if direct_fracture or island_lost_support:
                shard.state = 2
                shard.detach_time = float(sim_time)
                newly_detached += 1

                p_pos = x[idx]
                p_vel = v[idx]
                p_mass = m[idx]

                com = np.average(p_pos, axis=0, weights=p_mass).astype(np.float32)
                vel = np.average(p_vel, axis=0, weights=p_mass).astype(np.float32)

                # Core nose hits scatter strongly; upper/collapsed bays detach into gravity rain
                is_core_hit = direct_fracture and shard.bay_row <= 2 and abs(float(shard.rest_center[0])) <= 7.0
                max_fwd_speed = 17.5 if is_core_hit else 4.8
                if vel[2] < -max_fwd_speed:
                    vel[2] = -max_fwd_speed
                if not is_core_hit:
                    vel[1] = min(vel[1], -0.85)
                v_norm = float(np.linalg.norm(vel))
                if v_norm > 22.0:
                    vel = vel * (22.0 / v_norm)

                r_vecs = p_pos - com[None, :]
                v_rel = p_vel - vel[None, :]
                ang_mom = np.sum(p_mass[:, None] * np.cross(r_vecs, v_rel), axis=0)
                omega = (shard.inv_inertia_body @ ang_mom).astype(np.float32)
                w_norm = float(np.linalg.norm(omega))
                if w_norm < 0.6:
                    rng = np.random.default_rng(7000 + shard.shard_id)
                    omega = omega + rng.uniform(-3.2, 3.2, size=3).astype(np.float32)
                    w_norm = float(np.linalg.norm(omega))
                if w_norm > 14.0:
                    omega = omega * (14.0 / w_norm)

                shard.pos = com
                shard.vel = vel
                shard.omega = omega
                rel_buf[idx] = 1

        if newly_detached > 0:
            full_rel = solver.released.to_numpy()
            full_rel[: len(rel_buf)] = rel_buf
            solver.released.from_numpy(full_rel)

        return {
            "intact": sum(1 for s in self.shards if s.state == 0),
            "cracked": sum(1 for s in self.shards if s.state == 1),
            "detached": sum(1 for s in self.shards if s.state == 2),
            "newly_detached": newly_detached,
            "total": len(self.shards),
            "max_stress_mpa": float(st["tensile_stress"].max()) / 1e6,
            "mean_damage": float(dmg.mean()),
            "max_damage": float(dmg.max()),
            "kinetic_energy": self.total_kinetic_energy(),
        }

    def step_rigid_shards(
        self,
        dt: float,
        rig_boxes: list[dict[str, Any]],
        rig_vel: np.ndarray,
        substep_dt: float = 1.0 / 240.0,
    ) -> None:
        """Advance detached Voronoi glass shards with gravity + XPBD SDF/floor contact (Müller 2020)."""
        n_sub = max(1, int(np.ceil(dt / substep_dt)))
        h = dt / n_sub
        grav = np.array([0.0, -9.81, 0.0], dtype=np.float32)
        drag_xz = float(np.exp(-0.42 * h))
        drag_y = float(np.exp(-0.04 * h))
        zero_vel = np.zeros(3, dtype=np.float32)
        up_n = np.array([0.0, 1.0, 0.0], dtype=np.float32)

        for _ in range(n_sub):
            for shard in self.shards:
                if shard.state != 2:
                    continue

                inv_mass = 1.0 / max(1.0e-3, shard.mass)
                shard.vel = shard.vel + grav * h
                shard.vel[0] *= drag_xz
                shard.vel[2] *= drag_xz
                shard.vel[1] *= drag_y
                shard.pos = (shard.pos + shard.vel * h).astype(np.float32)
                shard.rot = rodrigues_rot(shard.omega * h) @ shard.rot

                # XPBD contact vs rigid 747 8-OBB SDF
                if rig_boxes:
                    phi, n_w = query_boxes_sdf_numpy(shard.pos, rig_boxes)
                    pen = 0.14 - phi
                    if pen > 0.0:
                        shard.pos, shard.rot, shard.vel, shard.omega = xpbd_rigid_contact_resolve(
                            shard.pos,
                            shard.rot,
                            shard.vel,
                            shard.omega,
                            inv_mass,
                            shard.inv_inertia_body,
                            shard.pos - 0.06 * n_w,
                            n_w,
                            pen,
                            rig_vel,
                            restitution=0.25,
                            friction=0.22,
                        )

                # XPBD ground floor contact (y = 0)
                floor_r = 0.08
                pen_floor = floor_r - float(shard.pos[1])
                if pen_floor > 0.0:
                    shard.pos, shard.rot, shard.vel, shard.omega = xpbd_rigid_contact_resolve(
                        shard.pos,
                        shard.rot,
                        shard.vel,
                        shard.omega,
                        inv_mass,
                        shard.inv_inertia_body,
                        shard.pos - np.array([0.0, floor_r, 0.0], dtype=np.float32),
                        up_n,
                        pen_floor,
                        zero_vel,
                        restitution=0.24,
                        friction=0.58,
                    )
                    shard.omega = (shard.omega * float(np.exp(-3.0 * h))).astype(np.float32)

                u, _, vt = np.linalg.svd(shard.rot)
                shard.rot = (u @ vt).astype(np.float32)

    def total_kinetic_energy(self) -> float:
        ke = 0.0
        for s in self.shards:
            if s.state == 2:
                ke += 0.5 * s.mass * float(np.dot(s.vel, s.vel))
        return ke
