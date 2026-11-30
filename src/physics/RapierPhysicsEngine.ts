import * as THREE from 'three';
import RAPIER from '@dimforge/rapier3d-compat';
import {
  BodyState,
  IPhysicsEngine,
  RigidBodySpec,
  SolverType,
} from './PhysicsEngine';

interface RapierEntry {
  id: string;
  spec: RigidBodySpec;
  body: RAPIER.RigidBody;
  collider: RAPIER.Collider;
  isFrozen: boolean;
}

let rapierInitialized = false;

export class RapierPhysicsEngine implements IPhysicsEngine {
  public readonly name = 'RAPIER3D';
  public readonly type: SolverType = 'rapier';

  private world: RAPIER.World | null = null;
  private entries = new Map<string, RapierEntry>();

  public async init(): Promise<void> {
    if (!rapierInitialized) {
      await RAPIER.init();
      rapierInitialized = true;
    }
    this.reset();
  }

  public reset(): void {
    if (this.world) {
      this.world.free();
      this.world = null;
    }
    this.entries.clear();
    this.world = new RAPIER.World({ x: 0, y: -9.81, z: 0 });
    this.world.integrationParameters.numSolverIterations = 6;
  }

  public dispose(): void {
    if (this.world) {
      this.world.free();
      this.world = null;
    }
    this.entries.clear();
  }

  public addBody(spec: RigidBodySpec): string {
    if (!this.world) throw new Error('Rapier world not initialized');

    let rbDesc: RAPIER.RigidBodyDesc;
    const isFrozen = Boolean(spec.startFrozen);

    if (spec.kind === 'static') {
      rbDesc = RAPIER.RigidBodyDesc.fixed();
    } else if (spec.kind === 'kinematic' || isFrozen) {
      rbDesc = RAPIER.RigidBodyDesc.kinematicPositionBased();
    } else {
      rbDesc = RAPIER.RigidBodyDesc.dynamic();
    }

    rbDesc.setTranslation(spec.position.x, spec.position.y, spec.position.z);
    if (spec.quaternion) {
      rbDesc.setRotation({
        x: spec.quaternion.x,
        y: spec.quaternion.y,
        z: spec.quaternion.z,
        w: spec.quaternion.w,
      });
    }
    rbDesc.setLinearDamping(spec.linearDamping ?? 0.08);
    rbDesc.setAngularDamping(spec.angularDamping ?? 0.14);

    const body = this.world.createRigidBody(rbDesc);

    let colDesc: RAPIER.ColliderDesc;
    if (spec.shape.type === 'box') {
      const [hx, hy, hz] = spec.shape.halfExtents;
      colDesc = RAPIER.ColliderDesc.cuboid(
        Math.max(0.02, hx),
        Math.max(0.02, hy),
        Math.max(0.02, hz)
      );
    } else {
      colDesc = RAPIER.ColliderDesc.ball(Math.max(0.02, spec.shape.radius));
    }

    colDesc.setRestitution(spec.restitution ?? 0.25);
    colDesc.setFriction(spec.friction ?? 0.65);
    if (spec.mass && spec.mass > 0 && spec.kind === 'dynamic') {
      colDesc.setMass(spec.mass);
    }

    // Frozen shards shouldn't block the aircraft until released
    if (isFrozen) {
      colDesc.setSensor(true);
    }

    const collider = this.world.createCollider(colDesc, body);

    this.entries.set(spec.id, {
      id: spec.id,
      spec,
      body,
      collider,
      isFrozen,
    });
    return spec.id;
  }

  public setKinematicTransform(
    id: string,
    position: THREE.Vector3,
    quaternion: THREE.Quaternion
  ): void {
    const entry = this.entries.get(id);
    if (!entry) return;
    entry.body.setNextKinematicTranslation({
      x: position.x,
      y: position.y,
      z: position.z,
    });
    entry.body.setNextKinematicRotation({
      x: quaternion.x,
      y: quaternion.y,
      z: quaternion.z,
      w: quaternion.w,
    });
  }

  public releaseBody(
    id: string,
    linearVelocity: THREE.Vector3,
    angularVelocity: THREE.Vector3
  ): void {
    const entry = this.entries.get(id);
    if (!entry || !entry.isFrozen) return;

    entry.isFrozen = false;
    entry.body.setBodyType(RAPIER.RigidBodyType.Dynamic, true);
    entry.collider.setSensor(false);
    if (entry.spec.mass && entry.spec.mass > 0) {
      entry.collider.setMass(entry.spec.mass);
    }
    entry.body.setLinvel(
      { x: linearVelocity.x, y: linearVelocity.y, z: linearVelocity.z },
      true
    );
    entry.body.setAngvel(
      { x: angularVelocity.x, y: angularVelocity.y, z: angularVelocity.z },
      true
    );
  }

  public applyImpulse(id: string, impulse: THREE.Vector3): void {
    const entry = this.entries.get(id);
    if (!entry || entry.isFrozen) return;
    entry.body.applyImpulse({ x: impulse.x, y: impulse.y, z: impulse.z }, true);
  }

  public setVelocity(
    id: string,
    linearVelocity: THREE.Vector3,
    angularVelocity?: THREE.Vector3
  ): void {
    const entry = this.entries.get(id);
    if (!entry || entry.isFrozen) return;
    entry.body.setLinvel(
      { x: linearVelocity.x, y: linearVelocity.y, z: linearVelocity.z },
      true
    );
    if (angularVelocity) {
      entry.body.setAngvel(
        { x: angularVelocity.x, y: angularVelocity.y, z: angularVelocity.z },
        true
      );
    }
  }

  public step(dt: number): void {
    if (!this.world) return;
    this.world.timestep = dt;
    this.world.step();
  }

  public getBodyState(id: string): BodyState | null {
    const entry = this.entries.get(id);
    if (!entry) return null;
    const t = entry.body.translation();
    const r = entry.body.rotation();
    const lv = entry.body.linvel();
    const av = entry.body.angvel();
    return {
      id: entry.id,
      position: new THREE.Vector3(t.x, t.y, t.z),
      quaternion: new THREE.Quaternion(r.x, r.y, r.z, r.w),
      linearVelocity: new THREE.Vector3(lv.x, lv.y, lv.z),
      angularVelocity: new THREE.Vector3(av.x, av.y, av.z),
      isFrozen: entry.isFrozen,
      isDynamic: entry.spec.kind === 'dynamic' && !entry.isFrozen,
    };
  }

  public getAllBodyStates(): BodyState[] {
    const out: BodyState[] = [];
    for (const id of this.entries.keys()) {
      const s = this.getBodyState(id);
      if (s) out.push(s);
    }
    return out;
  }

  public getActiveDynamicCount(): number {
    let count = 0;
    for (const entry of this.entries.values()) {
      if (entry.spec.kind === 'dynamic' && !entry.isFrozen) {
        count++;
      }
    }
    return count;
  }
}
