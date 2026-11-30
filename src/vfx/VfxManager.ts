import * as THREE from 'three';

interface SparkParticle {
  active: boolean;
  pos: THREE.Vector3;
  vel: THREE.Vector3;
  age: number;
  life: number;
}

interface PuffParticle {
  active: boolean;
  pos: THREE.Vector3;
  vel: THREE.Vector3;
  age: number;
  life: number;
  size0: number;
  size1: number;
  isFire: boolean;
}

export interface VfxToggles {
  fire: boolean;
  sparks: boolean;
  smoke: boolean;
  rain: boolean;
}

function createSoftGlowTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 128;
  c.height = 128;
  const ctx = c.getContext('2d')!;
  const g = ctx.createRadialGradient(64, 64, 2, 64, 64, 64);
  g.addColorStop(0.0, 'rgba(255, 255, 255, 1.0)');
  g.addColorStop(0.28, 'rgba(255, 235, 200, 0.72)');
  g.addColorStop(0.65, 'rgba(255, 180, 110, 0.22)');
  g.addColorStop(1.0, 'rgba(255, 120, 40, 0.0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(c);
  return tex;
}

function createSmokeTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 128;
  c.height = 128;
  const ctx = c.getContext('2d')!;
  const g = ctx.createRadialGradient(64, 64, 8, 64, 64, 62);
  g.addColorStop(0.0, 'rgba(220, 228, 238, 0.65)');
  g.addColorStop(0.5, 'rgba(140, 155, 175, 0.35)');
  g.addColorStop(1.0, 'rgba(60, 72, 90, 0.0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}

/**
 * Cinema-grade GPU particle VFX Manager:
 * - Slanted night rain streaks catching floodlights
 * - Bouncing molten metal & electrical impact sparks
 * - Engine/impact ignition fireball & rising illuminated dust/smoke plume
 */
export class VfxManager {
  public readonly root = new THREE.Group();
  public toggles: VfxToggles = {
    fire: true,
    sparks: true,
    smoke: true,
    rain: true,
  };

  // Rain
  private rainLines: THREE.LineSegments;
  private rainCount = 2200;
  private rainPositions: Float32Array;
  private rainSpeeds: Float32Array;

  // Sparks
  private sparkCount = 480;
  private sparks: SparkParticle[] = [];
  private sparkGeo: THREE.BufferGeometry;
  private sparkPosAttr: THREE.BufferAttribute;
  private sparkLines: THREE.LineSegments;

  // Fire & Smoke Puffs
  private fireCount = 140;
  private smokeCount = 160;
  private firePuffs: PuffParticle[] = [];
  private smokePuffs: PuffParticle[] = [];
  private firePoints: THREE.Points;
  private smokePoints: THREE.Points;
  private firePosAttr: THREE.BufferAttribute;
  private fireColorAttr: THREE.BufferAttribute;
  private smokePosAttr: THREE.BufferAttribute;
  private smokeColorAttr: THREE.BufferAttribute;

  public currentFireIntensity = 0;

  constructor(scene: THREE.Scene) {
    this.root.name = 'VfxManager';

    // 1. Night Rain Streaks
    this.rainPositions = new Float32Array(this.rainCount * 2 * 3);
    this.rainSpeeds = new Float32Array(this.rainCount);
    for (let i = 0; i < this.rainCount; i++) {
      const x = (Math.random() - 0.5) * 90;
      const y = Math.random() * 28;
      const z = (Math.random() - 0.5) * 60 - 6;
      this.rainSpeeds[i] = 22 + Math.random() * 10;
      this.writeRainDrop(i, x, y, z);
    }
    const rainGeo = new THREE.BufferGeometry();
    rainGeo.setAttribute('position', new THREE.BufferAttribute(this.rainPositions, 3));
    const rainMat = new THREE.LineBasicMaterial({
      color: '#a8c8ec',
      transparent: true,
      opacity: 0.24,
      depthWrite: false,
    });
    this.rainLines = new THREE.LineSegments(rainGeo, rainMat);
    this.root.add(this.rainLines);

    // 2. Bouncing Impact Sparks (rendered as glowing motion-streaked segments!)
    for (let i = 0; i < this.sparkCount; i++) {
      this.sparks.push({
        active: false,
        pos: new THREE.Vector3(0, -100, 0),
        vel: new THREE.Vector3(),
        age: 0,
        life: 1,
      });
    }
    const sparkArr = new Float32Array(this.sparkCount * 2 * 3);
    this.sparkPosAttr = new THREE.BufferAttribute(sparkArr, 3);
    this.sparkGeo = new THREE.BufferGeometry();
    this.sparkGeo.setAttribute('position', this.sparkPosAttr);
    const sparkMat = new THREE.LineBasicMaterial({
      color: '#ffbe55',
      transparent: true,
      opacity: 0.95,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this.sparkLines = new THREE.LineSegments(this.sparkGeo, sparkMat);
    this.sparkLines.frustumCulled = false;
    this.root.add(this.sparkLines);

    // 3. Fireball Particles (Additive glowing puffs)
    const firePos = new Float32Array(this.fireCount * 3);
    const fireCol = new Float32Array(this.fireCount * 3);
    for (let i = 0; i < this.fireCount; i++) {
      firePos[i * 3 + 1] = -200;
      this.firePuffs.push({
        active: false,
        pos: new THREE.Vector3(0, -200, 0),
        vel: new THREE.Vector3(),
        age: 0,
        life: 1,
        size0: 2,
        size1: 6,
        isFire: true,
      });
    }
    this.firePosAttr = new THREE.BufferAttribute(firePos, 3);
    this.fireColorAttr = new THREE.BufferAttribute(fireCol, 3);
    const fireGeo = new THREE.BufferGeometry();
    fireGeo.setAttribute('position', this.firePosAttr);
    fireGeo.setAttribute('color', this.fireColorAttr);
    const fireMat = new THREE.PointsMaterial({
      size: 3.1,
      map: createSoftGlowTexture(),
      vertexColors: true,
      transparent: true,
      opacity: 0.48,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      sizeAttenuation: true,
    });
    this.firePoints = new THREE.Points(fireGeo, fireMat);
    this.firePoints.frustumCulled = false;
    this.root.add(this.firePoints);

    // 4. Smoke & Glass-Dust Plume Particles
    const smokePos = new Float32Array(this.smokeCount * 3);
    const smokeCol = new Float32Array(this.smokeCount * 3);
    for (let i = 0; i < this.smokeCount; i++) {
      smokePos[i * 3 + 1] = -200;
      this.smokePuffs.push({
        active: false,
        pos: new THREE.Vector3(0, -200, 0),
        vel: new THREE.Vector3(),
        age: 0,
        life: 1,
        size0: 3,
        size1: 9,
        isFire: false,
      });
    }
    this.smokePosAttr = new THREE.BufferAttribute(smokePos, 3);
    this.smokeColorAttr = new THREE.BufferAttribute(smokeCol, 3);
    const smokeGeo = new THREE.BufferGeometry();
    smokeGeo.setAttribute('position', this.smokePosAttr);
    smokeGeo.setAttribute('color', this.smokeColorAttr);
    const smokeMat = new THREE.PointsMaterial({
      size: 6.4,
      map: createSmokeTexture(),
      vertexColors: true,
      transparent: true,
      opacity: 0.42,
      depthWrite: false,
      sizeAttenuation: true,
    });
    this.smokePoints = new THREE.Points(smokeGeo, smokeMat);
    this.smokePoints.frustumCulled = false;
    this.root.add(this.smokePoints);

    scene.add(this.root);
  }

  private writeRainDrop(i: number, x: number, y: number, z: number): void {
    const idx = i * 6;
    this.rainPositions[idx] = x;
    this.rainPositions[idx + 1] = y;
    this.rainPositions[idx + 2] = z;
    // Slight wind slant
    this.rainPositions[idx + 3] = x - 0.14;
    this.rainPositions[idx + 4] = y - 0.85;
    this.rainPositions[idx + 5] = z + 0.04;
  }

  public reset(): void {
    this.currentFireIntensity = 0;
    for (const s of this.sparks) {
      s.active = false;
      s.pos.set(0, -200, 0);
    }
    for (const p of this.firePuffs) {
      p.active = false;
      p.pos.set(0, -200, 0);
    }
    for (const p of this.smokePuffs) {
      p.active = false;
      p.pos.set(0, -200, 0);
    }
    this.syncBuffers();
  }

  public emitSparkBurst(origin: THREE.Vector3, count: number, baseVel?: THREE.Vector3): void {
    if (!this.toggles.sparks) return;
    let emitted = 0;
    for (const s of this.sparks) {
      if (s.active) continue;
      s.active = true;
      s.age = 0;
      s.life = 0.55 + Math.random() * 1.15;
      s.pos.copy(origin).add(
        new THREE.Vector3(
          (Math.random() - 0.5) * 1.4,
          (Math.random() - 0.5) * 1.2,
          (Math.random() - 0.5) * 1.4
        )
      );
      const speed = 5 + Math.random() * 17;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.random() * Math.PI * 0.65;
      s.vel.set(
        Math.cos(theta) * Math.sin(phi) * speed,
        Math.cos(phi) * speed * 0.85 + 2.5,
        Math.sin(theta) * Math.sin(phi) * speed
      );
      if (baseVel) s.vel.addScaledVector(baseVel, 0.35);
      if (++emitted >= count) break;
    }
  }

  public emitFireBurst(origin: THREE.Vector3, count: number): void {
    if (!this.toggles.fire) return;
    this.currentFireIntensity = Math.min(1.3, this.currentFireIntensity + 0.45);
    let emitted = 0;
    for (const p of this.firePuffs) {
      if (p.active) continue;
      p.active = true;
      p.age = 0;
      p.life = 0.65 + Math.random() * 0.95;
      p.pos.copy(origin).add(
        new THREE.Vector3(
          (Math.random() - 0.5) * 2.2,
          (Math.random() - 0.3) * 1.6,
          (Math.random() - 0.5) * 2.2
        )
      );
      p.vel.set(
        (Math.random() - 0.5) * 5.2,
        2.2 + Math.random() * 4.5,
        (Math.random() - 0.5) * 5.2
      );
      if (++emitted >= count) break;
    }
  }

  public emitSmokeBurst(origin: THREE.Vector3, count: number): void {
    if (!this.toggles.smoke) return;
    let emitted = 0;
    for (const p of this.smokePuffs) {
      if (p.active) continue;
      p.active = true;
      p.age = 0;
      p.life = 1.8 + Math.random() * 2.4;
      p.pos.copy(origin).add(
        new THREE.Vector3(
          (Math.random() - 0.5) * 3.0,
          Math.random() * 2.2,
          (Math.random() - 0.5) * 3.0
        )
      );
      p.vel.set(
        (Math.random() - 0.5) * 3.8 + 0.6,
        1.2 + Math.random() * 2.6,
        (Math.random() - 0.5) * 3.8
      );
      if (++emitted >= count) break;
    }
  }

  public update(dt: number): void {
    this.rainLines.visible = this.toggles.rain;
    this.sparkLines.visible = this.toggles.sparks;
    this.firePoints.visible = this.toggles.fire;
    this.smokePoints.visible = this.toggles.smoke;

    // 1. Update Rain
    if (this.toggles.rain) {
      const posAttr = this.rainLines.geometry.getAttribute('position') as THREE.BufferAttribute;
      for (let i = 0; i < this.rainCount; i++) {
        const idx = i * 6;
        let x = this.rainPositions[idx] - 1.8 * dt;
        let y = this.rainPositions[idx + 1] - this.rainSpeeds[i] * dt;
        const z = this.rainPositions[idx + 2];
        if (y < 0.05) {
          y = 24 + Math.random() * 6;
          x = (Math.random() - 0.5) * 90;
        }
        this.writeRainDrop(i, x, y, z);
      }
      posAttr.needsUpdate = true;
    }

    // 2. Update Sparks with gravity & ground bounce
    for (const s of this.sparks) {
      if (!s.active) continue;
      s.age += dt;
      if (s.age >= s.life) {
        s.active = false;
        s.pos.set(0, -200, 0);
        continue;
      }
      s.vel.y -= 14.5 * dt;
      s.vel.multiplyScalar(Math.max(0, 1 - 0.8 * dt));
      s.pos.addScaledVector(s.vel, dt);
      if (s.pos.y < 0.05) {
        s.pos.y = 0.05;
        s.vel.y = Math.abs(s.vel.y) * 0.45;
        s.vel.x *= 0.72;
        s.vel.z *= 0.72;
      }
    }

    // 3. Update Fire Puffs
    let activeFire = 0;
    for (const p of this.firePuffs) {
      if (!p.active) continue;
      p.age += dt;
      if (p.age >= p.life) {
        p.active = false;
        p.pos.set(0, -200, 0);
        continue;
      }
      activeFire++;
      p.vel.y += 1.6 * dt; // buoyancy
      p.vel.multiplyScalar(Math.max(0, 1 - 1.6 * dt));
      p.pos.addScaledVector(p.vel, dt);
    }
    const targetFire = this.toggles.fire ? Math.min(1.2, activeFire / 32) : 0;
    this.currentFireIntensity += (targetFire - this.currentFireIntensity) * Math.min(1, dt * 6);

    // 4. Update Smoke Puffs
    for (const p of this.smokePuffs) {
      if (!p.active) continue;
      p.age += dt;
      if (p.age >= p.life) {
        p.active = false;
        p.pos.set(0, -200, 0);
        continue;
      }
      p.vel.y += 0.35 * dt;
      p.vel.multiplyScalar(Math.max(0, 1 - 0.85 * dt));
      p.pos.addScaledVector(p.vel, dt);
    }

    this.syncBuffers();
  }

  private syncBuffers(): void {
    // Sparks
    const sArr = this.sparkPosAttr.array as Float32Array;
    for (let i = 0; i < this.sparkCount; i++) {
      const s = this.sparks[i];
      const idx = i * 6;
      if (!s.active) {
        sArr[idx + 1] = -200;
        sArr[idx + 4] = -200;
      } else {
        sArr[idx] = s.pos.x;
        sArr[idx + 1] = s.pos.y;
        sArr[idx + 2] = s.pos.z;
        // Motion-blur tail proportional to velocity
        const tailScale = 0.045;
        sArr[idx + 3] = s.pos.x - s.vel.x * tailScale;
        sArr[idx + 4] = s.pos.y - s.vel.y * tailScale;
        sArr[idx + 5] = s.pos.z - s.vel.z * tailScale;
      }
    }
    this.sparkPosAttr.needsUpdate = true;

    // Fire
    const fPos = this.firePosAttr.array as Float32Array;
    const fCol = this.fireColorAttr.array as Float32Array;
    for (let i = 0; i < this.fireCount; i++) {
      const p = this.firePuffs[i];
      const i3 = i * 3;
      if (!p.active) {
        fPos[i3 + 1] = -200;
        fCol[i3] = fCol[i3 + 1] = fCol[i3 + 2] = 0;
      } else {
        const t = p.age / p.life;
        const fade = Math.sin(t * Math.PI);
        fPos[i3] = p.pos.x;
        fPos[i3 + 1] = p.pos.y;
        fPos[i3 + 2] = p.pos.z;
        // Rich cinematic amber-orange flame fading to deep crimson ember (no whiteout!)
        fCol[i3] = 0.92 * fade;
        fCol[i3 + 1] = (0.42 * (1 - t) + 0.08) * fade;
        fCol[i3 + 2] = (0.09 * (1 - t) * (1 - t)) * fade;
      }
    }
    this.firePosAttr.needsUpdate = true;
    this.fireColorAttr.needsUpdate = true;

    // Smoke
    const mPos = this.smokePosAttr.array as Float32Array;
    const mCol = this.smokeColorAttr.array as Float32Array;
    for (let i = 0; i < this.smokeCount; i++) {
      const p = this.smokePuffs[i];
      const i3 = i * 3;
      if (!p.active) {
        mPos[i3 + 1] = -200;
        mCol[i3] = mCol[i3 + 1] = mCol[i3 + 2] = 0;
      } else {
        const t = p.age / p.life;
        const fade = Math.min(1, t * 4) * (1 - t);
        mPos[i3] = p.pos.x;
        mPos[i3 + 1] = p.pos.y;
        mPos[i3 + 2] = p.pos.z;
        // Cool glass-dust lit slightly amber by fire near base
        const warm = this.currentFireIntensity * 0.45 * (1 - t);
        mCol[i3] = (0.36 + warm * 0.8) * fade;
        mCol[i3 + 1] = (0.42 + warm * 0.4) * fade;
        mCol[i3 + 2] = (0.52) * fade;
      }
    }
    this.smokePosAttr.needsUpdate = true;
    this.smokeColorAttr.needsUpdate = true;
  }
}
