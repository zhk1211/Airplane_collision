import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

export type CameraPreset = 'director' | 'tenet' | 'cockpit' | 'wing' | 'interior' | 'orbit';

interface PresetPose {
  pos: THREE.Vector3;
  target: THREE.Vector3;
  fov: number;
}

const PRESETS: Record<'tenet' | 'interior', PresetPose> = {
  // Iconic Tenet Low-Angle Right-Rear Wet Tarmac Hero Shot (matches Tenet_clip 00:08!)
  tenet: {
    pos: new THREE.Vector3(26.5, 2.2, 34.0),
    target: new THREE.Vector3(-4.5, 8.8, -16.5),
    fov: 46,
  },
  // Inside Cavernous 40m x 20.5m Hangar Atrium (matches Tenet_clip 00:17–00:21!)
  interior: {
    pos: new THREE.Vector3(16.8, 4.6, -34.0),
    target: new THREE.Vector3(-2.0, 6.2, -16.0),
    fov: 50,
  },
};

export class CameraDirector {
  public readonly camera: THREE.PerspectiveCamera;
  public readonly controls: OrbitControls;
  public preset: CameraPreset = 'director';
  public shakeEnabled = true;

  private shakeMagnitude = 0;
  private shakeTime = 0;
  private currentPos = new THREE.Vector3();
  private currentTarget = new THREE.Vector3();
  private initialized = false;
  private lastDirectorCut = -1;

  constructor(canvas: HTMLCanvasElement, aspect: number) {
    this.camera = new THREE.PerspectiveCamera(46, aspect, 0.25, 600);
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.06;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.controls.minDistance = 6;
    this.controls.maxDistance = 180;
    this.setPreset('director', true);
  }

  public setPreset(preset: CameraPreset, instant = false): void {
    this.preset = preset;
    this.controls.enabled = preset === 'orbit';
    this.lastDirectorCut = -1;

    if (preset === 'tenet' || preset === 'interior') {
      const p = PRESETS[preset];
      if (instant || !this.initialized) {
        this.currentPos.copy(p.pos);
        this.currentTarget.copy(p.target);
        this.camera.position.copy(p.pos);
        this.camera.fov = p.fov;
        this.camera.updateProjectionMatrix();
        this.camera.lookAt(p.target);
        this.controls.target.copy(p.target);
        this.initialized = true;
      }
    }
  }

  public setSandboxView(): void {
    this.preset = 'orbit';
    this.controls.enabled = true;
    this.camera.position.set(11.5, 7.2, 14.5);
    this.camera.fov = 45;
    this.camera.updateProjectionMatrix();
    this.controls.target.set(0, 2.2, 0);
    this.controls.update();
  }

  public triggerShake(intensity: number): void {
    if (!this.shakeEnabled) return;
    this.shakeMagnitude = Math.min(1.4, this.shakeMagnitude + intensity);
  }

  public getShakeAmount(): number {
    return this.shakeEnabled ? this.shakeMagnitude : 0;
  }

  /**
   * 12.0-Second 6-Shot Tenet Multi-Camera Director Edit for True-Scale 60m 747 Head-On Crash:
   *  Cut 0 (0.0–2.2s): Low Aft-3/4 Wet Tarmac Tracking Shot (Tenet_clip 00:00)
   *  Cut 1 (2.2–3.8s): Over-the-Wing Fuselage Shoulder Shot (Tenet_clip 00:04)
   *  Cut 2 (3.8–5.2s): 747 Cockpit POV rushing perpendicular into glowing glass facade (Tenet_clip 00:06)
   *  Cut 3 (5.2–8.2s): Iconic Tenet Hero Low-Angle Wide Explosion Shot (Tenet_clip 00:08–00:10)
   *  Cut 4 (8.2–9.8s): Over-the-Wing Hangar Crush & Black Smoke Plume (Tenet_clip 00:11)
   *  Cut 5 (9.8–12.0s): Cavernous Hangar Interior Plow with Sprinkler Mist (Tenet_clip 00:17–00:21)
   */
  public update(
    dt: number,
    simTime: number,
    aircraftPos?: THREE.Vector3,
    aircraftQuat?: THREE.Quaternion
  ): void {
    this.shakeTime += dt;
    this.shakeMagnitude = Math.max(0, this.shakeMagnitude * Math.exp(-3.2 * dt));

    if (this.preset === 'orbit') {
      this.controls.update();
      return;
    }

    const aPos = aircraftPos ?? new THREE.Vector3();
    const aQuat = aircraftQuat ?? new THREE.Quaternion();
    const s = 1.85; // 747 true-scale multiplier

    let desiredPos = new THREE.Vector3();
    let desiredTarget = new THREE.Vector3();
    let desiredFov = 46;
    let instantCut = false;

    const toWorld = (local: THREE.Vector3) =>
      local.clone().multiplyScalar(s).applyQuaternion(aQuat).add(aPos);

    if (this.preset === 'director') {
      let cut = 0;
      if (simTime < 2.2) cut = 0;
      else if (simTime < 3.8) cut = 1;
      else if (simTime < 5.2) cut = 2;
      else if (simTime < 8.2) cut = 3;
      else if (simTime < 9.8) cut = 4;
      else cut = 5;

      if (cut !== this.lastDirectorCut) {
        instantCut = true;
        this.lastDirectorCut = cut;
      }

      if (cut === 0) {
        // Cut 0: Monumental Low Aft-3/4 Wet Tarmac Tracking Shot (Tenet_clip 00:00)
        desiredPos.set(24.0, 2.0, aPos.z + 25.0);
        desiredTarget.set(-5.0, 7.2, aPos.z - 28.0);
        desiredFov = 44;
      } else if (cut === 1) {
        // Cut 1: Over-the-Wing High Fuselage Shoulder Shot (Tenet_clip 00:04)
        desiredPos = toWorld(new THREE.Vector3(-8.2, 7.4, -3.6));
        desiredTarget = toWorld(new THREE.Vector3(18.0, 4.4, -2.5));
        desiredFov = 46;
      } else if (cut === 2) {
        // Cut 2: Inside 747 Cockpit POV — crystal-clear view over glareshield & center pillar straight into Hangar 04!
        desiredPos = toWorld(new THREE.Vector3(10.05, 4.78, 0.28));
        desiredTarget = toWorld(new THREE.Vector3(28.0, 4.35, 0.0));
        desiredFov = 54;
      } else if (cut === 3) {
        // Cut 3: Iconic Tenet Low-Angle Wet Tarmac Fireball Hero Shot (Tenet_clip 00:08–00:10)
        const drift = (simTime - 5.2) * 0.65;
        desiredPos.set(27.5 - drift * 0.4, 2.15, 34.5);
        desiredTarget.set(-5.5, 9.2, -16.5);
        desiredFov = 46;
      } else if (cut === 4) {
        // Cut 4: Over-the-Wing Hangar Crush & Billowing Black Smoke (Tenet_clip 00:11)
        desiredPos = toWorld(new THREE.Vector3(-9.5, 7.8, -4.4));
        desiredTarget = toWorld(new THREE.Vector3(14.0, 4.8, -4.0));
        desiredFov = 48;
      } else {
        // Cut 5: Inside Cavernous 40m Hangar Atrium watching 747 plow through (Tenet_clip 00:17–00:21)
        const pan = (simTime - 9.8) * 0.7;
        desiredPos.set(17.2 - pan * 0.35, 4.6, -34.5);
        desiredTarget.set(-2.5, 6.2, -17.5);
        desiredFov = 50;
      }
    } else if (this.preset === 'cockpit') {
      desiredPos = toWorld(new THREE.Vector3(10.05, 4.78, 0.28));
      desiredTarget = toWorld(new THREE.Vector3(28.0, 4.35, 0.0));
      desiredFov = 54;
      instantCut = true;
    } else if (this.preset === 'wing') {
      desiredPos = toWorld(new THREE.Vector3(-9.0, 7.6, -4.0));
      desiredTarget = toWorld(new THREE.Vector3(16.0, 4.6, -3.2));
      desiredFov = 47;
      instantCut = true;
    } else {
      const p = PRESETS[this.preset];
      desiredPos.copy(p.pos);
      desiredTarget.copy(p.target);
      desiredFov = p.fov;
    }

    if (instantCut || !this.initialized) {
      this.currentPos.copy(desiredPos);
      this.currentTarget.copy(desiredTarget);
      this.camera.fov = desiredFov;
      this.initialized = true;
    } else {
      const lerp = Math.min(1, dt * 6.0);
      this.currentPos.lerp(desiredPos, lerp);
      this.currentTarget.lerp(desiredTarget, lerp);
      this.camera.fov += (desiredFov - this.camera.fov) * lerp;
    }

    // Impact camera shake
    let sx = 0;
    let sy = 0;
    let sz = 0;
    if (this.shakeEnabled && this.shakeMagnitude > 0.002) {
      const scale = this.preset === 'cockpit' || this.lastDirectorCut === 2 ? 0.14 : 0.65;
      const m = this.shakeMagnitude * scale;
      sx = (Math.sin(this.shakeTime * 54.0) + Math.cos(this.shakeTime * 89.0) * 0.5) * m;
      sy = (Math.cos(this.shakeTime * 67.0) + Math.sin(this.shakeTime * 103.0) * 0.5) * m;
      sz = Math.sin(this.shakeTime * 41.0) * m * 0.5;
    }

    this.camera.position.set(
      this.currentPos.x + sx,
      Math.max(0.65, this.currentPos.y + sy),
      this.currentPos.z + sz
    );
    this.camera.updateProjectionMatrix();
    this.camera.lookAt(
      this.currentTarget.x + sx * 0.35,
      this.currentTarget.y + sy * 0.35,
      this.currentTarget.z
    );
  }

  public resize(aspect: number): void {
    this.camera.aspect = aspect;
    this.camera.updateProjectionMatrix();
  }
}
