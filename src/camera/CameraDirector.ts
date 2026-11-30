import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

export type CameraPreset = 'tenet' | 'impact' | 'interior' | 'aerial' | 'orbit';

interface PresetPose {
  pos: THREE.Vector3;
  target: THREE.Vector3;
  fov: number;
}

const PRESETS: Record<Exclude<CameraPreset, 'orbit'>, PresetPose> = {
  // Signature Tenet low-angle wet-tarmac hero shot (full 747 + Hangar 04 + side hangars + wet reflections!)
  tenet: {
    pos: new THREE.Vector3(-4.5, 2.5, 26.5),
    target: new THREE.Vector3(0.5, 5.1, -17.5),
    fov: 45,
  },
  // Dramatic close-up right at the glass curtain wall & nose fracture zone
  impact: {
    pos: new THREE.Vector3(12.5, 2.8, -3.5),
    target: new THREE.Vector3(1.5, 3.8, -17.5),
    fov: 44,
  },
  // Inside Oslo Freeport atrium looking out as the 747 bursts through the glass!
  interior: {
    pos: new THREE.Vector3(7.5, 4.2, -31.0),
    target: new THREE.Vector3(-1.5, 3.6, -14.0),
    fov: 50,
  },
  // Sweeping elevated apron wide shot showing full 747 wingspan & hangar complex
  aerial: {
    pos: new THREE.Vector3(-24.0, 16.5, 24.0),
    target: new THREE.Vector3(1.0, 3.5, -16.5),
    fov: 46,
  },
};

export class CameraDirector {
  public readonly camera: THREE.PerspectiveCamera;
  public readonly controls: OrbitControls;
  public preset: CameraPreset = 'tenet';
  public shakeEnabled = true;

  private shakeMagnitude = 0;
  private shakeTime = 0;
  private currentPos = new THREE.Vector3();
  private currentTarget = new THREE.Vector3();
  private initialized = false;

  constructor(canvas: HTMLCanvasElement, aspect: number) {
    this.camera = new THREE.PerspectiveCamera(40, aspect, 0.2, 450);
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.06;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.controls.minDistance = 4;
    this.controls.maxDistance = 120;
    this.setPreset('tenet', true);
  }

  public setPreset(preset: CameraPreset, instant = false): void {
    this.preset = preset;
    this.controls.enabled = preset === 'orbit';

    if (preset !== 'orbit') {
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

  public update(dt: number, simTime: number): void {
    this.shakeTime += dt;
    this.shakeMagnitude = Math.max(0, this.shakeMagnitude * Math.exp(-3.4 * dt));

    if (this.preset === 'orbit') {
      this.controls.update();
      return;
    }

    const p = PRESETS[this.preset];
    const lerp = Math.min(1, dt * 5.5);
    this.currentPos.lerp(p.pos, lerp);
    this.currentTarget.lerp(p.target, lerp);

    // Subtle cinema handheld / dolly drift
    const driftX = Math.sin(simTime * 0.45) * 0.14;
    const driftY = Math.cos(simTime * 0.35) * 0.06;

    // Impact shake offset
    let sx = 0;
    let sy = 0;
    let sz = 0;
    if (this.shakeEnabled && this.shakeMagnitude > 0.002) {
      const m = this.shakeMagnitude * 0.48;
      sx = (Math.sin(this.shakeTime * 54.0) + Math.cos(this.shakeTime * 89.0) * 0.5) * m;
      sy = (Math.cos(this.shakeTime * 67.0) + Math.sin(this.shakeTime * 103.0) * 0.5) * m;
      sz = Math.sin(this.shakeTime * 41.0) * m * 0.5;
    }

    this.camera.position.set(
      this.currentPos.x + driftX + sx,
      Math.max(0.45, this.currentPos.y + driftY + sy),
      this.currentPos.z + sz
    );
    this.camera.fov += (p.fov - this.camera.fov) * lerp;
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
