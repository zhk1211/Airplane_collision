"""Rigid 8-part Boeing 747 OBB Signed Distance Field (SDF) impactor.

Aligned 1:1 with the Phase 1 TypeScript rig in
``src/physics/StructuralCollisionSystem.ts`` and ``src/scenes/HangarCrashScene.ts``.
Supports both the full 8-part 747 assembly and single-box/sphere impactor modes
for isolated beam benchmarks.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np
import taichi as ti

AIRCRAFT_SCALE = 1.85
AIRCRAFT_YAW = math.pi / 2.0  # Local +X nose points along world -Z
AIRCRAFT_MASS = 400_000.0  # kg (Boeing 747-400 MTOW scale)
MAX_SDF_PARTS = 8


@dataclass(frozen=True)
class OBBPartSpec:
    name: str
    local_center: tuple[float, float, float]
    local_half_extents: tuple[float, float, float]
    local_euler: tuple[float, float, float] = (0.0, 0.0, 0.0)


# Exact 8-part 747 OBB definitions matching src/physics/StructuralCollisionSystem.ts
BOEING_747_PARTS: tuple[OBBPartSpec, ...] = (
    OBBPartSpec("nose_cone", (11.6, 3.25, 0.0), (3.2, 1.85, 1.85)),
    OBBPartSpec("main_fuselage", (0.0, 3.35, 0.0), (10.0, 2.15, 2.05)),
    OBBPartSpec("port_wing", (-3.4, 2.95, -9.8), (2.4, 0.85, 9.2), (0.0, 0.42, 0.0)),
    OBBPartSpec("starboard_wing", (-3.4, 2.95, 9.8), (2.4, 0.85, 9.2), (0.0, -0.42, 0.0)),
    OBBPartSpec("engine_port_in", (1.4, 1.7, -6.2), (1.75, 0.95, 0.95)),
    OBBPartSpec("engine_stbd_in", (1.4, 1.7, 6.2), (1.75, 0.95, 0.95)),
    OBBPartSpec("engine_port_out", (-1.8, 2.0, -11.4), (1.75, 0.95, 0.95)),
    OBBPartSpec("engine_stbd_out", (-1.8, 2.0, 11.4), (1.75, 0.95, 0.95)),
)


def _rot_x(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float32)


def _rot_y(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float32)


def _rot_z(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float32)


def euler_yxz_matrix(roll: float, yaw: float, pitch: float) -> np.ndarray:
    """Matches Three.js ``THREE.Euler(roll, yaw, pitch, 'YXZ')``."""
    return _rot_y(yaw) @ _rot_x(roll) @ _rot_z(pitch)


def euler_xyz_matrix(rx: float, ry: float, rz: float) -> np.ndarray:
    """Matches Three.js ``THREE.Euler(rx, ry, rz, 'XYZ')``."""
    return _rot_x(rx) @ _rot_y(ry) @ _rot_z(rz)


def eval_phase1_aircraft_pose(t: float, fps: float = 24.0) -> tuple[np.ndarray, np.ndarray, float]:
    """Reference kinematic trajectory from ``HangarCrashScene.ts``."""
    t_impact = 115.0 / fps  # 4.79167 s
    t_stop = 232.0 / fps  # 9.66667 s
    start_pos = np.array([0.0, 0.0, 84.0], dtype=np.float32)
    forward_dir = np.array([0.0, 0.0, -1.0], dtype=np.float32)
    impact_s = 76.8
    stop_s = 100.5
    cruise_speed = impact_s / t_impact

    if t <= t_impact:
        s = cruise_speed * t
        speed = cruise_speed
        pitch = 0.0
        roll = 0.0
    elif t <= t_stop:
        u = (t - t_impact) / (t_stop - t_impact)
        decel = 1.0 - (1.0 - u) ** 2.25
        s = impact_s + (stop_s - impact_s) * decel
        speed = ((stop_s - impact_s) / (t_stop - t_impact)) * 2.25 * ((1.0 - u) ** 1.25)
        pitch = -0.025 * math.sin(u * math.pi * 0.85) - 0.012 * u
        roll = math.sin(u * math.pi * 4.5) * 0.015 * (1.0 - u)
    else:
        s = stop_s
        speed = 0.0
        pitch = -0.012
        roll = 0.0

    pos = start_pos + forward_dir * float(s)
    rot = euler_yxz_matrix(roll, AIRCRAFT_YAW, pitch)
    return pos, rot, float(speed)


@ti.data_oriented
class AircraftSDFRig:
    """Taichi data-oriented rigid multi-OBB SDF impactor with two-way impulse accumulation."""

    def __init__(
        self,
        parts: Sequence[OBBPartSpec] = BOEING_747_PARTS,
        scale: float = AIRCRAFT_SCALE,
        mass: float = AIRCRAFT_MASS,
        constrain_ground: bool = True,
    ) -> None:
        if len(parts) > MAX_SDF_PARTS:
            raise ValueError(f"Expected at most {MAX_SDF_PARTS} OBB parts, got {len(parts)}")

        self.parts = list(parts)
        self.num_parts = len(self.parts)
        self.scale = float(scale)
        self.constrain_ground = bool(constrain_ground)

        # Static part metadata
        self.local_centers = np.array(
            [np.array(p.local_center, dtype=np.float32) * self.scale for p in self.parts],
            dtype=np.float32,
        )
        self.world_half_extents = np.array(
            [np.array(p.local_half_extents, dtype=np.float32) * self.scale for p in self.parts],
            dtype=np.float32,
        )
        self.local_rots = np.array(
            [euler_xyz_matrix(*p.local_euler) for p in self.parts],
            dtype=np.float32,
        )

        # Taichi fields
        self.part_local_center = ti.Vector.field(3, dtype=ti.f32, shape=MAX_SDF_PARTS)
        self.part_center = ti.Vector.field(3, dtype=ti.f32, shape=MAX_SDF_PARTS)
        self.part_half_extents = ti.Vector.field(3, dtype=ti.f32, shape=MAX_SDF_PARTS)
        self.part_rot = ti.Matrix.field(3, 3, dtype=ti.f32, shape=MAX_SDF_PARTS)
        self.part_inv_rot = ti.Matrix.field(3, 3, dtype=ti.f32, shape=MAX_SDF_PARTS)

        local_c_pad = np.zeros((MAX_SDF_PARTS, 3), dtype=np.float32)
        local_c_pad[: self.num_parts] = self.local_centers
        self.part_local_center.from_numpy(local_c_pad)

        self.rig_pos = ti.Vector.field(3, dtype=ti.f32, shape=())
        self.rig_vel = ti.Vector.field(3, dtype=ti.f32, shape=())
        self.rig_omega = ti.Vector.field(3, dtype=ti.f32, shape=())
        self.rig_rot = ti.Matrix.field(3, 3, dtype=ti.f32, shape=())
        self.rig_mass = ti.field(dtype=ti.f32, shape=())
        self.rig_inv_mass = ti.field(dtype=ti.f32, shape=())
        self.rig_impulse = ti.Vector.field(3, dtype=ti.f32, shape=())
        self.rig_torque_impulse = ti.Vector.field(3, dtype=ti.f32, shape=())
        self.frame_impulse = ti.Vector.field(3, dtype=ti.f32, shape=())
        self._step_dt = ti.field(dtype=ti.f32, shape=())
        self._step_two_way = ti.field(dtype=ti.i32, shape=())
        self._cached_dt = -1.0
        self._cached_two_way = -1

        self.rig_mass[None] = float(mass)
        self.rig_inv_mass[None] = 1.0 / float(mass) if mass > 0.0 else 0.0
        self.rig_omega[None] = ti.Vector([0.0, 0.0, 0.0])

        self._host_rot = np.eye(3, dtype=np.float32)
        self.set_pose(
            pos=np.array([0.0, 0.0, 0.0], dtype=np.float32),
            vel=np.array([0.0, 0.0, 0.0], dtype=np.float32),
            rot=np.eye(3, dtype=np.float32),
        )

    @classmethod
    def single_box(
        cls,
        half_extents: tuple[float, float, float],
        mass: float = 5000.0,
        constrain_ground: bool = False,
    ) -> "AircraftSDFRig":
        """Create a 1-OBB rigid impactor for isolated beam / glass unit tests."""
        spec = OBBPartSpec(
            name="impactor_box",
            local_center=(0.0, 0.0, 0.0),
            local_half_extents=half_extents,
        )
        return cls(parts=[spec], scale=1.0, mass=mass, constrain_ground=constrain_ground)

    def set_pose(
        self,
        pos: np.ndarray,
        vel: np.ndarray,
        rot: np.ndarray | None = None,
        omega: np.ndarray | None = None,
    ) -> None:
        pos32 = np.asarray(pos, dtype=np.float32)
        vel32 = np.asarray(vel, dtype=np.float32)
        rot32 = np.eye(3, dtype=np.float32) if rot is None else np.asarray(rot, dtype=np.float32)
        omega32 = np.zeros(3, dtype=np.float32) if omega is None else np.asarray(omega, dtype=np.float32)

        self._host_rot = rot32.copy()
        self.rig_pos[None] = pos32
        self.rig_vel[None] = vel32
        self.rig_omega[None] = omega32
        self.rig_rot[None] = rot32
        self.sync_parts_from_host(pos32, rot32)

    def sync_parts_from_host(self, pos32: np.ndarray, rot32: np.ndarray) -> None:
        centers = np.zeros((MAX_SDF_PARTS, 3), dtype=np.float32)
        halfs = np.ones((MAX_SDF_PARTS, 3), dtype=np.float32)
        rots = np.repeat(np.eye(3, dtype=np.float32)[None, :, :], MAX_SDF_PARTS, axis=0)
        inv_rots = np.repeat(np.eye(3, dtype=np.float32)[None, :, :], MAX_SDF_PARTS, axis=0)

        for i in range(self.num_parts):
            centers[i] = rot32 @ self.local_centers[i] + pos32
            halfs[i] = self.world_half_extents[i]
            w_rot = rot32 @ self.local_rots[i]
            rots[i] = w_rot
            inv_rots[i] = w_rot.T

        self.part_center.from_numpy(centers)
        self.part_half_extents.from_numpy(halfs)
        self.part_rot.from_numpy(rots)
        self.part_inv_rot.from_numpy(inv_rots)

    @ti.kernel
    def clear_impulses(self):
        self.rig_impulse[None] = ti.Vector([0.0, 0.0, 0.0])
        self.rig_torque_impulse[None] = ti.Vector([0.0, 0.0, 0.0])

    @ti.kernel
    def clear_frame_impulse(self):
        self.frame_impulse[None] = ti.Vector([0.0, 0.0, 0.0])

    @ti.kernel
    def advance_rigid_body_kernel(self):
        dt = self._step_dt[None]
        two_way = self._step_two_way[None]
        imp = self.rig_impulse[None]
        self.frame_impulse[None] += imp
        vel = self.rig_vel[None]
        inv_m = self.rig_inv_mass[None]
        if two_way != 0 and inv_m > 0.0:
            vel = vel + imp * inv_m
            if ti.static(self.constrain_ground):
                vel[1] = 0.0
            self.rig_vel[None] = vel
        pos = self.rig_pos[None] + dt * vel
        self.rig_pos[None] = pos
        rot = self.rig_rot[None]
        for i in ti.static(range(self.num_parts)):
            self.part_center[i] = rot @ self.part_local_center[i] + pos

    def advance_rigid_body_async(self, dt: float, two_way: bool = True) -> None:
        """Advance rigid pose on GPU without host synchronization."""
        dt_f = float(dt)
        tw_i = 1 if two_way else 0
        if dt_f != self._cached_dt:
            self._step_dt[None] = dt_f
            self._cached_dt = dt_f
        if tw_i != self._cached_two_way:
            self._step_two_way[None] = tw_i
            self._cached_two_way = tw_i
        self.advance_rigid_body_kernel()

    def advance_rigid_body(self, dt: float, two_way: bool = True) -> np.ndarray:
        """Apply accumulated contact impulses and advance rigid pose by dt."""
        self.advance_rigid_body_async(dt, two_way=two_way)
        return self.rig_impulse[None].to_numpy()

    def get_world_part_boxes(self) -> list[dict]:
        """Return current world-space OBB dictionaries for visualization/export."""
        centers = self.part_center.to_numpy()
        halfs = self.part_half_extents.to_numpy()
        rots = self.part_rot.to_numpy()
        out = []
        for i, p in enumerate(self.parts):
            out.append(
                {
                    "name": p.name,
                    "center": centers[i].tolist(),
                    "half_extents": halfs[i].tolist(),
                    "rotation": rots[i].tolist(),
                }
            )
        return out

    @ti.func
    def query_sdf(self, x):
        """Return ``vec4(signed_distance, nx, ny, nz)`` in world space."""
        best_d = 1.0e9
        best_n = ti.Vector([0.0, 1.0, 0.0])

        for i in ti.static(range(MAX_SDF_PARTS)):
            if i < self.num_parts:
                p_loc = self.part_inv_rot[i] @ (x - self.part_center[i])
                b = self.part_half_extents[i]
                q = ti.abs(p_loc) - b
                q_pos = ti.max(q, 0.0)
                out_d = q_pos.norm()
                in_d = ti.min(ti.max(q.x, ti.max(q.y, q.z)), 0.0)
                d = out_d + in_d

                if d < best_d:
                    best_d = d
                    n_loc = ti.Vector([0.0, 1.0, 0.0])
                    if out_d > 1.0e-6:
                        sx = 1.0 if p_loc.x >= 0.0 else -1.0
                        sy = 1.0 if p_loc.y >= 0.0 else -1.0
                        sz = 1.0 if p_loc.z >= 0.0 else -1.0
                        n_loc = ti.Vector([sx * q_pos.x, sy * q_pos.y, sz * q_pos.z]) / out_d
                    else:
                        if q.x >= q.y and q.x >= q.z:
                            n_loc = ti.Vector([1.0 if p_loc.x >= 0.0 else -1.0, 0.0, 0.0])
                        elif q.y >= q.z:
                            n_loc = ti.Vector([0.0, 1.0 if p_loc.y >= 0.0 else -1.0, 0.0])
                        else:
                            n_loc = ti.Vector([0.0, 0.0, 1.0 if p_loc.z >= 0.0 else -1.0])
                    best_n = (self.part_rot[i] @ n_loc).normalized()

        return ti.Vector([best_d, best_n.x, best_n.y, best_n.z])
