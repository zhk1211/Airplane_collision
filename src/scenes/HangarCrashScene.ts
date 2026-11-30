import * as THREE from 'three';
import { IPhysicsEngine } from '../physics/PhysicsEngine';
import { AircraftBuildResult, buildAircraft } from '../scene/AircraftBuilder';
import { buildHangarComplex, HangarBuildResult } from '../scene/HangarBuilder';
import { buildWetTarmac } from '../scene/TarmacBuilder';
import { buildLightingRig, LightingRig } from '../vfx/LightingRig';
import { VfxManager } from '../vfx/VfxManager';
import { OilSlick } from '../vfx/OilSlick';
import { VolumetricPyro } from '../vfx/VolumetricPyro';
import { CameraDirector } from '../camera/CameraDirector';
import { SoundEngine } from '../vfx/SoundEngine';

export const TOTAL_FRAMES = 168;
export const FPS = 24;
export const TOTAL_DURATION = TOTAL_FRAMES / FPS; // 7.0 seconds

interface TrackedDebris {
  id: string;
  mesh: THREE.Mesh;
  bayKey?: string;
  kind: 'glass' | 'steel' | 'nose';
  released: boolean;
  distFromImpact: number;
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
  private debris: TrackedDebris[] = [];
  private shatteredBays = new Set<string>();
  private engine: IPhysicsEngine;
  private cameraDirector: CameraDirector;
  private sound: SoundEngine;

  // Aircraft trajectory parameters
  private readonly yaw = 0.285; // ~16.3 deg heading into Hangar 04 (+X, -Z)
  private readonly forwardDir = new THREE.Vector3(Math.cos(0.285), 0, -Math.sin(0.285)).normalize();
  private readonly startPos = new THREE.Vector3(-42.5, 0, -4.2);
  private readonly impactS = 33.4; // Distance along forwardDir when nose tip hits glass at z=-18
  private readonly stopS = 41.8;   // Final resting distance inside the breached atrium

  // Simulation state
  public simTime = 0;
  public currentFrame = 0;
  private glassTriggered = false;
  private noseTriggered = false;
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

  public setPhysicsEngine(engine: IPhysicsEngine): void {
    this.engine = engine;
    this.resetSimulation();
  }

  public setWireframe(enabled: boolean): void {
    this.showWireframe = enabled;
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
    const tImpact = 61 / FPS; // 2.54s
    const tStop = 104 / FPS;  // 4.33s
    const cruiseSpeed = this.impactS / tImpact; // ~15.4 m/s

    let s = 0;
    let speed = 0;
    let pitch = 0;
    let roll = 0;

    if (t <= tImpact) {
      s = cruiseSpeed * t;
      speed = cruiseSpeed;
    } else if (t <= tStop) {
      const u = (t - tImpact) / (tStop - tImpact);
      // Smooth heavy deceleration curve: fast initial crunch, grinding halt
      const decel = 1 - Math.pow(1 - u, 2.35);
      s = this.impactS + (this.stopS - this.impactS) * decel;
      speed = ((this.stopS - this.impactS) / (tStop - tImpact)) * 2.35 * Math.pow(1 - u, 1.35);
      // Subtle nose-down compression & shudder on impact
      pitch = -0.028 * Math.sin(u * Math.PI * 0.85) - 0.014 * u;
      roll = Math.sin(u * Math.PI * 4.5) * 0.018 * (1 - u);
    } else {
      s = this.stopS;
      speed = 0;
      pitch = -0.014;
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

    // Restore all seamless pristine intact glass panes (ZERO cracks before impact!)
    for (const bp of this.hangar.intactBayPanes) {
      bp.mesh.visible = true;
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

    // Kinematic collider for aircraft fuselage (pushes loose debris out of the way!)
    this.engine.addBody({
      id: 'aircraft_hull',
      kind: 'kinematic',
      shape: { type: 'box', halfExtents: [9.5, 2.2, 2.1] },
      position: pos.clone().add(new THREE.Vector3(0, 3.2, 0)),
      quaternion: quat.clone(),
      category: 'aircraft',
    });

    // 4. Register Hangar Glass Shards (hidden until bay shatters!) & Steel Mullions
    for (const s of this.hangar.shards) {
      s.mesh.position.copy(s.initialPosition);
      s.mesh.quaternion.copy(s.initialQuaternion);
      s.mesh.visible = s.kind === 'steel';

      this.engine.addBody({
        id: s.id,
        kind: 'dynamic',
        shape: { type: 'box', halfExtents: s.halfExtents },
        position: s.initialPosition.clone(),
        quaternion: s.initialQuaternion.clone(),
        mass: s.mass,
        restitution: s.kind === 'glass' ? 0.28 : 0.22,
        friction: s.kind === 'glass' ? 0.58 : 0.72,
        linearDamping: 0.08,
        angularDamping: 0.14,
        startFrozen: true,
        category: s.kind,
      });

      this.debris.push({
        id: s.id,
        mesh: s.mesh,
        bayKey: s.bayKey,
        kind: s.kind,
        released: false,
        distFromImpact: s.distFromImpact,
        initialPosition: s.initialPosition.clone(),
        initialQuaternion: s.initialQuaternion.clone(),
      });
    }

    // 5. Register Pre-Fractured Aircraft Nose Chunks (hidden while intactNoseGroup is shown, swapped at f67!)
    this.aircraft.intactNoseGroup.visible = true;
    for (const n of this.aircraft.noseChunks) {
      const worldPos = n.localOffset.clone().applyQuaternion(quat).add(pos);
      const localQ = n.mesh.quaternion.clone();
      const worldQ = quat.clone().multiply(localQ);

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
    const hullPos = new THREE.Vector3(-0.5, 3.2, 0).applyQuaternion(quat).add(pos);
    this.engine.setKinematicTransform('aircraft_hull', hullPos, quat);

    if (!silent) {
      this.sound.updateJetLevel(speed / 16.0, true);
    }

    // 2. Keep un-released nose chunks locked to aircraft fuselage
    for (const d of this.debris) {
      if (d.kind === 'nose' && !d.released && d.localOffset && d.initialQuaternion) {
        const wp = d.localOffset.clone().applyQuaternion(quat).add(pos);
        const wq = quat.clone().multiply(d.initialQuaternion);
        d.mesh.position.copy(wp);
        d.mesh.quaternion.copy(wq);
        this.engine.setKinematicTransform(d.id, wp, wq);
      }
    }

    // 3. Trigger Glass Curtain Wall Shatter Wave (starts at frame 61)
    // Seamless intact panes swap instantaneously to Voronoi shards + glittering tempered-glass spray!
    const impactWorld = this.hangar.impactPoint;
    if (this.currentFrame >= 61) {
      if (!this.glassTriggered) {
        this.glassTriggered = true;
        if (!silent) {
          this.cameraDirector.triggerShake(0.75);
          this.sound.playGlassShatter();
        }
        this.vfx.emitSparkBurst(impactWorld, 180, this.forwardDir.clone().multiplyScalar(11));
        this.vfx.emitSplinterBurst(impactWorld, 650, this.forwardDir.clone().multiplyScalar(12));
        this.vfx.emitSmokeBurst(impactWorld, 16, 0.75);
      }

      const waveAge = this.simTime - 61 / FPS;
      const waveRadius = 2.4 + waveAge * 38.0;

      // Swap intact bay panes -> shattered Voronoi shards + micro-splinter spray per bay!
      for (const bp of this.hangar.intactBayPanes) {
        if (!this.shatteredBays.has(bp.bayKey) && bp.distFromImpact <= waveRadius) {
          this.shatteredBays.add(bp.bayKey);
          bp.mesh.visible = false;
          this.vfx.emitSplinterBurst(bp.mesh.position, 110, this.forwardDir.clone().multiplyScalar(10));
        }
      }

      for (const d of this.debris) {
        if ((d.kind === 'glass' || d.kind === 'steel') && !d.released) {
          const bayShattered = d.kind === 'glass' && d.bayKey && this.shatteredBays.has(d.bayKey);
          if (bayShattered || d.distFromImpact <= waveRadius) {
            d.released = true;
            d.mesh.visible = true;
            const outDir = d.mesh.position.clone().sub(impactWorld);
            if (outDir.lengthSq() < 0.01) outDir.set(0, 0.2, -1);
            outDir.normalize();

            const seed = d.id.charCodeAt(d.id.length - 1) * 13.7 + d.distFromImpact * 7.3;
            const rand1 = Math.sin(seed) * 0.5 + 0.5;
            const rand2 = Math.cos(seed * 1.7) * 0.5 + 0.5;

            const isGlass = d.kind === 'glass';
            // Directional ballistic momentum: shards shoot forward into the breach & fall fast (not floating confetti!)
            const blastSpeed = isGlass ? 7.5 + rand1 * 12.5 : 3.5 + rand1 * 5.0;
            const forwardBias = rand2 > 0.24 ? 1.15 : -0.32;
            const linVel = new THREE.Vector3()
              .addScaledVector(this.forwardDir, blastSpeed * forwardBias)
              .addScaledVector(outDir, blastSpeed * 0.38);
            linVel.y += 0.4 + rand1 * 2.2;

            const angVel = new THREE.Vector3(
              (rand1 - 0.5) * (isGlass ? 18 : 7),
              (rand2 - 0.5) * (isGlass ? 18 : 7),
              Math.sin(seed * 2.3) * (isGlass ? 16 : 6)
            );
            this.engine.releaseBody(d.id, linVel, angVel);
          }
        }
      }
    }

    // 4. Trigger Nose Cone Fracture + 3D Raymarched Volumetric Pyro Explosion (frame 67)
    if (this.currentFrame >= 67 && !this.noseTriggered) {
      this.noseTriggered = true;
      this.aircraft.intactNoseGroup.visible = false;
      if (!silent) {
        this.cameraDirector.triggerShake(1.15);
        this.sound.playHeavyImpact();
      }
      const noseWorld = new THREE.Vector3(11.2, 3.2, 0).applyQuaternion(quat).add(pos);
      this.vfx.emitSparkBurst(noseWorld, 260, this.forwardDir.clone().multiplyScalar(9));
      this.vfx.emitSplinterBurst(noseWorld, 360, this.forwardDir.clone().multiplyScalar(8));

      for (let i = 0; i < this.debris.length; i++) {
        const d = this.debris[i];
        if (d.kind === 'nose' && !d.released && d.radialDir) {
          d.released = true;
          d.mesh.visible = true;
          const worldRad = d.radialDir.clone().applyQuaternion(quat);
          const r = Math.sin(i * 19.3) * 0.5 + 0.5;
          const linVel = this.forwardDir
            .clone()
            .multiplyScalar(speed * 0.72 + r * 3.2)
            .addScaledVector(worldRad, 3.2 + r * 4.8);
          linVel.y += 1.2 + r * 2.1;

          const angVel = new THREE.Vector3(
            (r - 0.5) * 9,
            Math.cos(i * 11.1) * 9,
            Math.sin(i * 7.7) * 9
          );
          this.engine.releaseBody(d.id, linVel, angVel);
        }
      }
    }

    // 5. 3D Volumetric Pyro Evolution + Spreading Jet-Fuel Oil Slick + Engine Scrape Sparks (f67..f168)
    let dynamicFireLightLevel = 0;
    if (this.currentFrame >= 67) {
      this.pyroAge = Math.max(0.02, this.simTime - 67 / FPS);
      this.pyro.update(this.simTime, this.pyroAge, this.vfx.toggles.fire);

      // Dynamic firelight curve matching 3D pyro explosion peak -> sustained burning jet fuel
      const burstPeak = Math.sin(Math.min(1, this.pyroAge / 0.45) * (Math.PI * 0.5));
      const sustain = 0.65 + 0.65 * Math.exp(-Math.max(0, this.pyroAge - 0.6) * 0.48);
      dynamicFireLightLevel = this.vfx.toggles.fire ? burstPeak * sustain : 0;

      // Oil/jet-fuel pours out of ruptured forward hull & wing tank and spreads across wet tarmac
      const oilT = Math.max(0, Math.min(1, (this.simTime - 68 / FPS) / 3.4));
      this.oilSpread = 1 - Math.pow(1 - oilT, 1.8);
      const burnT = Math.max(0, Math.min(1, (this.simTime - 73 / FPS) / 2.2));
      this.oilBurn = this.vfx.toggles.fire ? burnT : 0;

      // Engine scrape sparks on wet concrete
      if (this.currentFrame <= 100 && Math.random() < 0.6) {
        const scrapePt = new THREE.Vector3(4.5, 0.5, 4.8).applyQuaternion(quat).add(pos);
        this.vfx.emitSparkBurst(scrapePt, 12);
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

    // 8. Update VFX, Spreading Oil Slick & Flickering Shadow-Casting Firelight
    this.lastFireLightLevel = dynamicFireLightLevel;
    this.vfx.update(dt, this.simTime);
    this.oilSlick.update(this.simTime, this.oilSpread, this.oilBurn);
    this.lighting.update(this.simTime, dynamicFireLightLevel, this.oilBurn);
  }
}
