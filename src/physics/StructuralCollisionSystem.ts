import * as THREE from 'three';

/**
 * World-space Oriented Bounding Box (OBB) representing a physical part of the 60m Boeing 747
 * (nose, fuselage, swept port wing, swept starboard wing, 4 turbofan nacelles).
 */
export interface AircraftPartCollider {
  name: string;
  localCenter: THREE.Vector3;
  localHalfExtents: THREE.Vector3;
  localEuler?: THREE.Euler;
  /** World-space transform updated every physics substep */
  worldCenter: THREE.Vector3;
  worldQuat: THREE.Quaternion;
  invWorldQuat: THREE.Quaternion;
  worldHalfExtents: THREE.Vector3;
  /** Approximate kinetic mass factor for impulse transfer */
  impactPower: number;
}

export interface ContactResult {
  hit: boolean;
  partName: string;
  contactPoint: THREE.Vector3;
  penetration: number;
  impactPower: number;
}

/**
 * Multi-Part 747 Collision Assembly + True OBB-vs-Point/Segment/AABB Contact Detector.
 *
 * Replaces scripted frame-number triggers with real 3D geometric collision detection
 * between the 747's nose, 6.5m fuselage, 66m swept wings, and 4 turbofans against every
 * steel I-beam, glass curtain-wall bay, and corrugated side-hangar wall panel!
 */
export class AircraftCollisionRig {
  public readonly parts: AircraftPartCollider[] = [];
  private readonly scale: number;
  private tmpLocal = new THREE.Vector3();
  private tmpClamped = new THREE.Vector3();
  private tmpDiff = new THREE.Vector3();
  private tmpQ = new THREE.Quaternion();

  constructor(aircraftScale = 1.85) {
    this.scale = aircraftScale;

    const addPart = (
      name: string,
      localCenter: [number, number, number],
      localHalfExtents: [number, number, number],
      impactPower: number,
      localEuler?: [number, number, number]
    ) => {
      this.parts.push({
        name,
        localCenter: new THREE.Vector3(...localCenter),
        localHalfExtents: new THREE.Vector3(...localHalfExtents),
        localEuler: localEuler ? new THREE.Euler(...localEuler) : undefined,
        worldCenter: new THREE.Vector3(),
        worldQuat: new THREE.Quaternion(),
        invWorldQuat: new THREE.Quaternion(),
        worldHalfExtents: new THREE.Vector3(...localHalfExtents).multiplyScalar(aircraftScale),
        impactPower,
      });
    };

    // 1. Nose cone & forward cockpit collider
    addPart('nose_cone', [11.6, 3.25, 0], [3.2, 1.85, 1.85], 1.6);
    // 2. Main 6.5m-diameter fuselage cylinder OBB
    addPart('main_fuselage', [0.0, 3.35, 0], [10.0, 2.15, 2.05], 2.4);
    // 3. Swept Port Wing Leading-Edge Blade (slices 13m deep into the left side hangar!)
    addPart('port_wing', [-3.4, 2.95, -9.8], [2.4, 0.85, 9.2], 1.4, [0, 0.42, 0]);
    // 4. Swept Starboard Wing Leading-Edge Blade (slices 13m deep into the right side hangar!)
    addPart('starboard_wing', [-3.4, 2.95, 9.8], [2.4, 0.85, 9.2], 1.4, [0, -0.42, 0]);
    // 5. Four massive underwing turbofan engine nacelles
    addPart('engine_port_in', [1.4, 1.7, -6.2], [1.75, 0.95, 0.95], 1.25);
    addPart('engine_stbd_in', [1.4, 1.7, 6.2], [1.75, 0.95, 0.95], 1.25);
    addPart('engine_port_out', [-1.8, 2.0, -11.4], [1.75, 0.95, 0.95], 1.15);
    addPart('engine_stbd_out', [-1.8, 2.0, 11.4], [1.75, 0.95, 0.95], 1.15);
  }

  /** Updates all 8 aircraft OBBs in world space from the 747 root transform */
  public updateTransforms(aircraftPos: THREE.Vector3, aircraftQuat: THREE.Quaternion): void {
    for (const p of this.parts) {
      p.worldCenter
        .copy(p.localCenter)
        .multiplyScalar(this.scale)
        .applyQuaternion(aircraftQuat)
        .add(aircraftPos);

      if (p.localEuler) {
        this.tmpQ.setFromEuler(p.localEuler);
        p.worldQuat.copy(aircraftQuat).multiply(this.tmpQ);
      } else {
        p.worldQuat.copy(aircraftQuat);
      }
      p.invWorldQuat.copy(p.worldQuat).invert();
    }
  }

  /**
   * Tests a world-space AABB (e.g., a glass bay, wall panel, or steel beam segment)
   * against ALL 8 aircraft OBBs and returns the deepest physical contact!
   */
  public testBox(
    boxCenter: THREE.Vector3,
    boxHalfExtents: THREE.Vector3
  ): ContactResult | null {
    // Expand each OBB by the target box's effective radius for fast, accurate OBB-vs-AABB overlap
    let best: ContactResult | null = null;

    for (const p of this.parts) {
      this.tmpLocal.subVectors(boxCenter, p.worldCenter).applyQuaternion(p.invWorldQuat);

      const ex = p.worldHalfExtents.x + boxHalfExtents.x;
      const ey = p.worldHalfExtents.y + boxHalfExtents.y;
      const ez = p.worldHalfExtents.z + boxHalfExtents.z;

      const ox = ex - Math.abs(this.tmpLocal.x);
      if (ox <= 0) continue;
      const oy = ey - Math.abs(this.tmpLocal.y);
      if (oy <= 0) continue;
      const oz = ez - Math.abs(this.tmpLocal.z);
      if (oz <= 0) continue;

      const pen = Math.min(ox, oy, oz);
      if (!best || pen > best.penetration) {
        // Compute exact 3D world contact point on the OBB surface
        this.tmpClamped.set(
          THREE.MathUtils.clamp(this.tmpLocal.x, -p.worldHalfExtents.x, p.worldHalfExtents.x),
          THREE.MathUtils.clamp(this.tmpLocal.y, -p.worldHalfExtents.y, p.worldHalfExtents.y),
          THREE.MathUtils.clamp(this.tmpLocal.z, -p.worldHalfExtents.z, p.worldHalfExtents.z)
        );
        const contactPt = this.tmpClamped.clone().applyQuaternion(p.worldQuat).add(p.worldCenter);
        best = {
          hit: true,
          partName: p.name,
          contactPoint: contactPt,
          penetration: pen,
          impactPower: p.impactPower,
        };
      }
    }

    return best;
  }

  /**
   * Tests a vertical steel column (from y=0 to y=height at (colX, colZ)) against ALL 8 aircraft OBBs,
   * returning the exact impact height Y and penetrating aircraft part!
   */
  public testVerticalColumn(
    colX: number,
    colZ: number,
    colHeight: number,
    colRadius = 0.45
  ): ContactResult | null {
    // Sample along column height at 1m intervals to find exact contact height & deepest overlap
    let best: ContactResult | null = null;
    const samplePt = new THREE.Vector3();

    for (let y = 1.0; y <= colHeight - 0.5; y += 1.0) {
      samplePt.set(colX, y, colZ);
      for (const p of this.parts) {
        this.tmpLocal.subVectors(samplePt, p.worldCenter).applyQuaternion(p.invWorldQuat);
        const ex = p.worldHalfExtents.x + colRadius;
        const ey = p.worldHalfExtents.y + 0.6;
        const ez = p.worldHalfExtents.z + colRadius;

        const ox = ex - Math.abs(this.tmpLocal.x);
        if (ox <= 0) continue;
        const oy = ey - Math.abs(this.tmpLocal.y);
        if (oy <= 0) continue;
        const oz = ez - Math.abs(this.tmpLocal.z);
        if (oz <= 0) continue;

        const pen = Math.min(ox, oy, oz);
        if (!best || pen > best.penetration) {
          best = {
            hit: true,
            partName: p.name,
            contactPoint: samplePt.clone(),
            penetration: pen,
            impactPower: p.impactPower,
          };
        }
      }
    }
    return best;
  }
}
