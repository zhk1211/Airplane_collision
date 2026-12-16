import * as THREE from 'three';

export interface Phase2RoofDrop {
  leftDrop: number;
  centerDrop: number;
  rightDrop: number;
  centerTiltX: number;
  centerTiltZ: number;
}

export interface Phase2CollapseFrame {
  // [roleIdx, x0, y0, z0, x1, y1, z1, plasticStrain]
  steelSegs: Array<[number, number, number, number, number, number, number, number]>;
  // [segKey, roleIdx, x0, y0, z0, x1, y1, z1, plasticStrain]
  fallingBars?: Array<[number, number, number, number, number, number, number, number, number]>;
  // [x, y, z, dmg]
  rubble: Array<[number, number, number, number]>;
  roofDrop: Phase2RoofDrop;
}

export interface Phase2CollapseReplayData {
  fps: number;
  startTime: number;
  endTime: number;
  replacedColumns: string[];
  frames: Phase2CollapseFrame[];
}

const ROLE_RADII = [
  0.22, // 0: ibeam (heavy structural steel column)
  0.065, // 1: longitudinal_rebar
  0.042, // 2: stirrup
  0.095, // 3: ring_beam
  0.06, // 4: slab_rebar
  0.125, // 5: truss_chord
  0.09, // 6: truss_diag
];

export class Phase2CollapseReplay {
  public readonly root = new THREE.Group();
  public readonly replacedColumns: Set<string>;
  private readonly data: Phase2CollapseReplayData;
  private readonly collapsibleRoof: THREE.Group;
  private readonly roofRestPos: THREE.Vector3;

  private readonly steelMesh: THREE.InstancedMesh;
  private readonly fallingMesh: THREE.InstancedMesh;
  private readonly rubbleMesh: THREE.InstancedMesh;
  private readonly steelMat: THREE.MeshStandardMaterial;
  private readonly fallingSteelMat: THREE.MeshStandardMaterial;
  private readonly rubbleMat: THREE.MeshStandardMaterial;

  private readonly maxSteelSegs: number;
  private readonly maxFallingBars: number;
  private readonly maxRubble: number;

  private readonly tmpMat4 = new THREE.Matrix4();
  private readonly tmpPos = new THREE.Vector3();
  private readonly tmpP0 = new THREE.Vector3();
  private readonly tmpP1 = new THREE.Vector3();
  private readonly tmpDir = new THREE.Vector3();
  private readonly tmpQuat = new THREE.Quaternion();
  private readonly tmpScale = new THREE.Vector3();
  private readonly tmpColor = new THREE.Color();
  private readonly upAxis = new THREE.Vector3(0, 1, 0);

  private readonly colBase = new THREE.Color('#273242');
  private readonly colYield = new THREE.Color('#d97706');
  private readonly colSnap = new THREE.Color('#ef4444');
  private readonly rubbleIntact = new THREE.Color('#5a6370');
  private readonly rubbleSpalled = new THREE.Color('#8e857a');

  public lastRoofDrop = 0;

  constructor(data: Phase2CollapseReplayData, collapsibleRoof: THREE.Group) {
    this.data = data;
    this.replacedColumns = new Set(data.replacedColumns);
    this.collapsibleRoof = collapsibleRoof;
    this.roofRestPos = collapsibleRoof.position.clone();
    this.root.name = 'Phase2_Rebar_Collapse_Skeleton';

    let maxSegs = 256;
    let maxFall = 128;
    let maxRub = 64;
    for (const f of data.frames) {
      if (f.steelSegs.length > maxSegs) maxSegs = f.steelSegs.length;
      if (f.fallingBars && f.fallingBars.length > maxFall) maxFall = f.fallingBars.length;
      if (f.rubble.length > maxRub) maxRub = f.rubble.length;
    }
    this.maxSteelSegs = maxSegs;
    this.maxFallingBars = maxFall;
    this.maxRubble = maxRub;

    const barGeo = new THREE.CylinderGeometry(1, 1, 1, 6, 1);
    this.steelMat = new THREE.MeshStandardMaterial({
      color: '#ffffff',
      roughness: 0.36,
      metalness: 0.85,
    });
    this.steelMesh = new THREE.InstancedMesh(barGeo, this.steelMat, this.maxSteelSegs);
    this.steelMesh.castShadow = true;
    this.steelMesh.receiveShadow = true;
    this.steelMesh.frustumCulled = false;
    this.root.add(this.steelMesh);

    this.fallingSteelMat = new THREE.MeshStandardMaterial({
      color: '#ffffff',
      roughness: 0.28,
      metalness: 0.88,
      emissive: '#451a03',
      emissiveIntensity: 0.22,
    });
    this.fallingMesh = new THREE.InstancedMesh(barGeo, this.fallingSteelMat, this.maxFallingBars);
    this.fallingMesh.castShadow = true;
    this.fallingMesh.receiveShadow = true;
    this.fallingMesh.frustumCulled = false;
    this.root.add(this.fallingMesh);

    const chunkGeo = new THREE.DodecahedronGeometry(0.24, 0);
    this.rubbleMat = new THREE.MeshStandardMaterial({
      color: '#ffffff',
      roughness: 0.88,
      metalness: 0.06,
    });
    this.rubbleMesh = new THREE.InstancedMesh(chunkGeo, this.rubbleMat, this.maxRubble);
    this.rubbleMesh.castShadow = true;
    this.rubbleMesh.receiveShadow = true;
    this.rubbleMesh.frustumCulled = false;
    this.root.add(this.rubbleMesh);

    this.reset();
  }

  public reset(): void {
    this.lastRoofDrop = 0;
    this.collapsibleRoof.position.copy(this.roofRestPos);
    this.collapsibleRoof.rotation.set(0, 0, 0);
    this.update(0);
  }

  public setWireframe(enabled: boolean): void {
    this.steelMat.wireframe = enabled;
    this.fallingSteelMat.wireframe = enabled;
    this.rubbleMat.wireframe = enabled;
  }

  public update(simTime: number): number {
    const { fps, startTime, frames } = this.data;
    if (frames.length === 0) return 0;

    const rawIdx = simTime <= startTime ? 0 : (simTime - startTime) * fps;
    const f0 = Math.max(0, Math.min(frames.length - 1, Math.floor(rawIdx)));
    const f1 = Math.max(0, Math.min(frames.length - 1, f0 + 1));
    const alpha = f0 === f1 || simTime <= startTime ? 0 : Math.max(0, Math.min(1, rawIdx - f0));

    const frameA = frames[f0];
    const frameB = frames[f1];

    // 1. Update Instanced Steel Rebar & H-Beam Skeleton
    const segCount = Math.min(this.maxSteelSegs, frameA.steelSegs.length);
    let activeSegs = 0;
    for (let i = 0; i < segCount; i++) {
      const sA = frameA.steelSegs[i];
      const sB = i < frameB.steelSegs.length ? frameB.steelSegs[i] : sA;
      const sameRole =
        sA[0] === sB[0] &&
        Math.abs(sB[1] - sA[1]) < 1.2 &&
        Math.abs(sB[2] - sA[2]) < 1.2 &&
        Math.abs(sB[3] - sA[3]) < 1.2;

      if (sameRole && alpha > 0) {
        this.tmpP0.set(
          sA[1] + (sB[1] - sA[1]) * alpha,
          sA[2] + (sB[2] - sA[2]) * alpha,
          sA[3] + (sB[3] - sA[3]) * alpha
        );
        this.tmpP1.set(
          sA[4] + (sB[4] - sA[4]) * alpha,
          sA[5] + (sB[5] - sA[5]) * alpha,
          sA[6] + (sB[6] - sA[6]) * alpha
        );
      } else {
        this.tmpP0.set(sA[1], sA[2], sA[3]);
        this.tmpP1.set(sA[4], sA[5], sA[6]);
      }

      this.tmpDir.subVectors(this.tmpP1, this.tmpP0);
      const len = this.tmpDir.length();
      if (len < 0.02 || len > 5.5) continue;

      this.tmpPos.addVectors(this.tmpP0, this.tmpP1).multiplyScalar(0.5);
      this.tmpDir.divideScalar(len);
      this.tmpQuat.setFromUnitVectors(this.upAxis, this.tmpDir);

      const radius = ROLE_RADII[sA[0]] ?? 0.08;
      this.tmpScale.set(radius, len, radius);
      this.tmpMat4.compose(this.tmpPos, this.tmpQuat, this.tmpScale);
      this.steelMesh.setMatrixAt(activeSegs, this.tmpMat4);

      const ps = sA[7] + ((sameRole ? sB[7] : sA[7]) - sA[7]) * alpha;
      const u = Math.min(1, ps / 0.25);
      if (u < 0.7) {
        this.tmpColor.copy(this.colBase).lerp(this.colYield, u / 0.7);
      } else {
        this.tmpColor.copy(this.colYield).lerp(this.colSnap, (u - 0.7) / 0.3);
      }
      this.steelMesh.setColorAt(activeSegs, this.tmpColor);
      activeSegs++;
    }
    this.steelMesh.count = activeSegs;
    this.steelMesh.instanceMatrix.needsUpdate = true;
    if (this.steelMesh.instanceColor) this.steelMesh.instanceColor.needsUpdate = true;

    // 1B. Update Gravity-Falling XPBD Steel Rebar & Severed Beams (ID-matched zero-flicker lerp)
    const fallA = frameA.fallingBars ?? [];
    const fallB = frameB.fallingBars ?? [];
    const mapB = new Map<number, [number, number, number, number, number, number, number, number, number]>();
    for (let i = 0; i < fallB.length; i++) {
      mapB.set(fallB[i][0], fallB[i]);
    }
    const fallCount = Math.min(this.maxFallingBars, fallA.length);
    let activeFall = 0;
    for (let i = 0; i < fallCount; i++) {
      const fA = fallA[i];
      const fB = mapB.get(fA[0]) ?? fA;
      this.tmpP0.set(
        fA[2] + (fB[2] - fA[2]) * alpha,
        fA[3] + (fB[3] - fA[3]) * alpha,
        fA[4] + (fB[4] - fA[4]) * alpha
      );
      this.tmpP1.set(
        fA[5] + (fB[5] - fA[5]) * alpha,
        fA[6] + (fB[6] - fA[6]) * alpha,
        fA[7] + (fB[7] - fA[7]) * alpha
      );
      this.tmpDir.subVectors(this.tmpP1, this.tmpP0);
      const len = this.tmpDir.length();
      if (len < 0.02 || len > 7.5) continue;

      this.tmpPos.addVectors(this.tmpP0, this.tmpP1).multiplyScalar(0.5);
      this.tmpDir.divideScalar(len);
      this.tmpQuat.setFromUnitVectors(this.upAxis, this.tmpDir);

      const radius = (ROLE_RADII[fA[1]] ?? 0.08) * 1.15;
      this.tmpScale.set(radius, len, radius);
      this.tmpMat4.compose(this.tmpPos, this.tmpQuat, this.tmpScale);
      this.fallingMesh.setMatrixAt(activeFall, this.tmpMat4);

      const u = Math.min(1, fA[8] / 0.22);
      this.tmpColor.copy(this.colYield).lerp(this.colSnap, u);
      this.fallingMesh.setColorAt(activeFall, this.tmpColor);
      activeFall++;
    }
    this.fallingMesh.count = activeFall;
    this.fallingMesh.instanceMatrix.needsUpdate = true;
    if (this.fallingMesh.instanceColor) this.fallingMesh.instanceColor.needsUpdate = true;

    // 2. Update Instanced Spalling Concrete Rubble Chunks
    const rubCount = Math.min(this.maxRubble, frameA.rubble.length);
    for (let i = 0; i < rubCount; i++) {
      const rA = frameA.rubble[i];
      const rB = i < frameB.rubble.length ? frameB.rubble[i] : rA;
      this.tmpPos.set(
        rA[0] + (rB[0] - rA[0]) * alpha,
        rA[1] + (rB[1] - rA[1]) * alpha,
        rA[2] + (rB[2] - rA[2]) * alpha
      );
      const dmg = rA[3] + (rB[3] - rA[3]) * alpha;
      this.tmpQuat.setFromEuler(
        new THREE.Euler(i * 0.7 + dmg * 2.1, i * 1.1 + dmg * 1.7, i * 0.5)
      );
      const sc = 0.65 + (i % 5) * 0.14;
      this.tmpScale.set(sc, sc * 0.85, sc);
      this.tmpMat4.compose(this.tmpPos, this.tmpQuat, this.tmpScale);
      this.rubbleMesh.setMatrixAt(i, this.tmpMat4);
      this.tmpColor.copy(this.rubbleIntact).lerp(this.rubbleSpalled, Math.min(1, dmg));
      this.rubbleMesh.setColorAt(i, this.tmpColor);
    }
    this.rubbleMesh.count = rubCount;
    this.rubbleMesh.instanceMatrix.needsUpdate = true;
    if (this.rubbleMesh.instanceColor) this.rubbleMesh.instanceColor.needsUpdate = true;

    // 3. Drive Progressive Central Roof & Fascia Collapse from Taichi MPM Drop Metrics
    const dA = frameA.roofDrop;
    const dB = frameB.roofDrop;
    const centerDrop = dA.centerDrop + (dB.centerDrop - dA.centerDrop) * alpha;
    const tiltX = dA.centerTiltX + (dB.centerTiltX - dA.centerTiltX) * alpha;
    const tiltZ = dA.centerTiltZ + (dB.centerTiltZ - dA.centerTiltZ) * alpha;

    // Subtract tiny initial static elastic sag (<0.2m) so pre-impact roof stays flush
    const netDrop = Math.max(0, centerDrop - 0.18);
    this.collapsibleRoof.position.set(
      this.roofRestPos.x,
      this.roofRestPos.y - netDrop * 0.55,
      this.roofRestPos.z - netDrop * 0.12
    );
    this.collapsibleRoof.rotation.set(
      Math.max(-0.42, -netDrop * 0.045 + tiltX * 0.35),
      0,
      tiltZ * 0.5
    );

    const dropDelta = Math.max(0, netDrop - this.lastRoofDrop);
    this.lastRoofDrop = netDrop;
    return dropDelta;
  }
}

export async function loadPhase2CollapseReplay(
  collapsibleRoof: THREE.Group,
  url = '/phase2_collapse_replay.json'
): Promise<Phase2CollapseReplay | null> {
  try {
    const resp = await fetch(url);
    if (!resp.ok) return null;
    const data = (await resp.json()) as Phase2CollapseReplayData;
    if (!data || !Array.isArray(data.frames) || data.frames.length === 0) {
      return null;
    }
    return new Phase2CollapseReplay(data, collapsibleRoof);
  } catch {
    return null;
  }
}
