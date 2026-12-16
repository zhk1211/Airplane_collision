import * as THREE from 'three';
import { IPhysicsEngine } from '../physics/PhysicsEngine';
import { AircraftCollisionRig } from '../physics/StructuralCollisionSystem';
import { AircraftBuildResult, buildAircraft } from '../scene/AircraftBuilder';
import { buildHangarComplex, HangarBuildResult } from '../scene/HangarBuilder';
import { buildWetTarmac } from '../scene/TarmacBuilder';
import { buildLightingRig, LightingRig } from '../vfx/LightingRig';
import { VfxManager } from '../vfx/VfxManager';
import { OilSlick } from '../vfx/OilSlick';
import { VolumetricPyro } from '../vfx/VolumetricPyro';
import { CameraDirector } from '../camera/CameraDirector';
import { SoundEngine } from '../vfx/SoundEngine';
import { loadPhase2GlassReplay, Phase2GlassReplay } from '../physics/Phase2GlassReplay';
import { loadPhase2CollapseReplay, Phase2CollapseReplay } from '../physics/Phase2CollapseReplay';

export const TOTAL_FRAMES = 288;
export const FPS = 24;
export const TOTAL_DURATION = TOTAL_FRAMES / FPS; // 12.0 seconds full Tenet cinema edit!

interface TrackedDebris {
  id: string;
  mesh: THREE.Mesh;
  bayKey?: string;
  kind: 'glass' | 'steel' | 'wall' | 'nose' | 'column_fly';
  released: boolean;
  distFromImpact: number;
  halfExtents: THREE.Vector3;
  radialDir?: THREE.Vector3;
  localOffset?: THREE.Vector3;
  initialPosition?: THREE.Vector3;
  initialQuaternion?: THREE.Quaternion;
}

export class HangarCrashScene {
  public readonly scene = new THREE.Scene();
  public readonly vfx: VfxManager;
  public readonly oilSlick: OilSlick;
  public readonly pyro: VolumetricPyro;
  public readonly lighting: LightingRig;

  private aircraft: AircraftBuildResult;
  private hangar: HangarBuildResult;
  private collisionRig: AircraftCollisionRig;
  private phase2Glass: Phase2GlassReplay | null = null;
  public phase2GlassLoaded = false;
  private phase2Collapse: Phase2CollapseReplay | null = null;
  public phase2CollapseLoaded = false;
  private debris: TrackedDebris[] = [];
  private shatteredBays = new Set<string>();
  private engine: IPhysicsEngine;
  private cameraDirector: CameraDirector;
  private sound: SoundEngine;

  // 90-degree HEAD-ON perpendicular trajectory straight into Oslo Freeport Hangar 04 (x = 0, z = -20)!
  private readonly aircraftScale = 1.85;
  private readonly yaw = Math.PI / 2; // local +X nose points straight along -Z!
  private readonly forwardDir = new THREE.Vector3(0, 0, -1);
  private readonly startPos = new THREE.Vector3(0, 0, 84.0);
  private readonly impactS = 76.8; // At s=76.8, root.z = +7.2 -> nose tip (27.3m ahead) hits glass at z = -20.1!
  private readonly stopS = 100.5;  // 400-ton 747 plows 23.7m deep into the cavernous 46m hangar atrium!

  // Simulation state
  public simTime = 0;
  public currentFrame = 0;
  private glassTriggered = false;
  private noseTriggered = false;
  private impactStartTime = -1;
  private fireStartTime = -1;
  public oilSpread = 0;
  public oilBurn = 0;
  public lastFireLightLevel = 0;
  private pyroAge = 0;

  // Debug overlays
  public showVelocityVectors = false;
  public showWireframe = false;
  private velLines: THREE.LineSegments;
  private velPositions: Float32Array;
  private maxVelLines = 260;

  constructor(
    renderer: THREE.WebGLRenderer,
    engine: IPhysicsEngine,
    cameraDirector: CameraDirector,
    sound: SoundEngine
  ) {
    this.engine = engine;
    this.cameraDirector = cameraDirector;
    this.sound = sound;

    this.scene.background = new THREE.Color('#03050a');

    // Build visual environment with HDR IBL & multi-shadow lighting
    this.lighting = buildLightingRig(this.scene, renderer);
    const tarmac = buildWetTarmac();
    this.scene.add(tarmac.root);

    this.oilSlick = new OilSlick(this.scene);
    this.pyro = new VolumetricPyro(this.scene);

    this.hangar = buildHangarComplex();
    this.scene.add(this.hangar.root);

    this.aircraft = buildAircraft();
    this.scene.add(this.aircraft.root);

    this.collisionRig = new AircraftCollisionRig(this.aircraftScale);

    // Add all fracturable hangar shards & nose chunks to scene
    for (const s of this.hangar.shards) {
      this.scene.add(s.mesh);
    }
    for (const n of this.aircraft.noseChunks) {
      this.scene.add(n.mesh);
    }

    this.vfx = new VfxManager(this.scene);

    // Debug velocity vector lines
    this.velPositions = new Float32Array(this.maxVelLines * 2 * 3);
    const velGeo = new THREE.BufferGeometry();
    velGeo.setAttribute('position', new THREE.BufferAttribute(this.velPositions, 3));
    const velMat = new THREE.LineBasicMaterial({ color: '#38bdf8' });
    this.velLines = new THREE.LineSegments(velGeo, velMat);
    this.velLines.visible = false;
    this.velLines.frustumCulled = false;
    this.scene.add(this.velLines);

    this.resetSimulation();
  }

  public getAircraftPose(): { pos: THREE.Vector3; quat: THREE.Quaternion } {
    return {
      pos: this.aircraft.root.position.clone(),
      quat: this.aircraft.root.quaternion.clone(),
    };
  }

  public setPhysicsEngine(engine: IPhysicsEngine): void {
    this.engine = engine;
    this.resetSimulation();
  }

  public async initPhase2Glass(): Promise<boolean> {
    const replay = await loadPhase2GlassReplay(this.hangar.intactBayPanes);
    if (!replay) return false;
    this.phase2Glass = replay;
    this.phase2GlassLoaded = true;
    this.scene.add(replay.root);
    replay.setWireframe(this.showWireframe);
    for (const d of this.debris) {
      if (d.kind === 'glass' && d.bayKey && replay.coveredBays.has(d.bayKey)) {
        d.mesh.visible = false;
      }
    }
    this.phase2Glass.update(this.simTime);
    return true;
  }

  public async initPhase2Collapse(): Promise<boolean> {
    const replay = await loadPhase2CollapseReplay(this.hangar.collapsibleRoofGroup);
    if (!replay) return false;
    this.phase2Collapse = replay;
    this.phase2CollapseLoaded = true;
    this.scene.add(replay.root);
    replay.setWireframe(this.showWireframe);
    for (const col of this.hangar.steelColumns) {
      if (replay.replacedColumns.has(col.id)) {
        col.intactMesh.visible = false;
        col.lowerStubMesh.visible = false;
        col.upperStubMesh.visible = false;
        col.flyingBeamMesh.visible = false;
      }
    }
    for (const d of this.debris) {
      if (d.kind === 'steel' && d.bayKey && /^bay_[2-7]_/.test(d.bayKey)) {
        d.released = true;
        d.mesh.visible = false;
      }
    }
    this.phase2Collapse.reset();
    return true;
  }

  public setWireframe(enabled: boolean): void {
    this.showWireframe = enabled;
    if (this.phase2Glass) this.phase2Glass.setWireframe(enabled);
    if (this.phase2Collapse) this.phase2Collapse.setWireframe(enabled);
    for (const d of this.debris) {
      const mat = d.mesh.material as THREE.MeshStandardMaterial;
      if ('wireframe' in mat) mat.wireframe = enabled;
    }
  }

  public setVelocityVectors(enabled: boolean): void {
    this.showVelocityVectors = enabled;
    this.velLines.visible = enabled;
  }

  /**
   * Computes aircraft world position, quaternion, and forward speed at time t (seconds).
   */
  private evalAircraftPose(t: number): {
    pos: THREE.Vector3;
    quat: THREE.Quaternion;
    speed: number;
  } {
    const tImpact = 115 / FPS; // 4.79s (hits glass right during Cut 2 Cockpit POV!)
    const tStop = 232 / FPS;   // 9.67s (grinds to a halt deep inside the hangar!)
    const cruiseSpeed = this.impactS / tImpact; // ~16.0 m/s

    let s = 0;
    let speed = 0;
    let pitch = 0;
    let roll = 0;

    if (t <= tImpact) {
      s = cruiseSpeed * t;
      speed = cruiseSpeed;
    } else if (t <= tStop) {
      const u = (t - tImpact) / (tStop - tImpact);
      const decel = 1 - Math.pow(1 - u, 2.25);
      s = this.impactS + (this.stopS - this.impactS) * decel;
      speed = ((this.stopS - this.impactS) / (tStop - tImpact)) * 2.25 * Math.pow(1 - u, 1.25);
      pitch = -0.025 * Math.sin(u * Math.PI * 0.85) - 0.012 * u;
      roll = Math.sin(u * Math.PI * 4.5) * 0.015 * (1 - u);
    } else {
      s = this.stopS;
      speed = 0;
      pitch = -0.012;
      roll = 0;
    }

    const pos = this.startPos.clone().addScaledVector(this.forwardDir, s);
    const euler = new THREE.Euler(roll, this.yaw, pitch, 'YXZ');
    const quat = new THREE.Quaternion().setFromEuler(euler);
    return { pos, quat, speed };
  }

  public resetSimulation(): void {
    this.simTime = 0;
    this.currentFrame = 0;
    this.glassTriggered = false;
    this.noseTriggered = false;
    this.impactStartTime = -1;
    this.fireStartTime = -1;
    this.oilSpread = 0;
    this.oilBurn = 0;
    this.lastFireLightLevel = 0;
    this.pyroAge = 0;
    this.debris = [];
    this.shatteredBays.clear();

    this.engine.reset();
    this.vfx.reset();
    this.oilSlick.reset();
    this.pyro.reset();

    // Reset ductile plastic deformations, roof & all shearable steel columns!
    this.aircraft.applyPlasticDeformation(0, 0);
    this.hangar.resetColumns();
    this.hangar.resetRoof();
    if (this.phase2Collapse) {
      for (const col of this.hangar.steelColumns) {
        if (this.phase2Collapse.replacedColumns.has(col.id)) {
          col.intactMesh.visible = false;
        }
      }
      this.phase2Collapse.reset();
    }

    // Restore all seamless pristine intact glass panes (ZERO cracks before impact!)
    for (const bp of this.hangar.intactBayPanes) {
      bp.mesh.visible = true;
    }
    if (this.phase2Glass) {
      this.phase2Glass.reset();
      this.phase2Glass.update(0);
    }

    // 1. Static Ground Plane
    this.engine.addBody({
      id: 'ground',
      kind: 'static',
      shape: { type: 'box', halfExtents: [120, 0.5, 120] },
      position: new THREE.Vector3(0, -0.5, 0),
      restitution: 0.22,
      friction: 0.72,
      category: 'world',
    });

    // 2. Static Hangar Walls (so shards bounce realistically off walls & side hangars)
    for (const sc of this.hangar.staticColliders) {
      this.engine.addBody({
        id: sc.id,
        kind: 'static',
        shape: { type: 'box', halfExtents: sc.halfExtents },
        position: sc.position.clone(),
        restitution: 0.25,
        friction: 0.65,
        category: 'world',
      });
    }

    // 3. Place aircraft at t = 0
    const { pos, quat } = this.evalAircraftPose(0);
    this.aircraft.root.position.copy(pos);
    this.aircraft.root.quaternion.copy(quat);

    // Kinematic collider for true-scale 60m aircraft fuselage
    this.engine.addBody({
      id: 'aircraft_hull',
      kind: 'kinematic',
      shape: { type: 'box', halfExtents: [18.0, 4.0, 3.8] },
      position: pos.clone().add(new THREE.Vector3(0, 6.0, 0)),
      quaternion: quat.clone(),
      category: 'aircraft',
    });

    // 4. Register Hangar Glass Shards, Horizontal Transoms, Wing-Slice Wall Panels & Snappable Steel Girders
    for (const s of this.hangar.shards) {
      s.mesh.position.copy(s.initialPosition);
      s.mesh.quaternion.copy(s.initialQuaternion);
      s.mesh.visible = s.kind !== 'glass';

      this.engine.addBody({
        id: s.id,
        kind: 'dynamic',
        shape: { type: 'box', halfExtents: s.halfExtents },
        position: s.initialPosition.clone(),
        quaternion: s.initialQuaternion.clone(),
        mass: s.mass,
        restitution: s.kind === 'glass' ? 0.28 : 0.18,
        friction: s.kind === 'glass' ? 0.58 : 0.78,
        linearDamping: 0.08,
        angularDamping: 0.14,
        startFrozen: true,
        category: s.kind === 'wall' ? 'steel' : s.kind,
      });

      this.debris.push({
        id: s.id,
        mesh: s.mesh,
        bayKey: s.bayKey,
        kind: s.kind,
        released: false,
        distFromImpact: s.distFromImpact,
        halfExtents: new THREE.Vector3(...s.halfExtents),
        initialPosition: s.initialPosition.clone(),
        initialQuaternion: s.initialQuaternion.clone(),
      });
    }

    // Register free-flying snapped steel I-beam girder sections (start frozen & hidden until column snaps!)
    for (const col of this.hangar.steelColumns) {
      this.engine.addBody({
        id: col.flyingBeamId,
        kind: 'dynamic',
        shape: { type: 'box', halfExtents: col.flyingHalfExtents },
        position: col.flyingInitialPos.clone(),
        quaternion: new THREE.Quaternion(),
        mass: 220,
        restitution: 0.16,
        friction: 0.82,
        linearDamping: 0.08,
        angularDamping: 0.16,
        startFrozen: true,
        category: 'steel',
      });

      this.debris.push({
        id: col.flyingBeamId,
        mesh: col.flyingBeamMesh,
        kind: 'column_fly',
        released: false,
        distFromImpact: Math.abs(col.colX),
        halfExtents: new THREE.Vector3(...col.flyingHalfExtents),
        initialPosition: col.flyingInitialPos.clone(),
        initialQuaternion: new THREE.Quaternion(),
      });
    }

    // 5. Register Pre-Fractured Aircraft Nose Flaps (scaled 1.85x to match true-scale 747!)
    this.aircraft.intactNoseGroup.visible = true;
    for (const n of this.aircraft.noseChunks) {
      const worldPos = n.localOffset.clone().multiplyScalar(this.aircraftScale).applyQuaternion(quat).add(pos);
      const localQ = n.mesh.quaternion.clone();
      const worldQ = quat.clone().multiply(localQ);

      n.mesh.scale.setScalar(this.aircraftScale);
      n.mesh.position.copy(worldPos);
      n.mesh.quaternion.copy(worldQ);
      n.mesh.visible = false;

      this.engine.addBody({
        id: n.id,
        kind: 'dynamic',
        shape: { type: 'box', halfExtents: n.halfExtents },
        position: worldPos,
        quaternion: worldQ,
        mass: n.mass,
        restitution: 0.24,
        friction: 0.72,
        linearDamping: 0.06,
        angularDamping: 0.12,
        startFrozen: true,
        category: 'nose',
      });

      this.debris.push({
        id: n.id,
        mesh: n.mesh,
        kind: 'nose',
        released: false,
        distFromImpact: 0,
        halfExtents: new THREE.Vector3(...n.halfExtents),
        radialDir: n.radialDir.clone(),
        localOffset: n.localOffset.clone(),
        initialQuaternion: localQ.clone(),
      });
    }

    this.setWireframe(this.showWireframe);
  }

  /**
   * Deterministically seeks to any target frame by resetting & stepping forward.
   */
  public seekToFrame(targetFrame: number): void {
    const clamped = Math.max(0, Math.min(TOTAL_FRAMES, Math.round(targetFrame)));
    this.resetSimulation();
    const dt = 1 / 60;
    const targetTime = clamped / FPS;
    while (this.simTime < targetTime - 1e-4) {
      this.stepSimulation(Math.min(dt, targetTime - this.simTime), true);
    }
  }

  public stepSimulation(dt: number, silent = false): void {
    if (this.simTime >= TOTAL_DURATION) {
      if (this.phase2Glass) this.phase2Glass.update(this.simTime);
      if (this.phase2Collapse) this.phase2Collapse.update(this.simTime);
      this.vfx.update(dt, this.simTime);
      this.oilSlick.update(this.simTime, this.oilSpread, this.oilBurn);
      this.pyro.update(this.simTime, this.pyroAge, this.vfx.toggles.fire);
      const fireLit = this.vfx.toggles.fire ? Math.min(1.1, Math.exp(-Math.max(0, this.pyroAge - 1.2) * 0.22)) : 0;
      this.lighting.update(performance.now() * 0.001, fireLit, this.oilBurn);
      this.sound.updateJetLevel(0, false);
      return;
    }

    this.simTime = Math.min(TOTAL_DURATION, this.simTime + dt);
    this.currentFrame = Math.min(TOTAL_FRAMES, Math.floor(this.simTime * FPS));

    // 1. Update Aircraft Pose
    const { pos, quat, speed } = this.evalAircraftPose(this.simTime);
    this.aircraft.root.position.copy(pos);
    this.aircraft.root.quaternion.copy(quat);

    // Spin 4 turbofan rotors
    const spinRate = speed > 0.2 ? 22.0 : 4.5;
    for (const rotor of this.aircraft.fanRotors) {
      rotor.rotation.x += spinRate * dt;
    }

    // Pulse red anti-collision strobe beacons
    const strobe = Math.sin(this.simTime * 8.5) > 0.72 ? 1.0 : 0.12;
    for (const b of this.aircraft.beacons) {
      (b.material as THREE.MeshBasicMaterial).color.setRGB(strobe, strobe * 0.08, strobe * 0.08);
    }

    // Update kinematic hull collider
    const hullPos = new THREE.Vector3(-0.5, 3.2, 0).multiplyScalar(this.aircraftScale).applyQuaternion(quat).add(pos);
    this.engine.setKinematicTransform('aircraft_hull', hullPos, quat);

    if (!silent) {
      this.sound.updateJetLevel(speed / 16.0, true);
    }

    // 2. Keep un-released nose flaps locked to true-scale 747 fuselage
    for (const d of this.debris) {
      if (d.kind === 'nose' && !d.released && d.localOffset && d.initialQuaternion) {
        const wp = d.localOffset.clone().multiplyScalar(this.aircraftScale).applyQuaternion(quat).add(pos);
        const wq = quat.clone().multiply(d.initialQuaternion);
        d.mesh.position.copy(wp);
        d.mesh.quaternion.copy(wq);
        this.engine.setKinematicTransform(d.id, wp, wq);
      }
    }

    // =========================================================================
    // 3. TRUE MULTI-PART 8-OBB STRUCTURAL COLLISION & FRACTURE ENGINE!
    // =========================================================================
    this.collisionRig.updateTransforms(pos, quat);
    const impactWorld = this.hangar.impactPoint;

    // 3A. Test ALL 19 Vertical Steel I-Beams (11 Atrium + 8 Wing-Zone Pilasters) for REAL Contact -> Bend -> SNAP!
    for (const col of this.hangar.steelColumns) {
      if (col.snapped) continue;
      if (this.phase2Collapse && this.phase2Collapse.replacedColumns.has(col.id)) continue;
      const hit = this.collisionRig.testVerticalColumn(col.colX, col.colZ, col.height, 0.75);
      if (hit) {
        if (this.impactStartTime < 0) this.impactStartTime = this.simTime;
        col.contactY = hit.contactPoint.y;

        // Accumulate plastic shear stress rapidly under 400-ton 747 kinetic impact
        col.stress += hit.impactPower * Math.max(4.5, speed) * dt * 0.62;
        this.hangar.bendColumn(col, Math.min(1, col.stress), col.contactY);

        // Blazing metal-on-steel friction sparks at the EXACT 3D contact point!
        if (Math.random() < 0.75) {
          this.vfx.emitSparkBurst(hit.contactPoint, 18, this.forwardDir.clone().multiplyScalar(speed * 0.6));
        }

        // ULTIMATE SHEAR FAILURE: Steel column physically SNAPS IN TWO!
        if (col.stress >= 1.0) {
          col.snapped = true;
          col.intactMesh.visible = false;
          col.lowerStubMesh.visible = true;
          col.upperStubMesh.visible = true;
          col.flyingBeamMesh.visible = true;

          // Launch heavy 220kg snapped steel girder into the rigid-body physics solver!
          const flyEntry = this.debris.find((d) => d.id === col.flyingBeamId);
          if (flyEntry && !flyEntry.released) {
            flyEntry.released = true;
            const linVel = this.forwardDir
              .clone()
              .multiplyScalar(Math.max(8, speed) * 0.92)
              .add(new THREE.Vector3(col.bendDirX * (3.5 + Math.random() * 4.0), 1.8 + Math.random() * 2.5, 0));
            const angVel = new THREE.Vector3(
              -4.5 - Math.random() * 4.0,
              (Math.random() - 0.5) * 5.0,
              col.bendDirX * (2.5 + Math.random() * 3.0)
            );
            this.engine.releaseBody(col.flyingBeamId, linVel, angVel);
          }

          this.vfx.emitSparkBurst(hit.contactPoint, 65, this.forwardDir.clone().multiplyScalar(speed * 0.7));
          if (!silent) {
            this.cameraDirector.triggerShake(0.42);
          }
        }
      }
    }

    // 3B. Test ALL 40 Glass Curtain-Wall Bays against all 8 Aircraft OBBs (nose, fuselage, engines & 66m wings!)
    for (const bp of this.hangar.intactBayPanes) {
      if (this.shatteredBays.has(bp.bayKey)) continue;
      const isPhase2Bay = this.phase2Glass !== null && this.phase2Glass.coveredBays.has(bp.bayKey);
      const hit = this.collisionRig.testBox(bp.center, bp.halfExtents);
      if (hit) {
        if (this.impactStartTime < 0) this.impactStartTime = this.simTime;
        this.shatteredBays.add(bp.bayKey);
        if (!isPhase2Bay) {
          bp.mesh.visible = false;
        }

        if (!this.glassTriggered) {
          this.glassTriggered = true;
          if (!silent) {
            this.cameraDirector.triggerShake(0.85);
            this.sound.playGlassShatter();
          }
          this.vfx.emitSparkBurst(hit.contactPoint, 200, this.forwardDir.clone().multiplyScalar(14));
          this.vfx.emitSmokeBurst(hit.contactPoint, 18, 1.3);
        }

        // Burst diamond-like tempered-glass micro-splinters right at the shattered bay!
        this.vfx.emitSplinterBurst(bp.center, 85, this.forwardDir.clone().multiplyScalar(Math.max(8, speed)));

        // Stress-propagate to immediately adjacent glass bay above/beside for natural structural shatter!
        for (const neighbor of this.hangar.intactBayPanes) {
          if (!this.shatteredBays.has(neighbor.bayKey) && neighbor.center.distanceTo(bp.center) < 4.8) {
            this.shatteredBays.add(neighbor.bayKey);
            const nPhase2 = this.phase2Glass !== null && this.phase2Glass.coveredBays.has(neighbor.bayKey);
            if (!nPhase2) {
              neighbor.mesh.visible = false;
            }
            this.vfx.emitSplinterBurst(neighbor.center, 55, this.forwardDir.clone().multiplyScalar(Math.max(6, speed * 0.8)));
          }
        }
      }
    }

    // 3C. Release Shattered Glass Shards, Horizontal Transoms & WING-SLICED Corrugated Side-Hangar Wall Panels!
    for (const d of this.debris) {
      if (d.released || d.kind === 'nose' || d.kind === 'column_fly') continue;
      if (d.kind === 'glass' && this.phase2Glass && d.bayKey && this.phase2Glass.coveredBays.has(d.bayKey)) {
        continue;
      }

      let shouldRelease = false;
      let hitPt = d.initialPosition ?? impactWorld;

      if (d.kind === 'glass' && d.bayKey && this.shatteredBays.has(d.bayKey)) {
        shouldRelease = true;
      } else if (d.kind === 'steel' && d.bayKey && this.shatteredBays.has(d.bayKey)) {
        shouldRelease = true;
      } else if ((d.kind === 'wall' || d.kind === 'steel') && d.initialPosition) {
        // Real OBB collision test: 66m swept wings & outboard engines SLICE straight through side-hangar walls!
        const hit = this.collisionRig.testBox(d.initialPosition, d.halfExtents);
        if (hit) {
          shouldRelease = true;
          hitPt = hit.contactPoint;
          // Wing slicing steel corrugated wall triggers blazing sparks & wing-tank fire ignition!
          this.vfx.emitSparkBurst(hitPt, 45, this.forwardDir.clone().multiplyScalar(Math.max(8, speed)));
          if (this.fireStartTime < 0 && (hit.partName === 'port_wing' || hit.partName === 'engine_port_in')) {
            this.fireStartTime = this.simTime;
          }
        }
      }

      if (shouldRelease) {
        d.released = true;
        d.mesh.visible = true;

        const outDir = d.mesh.position.clone().sub(impactWorld);
        if (outDir.lengthSq() < 0.01) outDir.set(0, 0.2, -1);
        outDir.normalize();

        const seed = d.id.charCodeAt(d.id.length - 1) * 13.7 + d.distFromImpact * 7.3;
        const rand1 = Math.sin(seed) * 0.5 + 0.5;
        const rand2 = Math.cos(seed * 1.7) * 0.5 + 0.5;

        const isGlass = d.kind === 'glass';
        const isWall = d.kind === 'wall';
        const blastSpeed = isGlass ? 9.0 + rand1 * 14.0 : isWall ? 7.5 + rand1 * 8.5 : 5.0 + rand1 * 6.0;
        const forwardBias = isWall ? 1.35 : rand2 > 0.22 ? 1.2 : -0.25;

        const linVel = new THREE.Vector3()
          .addScaledVector(this.forwardDir, blastSpeed * forwardBias)
          .addScaledVector(outDir, blastSpeed * 0.35);
        linVel.y += isWall ? 1.5 + rand1 * 3.0 : 0.6 + rand1 * 2.5;

        const angVel = new THREE.Vector3(
          (rand1 - 0.5) * (isGlass ? 16 : 5),
          (rand2 - 0.5) * (isGlass ? 16 : 5),
          Math.sin(seed * 2.3) * (isGlass ? 14 : 5)
        );
        this.engine.releaseBody(d.id, linVel, angVel);
      }
    }

    // 4. Ductile Plastic Crumpling of 747 Nose & Swept Wing (driven by real impactStartTime!)
    if (this.impactStartTime >= 0) {
      const impactAge = this.simTime - this.impactStartTime;
      const crushT = Math.min(1, impactAge / 2.2);
      const noseCrush = 1 - Math.pow(1 - crushT, 2.2);
      const wingBend = Math.min(1, Math.max(0, (impactAge - 0.25) / 2.4));
      this.aircraft.applyPlasticDeformation(noseCrush, wingBend);

      // Ensure explosion fire ignites ~0.45s after initial nose breach if wing hasn't already ignited it
      if (this.fireStartTime < 0 && impactAge >= 0.45) {
        this.fireStartTime = this.simTime;
      }
    }

    // Tear loose 6 large bent metal cowling/skin flaps when heavy explosion erupts
    if (this.fireStartTime >= 0 && !this.noseTriggered) {
      this.noseTriggered = true;
      if (!silent) {
        this.cameraDirector.triggerShake(1.25);
        this.sound.playHeavyImpact();
      }
      const noseWorld = new THREE.Vector3(11.2 * this.aircraftScale, 5.8, 0).applyQuaternion(quat).add(pos);
      this.vfx.emitSparkBurst(noseWorld, 320, this.forwardDir.clone().multiplyScalar(10));
      this.vfx.emitSplinterBurst(noseWorld, 450, this.forwardDir.clone().multiplyScalar(10));

      let tornCount = 0;
      for (let i = 0; i < this.debris.length; i++) {
        const d = this.debris[i];
        if (d.kind === 'nose' && !d.released && d.radialDir) {
          if (i % 5 === 0 && tornCount < 6) {
            tornCount++;
            d.released = true;
            d.mesh.visible = true;
            const worldRad = d.radialDir.clone().applyQuaternion(quat);
            const r = Math.sin(i * 19.3) * 0.5 + 0.5;
            const linVel = this.forwardDir
              .clone()
              .multiplyScalar(speed * 0.65 + r * 3.0)
              .addScaledVector(worldRad, 3.2 + r * 4.5);
            linVel.y += 1.4 + r * 2.2;

            const angVel = new THREE.Vector3(
              (r - 0.5) * 6,
              Math.cos(i * 11.1) * 6,
              Math.sin(i * 7.7) * 6
            );
            this.engine.releaseBody(d.id, linVel, angVel);
          }
        }
      }
    }

    // 5. Towering 3D Volumetric Pyro Fireball + Oil Slick + Interior Sprinkler Mist
    let dynamicFireLightLevel = 0;
    if (this.fireStartTime >= 0) {
      this.pyroAge = Math.max(0.02, this.simTime - this.fireStartTime);
      this.pyro.update(this.simTime, this.pyroAge, this.vfx.toggles.fire);

      const burstPeak = Math.sin(Math.min(1, this.pyroAge / 0.45) * (Math.PI * 0.5));
      const sustain = 0.65 + 0.72 * Math.exp(-Math.max(0, this.pyroAge - 0.7) * 0.34);
      dynamicFireLightLevel = this.vfx.toggles.fire ? burstPeak * sustain : 0;

      const oilT = Math.max(0, Math.min(1, this.pyroAge / 4.2));
      this.oilSpread = 1 - Math.pow(1 - oilT, 1.8);
      const burnT = Math.max(0, Math.min(1, (this.pyroAge - 0.25) / 2.8));
      this.oilBurn = this.vfx.toggles.fire ? burnT : 0;

      if (this.currentFrame <= 220 && Math.random() < 0.65) {
        const scrapePt = new THREE.Vector3(8.0, 4.2, -9.5).applyQuaternion(quat).add(pos);
        this.vfx.emitSparkBurst(scrapePt, 12);
      }

      if (this.currentFrame >= 210 && Math.random() < 0.55) {
        const mistPt = new THREE.Vector3(
          (Math.random() - 0.5) * 18.0,
          14.5,
          -30.0 + (Math.random() - 0.5) * 14.0
        );
        this.vfx.emitSmokeBurst(mistPt, 1, 1.5);
      }
    }

    // 6. Step Rigid-Body Physics Engine
    this.engine.step(dt);

    // 7. Sync Dynamic Debris Meshes + Optional Velocity Vector Debug Overlay
    let lineIdx = 0;
    for (const d of this.debris) {
      if (!d.released) continue;
      const st = this.engine.getBodyState(d.id);
      if (!st) continue;
      d.mesh.position.copy(st.position);
      d.mesh.quaternion.copy(st.quaternion);

      if (this.showVelocityVectors && lineIdx < this.maxVelLines) {
        const i6 = lineIdx * 6;
        this.velPositions[i6] = st.position.x;
        this.velPositions[i6 + 1] = st.position.y;
        this.velPositions[i6 + 2] = st.position.z;
        this.velPositions[i6 + 3] = st.position.x + st.linearVelocity.x * 0.22;
        this.velPositions[i6 + 4] = st.position.y + st.linearVelocity.y * 0.22;
        this.velPositions[i6 + 5] = st.position.z + st.linearVelocity.z * 0.22;
        lineIdx++;
      }
    }

    if (this.showVelocityVectors) {
      for (let i = lineIdx; i < this.maxVelLines; i++) {
        this.velPositions[i * 6 + 1] = -200;
        this.velPositions[i * 6 + 4] = -200;
      }
      (this.velLines.geometry.getAttribute('position') as THREE.BufferAttribute).needsUpdate = true;
    }

    // 8. Update Phase 2 CD-MPM Glass & Rebar Collapse Replays, VFX, Oil Slick & Firelight
    if (this.phase2Glass) {
      this.phase2Glass.update(this.simTime);
    }
    if (this.phase2Collapse) {
      const dropDelta = this.phase2Collapse.update(this.simTime);
      if (dropDelta > 0.015 && Math.random() < 0.75) {
        const dustPt = new THREE.Vector3(
          (Math.random() - 0.5) * 14.0,
          Math.max(4.0, 20.0 - this.phase2Collapse.lastRoofDrop),
          -20.5 + (Math.random() - 0.5) * 4.5
        );
        this.vfx.emitSmokeBurst(dustPt, 2, 1.4);
      }
    }
    this.lastFireLightLevel = dynamicFireLightLevel;
    this.vfx.update(dt, this.simTime);
    this.oilSlick.update(this.simTime, this.oilSpread, this.oilBurn);
    this.lighting.update(this.simTime, dynamicFireLightLevel, this.oilBurn);
  }
}
