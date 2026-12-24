"""3D MLS-MPM solver with elastoplasticity, ductile snapping, brittle glass fracture, and two-way rigid SDF coupling.

Implements:
- Moving Least Squares Material Point Method (Hu et al., SIGGRAPH 2018)
- Steel / rebar Hencky elasticity + 3x3 SVD von Mises return mapping + ductile damage
- Curtain-wall glass Rankine maximum principal tensile stress fracture (Wolper et al., SIGGRAPH 2019)
- Two-way rigid multi-OBB SDF momentum & impulse exchange for the Boeing 747 impactor
"""

from dataclasses import dataclass
from typing import Optional

import numpy as np
import taichi as ti

from .aircraft_sdf import AircraftSDFRig

MAT_STEEL = 0
MAT_GLASS = 1
MAT_WALL = 2
MAT_CONCRETE = 3


def init_taichi(arch: str = "auto") -> str:
    """Initialize Taichi runtime (trying GPU backends before CPU when ``arch == 'auto'``)."""
    arch_map = {
        "cuda": ti.cuda,
        "metal": ti.metal,
        "vulkan": ti.vulkan,
        "cpu": ti.cpu,
    }
    order = ["cuda", "metal", "vulkan", "cpu"] if arch == "auto" else [arch]
    last_err: Optional[Exception] = None
    for backend in order:
        if backend not in arch_map:
            raise ValueError(f"Unsupported Taichi arch: {backend}")
        try:
            ti.init(arch=arch_map[backend], default_fp=ti.f32, random_seed=42)
            return backend
        except Exception as exc:  # pragma: no cover - fallback path
            last_err = exc
    raise RuntimeError(f"Failed to initialize Taichi with arch={arch}: {last_err}")


@dataclass(frozen=True)
class MaterialParams:
    # Steel I-beams & rebar (210 GPa scaled 1e-3 for explicit CFL; c_s ~ 163.5 m/s)
    steel_rho: float = 7850.0
    steel_E: float = 2.1e8
    steel_nu: float = 0.28
    steel_sigma_y: float = 3.6e6
    steel_alpha_onset: float = 0.11
    steel_alpha_fail: float = 0.30

    # Brittle tempered curtain-wall glass (70 GPa scaled 1e-3 -> exact E_steel / E_glass = 3.0; c_s ~ 167.3 m/s)
    glass_rho: float = 2500.0
    glass_E: float = 7.0e7
    glass_nu: float = 0.22
    glass_sigma_t: float = 0.65e6
    glass_damage_gain: float = 0.65

    # Corrugated cladding wall panels
    wall_rho: float = 4200.0
    wall_E: float = 8.0e7
    wall_nu: float = 0.30
    wall_sigma_y: float = 2.2e6
    wall_alpha_onset: float = 0.10
    wall_alpha_fail: float = 0.24

    # Encasing concrete piers & spandrel masonry (30 GPa scaled 1e-3 -> E_steel / E_conc = 7.0)
    conc_rho: float = 2400.0
    conc_E: float = 3.0e7
    conc_nu: float = 0.20
    conc_sigma_t: float = 0.42e6
    conc_friction_alpha: float = 0.385
    conc_cohesion: float = 0.008


def _lame(E: float, nu: float) -> tuple[float, float]:
    mu = E / (2.0 * (1.0 + nu))
    lam = (E * nu) / ((1.0 + nu) * (1.0 - 2.0 * nu))
    return mu, lam


@ti.data_oriented
class MLSMpmSolver:
    """3D MLS-MPM solver with quadratic B-spline weights and rigid SDF coupling."""

    def __init__(
        self,
        domain_min: tuple[float, float, float],
        domain_max: tuple[float, float, float],
        dx: float,
        max_particles: int = 80_000,
        rig: Optional[AircraftSDFRig] = None,
        params: MaterialParams = MaterialParams(),
        gravity: tuple[float, float, float] = (0.0, -9.81, 0.0),
        two_way_coupling: bool = True,
        ground_y: float = 0.0,
        mu_ground: float = 0.65,
        mu_rig: float = 0.35,
        contact_margin: float = 0.08,
    ) -> None:
        self.domain_min = np.array(domain_min, dtype=np.float32)
        self.dx = float(dx)
        self.inv_dx = 1.0 / self.dx
        span = np.array(domain_max, dtype=np.float32) - self.domain_min
        self.grid_dims = tuple(int(np.ceil(s / self.dx)) + 4 for s in span)
        self.domain_max = self.domain_min + np.array(self.grid_dims, dtype=np.float32) * self.dx

        self.max_particles = int(max_particles)
        self.num_particles = 0
        self.rig = rig if rig is not None else AircraftSDFRig.single_box((0.5, 0.5, 0.5), mass=1e9)
        self.has_rig = rig is not None
        self.params = params
        self.two_way_coupling = bool(two_way_coupling)
        self.ground_y = float(ground_y)
        self.mu_ground = float(mu_ground)
        self.mu_rig = float(mu_rig)
        self.contact_margin = float(contact_margin)

        self.steel_mu, self.steel_lam = _lame(params.steel_E, params.steel_nu)
        self.glass_mu, self.glass_lam = _lame(params.glass_E, params.glass_nu)
        self.wall_mu, self.wall_lam = _lame(params.wall_E, params.wall_nu)
        self.conc_mu, self.conc_lam = _lame(params.conc_E, params.conc_nu)

        # Particle fields (SoA)
        n = self.max_particles
        self.x = ti.Vector.field(3, dtype=ti.f32, shape=n)
        self.v = ti.Vector.field(3, dtype=ti.f32, shape=n)
        self.C = ti.Matrix.field(3, 3, dtype=ti.f32, shape=n)
        self.F = ti.Matrix.field(3, 3, dtype=ti.f32, shape=n)
        self.Jp = ti.field(dtype=ti.f32, shape=n)
        self.mass = ti.field(dtype=ti.f32, shape=n)
        self.vol0 = ti.field(dtype=ti.f32, shape=n)
        self.mat = ti.field(dtype=ti.i32, shape=n)
        self.pinned = ti.field(dtype=ti.i32, shape=n)
        self.released = ti.field(dtype=ti.i32, shape=n)
        self.plastic_strain = ti.field(dtype=ti.f32, shape=n)
        self.damage = ti.field(dtype=ti.f32, shape=n)
        self.group_id = ti.field(dtype=ti.i32, shape=n)
        self.seq_id = ti.field(dtype=ti.i32, shape=n)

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

        self.total_time = 0.0
        self.total_substeps = 0

    def load_particles(
        self,
        positions: np.ndarray,
        mat_ids: np.ndarray,
        vol0: np.ndarray,
        pinned: Optional[np.ndarray] = None,
        velocities: Optional[np.ndarray] = None,
        group_id: Optional[np.ndarray] = None,
        seq_id: Optional[np.ndarray] = None,
    ) -> int:
        """Populate Taichi particle buffers from NumPy arrays."""
        n = len(positions)
        if n > self.max_particles:
            raise ValueError(f"Particle count {n} exceeds max_particles={self.max_particles}")
        if n == 0:
            self.num_particles = 0
            self.n_active[None] = 0
            return 0

        pos_buf = np.zeros((self.max_particles, 3), dtype=np.float32)
        vel_buf = np.zeros((self.max_particles, 3), dtype=np.float32)
        c_buf = np.zeros((self.max_particles, 3, 3), dtype=np.float32)
        f_buf = np.repeat(np.eye(3, dtype=np.float32)[None, :, :], self.max_particles, axis=0)
        jp_buf = np.ones(self.max_particles, dtype=np.float32)
        vol_buf = np.zeros(self.max_particles, dtype=np.float32)
        mass_buf = np.zeros(self.max_particles, dtype=np.float32)
        mat_buf = np.zeros(self.max_particles, dtype=np.int32)
        pin_buf = np.zeros(self.max_particles, dtype=np.int32)
        rel_buf = np.zeros(self.max_particles, dtype=np.int32)
        ps_buf = np.zeros(self.max_particles, dtype=np.float32)
        dmg_buf = np.zeros(self.max_particles, dtype=np.float32)
        grp_buf = np.full(self.max_particles, -1, dtype=np.int32)
        seq_buf = np.full(self.max_particles, -1, dtype=np.int32)

        pos_buf[:n] = np.asarray(positions, dtype=np.float32)
        if velocities is not None:
            vel_buf[:n] = np.asarray(velocities, dtype=np.float32)
        vol_arr = np.asarray(vol0, dtype=np.float32)
        mat_arr = np.asarray(mat_ids, dtype=np.int32)
        vol_buf[:n] = vol_arr
        mat_buf[:n] = mat_arr

        rho_map = np.where(
            mat_arr == MAT_STEEL,
            self.params.steel_rho,
            np.where(
                mat_arr == MAT_GLASS,
                self.params.glass_rho,
                np.where(mat_arr == MAT_CONCRETE, self.params.conc_rho, self.params.wall_rho),
            ),
        ).astype(np.float32)
        mass_buf[:n] = rho_map * vol_arr

        if pinned is not None:
            pin_buf[:n] = np.asarray(pinned, dtype=np.int32)
        if group_id is not None:
            grp_buf[:n] = np.asarray(group_id, dtype=np.int32)
        if seq_id is not None:
            seq_buf[:n] = np.asarray(seq_id, dtype=np.int32)

        self.x.from_numpy(pos_buf)
        self.v.from_numpy(vel_buf)
        self.C.from_numpy(c_buf)
        self.F.from_numpy(f_buf)
        self.Jp.from_numpy(jp_buf)
        self.vol0.from_numpy(vol_buf)
        self.mass.from_numpy(mass_buf)
        self.mat.from_numpy(mat_buf)
        self.pinned.from_numpy(pin_buf)
        self.released.from_numpy(rel_buf)
        self.plastic_strain.from_numpy(ps_buf)
        self.damage.from_numpy(dmg_buf)
        self.group_id.from_numpy(grp_buf)
        self.seq_id.from_numpy(seq_buf)

        self.num_particles = n
        self.n_active[None] = n
        self.total_time = 0.0
        self.total_substeps = 0
        return n

    @ti.kernel
    def clear_grid(self):
        for I in ti.grouped(self.grid_m):
            self.grid_v[I] = ti.Vector([0.0, 0.0, 0.0])
            self.grid_m[I] = 0.0
            self.grid_pinned[I] = 0

    @ti.kernel
    def p2g(self, dt: ti.f32):
        inv_dx = ti.static(self.inv_dx)
        dom_min = self.dom_min_ti[None]
        nx, ny, nz = ti.static(self.grid_dims)

        for p in range(self.n_active[None]):
            if self.released[p] != 0:
                continue
            xp = (self.x[p] - dom_min) * inv_dx
            base = ti.cast(xp - 0.5, ti.i32)
            fx = xp - ti.cast(base, ti.f32)
            w = [
                0.5 * (1.5 - fx) ** 2,
                0.75 - (fx - 1.0) ** 2,
                0.5 * (fx - 0.5) ** 2,
            ]

            # Update deformation gradient F_p
            Fp = (ti.Matrix.identity(ti.f32, 3) + dt * self.C[p]) @ self.F[p]
            U, sig, V = ti.svd(Fp)

            s = ti.Vector([sig[0, 0], sig[1, 1], sig[2, 2]])
            s = ti.max(s, 0.15)
            s = ti.min(s, 3.0)

            mat_id = self.mat[p]
            dmg = self.damage[p]
            tau_diag = ti.Vector([0.0, 0.0, 0.0])
            s_out = s

            if mat_id == MAT_GLASS:
                # Brittle glass: Hencky elasticity + Rankine max principal tensile stress
                eps = ti.log(s)
                tr_eps = eps[0] + eps[1] + eps[2]
                mu = ti.static(self.glass_mu)
                lam = ti.static(self.glass_lam)
                sig_princ = 2.0 * mu * eps + lam * tr_eps * ti.Vector([1.0, 1.0, 1.0])
                sig_max = ti.max(sig_princ[0], ti.max(sig_princ[1], sig_princ[2]))

                if sig_max > ti.static(self.params.glass_sigma_t) and self.pinned[p] == 0:
                    over = (sig_max - ti.static(self.params.glass_sigma_t)) / ti.static(self.params.glass_sigma_t)
                    inc = ti.min(1.0, 0.35 + ti.static(self.params.glass_damage_gain) * over)
                    dmg = ti.min(1.0, ti.max(dmg, dmg + inc))
                    self.damage[p] = dmg

                if dmg > 0.98:
                    # Release tensile stretch and soften shattered debris compression to avoid spurious rebound
                    s_out = ti.max(ti.min(s, 1.0), 0.80)
                    eps = ti.log(s_out)
                    tr_eps = eps[0] + eps[1] + eps[2]

                deg = (1.0 - dmg) * (1.0 - dmg)
                comp_scale = 0.06 if dmg > 0.98 else 1.0
                tau_vol = deg * lam * tr_eps if tr_eps >= 0.0 else comp_scale * lam * tr_eps
                tau_dev = deg * 2.0 * mu * (eps - (tr_eps / 3.0) * ti.Vector([1.0, 1.0, 1.0]))
                tau_diag = tau_dev + tau_vol * ti.Vector([1.0, 1.0, 1.0])
                Fp = U @ ti.Matrix([[s_out[0], 0.0, 0.0], [0.0, s_out[1], 0.0], [0.0, 0.0, s_out[2]]]) @ V.transpose()
            elif mat_id == MAT_CONCRETE:
                # Concrete cover & piers: Rankine brittle tensile spalling + Drucker-Prager granular yield cone
                mu = ti.static(self.conc_mu)
                lam = ti.static(self.conc_lam)
                eps = ti.log(s)
                tr_eps = eps[0] + eps[1] + eps[2]
                sig_princ = 2.0 * mu * eps + lam * tr_eps * ti.Vector([1.0, 1.0, 1.0])
                sig_max = ti.max(sig_princ[0], ti.max(sig_princ[1], sig_princ[2]))

                if sig_max > ti.static(self.params.conc_sigma_t) and self.pinned[p] == 0:
                    over = (sig_max - ti.static(self.params.conc_sigma_t)) / ti.static(self.params.conc_sigma_t)
                    inc = ti.min(1.0, 0.30 + 0.50 * over)
                    dmg = ti.min(1.0, ti.max(dmg, dmg + inc))
                    self.damage[p] = dmg

                eps_dev = eps - (tr_eps / 3.0) * ti.Vector([1.0, 1.0, 1.0])
                norm_dev = eps_dev.norm()
                coh = ti.static(self.params.conc_cohesion) * (1.0 - dmg)
                dp_factor = ti.static(self.params.conc_friction_alpha * (3.0 * self.conc_lam + 2.0 * self.conc_mu) / (2.0 * self.conc_mu))

                if self.pinned[p] == 0:
                    if dmg > 0.5 and tr_eps > 0.0:
                        eps = ti.Vector([0.0, 0.0, 0.0])
                        s_out = ti.Vector([1.0, 1.0, 1.0])
                    else:
                        delta_gamma = norm_dev + dp_factor * tr_eps - coh
                        if delta_gamma > 0.0 and norm_dev > 1.0e-7:
                            eps = eps - (delta_gamma / norm_dev) * eps_dev
                            s_out = ti.exp(eps)
                            self.plastic_strain[p] += delta_gamma

                if dmg > 0.92:
                    s_out = ti.max(ti.min(s_out, 1.0), 0.80)
                    eps = ti.log(s_out)

                tr_eps = eps[0] + eps[1] + eps[2]
                deg = (1.0 - dmg) * (1.0 - dmg)
                comp_scale = 0.12 if dmg > 0.92 else 1.0
                tau_vol = deg * lam * tr_eps if tr_eps >= 0.0 else comp_scale * lam * tr_eps
                tau_dev = deg * 2.0 * mu * (eps - (tr_eps / 3.0) * ti.Vector([1.0, 1.0, 1.0]))
                tau_diag = tau_dev + tau_vol * ti.Vector([1.0, 1.0, 1.0])
                Fp = U @ ti.Matrix([[s_out[0], 0.0, 0.0], [0.0, s_out[1], 0.0], [0.0, 0.0, s_out[2]]]) @ V.transpose()
            else:
                # Elastoplastic steel (MAT_STEEL) or corrugated wall (MAT_WALL)
                mu = ti.static(self.steel_mu)
                lam = ti.static(self.steel_lam)
                sig_y = ti.static(self.params.steel_sigma_y)
                a_on = ti.static(self.params.steel_alpha_onset)
                a_fail = ti.static(self.params.steel_alpha_fail)
                if mat_id == MAT_WALL:
                    mu = ti.static(self.wall_mu)
                    lam = ti.static(self.wall_lam)
                    sig_y = ti.static(self.params.wall_sigma_y)
                    a_on = ti.static(self.params.wall_alpha_onset)
                    a_fail = ti.static(self.params.wall_alpha_fail)

                eps = ti.log(s)
                tr_eps = eps[0] + eps[1] + eps[2]
                eps_dev = eps - (tr_eps / 3.0) * ti.Vector([1.0, 1.0, 1.0])
                norm_dev = eps_dev.norm()

                # von Mises yield criterion: sqrt(3/2) * 2 * mu * ||eps_dev|| > sigma_y
                yield_norm = sig_y / (2.0 * mu * 1.22474487)
                if norm_dev > yield_norm and norm_dev > 1.0e-7 and self.pinned[p] == 0 and dmg < 0.99:
                    d_eps_p = norm_dev - yield_norm
                    d_alpha = 0.81649658 * d_eps_p
                    ps = self.plastic_strain[p] + d_alpha
                    self.plastic_strain[p] = ps
                    eps = (tr_eps / 3.0) * ti.Vector([1.0, 1.0, 1.0]) + (yield_norm / norm_dev) * eps_dev
                    s_out = ti.exp(eps)
                    if ps > a_on:
                        d_target = ti.min(1.0, (ps - a_on) / ti.max(1.0e-4, a_fail - a_on))
                        dmg = ti.max(dmg, d_target)
                        self.damage[p] = dmg

                if dmg > 0.98:
                    s_out = ti.max(ti.min(s_out, 1.0), 0.80)
                    eps = ti.log(s_out)
                    tr_eps = eps[0] + eps[1] + eps[2]

                deg = (1.0 - dmg) * (1.0 - dmg)
                comp_scale = 0.08 if dmg > 0.98 else 1.0
                tau_vol = deg * lam * tr_eps if tr_eps >= 0.0 else comp_scale * lam * tr_eps
                tau_dev = deg * 2.0 * mu * (eps - (tr_eps / 3.0) * ti.Vector([1.0, 1.0, 1.0]))
                tau_diag = tau_dev + tau_vol * ti.Vector([1.0, 1.0, 1.0])
                Fp = U @ ti.Matrix([[s_out[0], 0.0, 0.0], [0.0, s_out[1], 0.0], [0.0, 0.0, s_out[2]]]) @ V.transpose()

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
                    if is_pin != 0:
                        ti.atomic_max(self.grid_pinned[ix, iy, iz], 1)

    @ti.kernel
    def grid_op(self, dt: ti.f32, use_rig: ti.i32):
        dx = ti.static(self.dx)
        dom_min = self.dom_min_ti[None]
        nx, ny, nz = ti.static(self.grid_dims)
        grav = self.gravity[None]
        ground_y = ti.static(self.ground_y)
        mu_g = ti.static(self.mu_ground)
        mu_r = ti.static(self.mu_rig)
        margin = ti.static(self.contact_margin)
        rig_pos = self.rig.rig_pos[None]
        rig_vel = self.rig.rig_vel[None]
        rig_omega = self.rig.rig_omega[None]

        for i, j, k in self.grid_m:
            m = self.grid_m[i, j, k]
            if m > 1.0e-6:
                v_node = self.grid_v[i, j, k] / m
                v_node += dt * grav

                if self.grid_pinned[i, j, k] != 0:
                    v_node = ti.Vector([0.0, 0.0, 0.0])
                else:
                    w_pos = dom_min + ti.Vector([i, j, k], dt=ti.f32) * dx

                    # Two-way rigid multi-OBB SDF contact
                    if use_rig != 0:
                        sdf_n = self.rig.query_sdf(w_pos)
                        phi = sdf_n[0]
                        if phi < margin:
                            n = ti.Vector([sdf_n[1], sdf_n[2], sdf_n[3]])
                            v_rig = rig_vel + rig_omega.cross(w_pos - rig_pos)
                            v_rel = v_node - v_rig
                            vn = v_rel.dot(n)
                            if vn < 0.0:
                                vt = v_rel - vn * n
                                vt_norm = vt.norm()
                                v_rel_new = ti.Vector([0.0, 0.0, 0.0])
                                if vt_norm > 1.0e-6:
                                    # Coulomb friction clamp
                                    scale = ti.max(0.0, 1.0 + mu_r * vn / vt_norm)
                                    v_rel_new = vt * scale
                                v_new = v_rig + v_rel_new
                                dp = m * (v_node - v_new)
                                ti.atomic_add(self.rig.rig_impulse[None], dp)
                                ti.atomic_add(self.rig.rig_torque_impulse[None], (w_pos - rig_pos).cross(dp))
                                v_node = v_new

                    # Ground plane with Coulomb friction
                    if w_pos.y <= ground_y + 0.25 * dx and v_node.y < 0.0:
                        vn = v_node.y
                        vt = ti.Vector([v_node.x, 0.0, v_node.z])
                        vt_norm = vt.norm()
                        if vt_norm > 1.0e-6:
                            scale = ti.max(0.0, 1.0 + mu_g * vn / vt_norm)
                            v_node = vt * scale
                        else:
                            v_node = ti.Vector([0.0, 0.0, 0.0])

                    # Outer domain walls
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
    def g2p(self, dt: ti.f32):
        inv_dx = ti.static(self.inv_dx)
        dom_min = self.dom_min_ti[None]
        nx, ny, nz = ti.static(self.grid_dims)

        for p in range(self.n_active[None]):
            if self.released[p] != 0:
                continue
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

                v_norm = new_v.norm()
                if v_norm > 80.0:
                    new_v = new_v * (80.0 / v_norm)

                self.v[p] = new_v
                self.C[p] = new_C
                new_x = self.x[p] + dt * new_v
                # Clamp inside simulation domain to avoid out-of-bounds indices
                new_x = ti.max(new_x, dom_min + 2.0 * ti.static(self.dx))
                new_x = ti.min(
                    new_x,
                    dom_min + ti.Vector([nx - 2, ny - 2, nz - 2], dt=ti.f32) * ti.static(self.dx),
                )
                self.x[p] = new_x

    def substep(self, dt: float, sync_impulse: bool = True) -> np.ndarray:
        """Execute one MLS-MPM + rigid SDF substep."""
        self.clear_grid()
        if self.has_rig:
            self.rig.clear_impulses()
        self.p2g(dt)
        self.grid_op(dt, 1 if self.has_rig else 0)
        imp = np.zeros(3, dtype=np.float32)
        if self.has_rig:
            if sync_impulse:
                imp = self.rig.advance_rigid_body(dt, two_way=self.two_way_coupling)
            else:
                self.rig.advance_rigid_body_async(dt, two_way=self.two_way_coupling)
        self.g2p(dt)
        self.total_time += float(dt)
        self.total_substeps += 1
        return imp

    def step(self, frame_dt: float, substep_dt: float = 2.5e-4) -> np.ndarray:
        """Advance simulation by ``frame_dt`` using fixed substeps."""
        n_sub = max(1, int(np.ceil(frame_dt / substep_dt)))
        dt = frame_dt / n_sub
        if self.has_rig:
            self.rig.clear_frame_impulse()
        for _ in range(n_sub):
            self.substep(dt, sync_impulse=False)
        if self.has_rig:
            return self.rig.frame_impulse[None].to_numpy()
        return np.zeros(3, dtype=np.float32)

    def mark_released(self, indices: np.ndarray) -> None:
        """Mark detached particles released so MPM grid-sticking ceases across fracture cuts."""
        if len(indices) == 0:
            return
        rel_buf = self.released.to_numpy()
        rel_buf[np.asarray(indices, dtype=np.int32)] = 1
        self.released.from_numpy(rel_buf)

    def export_state(self) -> dict[str, np.ndarray]:
        """Return NumPy snapshot of active particles."""
        n = self.num_particles
        return {
            "x": self.x.to_numpy()[:n],
            "v": self.v.to_numpy()[:n],
            "mass": self.mass.to_numpy()[:n],
            "mat": self.mat.to_numpy()[:n],
            "pinned": self.pinned.to_numpy()[:n],
            "released": self.released.to_numpy()[:n],
            "plastic_strain": self.plastic_strain.to_numpy()[:n],
            "damage": self.damage.to_numpy()[:n],
            "group_id": self.group_id.to_numpy()[:n],
            "seq_id": self.seq_id.to_numpy()[:n],
        }
