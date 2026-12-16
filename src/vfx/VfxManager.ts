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
  seed: number;
}

interface MicroSplinter {
  active: boolean;
  pos: THREE.Vector3;
  vel: THREE.Vector3;
  rot: THREE.Euler;
  angVel: THREE.Vector3;
  scale: THREE.Vector3;
  age: number;
  life: number;
}

export interface VfxToggles {
  fire: boolean;
  sparks: boolean;
  smoke: boolean;
  rain: boolean;
}

/**
 * Cinema-Grade Volumetric GLSL Particle & Micro-Debris VFX Manager:
 * - Procedural FBM turbulent Tenet-style golden-amber fireball plumes (not circular dots!)
 * - Dense billowing black aviation-fuel smoke underlit with warm orange fire-scatter
 * - 500 sparkling instanced micro-glass & aluminum splinters with real ground bounce
 * - High-velocity bouncing molten sparks & rising embers
 * - Subtle night rain streaks catching the firelight & floodlights
 */
export class VfxManager {
  public readonly root = new THREE.Group();
  public toggles: VfxToggles = {
    fire: true,
    sparks: true,
    smoke: true,
    rain: false,
  };

  // Rain
  private rainLines: THREE.LineSegments;
  private rainCount = 1800;
  private rainPositions: Float32Array;
  private rainSpeeds: Float32Array;

  // Sparks
  private sparkCount = 520;
  private sparks: SparkParticle[] = [];
  private sparkPosAttr: THREE.BufferAttribute;
  private sparkLines: THREE.LineSegments;

  // 2200 Instanced Tempered-Glass "Diamond Sugar" Micro-Splinters (real tempered glass burst!)
  private splinterCount = 2200;
  private splinters: MicroSplinter[] = [];
  private splinterMesh: THREE.InstancedMesh;
  private dummy = new THREE.Object3D();

  // Procedural GLSL FBM Fireball Plumes
  private fireCount = 190;
  private firePuffs: PuffParticle[] = [];
  private firePoints: THREE.Points;
  private firePosAttr: THREE.BufferAttribute;
  private fireMetaAttr: THREE.BufferAttribute; // (size, progress 0..1, seed)
  private fireUniforms = { uTime: { value: 0 }, uPixelRatio: { value: 1 } };

  // Procedural GLSL FBM Black Aviation Smoke Plumes
  private smokeCount = 210;
  private smokePuffs: PuffParticle[] = [];
  private smokePoints: THREE.Points;
  private smokePosAttr: THREE.BufferAttribute;
  private smokeMetaAttr: THREE.BufferAttribute;
  private smokeUniforms = { uTime: { value: 0 }, uPixelRatio: { value: 1 }, uFireGlow: { value: 0 } };

  public currentFireIntensity = 0;

  constructor(scene: THREE.Scene) {
    this.root.name = 'VfxManager';
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.fireUniforms.uPixelRatio.value = dpr;
    this.smokeUniforms.uPixelRatio.value = dpr;

    // 1. Subtle Night Rain Streaks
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
      color: '#a8c2de',
      transparent: true,
      opacity: 0.18,
      depthWrite: false,
    });
    this.rainLines = new THREE.LineSegments(rainGeo, rainMat);
    this.rainLines.visible = false;
    this.root.add(this.rainLines);

    // 2. Bouncing Molten Sparks
    for (let i = 0; i < this.sparkCount; i++) {
      this.sparks.push({
        active: false,
        pos: new THREE.Vector3(0, -200, 0),
        vel: new THREE.Vector3(),
        age: 0,
        life: 1,
      });
    }
    const sparkArr = new Float32Array(this.sparkCount * 2 * 3);
    this.sparkPosAttr = new THREE.BufferAttribute(sparkArr, 3);
    const sparkGeo = new THREE.BufferGeometry();
    sparkGeo.setAttribute('position', this.sparkPosAttr);
    const sparkMat = new THREE.LineBasicMaterial({
      color: '#ffcc66',
      transparent: true,
      opacity: 0.95,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this.sparkLines = new THREE.LineSegments(sparkGeo, sparkMat);
    this.sparkLines.frustumCulled = false;
    this.root.add(this.sparkLines);

    // 3. 2200 Sparkling Tempered-Glass Micro-Splinters (tiny crystal-clear diamond shards)
    const splinterShape = new THREE.Shape();
    splinterShape.moveTo(-0.045, -0.03);
    splinterShape.lineTo(0.06, -0.015);
    splinterShape.lineTo(0.01, 0.055);
    splinterShape.closePath();
    const splinterGeo = new THREE.ExtrudeGeometry(splinterShape, { depth: 0.012, bevelEnabled: false });
    const splinterMat = new THREE.MeshPhysicalMaterial({
      color: '#e6f4ff',
      roughness: 0.02,
      metalness: 0.15,
      transmission: 0.72,
      ior: 1.52,
      clearcoat: 1.0,
      envMapIntensity: 4.0,
      transparent: true,
      opacity: 0.65,
    });
    this.splinterMesh = new THREE.InstancedMesh(splinterGeo, splinterMat, this.splinterCount);
    this.splinterMesh.frustumCulled = false;
    for (let i = 0; i < this.splinterCount; i++) {
      this.splinters.push({
        active: false,
        pos: new THREE.Vector3(0, -200, 0),
        vel: new THREE.Vector3(),
        rot: new THREE.Euler(),
        angVel: new THREE.Vector3(),
        scale: new THREE.Vector3(1, 1, 1),
        age: 0,
        life: 5,
      });
      this.dummy.position.set(0, -200, 0);
      this.dummy.updateMatrix();
      this.splinterMesh.setMatrixAt(i, this.dummy.matrix);
    }
    this.splinterMesh.instanceMatrix.needsUpdate = true;
    this.root.add(this.splinterMesh);

    // 4. Procedural GLSL FBM Volumetric Fireball (Tenet-style roaring golden flames!)
    const fPos = new Float32Array(this.fireCount * 3);
    const fMeta = new Float32Array(this.fireCount * 3);
    for (let i = 0; i < this.fireCount; i++) {
      fPos[i * 3 + 1] = -200;
      this.firePuffs.push({
        active: false,
        pos: new THREE.Vector3(0, -200, 0),
        vel: new THREE.Vector3(),
        age: 0,
        life: 1,
        size0: 2.2,
        size1: 7.5,
        seed: Math.random() * 100,
      });
    }
    this.firePosAttr = new THREE.BufferAttribute(fPos, 3);
    this.fireMetaAttr = new THREE.BufferAttribute(fMeta, 3);
    const fireGeo = new THREE.BufferGeometry();
    fireGeo.setAttribute('position', this.firePosAttr);
    fireGeo.setAttribute('aMeta', this.fireMetaAttr);

    const fireMat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: this.fireUniforms,
      vertexShader: /* glsl */ `
        attribute vec3 aMeta;
        uniform float uPixelRatio;
        varying float vProg;
        varying float vSeed;
        void main() {
          vProg = aMeta.y;
          vSeed = aMeta.z;
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          gl_PointSize = (aMeta.x * uPixelRatio * 290.0) / max(1.0, -mv.z);
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uTime;
        varying float vProg;
        varying float vSeed;

        float hash(vec2 p) {
          return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
        }
        float noise(vec2 p) {
          vec2 i = floor(p);
          vec2 f = fract(p);
          f = f * f * (3.0 - 2.0 * f);
          return mix(
            mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
            mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x),
            f.y
          );
        }
        float fbm(vec2 p) {
          float v = 0.0;
          float a = 0.5;
          for (int i = 0; i < 4; i++) {
            v += a * noise(p);
            p *= 2.1;
            a *= 0.5;
          }
          return v;
        }

        void main() {
          vec2 uv = gl_PointCoord - 0.5;
          float r = length(uv) * 2.0;
          if (r > 1.0) discard;

          // Billowing upward turbulent flame tongues!
          vec2 nUv = uv * 3.8 + vec2(vSeed * 0.13, uTime * 1.85 + vSeed * 0.07);
          float turb = fbm(nUv);
          float shape = 1.0 - r - (0.52 - turb) * 0.65;
          float alpha = smoothstep(0.02, 0.55, shape);

          // Lifecycle envelope: rapid burst -> roaring -> fade into embers
          float env = smoothstep(0.0, 0.12, vProg) * smoothstep(1.0, 0.32, vProg);
          alpha *= env * 0.46;
          if (alpha < 0.01) discard;

          // Physical blackbody flame color ramp: incandescent gold -> rich orange -> deep red
          float heat = clamp(shape * 1.25 * (1.0 - vProg * 0.55), 0.0, 1.0);
          vec3 col = mix(vec3(0.72, 0.10, 0.01), vec3(1.0, 0.44, 0.03), smoothstep(0.05, 0.54, heat));
          col = mix(col, vec3(1.0, 0.88, 0.46), smoothstep(0.58, 0.96, heat));

          gl_FragColor = vec4(col * 1.02, alpha);
        }
      `,
    });
    this.firePoints = new THREE.Points(fireGeo, fireMat);
    this.firePoints.frustumCulled = false;
    this.firePoints.renderOrder = 5;
    this.root.add(this.firePoints);

    // 5. Procedural GLSL FBM Dense Black Aviation Smoke (underlit by fire!)
    const sPos = new Float32Array(this.smokeCount * 3);
    const sMeta = new Float32Array(this.smokeCount * 3);
    for (let i = 0; i < this.smokeCount; i++) {
      sPos[i * 3 + 1] = -200;
      this.smokePuffs.push({
        active: false,
        pos: new THREE.Vector3(0, -200, 0),
        vel: new THREE.Vector3(),
        age: 0,
        life: 2.5,
        size0: 3.5,
        size1: 11.0,
        seed: Math.random() * 100,
      });
    }
    this.smokePosAttr = new THREE.BufferAttribute(sPos, 3);
    this.smokeMetaAttr = new THREE.BufferAttribute(sMeta, 3);
    const smokeGeo = new THREE.BufferGeometry();
    smokeGeo.setAttribute('position', this.smokePosAttr);
    smokeGeo.setAttribute('aMeta', this.smokeMetaAttr);

    const smokeMat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      uniforms: this.smokeUniforms,
      vertexShader: /* glsl */ `
        attribute vec3 aMeta;
        uniform float uPixelRatio;
        varying float vProg;
        varying float vSeed;
        void main() {
          vProg = aMeta.y;
          vSeed = aMeta.z;
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          gl_PointSize = (aMeta.x * uPixelRatio * 310.0) / max(1.0, -mv.z);
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uTime;
        uniform float uFireGlow;
        varying float vProg;
        varying float vSeed;

        float hash(vec2 p) {
          return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
        }
        float noise(vec2 p) {
          vec2 i = floor(p);
          vec2 f = fract(p);
          f = f * f * (3.0 - 2.0 * f);
          return mix(
            mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
            mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x),
            f.y
          );
        }
        float fbm(vec2 p) {
          float v = 0.0;
          float a = 0.5;
          for (int i = 0; i < 4; i++) {
            v += a * noise(p);
            p *= 2.0;
            a *= 0.5;
          }
          return v;
        }

        void main() {
          vec2 uv = gl_PointCoord - 0.5;
          float r = length(uv) * 2.0;
          if (r > 1.0) discard;

          float n = fbm(uv * 3.2 + vec2(vSeed * 0.17, uTime * 0.45));
          float density = smoothstep(1.0, 0.18, r + (0.5 - n) * 0.55);
          float env = smoothstep(0.0, 0.18, vProg) * smoothstep(1.0, 0.35, vProg);
          float alpha = density * env * 0.62;
          if (alpha < 0.01) discard;

          // Dense charcoal jet-fuel smoke underlit with warm fire scatter near the base!
          vec3 darkSmoke = vec3(0.07, 0.08, 0.10);
          float underlit = smoothstep(0.2, -0.5, uv.y) * (1.0 - vProg * 0.75) * uFireGlow;
          vec3 col = mix(darkSmoke, vec3(0.75, 0.32, 0.06), clamp(underlit * 0.85, 0.0, 0.82));

          gl_FragColor = vec4(col, alpha);
        }
      `,
    });
    this.smokePoints = new THREE.Points(smokeGeo, smokeMat);
    this.smokePoints.frustumCulled = false;
    this.smokePoints.renderOrder = 4;
    this.root.add(this.smokePoints);

    scene.add(this.root);
  }

  private writeRainDrop(i: number, x: number, y: number, z: number): void {
    const idx = i * 6;
    this.rainPositions[idx] = x;
    this.rainPositions[idx + 1] = y;
    this.rainPositions[idx + 2] = z;
    this.rainPositions[idx + 3] = x - 0.12;
    this.rainPositions[idx + 4] = y - 0.78;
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
    for (let i = 0; i < this.splinterCount; i++) {
      this.splinters[i].active = false;
      this.splinters[i].pos.set(0, -200, 0);
      this.dummy.position.set(0, -200, 0);
      this.dummy.updateMatrix();
      this.splinterMesh.setMatrixAt(i, this.dummy.matrix);
    }
    this.splinterMesh.instanceMatrix.needsUpdate = true;
    this.syncBuffers();
  }

  public emitSplinterBurst(origin: THREE.Vector3, count: number, baseVel: THREE.Vector3): void {
    let emitted = 0;
    for (let i = 0; i < this.splinterCount; i++) {
      const sp = this.splinters[i];
      if (sp.active) continue;
      sp.active = true;
      sp.age = 0;
      sp.life = 4.0 + Math.random() * 2.5;
      sp.pos.copy(origin).add(
        new THREE.Vector3(
          (Math.random() - 0.5) * 4.5,
          (Math.random() - 0.3) * 3.8,
          (Math.random() - 0.5) * 2.2
        )
      );
      const speed = 4 + Math.random() * 14;
      const a = Math.random() * Math.PI * 2;
      sp.vel.set(
        Math.cos(a) * speed * 0.8 + baseVel.x * 0.45,
        2.0 + Math.random() * 8.5,
        Math.sin(a) * speed * 0.8 + baseVel.z * 0.45
      );
      sp.rot.set(Math.random() * 6, Math.random() * 6, Math.random() * 6);
      sp.angVel.set((Math.random() - 0.5) * 20, (Math.random() - 0.5) * 20, (Math.random() - 0.5) * 20);
      const sc = 0.55 + Math.random() * 1.9;
      sp.scale.set(sc, sc * (0.55 + Math.random() * 0.85), 1);
      if (++emitted >= count) break;
    }
  }

  public emitSparkBurst(origin: THREE.Vector3, count: number, baseVel?: THREE.Vector3): void {
    if (!this.toggles.sparks) return;
    let emitted = 0;
    for (const s of this.sparks) {
      if (s.active) continue;
      s.active = true;
      s.age = 0;
      s.life = 0.55 + Math.random() * 1.25;
      s.pos.copy(origin).add(
        new THREE.Vector3(
          (Math.random() - 0.5) * 1.6,
          (Math.random() - 0.4) * 1.4,
          (Math.random() - 0.5) * 1.6
        )
      );
      const speed = 6 + Math.random() * 18;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.random() * Math.PI * 0.65;
      s.vel.set(
        Math.cos(theta) * Math.sin(phi) * speed,
        Math.cos(phi) * speed * 0.9 + 3.0,
        Math.sin(theta) * Math.sin(phi) * speed
      );
      if (baseVel) s.vel.addScaledVector(baseVel, 0.35);
      if (++emitted >= count) break;
    }
  }

  public emitFireBurst(origin: THREE.Vector3, count: number, scale = 1.0): void {
    if (!this.toggles.fire) return;
    this.currentFireIntensity = Math.min(1.6, this.currentFireIntensity + 0.5 * scale);
    let emitted = 0;
    for (const p of this.firePuffs) {
      if (p.active) continue;
      p.active = true;
      p.age = 0;
      p.life = (0.75 + Math.random() * 1.05) * Math.sqrt(scale);
      p.size0 = (2.2 + Math.random() * 1.6) * scale;
      p.size1 = (6.8 + Math.random() * 3.8) * scale;
      p.seed = Math.random() * 100;
      p.pos.copy(origin).add(
        new THREE.Vector3(
          (Math.random() - 0.5) * 2.4 * scale,
          Math.random() * 1.8 * scale,
          (Math.random() - 0.5) * 2.4 * scale
        )
      );
      p.vel.set(
        (Math.random() - 0.5) * 4.5 * scale,
        (3.2 + Math.random() * 5.8) * scale,
        (Math.random() - 0.5) * 4.5 * scale
      );
      if (++emitted >= count) break;
    }
  }

  public emitSmokeBurst(origin: THREE.Vector3, count: number, scale = 1.0): void {
    if (!this.toggles.smoke) return;
    let emitted = 0;
    for (const p of this.smokePuffs) {
      if (p.active) continue;
      p.active = true;
      p.age = 0;
      p.life = 2.2 + Math.random() * 2.6;
      p.size0 = (3.4 + Math.random() * 1.8) * scale;
      p.size1 = (11.5 + Math.random() * 5.0) * scale;
      p.seed = Math.random() * 100;
      p.pos.copy(origin).add(
        new THREE.Vector3(
          (Math.random() - 0.5) * 3.2 * scale,
          (0.8 + Math.random() * 2.2) * scale,
          (Math.random() - 0.5) * 3.2 * scale
        )
      );
      p.vel.set(
        (Math.random() - 0.5) * 3.4 + 0.8,
        (2.4 + Math.random() * 3.6) * scale,
        (Math.random() - 0.5) * 3.4
      );
      if (++emitted >= count) break;
    }
  }

  public update(dt: number, simTime = 0): void {
    this.fireUniforms.uTime.value = simTime;
    this.smokeUniforms.uTime.value = simTime;
    this.smokeUniforms.uFireGlow.value = this.currentFireIntensity;

    this.rainLines.visible = this.toggles.rain;
    this.sparkLines.visible = this.toggles.sparks;
    this.firePoints.visible = this.toggles.fire;
    this.smokePoints.visible = this.toggles.smoke;

    // 1. Update Rain
    if (this.toggles.rain) {
      const posAttr = this.rainLines.geometry.getAttribute('position') as THREE.BufferAttribute;
      for (let i = 0; i < this.rainCount; i++) {
        const idx = i * 6;
        let x = this.rainPositions[idx] - 1.6 * dt;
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

    // 2. Update Sparks
    for (const s of this.sparks) {
      if (!s.active) continue;
      s.age += dt;
      if (s.age >= s.life) {
        s.active = false;
        s.pos.set(0, -200, 0);
        continue;
      }
      s.vel.y -= 14.5 * dt;
      s.vel.multiplyScalar(Math.max(0, 1 - 0.75 * dt));
      s.pos.addScaledVector(s.vel, dt);
      if (s.pos.y < 0.05) {
        s.pos.y = 0.05;
        s.vel.y = Math.abs(s.vel.y) * 0.45;
        s.vel.x *= 0.72;
        s.vel.z *= 0.72;
      }
    }

    // 3. Update 500 Micro-Splinters with bounce & tumble
    let anySplinter = false;
    for (let i = 0; i < this.splinterCount; i++) {
      const sp = this.splinters[i];
      if (!sp.active) continue;
      anySplinter = true;
      sp.age += dt;
      if (sp.age >= sp.life) {
        sp.active = false;
        this.dummy.position.set(0, -200, 0);
        this.dummy.updateMatrix();
        this.splinterMesh.setMatrixAt(i, this.dummy.matrix);
        continue;
      }
      sp.vel.y -= 9.81 * dt;
      sp.vel.multiplyScalar(Math.max(0, 1 - 0.15 * dt));
      sp.pos.addScaledVector(sp.vel, dt);
      if (sp.pos.y < 0.04) {
        sp.pos.y = 0.04;
        if (Math.abs(sp.vel.y) > 0.6) {
          sp.vel.y = Math.abs(sp.vel.y) * 0.36;
          sp.vel.x *= 0.68;
          sp.vel.z *= 0.68;
          sp.angVel.multiplyScalar(0.65);
        } else {
          sp.vel.set(0, 0, 0);
          sp.angVel.set(0, 0, 0);
        }
      }
      sp.rot.x += sp.angVel.x * dt;
      sp.rot.y += sp.angVel.y * dt;
      sp.rot.z += sp.angVel.z * dt;
      this.dummy.position.copy(sp.pos);
      this.dummy.rotation.copy(sp.rot);
      this.dummy.scale.copy(sp.scale);
      this.dummy.updateMatrix();
      this.splinterMesh.setMatrixAt(i, this.dummy.matrix);
    }
    if (anySplinter) this.splinterMesh.instanceMatrix.needsUpdate = true;

    // 4. Update Fire Plumes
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
      p.vel.y += 2.6 * dt; // strong fiery buoyancy
      p.vel.multiplyScalar(Math.max(0, 1 - 1.35 * dt));
      p.pos.addScaledVector(p.vel, dt);
    }
    const targetFire = this.toggles.fire ? Math.min(1.5, activeFire / 34) : 0;
    this.currentFireIntensity += (targetFire - this.currentFireIntensity) * Math.min(1, dt * 6);

    // 5. Update Black Aviation Smoke
    for (const p of this.smokePuffs) {
      if (!p.active) continue;
      p.age += dt;
      if (p.age >= p.life) {
        p.active = false;
        p.pos.set(0, -200, 0);
        continue;
      }
      p.vel.y += 0.55 * dt;
      p.vel.multiplyScalar(Math.max(0, 1 - 0.72 * dt));
      p.pos.addScaledVector(p.vel, dt);
    }

    this.syncBuffers();
  }

  private syncBuffers(): void {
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
        sArr[idx + 3] = s.pos.x - s.vel.x * 0.045;
        sArr[idx + 4] = s.pos.y - s.vel.y * 0.045;
        sArr[idx + 5] = s.pos.z - s.vel.z * 0.045;
      }
    }
    this.sparkPosAttr.needsUpdate = true;

    const fPos = this.firePosAttr.array as Float32Array;
    const fMeta = this.fireMetaAttr.array as Float32Array;
    for (let i = 0; i < this.fireCount; i++) {
      const p = this.firePuffs[i];
      const i3 = i * 3;
      if (!p.active) {
        fPos[i3 + 1] = -200;
        fMeta[i3] = 0;
      } else {
        const prog = p.age / p.life;
        fPos[i3] = p.pos.x;
        fPos[i3 + 1] = p.pos.y;
        fPos[i3 + 2] = p.pos.z;
        fMeta[i3] = p.size0 + (p.size1 - p.size0) * Math.pow(prog, 0.7);
        fMeta[i3 + 1] = prog;
        fMeta[i3 + 2] = p.seed;
      }
    }
    this.firePosAttr.needsUpdate = true;
    this.fireMetaAttr.needsUpdate = true;

    const mPos = this.smokePosAttr.array as Float32Array;
    const mMeta = this.smokeMetaAttr.array as Float32Array;
    for (let i = 0; i < this.smokeCount; i++) {
      const p = this.smokePuffs[i];
      const i3 = i * 3;
      if (!p.active) {
        mPos[i3 + 1] = -200;
        mMeta[i3] = 0;
      } else {
        const prog = p.age / p.life;
        mPos[i3] = p.pos.x;
        mPos[i3 + 1] = p.pos.y;
        mPos[i3 + 2] = p.pos.z;
        mMeta[i3] = p.size0 + (p.size1 - p.size0) * prog;
        mMeta[i3 + 1] = prog;
        mMeta[i3 + 2] = p.seed;
      }
    }
    this.smokePosAttr.needsUpdate = true;
    this.smokeMetaAttr.needsUpdate = true;
  }
}
