"""A small three-dimensional impulse solver for solid spheres and static planes."""

from dataclasses import dataclass, field
from itertools import combinations
from math import cos, isfinite, sin, sqrt
from typing import Optional


@dataclass(frozen=True)
class Vec3:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0

    def __iter__(self):
        return iter((self.x, self.y, self.z))

    def __add__(self, other):
        return Vec3(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other):
        return Vec3(self.x - other.x, self.y - other.y, self.z - other.z)

    def __mul__(self, scale):
        return Vec3(self.x * scale, self.y * scale, self.z * scale)

    def dot(self, other):
        return self.x * other.x + self.y * other.y + self.z * other.z

    def cross(self, other):
        return Vec3(self.y * other.z - self.z * other.y,
                    self.z * other.x - self.x * other.z,
                    self.x * other.y - self.y * other.x)


Quaternion = tuple[float, float, float, float]
UP = Vec3(0.0, 0.0, 1.0)


def advance_orientation(orientation: Quaternion, omega: Vec3, dt: float) -> Quaternion:
    speed = sqrt(omega.dot(omega))
    if speed == 0.0:
        return orientation
    half_angle = speed * dt * 0.5
    increment_w = cos(half_angle)
    increment_v = omega * (sin(half_angle) / speed)
    w, x, y, z = orientation
    v = Vec3(x, y, z)
    # Angular velocity is in world coordinates, so the increment multiplies on the left.
    result_w = increment_w * w - increment_v.dot(v)
    result_v = v * increment_w + increment_v * w + increment_v.cross(v)
    magnitude = sqrt(result_w * result_w + result_v.dot(result_v))
    return tuple(value / magnitude for value in (result_w, *result_v))


def check_surface(restitution, friction):
    if not isfinite(restitution) or not 0 <= restitution <= 1:
        raise ValueError('restitution must be in [0, 1]')
    if not isfinite(friction) or friction < 0:
        raise ValueError('friction must be non-negative')


@dataclass
class Sphere:
    id: str
    radius: float
    mass: float
    position: Vec3
    velocity: Vec3 = field(default_factory=Vec3)
    restitution: float = 0.5
    friction: float = 0.45
    angular_velocity: Vec3 = field(default_factory=Vec3)
    orientation: Quaternion = (1.0, 0.0, 0.0, 0.0)

    def __post_init__(self):
        if not isfinite(self.radius) or self.radius <= 0 or not isfinite(self.mass) or self.mass <= 0:
            raise ValueError('sphere radius and mass must be positive')
        check_surface(self.restitution, self.friction)

    @property
    def inverse_mass(self):
        return 1.0 / self.mass

    @property
    def inverse_inertia(self):
        # I = 2mr²/5 for a homogeneous solid sphere.
        return 2.5 / (self.mass * self.radius * self.radius)

    def velocity_at(self, arm: Vec3) -> Vec3:
        return self.velocity + self.angular_velocity.cross(arm)

    def apply_impulse(self, impulse: Vec3, arm: Vec3):
        self.velocity = self.velocity + impulse * self.inverse_mass
        self.angular_velocity = self.angular_velocity + arm.cross(impulse) * self.inverse_inertia


@dataclass(frozen=True)
class Floor:
    height: float = 0.0
    restitution: float = 0.4
    friction: float = 0.6

    def __post_init__(self):
        if not isfinite(self.height):
            raise ValueError('floor height must be finite')
        check_surface(self.restitution, self.friction)


@dataclass(frozen=True)
class Plane:
    normal: Vec3
    offset: float
    restitution: float = 0.4
    friction: float = 0.6

    def __post_init__(self):
        if not isfinite(self.offset) or not isfinite(self.normal.dot(self.normal)):
            raise ValueError('plane normal and offset must be finite')
        if abs(self.normal.dot(self.normal) - 1.0) > 1e-6:
            raise ValueError('plane normal must be a unit vector')
        check_surface(self.restitution, self.friction)


@dataclass
class Contact:
    a: Sphere
    b: Optional[Sphere]
    normal: Vec3  # Points from b (or the floor) toward a.
    depth: float
    restitution: float
    friction: float
    arm_a: Vec3 = field(init=False)
    arm_b: Vec3 = field(init=False)
    inverse_mass: float = field(init=False)
    tangent_inverse_mass: float = field(init=False)
    bounce_speed: float = 0.0
    normal_impulse: float = 0.0
    tangent_impulse: Vec3 = field(default_factory=Vec3)

    def __post_init__(self):
        self.arm_a = self.normal * -self.a.radius
        self.arm_b = self.normal * self.b.radius if self.b else Vec3()
        self.inverse_mass = self.a.inverse_mass + (self.b.inverse_mass if self.b else 0.0)
        # On a sphere the normal impulse has no lever arm. Tangential impulses do.
        self.tangent_inverse_mass = self.inverse_mass + 2.5 * self.inverse_mass

    def relative_velocity(self):
        velocity_b = self.b.velocity_at(self.arm_b) if self.b else Vec3()
        return self.a.velocity_at(self.arm_a) - velocity_b

    def apply(self, impulse):
        self.a.apply_impulse(impulse, self.arm_a)
        if self.b:
            self.b.apply_impulse(impulse * -1.0, self.arm_b)

    def solve_velocity(self):
        normal_speed = self.relative_velocity().dot(self.normal)
        previous = self.normal_impulse
        self.normal_impulse = max(0.0, previous + (self.bounce_speed - normal_speed) / self.inverse_mass)
        self.apply(self.normal * (self.normal_impulse - previous))

        velocity = self.relative_velocity()
        tangent_speed = velocity - self.normal * velocity.dot(self.normal)
        candidate = self.tangent_impulse - tangent_speed * (1.0 / self.tangent_inverse_mass)
        magnitude = sqrt(candidate.dot(candidate))
        limit = self.friction * self.normal_impulse
        if magnitude > limit:
            candidate = candidate * (limit / magnitude)
        self.apply(candidate - self.tangent_impulse)
        self.tangent_impulse = candidate

    def correct_position(self):
        # Correct penetration separately so resting bodies do not gain kinetic energy.
        error = max(self.depth - 1e-5, 0.0)
        correction = self.normal * (0.85 * error / self.inverse_mass)
        self.a.position = self.a.position + correction * self.a.inverse_mass
        if self.b:
            self.b.position = self.b.position - correction * self.b.inverse_mass


class World:
    def __init__(self, spheres, gravity=Vec3(0.0, 0.0, -9.81), floor=Floor(), planes=()):
        self.spheres = tuple(spheres)
        self.gravity = gravity
        self.floor = floor
        ground = () if floor is None else (Plane(UP, floor.height, floor.restitution, floor.friction),)
        self.planes = ground + tuple(planes)

    def contacts(self):
        for plane in self.planes:
            for body in self.spheres:
                depth = plane.offset + body.radius - plane.normal.dot(body.position)
                if depth >= 0:
                    yield Contact(body, None, plane.normal, depth, min(body.restitution, plane.restitution),
                                  sqrt(body.friction * plane.friction))
        for a, b in combinations(self.spheres, 2):
            delta = a.position - b.position
            distance_squared = delta.dot(delta)
            radius_sum = a.radius + b.radius
            if distance_squared > radius_sum * radius_sum:
                continue
            distance = sqrt(distance_squared)
            if distance > 1e-12:
                normal = delta * (1.0 / distance)
            else:
                axis = b.velocity - a.velocity
                speed = sqrt(axis.dot(axis))
                normal = axis * (1.0 / speed) if speed > 1e-12 else Vec3(1.0, 0.0, 0.0)
            yield Contact(a, b, normal, radius_sum - distance, min(a.restitution, b.restitution),
                          sqrt(a.friction * b.friction))

    def step(self, dt: float):
        if not isfinite(dt) or dt <= 0:
            raise ValueError('time step must be positive and finite')
        for body in self.spheres:
            body.velocity = body.velocity + self.gravity * dt
            body.position = body.position + body.velocity * dt

        contacts = list(self.contacts())
        for contact in contacts:
            approach_speed = contact.relative_velocity().dot(contact.normal)
            if approach_speed < -0.3:
                contact.bounce_speed = -contact.restitution * approach_speed
        for _ in range(8):
            for contact in contacts:
                contact.solve_velocity()
        for _ in range(3):
            for contact in list(self.contacts()):
                contact.correct_position()
        for body in self.spheres:
            body.orientation = advance_orientation(body.orientation, body.angular_velocity, dt)
