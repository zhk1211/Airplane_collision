import * as THREE from 'three';
import {
  BodyState,
  IPhysicsEngine,
  RigidBodySpec,
  SolverType,
} from './PhysicsEngine';

interface CustomBody {
  id: string;
  spec: RigidBodySpec;
  position: THREE.Vector3;
  quaternion: THREE.Quaternion;
  linearVelocity: THREE.Vector3;
  angularVelocity: THREE.Vector3;
  invMass: number;
  radius: number;
  halfExtents: THREE.Vector3;
  restitution: number;
  friction: number;
  linearDamping: number;
  angularDamping: number;
  isFrozen: boolean;
}

/**
 * Clean, from-scratch Rigid-Body Physics Solver (Phase-2 Baseline).
 *
 * Implements:
 * - Fixed-timestep Symplectic Euler integration
 * - Quaternion angular integration
 * - Ground-plane contact with restitution & Coulomb friction
 * - Two-way sphere/AABB impulse-based collision response + Baumgarte separation
 *
 * Ready to be extended with BVH broadphase, GJK/EPA, and sequential impulses.
 */
export class CustomRigidBodyEngine implements IPhysicsEngine {
  public readonly name = 'CUSTOM';
  public readonly type: SolverType = 'custom';

  private bodies = new Map<string, CustomBody>();
  private gravity = new THREE.Vector3(0, -9.81, 0);

  public async init(): Promise<void> {
    this.reset();
  }

  public reset(): void {
    this.bodies.clear();
  }

  public dispose(): void {
    this.bodies.clear();
  }

  public addBody(spec: RigidBodySpec): string {
    const isFrozen = Boolean(spec.startFrozen);
    const isDynamic = spec.kind === 'dynamic';
    const mass = spec.mass ?? 1.0;

    let halfExtents: THREE.Vector3;
    let radius: number;
    if (spec.shape.type === 'box') {
      halfExtents = new THREE.Vector3(...spec.shape.halfExtents);
      radius = Math.max(0.06, Math.min(halfExtents.x, halfExtents.y, halfExtents.z));
    } else {
      radius = spec.shape.radius;
      halfExtents = new THREE.Vector3(radius, radius, radius);
    }

    const body: CustomBody = {
      id: spec.id,
      spec,
      position: spec.position.clone(),
      quaternion: spec.quaternion ? spec.quaternion.clone() : new THREE.Quaternion(),
      linearVelocity: new THREE.Vector3(),
      angularVelocity: new THREE.Vector3(),
      invMass: isDynamic ? 1 / Math.max(0.05, mass) : 0,
      radius,
      halfExtents,
      restitution: spec.restitution ?? 0.28,
      friction: spec.friction ?? 0.65,
      linearDamping: spec.linearDamping ?? 0.08,
      angularDamping: spec.angularDamping ?? 0.16,
      isFrozen,
    };

    this.bodies.set(spec.id, body);
    return spec.id;
  }

  public setKinematicTransform(
    id: string,
    position: THREE.Vector3,
    quaternion: THREE.Quaternion
  ): void {
    const b = this.bodies.get(id);
    if (!b) return;
    b.position.copy(position);
    b.quaternion.copy(quaternion);
  }

  public releaseBody(
    id: string,
    linearVelocity: THREE.Vector3,
    angularVelocity: THREE.Vector3
  ): void {
    const b = this.bodies.get(id);
    if (!b || !b.isFrozen) return;
    b.isFrozen = false;
    b.linearVelocity.copy(linearVelocity);
    b.angularVelocity.copy(angularVelocity);
  }

  public applyImpulse(id: string, impulse: THREE.Vector3): void {
    const b = this.bodies.get(id);
    if (!b || b.isFrozen || b.invMass === 0) return;
    b.linearVelocity.addScaledVector(impulse, b.invMass);
  }

  public setVelocity(
    id: string,
    linearVelocity: THREE.Vector3,
    angularVelocity?: THREE.Vector3
  ): void {
    const b = this.bodies.get(id);
    if (!b || b.isFrozen) return;
    b.linearVelocity.copy(linearVelocity);
    if (angularVelocity) {
      b.angularVelocity.copy(angularVelocity);
    }
  }

  public step(dt: number): void {
    const dynamicBodies: CustomBody[] = [];
    const staticBodies: CustomBody[] = [];

    for (const b of this.bodies.values()) {
      if (b.spec.kind === 'dynamic' && !b.isFrozen) {
        dynamicBodies.push(b);
      } else if (b.spec.kind === 'static') {
        staticBodies.push(b);
      }
    }

    // 1. Symplectic Euler velocity & position integration
    const tmpQ = new THREE.Quaternion();
    for (const b of dynamicBodies) {
      b.linearVelocity.addScaledVector(this.gravity, dt);
      const linDamp = Math.max(0, 1 - b.linearDamping * dt);
      const angDamp = Math.max(0, 1 - b.angularDamping * dt);
      b.linearVelocity.multiplyScalar(linDamp);
      b.angularVelocity.multiplyScalar(angDamp);

      b.position.addScaledVector(b.linearVelocity, dt);

      // Quaternion integration: q' = q + 0.5 * dt * (w, 0) * q
      const wx = b.angularVelocity.x;
      const wy = b.angularVelocity.y;
      const wz = b.angularVelocity.z;
      tmpQ.set(wx, wy, wz, 0).multiply(b.quaternion);
      b.quaternion.x += 0.5 * dt * tmpQ.x;
      b.quaternion.y += 0.5 * dt * tmpQ.y;
      b.quaternion.z += 0.5 * dt * tmpQ.z;
      b.quaternion.w += 0.5 * dt * tmpQ.w;
      b.quaternion.normalize();
    }

    // 2. Ground plane contact (y = 0) with restitution + Coulomb friction
    for (const b of dynamicBodies) {
      const supportY = b.spec.shape.type === 'sphere' ? b.radius : Math.min(b.halfExtents.y, b.radius * 1.15);
      const penetration = supportY - b.position.y;
      if (penetration > 0) {
        b.position.y = supportY;
        if (b.linearVelocity.y < 0) {
          const vn = b.linearVelocity.y;
          const restitution = Math.abs(vn) < 0.7 ? 0 : b.restitution;
          b.linearVelocity.y = -vn * restitution;

          // Tangential Coulomb friction
          const frictionFactor = Math.max(0, 1 - b.friction * dt * 12);
          b.linearVelocity.x *= frictionFactor;
          b.linearVelocity.z *= frictionFactor;
          b.angularVelocity.multiplyScalar(Math.max(0, 1 - b.friction * dt * 8));

          // Subtle rolling torque from ground impact
          if (Math.abs(vn) > 1.2) {
            b.angularVelocity.x += (b.linearVelocity.z * 0.25) * dt;
            b.angularVelocity.z -= (b.linearVelocity.x * 0.25) * dt;
          }
        }
      }
    }

    // 3. Dynamic vs Static AABB collisions
    for (const d of dynamicBodies) {
      for (const s of staticBodies) {
        if (s.id === 'ground') continue;
        this.resolveSphereVsBox(d, s);
      }
    }

    // 4. Two-way Dynamic vs Dynamic collisions
    const n = dynamicBodies.length;
    const diff = new THREE.Vector3();
    const relVel = new THREE.Vector3();
    for (let i = 0; i < n; i++) {
      const a = dynamicBodies[i];
      for (let j = i + 1; j < n; j++) {
        const b = dynamicBodies[j];
        diff.subVectors(b.position, a.position);
        const minDist = a.radius + b.radius;
        const distSq = diff.lengthSq();
        if (distSq < minDist * minDist && distSq > 1e-8) {
          const dist = Math.sqrt(distSq);
          const normal = diff.multiplyScalar(1 / dist);
          const overlap = minDist - dist;

          const invMassSum = a.invMass + b.invMass;
          if (invMassSum <= 0) continue;

          // Positional correction
          const corr = (overlap * 0.8) / invMassSum;
          a.position.addScaledVector(normal, -corr * a.invMass);
          b.position.addScaledVector(normal, corr * b.invMass);

          // Normal impulse
          relVel.subVectors(b.linearVelocity, a.linearVelocity);
          const velAlongNormal = relVel.dot(normal);
          if (velAlongNormal < 0) {
            const e = Math.min(a.restitution, b.restitution);
            const jImp = (-(1 + e) * velAlongNormal) / invMassSum;
            a.linearVelocity.addScaledVector(normal, -jImp * a.invMass);
            b.linearVelocity.addScaledVector(normal, jImp * b.invMass);
          }
        }
      }
    }
  }

  private resolveSphereVsBox(dyn: CustomBody, stat: CustomBody): void {
    const cx = Math.max(
      stat.position.x - stat.halfExtents.x,
      Math.min(dyn.position.x, stat.position.x + stat.halfExtents.x)
    );
    const cy = Math.max(
      stat.position.y - stat.halfExtents.y,
      Math.min(dyn.position.y, stat.position.y + stat.halfExtents.y)
    );
    const cz = Math.max(
      stat.position.z - stat.halfExtents.z,
      Math.min(dyn.position.z, stat.position.z + stat.halfExtents.z)
    );

    const dx = dyn.position.x - cx;
    const dy = dyn.position.y - cy;
    const dz = dyn.position.z - cz;
    const distSq = dx * dx + dy * dy + dz * dz;
    const r = dyn.radius;

    if (distSq < r * r && distSq > 1e-8) {
      const dist = Math.sqrt(distSq);
      const nx = dx / dist;
      const ny = dy / dist;
      const nz = dz / dist;
      const pen = r - dist;
      dyn.position.x += nx * pen;
      dyn.position.y += ny * pen;
      dyn.position.z += nz * pen;

      const vn =
        dyn.linearVelocity.x * nx +
        dyn.linearVelocity.y * ny +
        dyn.linearVelocity.z * nz;
      if (vn < 0) {
        const j = -(1 + dyn.restitution) * vn;
        dyn.linearVelocity.x += nx * j;
        dyn.linearVelocity.y += ny * j;
        dyn.linearVelocity.z += nz * j;
      }
    }
  }

  public getBodyState(id: string): BodyState | null {
    const b = this.bodies.get(id);
    if (!b) return null;
    return {
      id: b.id,
      position: b.position.clone(),
      quaternion: b.quaternion.clone(),
      linearVelocity: b.linearVelocity.clone(),
      angularVelocity: b.angularVelocity.clone(),
      isFrozen: b.isFrozen,
      isDynamic: b.spec.kind === 'dynamic' && !b.isFrozen,
    };
  }

  public getAllBodyStates(): BodyState[] {
    const out: BodyState[] = [];
    for (const b of this.bodies.values()) {
      out.push({
        id: b.id,
        position: b.position.clone(),
        quaternion: b.quaternion.clone(),
        linearVelocity: b.linearVelocity.clone(),
        angularVelocity: b.angularVelocity.clone(),
        isFrozen: b.isFrozen,
        isDynamic: b.spec.kind === 'dynamic' && !b.isFrozen,
      });
    }
    return out;
  }

  public getActiveDynamicCount(): number {
    let count = 0;
    for (const b of this.bodies.values()) {
      if (b.spec.kind === 'dynamic' && !b.isFrozen) count++;
    }
    return count;
  }
}
