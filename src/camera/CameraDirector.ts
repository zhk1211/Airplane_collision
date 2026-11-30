import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

export type CameraPreset = 'director' | 'tenet' | 'cockpit' | 'wing' | 'interior' | 'orbit';

interface PresetPose {
  pos: THREE.Vector3;
  target: THREE.Vector3;
  fov: number;
}

const PRESETS: Record<'tenet' | 'interior', PresetPose> = {
  // Signature Tenet low-angle wet-tarmac hero shot
  tenet: {
    pos: new THREE.Vector3(-4.5, 2.2, 26.0),
    target: new THREE.Vector3(0.5, 5.2, -17.5),
    fov: 45,
  },
  // Inside Oslo Freeport atrium watching the colossal 747 plow through the bent steel & glass!
  interior: {
    pos: new THREE.Vector3(7.6, 3.4, -27.8),
    target: new THREE.Vector3(-1.8, 3.6, -13.5),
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
    this.camera = new THREE.PerspectiveCamera(45, aspect, 0.15, 450);
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.06;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.controls.minDistance = 4;
    this.controls.maxDistance = 120;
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
   * Computes camera pose for any preset, including the 5-Shot Tenet Multi-Camera Director Cut!
   */
  public update(
    dt: number,
    simTime: number,
    aircraftPos?: THREE.Vector3,
    aircraftQuat?: THREE.Quaternion
  ): void {
    this.shakeTime += dt;
    this.shakeMagnitude = Math.max(0, this.shakeMagnitude * Math.exp(-3.4 * dt));

    if (this.preset === 'orbit') {
      this.controls.update();
      return;
    }

    const aPos = aircraftPos ?? new THREE.Vector3();
    const aQuat = aircraftQuat ?? new THREE.Quaternion();

    let desiredPos = new THREE.Vector3();
    let desiredTarget = new THREE.Vector3();
    let desiredFov = 45;
    let instantCut = false;

    const toWorld = (local: THREE.Vector3) => local.clone().applyQuaternion(aQuat).add(aPos);

    if (this.preset === 'director') {
      // Authentic 5-Shot Tenet Multi-Camera Cinema Edit (7.5s total):
      // Cut 0 (0.00–1.50s): Low aft-3/4 wet-tarmac tracking shot along the massive 747 fuselage & engines
      // Cut 1 (1.50–2.65s): Inside 747 Cockpit POV rushing straight into the glowing yellow glass facade!
      // Cut 2 (2.65–4.85s): Iconic Tenet low-angle wet tarmac hero shot — towering fireball & bending steel!
      // Cut 3 (4.85–5.95s): Over-the-wing high fuselage shoulder shot watching the wing crush the hangar!
      // Cut 4 (5.95–7.50s): Inside Hangar Atrium watching the intact crumpled 747 plow through bent steel!
      let cut = 0;
      if (simTime < 1.50) cut = 0;
      else if (simTime < 2.65) cut = 1;
      else if (simTime < 4.85) cut = 2;
      else if (simTime < 5.95) cut = 3;
      else cut = 4;

      if (cut !== this.lastDirectorCut) {
        instantCut = true;
        this.lastDirectorCut = cut;
      }

      if (cut === 0) {
        // Shot 1: Monumental low wet-tarmac aft-3/4 shot (Tenet_clip 00:00)
        desiredPos = toWorld(new THREE.Vector3(-19.0, 1.55, 11.2));
        desiredTarget = toWorld(new THREE.Vector3(10.5, 4.1, -1.5));
        desiredFov = 42;
      } else if (cut === 1) {
        // Shot 2: Cockpit POV looking over the glowing instrument panel straight into Hangar 04! (Tenet_clip 00:06)
        desiredPos = toWorld(new THREE.Vector3(8.55, 4.78, 0.28));
        desiredTarget = toWorld(new THREE.Vector3(24.0, 4.25, -0.1));
        desiredFov = 54;
      } else if (cut === 2) {
        // Shot 3: Iconic Tenet Low-Angle Wet Tarmac Fireball Hero Shot (Tenet_clip 00:08–00:10)
        desiredPos.set(-4.8, 2.05, 25.5);
        desiredTarget.set(0.6, 5.4, -17.0);
        desiredFov = 46;
      } else if (cut === 3) {
        // Shot 4: Over-the-Wing Fuselage Shoulder Shot (Tenet_clip 00:04 & 00:11)
        desiredPos = toWorld(new THREE.Vector3(-12.5, 7.6, -4.6));
        desiredTarget = toWorld(new THREE.Vector3(11.0, 4.2, -3.5));
        desiredFov = 48;
      } else {
        // Shot 5: Inside Hangar Atrium watching the massive 747 plow through bent steel (Tenet_clip 00:17–00:21)
        const pan = (simTime - 5.95) * 0.65;
        desiredPos.set(8.2 - pan * 0.4, 3.1, -27.5);
        desiredTarget.set(-1.5, 3.8, -14.2);
        desiredFov = 50;
      }
    } else if (this.preset === 'cockpit') {
      desiredPos = toWorld(new THREE.Vector3(8.55, 4.78, 0.28));
      desiredTarget = toWorld(new THREE.Vector3(24.0, 4.25, -0.1));
      desiredFov = 54;
      instantCut = true;
    } else if (this.preset === 'wing') {
      desiredPos = toWorld(new THREE.Vector3(-12.5, 7.6, -4.6));
      desiredTarget = toWorld(new THREE.Vector3(11.0, 4.2, -3.5));
      desiredFov = 48;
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

    // Impact camera shake (scaled down slightly inside cockpit so framing stays legible)
    let sx = 0;
    let sy = 0;
    let sz = 0;
    if (this.shakeEnabled && this.shakeMagnitude > 0.002) {
      const scale = this.preset === 'cockpit' || this.lastDirectorCut === 1 ? 0.12 : 0.46;
      const m = this.shakeMagnitude * scale;
      sx = (Math.sin(this.shakeTime * 54.0) + Math.cos(this.shakeTime * 89.0) * 0.5) * m;
      sy = (Math.cos(this.shakeTime * 67.0) + Math.sin(this.shakeTime * 103.0) * 0.5) * m;
      sz = Math.sin(this.shakeTime * 41.0) * m * 0.5;
    }

    this.camera.position.set(
      this.currentPos.x + sx,
      Math.max(0.45, this.currentPos.y + sy),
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
