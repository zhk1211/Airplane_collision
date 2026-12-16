"""XPBD rigid-body falling debris solver + structural island detection.

Implements the two Müller et al. components from the midterm report:
- Müller, Chentanez, Kim (SIGGRAPH 2013): Structural island connectivity detection
  for converting disconnected fractured steel/rebar sub-chains into active rigid bodies.
- Müller et al. (Computer Graphics Forum / SCA 2020): Extended Position Based Dynamics
  (XPBD) rigid-body solver with generalized inverse-mass contact constraints,
  restitution, and Coulomb friction for continuous gravity-driven falling debris.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


def rodrigues_rot(rot_vec: np.ndarray) -> np.ndarray:
    """Compute a 3x3 SO(3) rotation matrix from a rotation vector using Rodrigues' formula."""
    angle = float(np.linalg.norm(rot_vec))
    if angle < 1.0e-8:
        return np.eye(3, dtype=np.float32)
    axis = rot_vec / angle
    kx, ky, kz = float(axis[0]), float(axis[1]), float(axis[2])
    k_mat = np.array(
        [
            [0.0, -kz, ky],
            [kz, 0.0, -kx],
            [-ky, kx, 0.0],
        ],
        dtype=np.float32,
    )
    return (
        np.eye(3, dtype=np.float32)
        + np.sin(angle) * k_mat
        + (1.0 - np.cos(angle)) * (k_mat @ k_mat)
    ).astype(np.float32)


def query_boxes_sdf_numpy(
    point: np.ndarray,
    rig_boxes: list[dict[str, Any]],
) -> tuple[float, np.ndarray]:
    """Exact world-space SDF and outward normal against a list of OBB dicts."""
    best_d = 1.0e9
    best_n = np.array([0.0, 1.0, 0.0], dtype=np.float32)

    for box in rig_boxes:
        c = np.asarray(box["center"], dtype=np.float32)
        h = np.asarray(box["half_extents"], dtype=np.float32)
        r = np.asarray(box["rotation"], dtype=np.float32)
        p_loc = r.T @ (point - c)
        q = np.abs(p_loc) - h
        q_pos = np.maximum(q, 0.0)
        out_d = float(np.linalg.norm(q_pos))
        in_d = float(min(max(q[0], q[1], q[2]), 0.0))
        d = out_d + in_d
        if d < best_d:
            best_d = d
            if out_d > 1.0e-6:
                n_loc = np.sign(p_loc) * (q_pos / out_d)
            else:
                idx = int(np.argmax(q))
                n_loc = np.zeros(3, dtype=np.float32)
                n_loc[idx] = 1.0 if p_loc[idx] >= 0.0 else -1.0
            n_w = r @ n_loc
            n_norm = float(np.linalg.norm(n_w))
            best_n = (n_w / n_norm) if n_norm > 1.0e-6 else best_n
    return best_d, best_n


def xpbd_rigid_contact_resolve(
    pos: np.ndarray,
    rot: np.ndarray,
    vel: np.ndarray,
    omega: np.ndarray,
    inv_mass: float,
    inv_inertia_body: np.ndarray,
    contact_pt: np.ndarray,
    normal_w: np.ndarray,
    penetration: float,
    obs_vel: np.ndarray,
    restitution: float = 0.18,
    friction: float = 0.55,
    compliance_tilde: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Resolve one XPBD positional + velocity contact constraint (Müller et al., SCA 2020).

    Args:
        pos, rot, vel, omega: Rigid body COM pose and twist.
        inv_mass, inv_inertia_body: Inverse mass and 3x3 local inverse inertia tensor.
        contact_pt: World-space contact point on the rigid body.
        normal_w: Unit outward normal pushing the body out of the obstacle.
        penetration: Positive penetration depth ``c > 0``.
        obs_vel: Velocity of the contacted obstacle at ``contact_pt``.
        restitution: Normal coefficient of restitution (suppressed below settling speed).
        friction: Coulomb tangential friction coefficient.
        compliance_tilde: Time-step scaled XPBD compliance ``alpha / dt^2``.
    """
    if penetration <= 0.0:
        return pos, rot, vel, omega

    r = contact_pt - pos
    i_w_inv = (rot @ inv_inertia_body @ rot.T).astype(np.float32)
    r_cross_n = np.cross(r, normal_w)
    w_rot = float(r_cross_n @ (i_w_inv @ r_cross_n))
    w_eff = inv_mass + w_rot
    if w_eff <= 1.0e-9:
        return pos, rot, vel, omega

    # Positional XPBD correction: delta_lambda = c / (w_eff + alpha_tilde)
    d_lambda = float(penetration) / (w_eff + compliance_tilde)
    pos = (pos + (d_lambda * inv_mass) * normal_w).astype(np.float32)
    d_theta = d_lambda * (i_w_inv @ r_cross_n)
    rot = rodrigues_rot(d_theta) @ rot

    # Velocity-level restitution & Coulomb friction
    v_pt = vel + np.cross(omega, r) - obs_vel
    vn = float(np.dot(v_pt, normal_w))
    if vn < 0.0:
        e_eff = restitution if abs(vn) > 0.45 else 0.0
        j_n = -(1.0 + e_eff) * vn / w_eff

        v_t = v_pt - vn * normal_w
        vt_norm = float(np.linalg.norm(v_t))
        j_vec = j_n * normal_w
        if vt_norm > 1.0e-5 and friction > 0.0:
            t_dir = v_t / vt_norm
            r_cross_t = np.cross(r, t_dir)
            w_t = inv_mass + float(r_cross_t @ (i_w_inv @ r_cross_t))
            j_t_stop = vt_norm / max(1.0e-9, w_t)
            j_t_mag = min(j_t_stop, friction * j_n)
            j_vec = j_vec - j_t_mag * t_dir

        vel = (vel + inv_mass * j_vec).astype(np.float32)
        omega = (omega + (i_w_inv @ np.cross(r, j_vec))).astype(np.float32)

    return pos, rot, vel, omega


@dataclass
class XPBDFallingSteelBar:
    """Disconnected bent/snapped steel rebar or girder simulated with XPBD under gravity."""

    bar_id: int
    role: str
    role_idx: int
    radius: float
    plastic_strain: float
    detach_time: float
    local_pts: np.ndarray  # (K, 3) relative to COM at detachment
    mass: float
    inv_mass: float
    inv_inertia_body: np.ndarray
    pos: np.ndarray
    rot: np.ndarray
    vel: np.ndarray
    omega: np.ndarray

    def world_pts(self) -> np.ndarray:
        """Return world-space deformed centerline vertices of this falling steel bar."""
        return (self.local_pts @ self.rot.T) + self.pos[None, :]


def _subsample_polyline(pts: np.ndarray, max_verts: int = 5) -> np.ndarray:
    """Subsample an ordered polyline keeping both endpoints and intermediate curvature."""
    n = len(pts)
    if n <= max_verts:
        return pts.copy()
    idx = np.linspace(0, n - 1, max_verts).round().astype(np.int32)
    idx = np.unique(idx)
    return pts[idx].copy()


class XPBDFallingSteelSystem:
    """Structural island detector + XPBD rigid solver for falling steel rebar/girders."""

    def __init__(self, rest_positions: np.ndarray | None = None) -> None:
        self.bars: list[XPBDFallingSteelBar] = []
        self._next_bar_id = 0
        self._rest_pos = rest_positions

    def _spawn_bar_from_particles(
        self,
        centers: np.ndarray,
        ps_vals: np.ndarray,
        p_pos: np.ndarray,
        p_vel: np.ndarray,
        p_mass: np.ndarray,
        role: str,
        role_idx: int,
        radius: float,
        sim_time: float,
        downward_bias: float = 0.0,
    ) -> None:
        if len(centers) < 2 or float(p_mass.sum()) <= 1.0e-5:
            return
        span_len = float(np.linalg.norm(centers[-1] - centers[0]))
        if span_len < 0.25:
            return

        tot_m = float(p_mass.sum())
        com = np.average(p_pos, axis=0, weights=p_mass).astype(np.float32)
        vel = np.average(p_vel, axis=0, weights=p_mass).astype(np.float32)
        if downward_bias > 0.0:
            vel[1] = min(vel[1], -downward_bias)
        v_norm = float(np.linalg.norm(vel))
        if v_norm > 22.0:
            vel = vel * (22.0 / v_norm)

        rel = p_pos - com[None, :]
        inertia = np.zeros((3, 3), dtype=np.float32)
        for idx_p in range(len(rel)):
            r_vec = rel[idx_p]
            r2 = float(np.dot(r_vec, r_vec))
            inertia += float(p_mass[idx_p]) * (
                r2 * np.eye(3, dtype=np.float32) - np.outer(r_vec, r_vec)
            )
        tr = float(np.trace(inertia))
        inertia += max(1.0e-1, 0.08 * tr) * np.eye(3, dtype=np.float32)
        inv_inertia = np.linalg.inv(inertia).astype(np.float32)

        v_rel = p_vel - vel[None, :]
        ang_mom = np.sum(p_mass[:, None] * np.cross(rel, v_rel), axis=0)
        omega = (inv_inertia @ ang_mom).astype(np.float32)
        w_norm = float(np.linalg.norm(omega))
        if w_norm < 0.45:
            rng = np.random.default_rng(5000 + self._next_bar_id)
            omega = omega + rng.uniform(-1.8, 1.8, size=3).astype(np.float32)
            w_norm = float(np.linalg.norm(omega))
        if w_norm > 8.5:
            omega = omega * (8.5 / w_norm)

        sampled_world = _subsample_polyline(centers, max_verts=5)
        local_pts = (sampled_world - com[None, :]).astype(np.float32)

        self.bars.append(
            XPBDFallingSteelBar(
                bar_id=self._next_bar_id,
                role=role,
                role_idx=role_idx,
                radius=radius,
                plastic_strain=float(np.max(ps_vals)),
                detach_time=float(sim_time),
                local_pts=local_pts,
                mass=tot_m,
                inv_mass=1.0 / tot_m,
                inv_inertia_body=inv_inertia,
                pos=com,
                rot=np.eye(3, dtype=np.float32),
                vel=vel,
                omega=omega,
            )
        )
        self._next_bar_id += 1

    def detect_and_detach_islands(
        self,
        solver: Any,
        beam_specs: dict[int, Any],
        role_to_idx: dict[str, int],
        role_radii: dict[str, float],
        sim_time: float,
        damage_thresh: float = 0.72,
        gap_factor: float = 1.95,
        roof_drop_m: float = 0.0,
    ) -> int:
        """Detect fractured or roof-collapse steel islands and detach them into XPBD.

        Returns the number of particle indices newly handed off from MLS-MPM to XPBD.
        """
        st = solver.export_state()
        x = st["x"]
        v = st["v"]
        mass = st["mass"]
        ps = st["plastic_strain"]
        dmg = st["damage"]
        grp = st["group_id"]
        seq = st["seq_id"]
        pin = st["pinned"]
        rel = st["released"]

        to_release: list[np.ndarray] = []

        for gid, spec in beam_specs.items():
            mask = (grp == gid) & (rel == 0)
            if not np.any(mask):
                continue

            g_indices = np.where(mask)[0]
            s_sub = seq[g_indices]
            slices = np.unique(s_sub)
            slices.sort()
            if len(slices) < 2:
                continue

            n_slices = len(slices)
            centers = np.zeros((n_slices, 3), dtype=np.float32)
            slice_ps = np.zeros(n_slices, dtype=np.float32)
            slice_dmg = np.zeros(n_slices, dtype=np.float32)
            slice_pin = np.zeros(n_slices, dtype=bool)
            slice_drop = np.zeros(n_slices, dtype=np.float32)
            slice_p_lists: list[np.ndarray] = []

            for i, sid in enumerate(slices):
                sm = s_sub == sid
                p_idx = g_indices[sm]
                slice_p_lists.append(p_idx)
                centers[i] = x[p_idx].mean(axis=0)
                slice_ps[i] = float(ps[p_idx].max())
                slice_dmg[i] = float(dmg[p_idx].max())
                slice_pin[i] = bool(np.any(pin[p_idx] != 0))
                if self._rest_pos is not None:
                    slice_drop[i] = float(self._rest_pos[p_idx, 1].mean() - centers[i, 1])

            max_gap = spec.rest_spacing * gap_factor
            # Detect breaks between adjacent slices
            breaks = np.zeros(max(0, n_slices - 1), dtype=bool)
            for i in range(n_slices - 1):
                dist = float(np.linalg.norm(centers[i + 1] - centers[i]))
                if (
                    slices[i + 1] - slices[i] > 1
                    or dist > max_gap
                    or slice_dmg[i] >= damage_thresh
                    or slice_dmg[i + 1] >= damage_thresh
                ):
                    breaks[i] = True

            # Roof/mezzanine progressive hinge fracture during structural collapse
            allow_hinge = (
                sim_time > 5.30
                and roof_drop_m > 0.55
                and spec.role in ("ring_beam", "slab_rebar", "truss_chord", "truss_diag")
            )
            if allow_hinge:
                hinge_step_slices = max(6, int(round(3.6 / max(0.15, spec.rest_spacing))))
                last_hinge = -hinge_step_slices
                for i in range(1, n_slices - 1):
                    if slice_pin[i] or abs(float(centers[i, 0])) >= 10.6:
                        continue
                    if (slice_drop[i] > 1.05 or slice_ps[i] >= 0.065) and (i - last_hinge) >= hinge_step_slices:
                        breaks[i] = True
                        last_hinge = i

            # Partition contiguous sub-chains between break indices
            chains: list[tuple[int, int]] = []
            c_start = 0
            for i in range(n_slices - 1):
                if breaks[i]:
                    if i + 1 - c_start >= 1:
                        chains.append((c_start, i + 1))
                    c_start = i + 1
            if n_slices - c_start >= 1:
                chains.append((c_start, n_slices))

            element_is_broken = len(chains) >= 2 or float(slice_dmg.max()) >= damage_thresh
            if not element_is_broken:
                continue

            for a, b in chains:
                chain_len = b - a
                if chain_len < 3:
                    continue
                if np.any(slice_pin[a:b]):
                    continue
                # Require no end still anchored deep inside the outer intact frame piers
                end_a = centers[a]
                end_b = centers[b - 1]
                anchored_outer = (
                    (abs(float(end_a[0])) >= 11.15 and float(end_a[1]) > 14.0)
                    or (abs(float(end_b[0])) >= 11.15 and float(end_b[1]) > 14.0)
                )
                if anchored_outer:
                    continue

                # Split very long free-floating column shafts (>6m) at peak strain into natural bars
                chain_pts = centers[a:b]
                chord_len = float(np.linalg.norm(chain_pts[-1] - chain_pts[0]))
                sub_spans: list[tuple[int, int]] = []
                if chord_len > 6.2 and chain_len >= 10:
                    mid = a + chain_len // 2
                    sub_spans = [(a, mid), (mid, b)]
                else:
                    sub_spans = [(a, b)]

                for sa, sb in sub_spans:
                    if sb - sa < 3:
                        continue
                    idx_piece = np.concatenate(slice_p_lists[sa:sb]).astype(np.int32)
                    p_pos = x[idx_piece]
                    p_vel = v[idx_piece]
                    p_m = mass[idx_piece]
                    down_bias = 1.4 if (spec.role in ("truss_chord", "truss_diag", "ring_beam", "slab_rebar")) else 0.6
                    self._spawn_bar_from_particles(
                        centers=centers[sa:sb],
                        ps_vals=slice_ps[sa:sb],
                        p_pos=p_pos,
                        p_vel=p_vel,
                        p_mass=p_m,
                        role=spec.role,
                        role_idx=role_to_idx.get(spec.role, 0),
                        radius=role_radii.get(spec.role, 0.08),
                        sim_time=sim_time,
                        downward_bias=down_bias,
                    )
                    to_release.append(idx_piece)

        if to_release:
            rel_idx = np.unique(np.concatenate(to_release))
            solver.mark_released(rel_idx)
            return int(len(rel_idx))
        return 0

    def step(
        self,
        dt: float,
        rig_boxes: list[dict[str, Any]],
        rig_vel: np.ndarray,
        substep_dt: float = 1.0 / 240.0,
    ) -> None:
        """Advance all falling XPBD steel bars under gravity, 747 OBB SDF & floor contact."""
        if not self.bars or dt <= 0.0:
            return
        n_sub = max(1, int(np.ceil(dt / substep_dt)))
        h = dt / n_sub
        grav = np.array([0.0, -9.81, 0.0], dtype=np.float32)
        drag_xz = float(np.exp(-0.04 * h))
        drag_y = float(np.exp(-0.015 * h))
        zero_vel = np.zeros(3, dtype=np.float32)
        up_n = np.array([0.0, 1.0, 0.0], dtype=np.float32)

        for _ in range(n_sub):
            for bar in self.bars:
                bar.vel = bar.vel + grav * h
                bar.vel[0] *= drag_xz
                bar.vel[2] *= drag_xz
                bar.vel[1] *= drag_y
                bar.pos = (bar.pos + bar.vel * h).astype(np.float32)
                bar.rot = rodrigues_rot(bar.omega * h) @ bar.rot

                w_pts = bar.world_pts()
                sample_ids = (0, len(w_pts) // 2, len(w_pts) - 1) if len(w_pts) >= 3 else (0, len(w_pts) - 1)

                # Multi-point XPBD contact against Boeing 747 8-OBB rig
                if rig_boxes:
                    margin = max(0.10, bar.radius)
                    for pid in sample_ids:
                        pt = w_pts[pid]
                        phi, n_w = query_boxes_sdf_numpy(pt, rig_boxes)
                        pen = margin - phi
                        if pen > 0.0:
                            bar.pos, bar.rot, bar.vel, bar.omega = xpbd_rigid_contact_resolve(
                                bar.pos,
                                bar.rot,
                                bar.vel,
                                bar.omega,
                                bar.inv_mass,
                                bar.inv_inertia_body,
                                pt,
                                n_w,
                                pen,
                                rig_vel,
                                restitution=0.22,
                                friction=0.32,
                            )
                            w_pts = bar.world_pts()

                # Multi-point XPBD ground floor collision (y = bar.radius)
                floor_y = max(0.05, bar.radius)
                hit_floor = False
                for pid in sample_ids:
                    pt = w_pts[pid]
                    pen = floor_y - float(pt[1])
                    if pen > 0.0:
                        hit_floor = True
                        bar.pos, bar.rot, bar.vel, bar.omega = xpbd_rigid_contact_resolve(
                            bar.pos,
                            bar.rot,
                            bar.vel,
                            bar.omega,
                            bar.inv_mass,
                            bar.inv_inertia_body,
                            pt,
                            up_n,
                            pen,
                            zero_vel,
                            restitution=0.16,
                            friction=0.60,
                        )
                        w_pts = bar.world_pts()

                if hit_floor:
                    bar.omega = (bar.omega * float(np.exp(-2.8 * h))).astype(np.float32)

                # Re-orthonormalize SO(3) rotation
                u, _, vt = np.linalg.svd(bar.rot)
                bar.rot = (u @ vt).astype(np.float32)

    def total_kinetic_energy(self) -> float:
        ke = 0.0
        for bar in self.bars:
            ke += 0.5 * bar.mass * float(np.dot(bar.vel, bar.vel))
        return ke
