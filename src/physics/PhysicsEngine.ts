import * as THREE from 'three';

export type SolverType = 'rapier' | 'custom';

export type BodyKind = 'dynamic' | 'kinematic' | 'static';

export type ColliderShape =
  | { type: 'box'; halfExtents: [number, number, number] }
  | { type: 'sphere'; radius: number };

export interface RigidBodySpec {
  id: string;
  kind: BodyKind;
  shape: ColliderShape;
  position: THREE.Vector3;
  quaternion?: THREE.Quaternion;
  mass?: number;
  restitution?: number;
  friction?: number;
  linearDamping?: number;
  angularDamping?: number;
  /** If true, body starts asleep/frozen as kinematic until releaseBody() is called */
  startFrozen?: boolean;
  category?: 'aircraft' | 'glass' | 'steel' | 'nose' | 'debris' | 'world' | 'sandbox';
}

export interface BodyState {
  id: string;
  position: THREE.Vector3;
  quaternion: THREE.Quaternion;
  linearVelocity: THREE.Vector3;
  angularVelocity: THREE.Vector3;
  isFrozen: boolean;
  isDynamic: boolean;
}

/**
 * Modular Physics Engine Interface.
 *
 * Designed specifically for Phase 2 of the ACG project:
 * You can replace RapierPhysicsEngine with your own hand-crafted C++/WASM/TS
 * rigid-body solver (BVH, GJK/EPA, PGS/XPBD) simply by implementing this interface.
 */
export interface IPhysicsEngine {
  readonly name: string;
  readonly type: SolverType;

  init(): Promise<void>;
  reset(): void;
  dispose(): void;

  addBody(spec: RigidBodySpec): string;
  setKinematicTransform(id: string, position: THREE.Vector3, quaternion: THREE.Quaternion): void;

  /** Unfreeze a pre-fractured shard into a dynamic body with an initial impulse/velocity */
  releaseBody(
    id: string,
    linearVelocity: THREE.Vector3,
    angularVelocity: THREE.Vector3
  ): void;

  applyImpulse(id: string, impulse: THREE.Vector3): void;
  setVelocity(id: string, linearVelocity: THREE.Vector3, angularVelocity?: THREE.Vector3): void;

  step(dt: number): void;

  getBodyState(id: string): BodyState | null;
  getAllBodyStates(): BodyState[];
  getActiveDynamicCount(): number;
}
