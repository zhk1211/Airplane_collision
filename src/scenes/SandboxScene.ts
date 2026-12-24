import * as THREE from 'three';
import { IPhysicsEngine } from '../physics/PhysicsEngine';

interface SandboxObject {
  id: string;
  mesh: THREE.Mesh;
}

/**
 * Interactive Rigid-Body Solver Verification Lab (for TA live demo & Phase 2 testing).
 * Lets you switch between Rapier3D and the Custom Rigid-Body Solver in real time,
 * spawn block towers or two-way collision cradles, and launch high-speed projectiles.
 */
export class SandboxScene {
  public readonly scene = new THREE.Scene();
  private engine: IPhysicsEngine;
  private objects: SandboxObject[] = [];
  private dynamicGroup = new THREE.Group();
  private projectileCount = 0;

  // Debug velocity lines
  public showVelocityVectors = false;
  public showWireframe = false;
  private velLines: THREE.LineSegments;
  private velPositions: Float32Array;
  private maxVelLines = 180;

  constructor(engine: IPhysicsEngine) {
    this.engine = engine;
    this.scene.background = new THREE.Color('#0a101b');
    this.scene.fog = new THREE.FogExp2('#0a101b', 0.015);

    // Clean studio lighting
    this.scene.add(new THREE.HemisphereLight('#8cb8f5', '#1d2430', 0.85));
    const dir = new THREE.DirectionalLight('#ffffff', 1.85);
    dir.position.set(12, 22, 14);
    dir.castShadow = true;
    dir.shadow.mapSize.set(1024, 1024);
    this.scene.add(dir);

    const accent = new THREE.PointLight('#f59e0b', 55, 35, 1.5);
    accent.position.set(-8, 6, 8);
    this.scene.add(accent);

    // Ground grid & floor
    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(80, 80),
      new THREE.MeshStandardMaterial({ color: '#141c28', roughness: 0.45, metalness: 0.25 })
    );
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    this.scene.add(floor);

    const grid = new THREE.GridHelper(60, 30, '#38bdf8', '#1e2c40');
    grid.position.y = 0.01;
    this.scene.add(grid);

    this.scene.add(this.dynamicGroup);

    // Velocity vector debug lines
    this.velPositions = new Float32Array(this.maxVelLines * 2 * 3);
    const velGeo = new THREE.BufferGeometry();
    velGeo.setAttribute('position', new THREE.BufferAttribute(this.velPositions, 3));
    this.velLines = new THREE.LineSegments(
      velGeo,
      new THREE.LineBasicMaterial({ color: '#38bdf8' })
    );
    this.velLines.visible = false;
    this.velLines.frustumCulled = false;
    this.scene.add(this.velLines);

    this.loadBlockTower();
  }

  public setPhysicsEngine(engine: IPhysicsEngine): void {
    this.engine = engine;
    this.loadBlockTower();
  }

  public setWireframe(enabled: boolean): void {
    this.showWireframe = enabled;
    for (const o of this.objects) {
      (o.mesh.material as THREE.MeshStandardMaterial).wireframe = enabled;
    }
  }

  public setVelocityVectors(enabled: boolean): void {
    this.showVelocityVectors = enabled;
    this.velLines.visible = enabled;
  }

  private clearDynamic(): void {
    while (this.dynamicGroup.children.length > 0) {
      this.dynamicGroup.remove(this.dynamicGroup.children[0]);
    }
    this.objects = [];
    this.projectileCount = 0;
    this.engine.reset();

    // Static ground
    this.engine.addBody({
      id: 'ground',
      kind: 'static',
      shape: { type: 'box', halfExtents: [60, 0.5, 60] },
      position: new THREE.Vector3(0, -0.5, 0),
      restitution: 0.35,
      friction: 0.65,
      category: 'world',
    });
  }

  public loadBlockTower(): void {
    this.clearDynamic();
    const colors = ['#38bdf8', '#f59e0b', '#e2e8f0', '#64748b'];
    let idx = 0;
    for (let y = 0; y < 5; y++) {
      for (let x = -1; x <= 1; x++) {
        for (let z = -1; z <= 1; z++) {
          if ((y % 2 === 1) && (x === 0 && z === 0)) continue;
          const pos = new THREE.Vector3(x * 1.12, 0.52 + y * 1.04, z * 1.12);
          const id = `block_${idx++}`;
          const mesh = new THREE.Mesh(
            new THREE.BoxGeometry(1.0, 1.0, 1.0),
            new THREE.MeshStandardMaterial({
              color: colors[(y + idx) % colors.length],
              roughness: 0.35,
              metalness: 0.35,
              wireframe: this.showWireframe,
            })
          );
          mesh.position.copy(pos);
          mesh.castShadow = true;
          mesh.receiveShadow = true;
          this.dynamicGroup.add(mesh);

          this.engine.addBody({
            id,
            kind: 'dynamic',
            shape: { type: 'box', halfExtents: [0.5, 0.5, 0.5] },
            position: pos,
            mass: 2.0,
            restitution: 0.25,
            friction: 0.65,
            category: 'sandbox',
          });
          this.objects.push({ id, mesh });
        }
      }
    }
  }

  public loadTwoWayCollisionDemo(): void {
    this.clearDynamic();
    // Heavy steel sphere colliding head-on with a row of lighter spheres (momentum transfer!)
    const configs: Array<{ pos: THREE.Vector3; r: number; mass: number; color: string; vel: THREE.Vector3 }> = [
      { pos: new THREE.Vector3(-8.5, 1.1, 0), r: 1.0, mass: 12, color: '#f59e0b', vel: new THREE.Vector3(14, 0, 0) },
      { pos: new THREE.Vector3(-1.5, 0.8, 0), r: 0.78, mass: 3, color: '#38bdf8', vel: new THREE.Vector3(0, 0, 0) },
      { pos: new THREE.Vector3(0.3, 0.8, 0.25), r: 0.78, mass: 3, color: '#38bdf8', vel: new THREE.Vector3(0, 0, 0) },
      { pos: new THREE.Vector3(0.3, 0.8, -0.25), r: 0.78, mass: 3, color: '#38bdf8', vel: new THREE.Vector3(0, 0, 0) },
      { pos: new THREE.Vector3(2.2, 0.8, 0), r: 0.78, mass: 3, color: '#e2e8f0', vel: new THREE.Vector3(-4, 0, 0) },
      { pos: new THREE.Vector3(6.5, 1.0, 0), r: 0.95, mass: 8, color: '#ef4444', vel: new THREE.Vector3(-10, 0, 0) },
    ];

    configs.forEach((c, idx) => {
      const id = `sphere_${idx}`;
      const mesh = new THREE.Mesh(
        new THREE.SphereGeometry(c.r, 24, 24),
        new THREE.MeshStandardMaterial({
          color: c.color,
          roughness: 0.22,
          metalness: 0.68,
          wireframe: this.showWireframe,
        })
      );
      mesh.position.copy(c.pos);
      mesh.castShadow = true;
      this.dynamicGroup.add(mesh);

      this.engine.addBody({
        id,
        kind: 'dynamic',
        shape: { type: 'sphere', radius: c.r },
        position: c.pos,
        mass: c.mass,
        restitution: 0.82,
        friction: 0.2,
        linearDamping: 0.02,
        category: 'sandbox',
      });
      this.engine.setVelocity(id, c.vel);
      this.objects.push({ id, mesh });
    });
  }

  public launchProjectile(origin: THREE.Vector3, dir: THREE.Vector3): void {
    const id = `proj_${this.projectileCount++}`;
    const r = 0.65;
    const spawn = origin.clone().addScaledVector(dir, 2.5);
    const mesh = new THREE.Mesh(
      new THREE.SphereGeometry(r, 20, 20),
      new THREE.MeshStandardMaterial({
        color: '#f59e0b',
        emissive: '#b45309',
        emissiveIntensity: 0.4,
        roughness: 0.2,
        metalness: 0.8,
        wireframe: this.showWireframe,
      })
    );
    mesh.position.copy(spawn);
    mesh.castShadow = true;
    this.dynamicGroup.add(mesh);

    this.engine.addBody({
      id,
      kind: 'dynamic',
      shape: { type: 'sphere', radius: r },
      position: spawn,
      mass: 8.5,
      restitution: 0.55,
      friction: 0.4,
      category: 'sandbox',
    });
    this.engine.setVelocity(id, dir.clone().multiplyScalar(24));
    this.objects.push({ id, mesh });
  }

  public step(dt: number): void {
    this.engine.step(dt);

    let lineIdx = 0;
    for (const o of this.objects) {
      const st = this.engine.getBodyState(o.id);
      if (!st) continue;
      o.mesh.position.copy(st.position);
      o.mesh.quaternion.copy(st.quaternion);

      if (this.showVelocityVectors && lineIdx < this.maxVelLines) {
        const i6 = lineIdx * 6;
        this.velPositions[i6] = st.position.x;
        this.velPositions[i6 + 1] = st.position.y;
        this.velPositions[i6 + 2] = st.position.z;
        this.velPositions[i6 + 3] = st.position.x + st.linearVelocity.x * 0.28;
        this.velPositions[i6 + 4] = st.position.y + st.linearVelocity.y * 0.28;
        this.velPositions[i6 + 5] = st.position.z + st.linearVelocity.z * 0.28;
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
  }
}
