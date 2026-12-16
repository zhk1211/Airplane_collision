import * as THREE from 'three';
import { createCorrugatedMetalTextures, createSignageTexture } from './ProceduralTextures';

export interface FractureShardSpec {
  id: string;
  mesh: THREE.Mesh;
  bayKey?: string;
  initialPosition: THREE.Vector3;
  initialQuaternion: THREE.Quaternion;
  halfExtents: [number, number, number];
  mass: number;
  kind: 'glass' | 'steel' | 'wall';
  distFromImpact: number;
}

export interface IntactBayPane {
  bayKey: string;
  mesh: THREE.Mesh;
  center: THREE.Vector3;
  halfExtents: THREE.Vector3;
  distFromImpact: number;
}

/**
 * Physically interactive 3-stage ductile-to-snap steel I-beam column:
 * - Intact -> plastic bend under OBB contact -> snaps into bent lower stub,
 *   dangling upper stub, and a heavy free-flying rigid-body steel girder!
 */
export interface ShearableSteelColumn {
  id: string;
  colX: number;
  colZ: number;
  height: number;
  intactMesh: THREE.Mesh;
  restPos: Float32Array;
  lowerStubMesh: THREE.Mesh;
  upperStubMesh: THREE.Mesh;
  flyingBeamId: string;
  flyingBeamMesh: THREE.Mesh;
  flyingInitialPos: THREE.Vector3;
  flyingHalfExtents: [number, number, number];
  stress: number;
  snapped: boolean;
  contactY: number;
  bendDirX: number;
}

export interface HangarBuildResult {
  root: THREE.Group;
  shards: FractureShardSpec[];
  intactBayPanes: IntactBayPane[];
  steelColumns: ShearableSteelColumn[];
  staticColliders: Array<{
    id: string;
    position: THREE.Vector3;
    halfExtents: [number, number, number];
  }>;
  impactPoint: THREE.Vector3;
  collapsibleRoofGroup: THREE.Group;
  bendColumn: (col: ShearableSteelColumn, bendAmount: number, contactY: number) => void;
  resetColumns: () => void;
  resetRoof: () => void;
}

/**
 * True Real-World Aviation Scale Oslo Freeport Hangar Complex with Real Structural Failure:
 * - Central Illuminated Glass Atrium: 40m wide x 20.5m tall x 46m deep
 *   * ALL 11 vertical 20.5m steel I-beams are physically shearable (bend -> snap into 3 pieces!)
 *   * ALL 10x5 glass bays are seamless before impact and shatter on real OBB contact!
 * - Flanking Left & Right Aviation Hangars (56m x 22.5m):
 *   * Inner 16m x 14m wing-impact zones are built from shearable corrugated steel wall panels
 *     + shearable steel pilasters so the 66m 747 wings ACTUALLY SLICE & CARVE into both side hangars!
 */
export function buildHangarComplex(): HangarBuildResult {
  const root = new THREE.Group();
  root.name = 'OsloFreeportHangar_Structural';

  const metalTex = createCorrugatedMetalTextures();
  metalTex.map.repeat.set(8, 3);
  metalTex.bumpMap.repeat.set(8, 3);
  metalTex.roughnessMap.repeat.set(8, 3);
  const signTex = createSignageTexture();

  const corrugatedMat = new THREE.MeshStandardMaterial({
    map: metalTex.map,
    bumpMap: metalTex.bumpMap,
    bumpScale: 0.05,
    roughnessMap: metalTex.roughnessMap,
    roughness: 0.58,
    metalness: 0.55,
  });

  const panelCorrugatedMat = new THREE.MeshStandardMaterial({
    color: '#4a5566',
    roughness: 0.52,
    metalness: 0.65,
    side: THREE.DoubleSide,
  });

  const darkSteelMat = new THREE.MeshStandardMaterial({
    color: '#18202a',
    roughness: 0.42,
    metalness: 0.82,
  });

  const concreteMat = new THREE.MeshStandardMaterial({
    color: '#2a313c',
    roughness: 0.85,
    metalness: 0.08,
  });

  const intactGlassMat = new THREE.MeshPhysicalMaterial({
    color: '#192a38',
    roughness: 0.05,
    metalness: 0.08,
    transmission: 0.62,
    ior: 1.52,
    transparent: true,
    opacity: 0.58,
    reflectivity: 1.0,
    clearcoat: 1.0,
    clearcoatRoughness: 0.04,
    envMapIntensity: 1.8,
    side: THREE.DoubleSide,
  });

  const shardGlassMat = new THREE.MeshPhysicalMaterial({
    color: '#cde5f5',
    roughness: 0.03,
    metalness: 0.05,
    transmission: 0.88,
    thickness: 0.03,
    ior: 1.52,
    transparent: true,
    opacity: 0.28,
    reflectivity: 1.0,
    clearcoat: 1.0,
    clearcoatRoughness: 0.02,
    envMapIntensity: 3.2,
    side: THREE.DoubleSide,
  });

  const yellowHazardMat = new THREE.MeshStandardMaterial({
    color: '#eab308',
    roughness: 0.42,
    metalness: 0.25,
  });

  const floodBulbMat = new THREE.MeshBasicMaterial({ color: '#eef7ff' });
  const warmLampMat = new THREE.MeshBasicMaterial({ color: '#ffdf9e' });

  const staticColliders: HangarBuildResult['staticColliders'] = [];
  const shards: FractureShardSpec[] = [];
  const intactBayPanes: IntactBayPane[] = [];
  const steelColumns: ShearableSteelColumn[] = [];

  const facadeZ = -20.0;
  const impactPoint = new THREE.Vector3(0.0, 6.2, facadeZ);

  // Helper to create a 3-stage shearable steel I-beam column (intact -> bend -> snap into 3 pieces!)
  const addShearableColumn = (id: string, colX: number, colZ: number, height: number) => {
    const beamGeo = new THREE.BoxGeometry(0.32, height, 0.44, 1, 20, 1);
    const posAttr = beamGeo.attributes.position as THREE.BufferAttribute;
    const restPos = new Float32Array(posAttr.array.length);
    restPos.set(posAttr.array as Float32Array);

    const intactMesh = new THREE.Mesh(beamGeo, darkSteelMat);
    intactMesh.position.set(colX, height * 0.5, colZ);
    intactMesh.castShadow = true;
    root.add(intactMesh);

    // Lower crushed/bent floor stub (hidden until snap!)
    const lowerStubMesh = new THREE.Mesh(new THREE.BoxGeometry(0.32, 2.3, 0.44), darkSteelMat);
    lowerStubMesh.position.set(colX, 1.05, colZ - 0.35);
    lowerStubMesh.rotation.x = -0.35;
    lowerStubMesh.visible = false;
    root.add(lowerStubMesh);

    // Upper dangling/bent roof stub (hidden until snap!)
    const upperLen = Math.max(3.5, height - 13.5);
    const upperStubMesh = new THREE.Mesh(new THREE.BoxGeometry(0.32, upperLen, 0.44), darkSteelMat);
    upperStubMesh.position.set(colX, height - upperLen * 0.5, colZ - 0.55);
    upperStubMesh.rotation.x = 0.26;
    upperStubMesh.visible = false;
    root.add(upperStubMesh);

    // Heavy free-flying middle girder section handed to rigid-body physics on snap!
    const flyLen = Math.max(5.5, height - upperLen - 2.6);
    const flyY = 2.4 + flyLen * 0.5;
    const flyingBeamMesh = new THREE.Mesh(new THREE.BoxGeometry(0.32, flyLen, 0.44), darkSteelMat);
    const flyingInitialPos = new THREE.Vector3(colX, flyY, colZ - 0.4);
    flyingBeamMesh.position.copy(flyingInitialPos);
    flyingBeamMesh.visible = false;
    flyingBeamMesh.castShadow = true;
    root.add(flyingBeamMesh);

    steelColumns.push({
      id,
      colX,
      colZ,
      height,
      intactMesh,
      restPos,
      lowerStubMesh,
      upperStubMesh,
      flyingBeamId: `${id}_fly`,
      flyingBeamMesh,
      flyingInitialPos,
      flyingHalfExtents: [0.18, flyLen * 0.48, 0.24],
      stress: 0,
      snapped: false,
      contactY: 6.2,
      bendDirX: colX >= 0 ? 1.0 : -1.0,
    });
  };

  // =========================================================================
  // 1. CENTRAL GLASS ATRIUM MEGASTRUCTURE (40m wide x 20.5m tall x 46m deep)
  // =========================================================================
  const atriumW = 40.0;
  const atriumH = 20.5;
  const atriumD = 46.0;
  const atriumBackZ = facadeZ - atriumD;

  const floor = new THREE.Mesh(new THREE.BoxGeometry(atriumW, 0.3, atriumD), concreteMat);
  floor.position.set(0, 0.15, facadeZ - atriumD * 0.5);
  floor.receiveShadow = true;
  root.add(floor);

  const backWall = new THREE.Mesh(new THREE.BoxGeometry(atriumW, atriumH, 0.8), corrugatedMat);
  backWall.position.set(0, atriumH * 0.5, atriumBackZ);
  backWall.receiveShadow = true;
  root.add(backWall);
  staticColliders.push({
    id: 'atrium_back_wall',
    position: new THREE.Vector3(0, atriumH * 0.5, atriumBackZ),
    halfExtents: [atriumW * 0.5, atriumH * 0.5, 0.6],
  });

  // Side interior partition walls ONLY start behind the wing-slice zone (z = -36..-66) so 66m wings slice cleanly!
  for (const sx of [-20.0, 20.0]) {
    const aftSideWall = new THREE.Mesh(new THREE.BoxGeometry(0.8, atriumH, 30.0), corrugatedMat);
    aftSideWall.position.set(sx, atriumH * 0.5, facadeZ - 16.0 - 15.0);
    aftSideWall.receiveShadow = true;
    root.add(aftSideWall);
  }

  // Heavy Cantilevered Roof Fascia & Signage (split front center span for progressive collapse!)
  const roofPivotZ = -26.5;
  const roofPivotY = atriumH + 0.75;
  const collapsibleRoofGroup = new THREE.Group();
  collapsibleRoofGroup.name = 'CollapsibleFrontRoof';
  collapsibleRoofGroup.position.set(0, roofPivotY, roofPivotZ);
  root.add(collapsibleRoofGroup);

  // Rear fixed roof (z = -66.75 .. -27.5)
  const rearRoof = new THREE.Mesh(new THREE.BoxGeometry(atriumW + 3.0, 1.5, atriumD - 6.75), darkSteelMat);
  rearRoof.position.set(0, roofPivotY, -47.125);
  rearRoof.castShadow = true;
  root.add(rearRoof);

  // Outer left & right fixed front roof wings (|x| = 9.0 .. 21.5, z = -27.5 .. -17.25)
  for (const side of [-1, 1] as const) {
    const wingRoof = new THREE.Mesh(new THREE.BoxGeometry(12.5, 1.5, 10.25), darkSteelMat);
    wingRoof.position.set(side * 15.25, roofPivotY, -22.375);
    wingRoof.castShadow = true;
    root.add(wingRoof);
  }

  // Collapsible central front roof slab & fascia (x = -9 .. +9, z = -27.5 .. -17.25)
  const centerFrontRoof = new THREE.Mesh(new THREE.BoxGeometry(18.0, 1.5, 10.25), darkSteelMat);
  centerFrontRoof.position.set(0, 0, -22.375 - roofPivotZ);
  centerFrontRoof.castShadow = true;
  collapsibleRoofGroup.add(centerFrontRoof);

  const signMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(18.5, 2.4),
    new THREE.MeshBasicMaterial({ map: signTex })
  );
  signMesh.position.set(0, 0, facadeZ + 2.82 - roofPivotZ);
  collapsibleRoofGroup.add(signMesh);

  // Interior Mezzanine, Columns, Roof Trusses, Pendant Lamps & ULD Cargo Containers
  const mezz = new THREE.Mesh(new THREE.BoxGeometry(atriumW - 2.0, 0.45, 8.5), darkSteelMat);
  mezz.position.set(0, 9.2, atriumBackZ + 5.0);
  root.add(mezz);
  const rail = new THREE.Mesh(new THREE.BoxGeometry(atriumW - 2.2, 0.12, 0.12), yellowHazardMat);
  rail.position.set(0, 10.6, atriumBackZ + 9.2);
  root.add(rail);

  for (const cx of [-14.0, 14.0]) {
    for (const cz of [-44.0, -58.0]) {
      const col = new THREE.Mesh(new THREE.BoxGeometry(0.75, atriumH, 0.75), darkSteelMat);
      col.position.set(cx, atriumH * 0.5, cz);
      col.castShadow = true;
      root.add(col);
    }
  }

  for (let bz = facadeZ - 5.5; bz > atriumBackZ + 3; bz -= 7.5) {
    const isFrontTruss = bz >= -26.0;
    const truss = new THREE.Mesh(new THREE.BoxGeometry(isFrontTruss ? 18.0 : atriumW - 1.5, 0.75, 0.45), darkSteelMat);
    if (isFrontTruss) {
      truss.position.set(0, atriumH - 1.1 - roofPivotY, bz - roofPivotZ);
      collapsibleRoofGroup.add(truss);
    } else {
      truss.position.set(0, atriumH - 1.1, bz);
      root.add(truss);
    }
    for (const lx of [-12.0, -4.0, 4.0, 12.0]) {
      const dome = new THREE.Mesh(new THREE.ConeGeometry(0.65, 0.55, 12), darkSteelMat);
      const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.42, 10, 10), warmLampMat);
      if (isFrontTruss && Math.abs(lx) <= 8.0) {
        dome.position.set(lx, atriumH - 2.0 - roofPivotY, bz - roofPivotZ);
        bulb.position.set(lx, atriumH - 2.35 - roofPivotY, bz - roofPivotZ);
        collapsibleRoofGroup.add(dome);
        collapsibleRoofGroup.add(bulb);
      } else {
        dome.position.set(lx, atriumH - 2.0, bz);
        bulb.position.set(lx, atriumH - 2.35, bz);
        root.add(dome);
        root.add(bulb);
      }
    }
  }

  const uldMat = new THREE.MeshStandardMaterial({ color: '#9ea8b4', roughness: 0.45, metalness: 0.55 });
  for (const [x, y, z] of [
    [-16.0, 1.35, -36.0],
    [-16.0, 1.35, -42.0],
    [16.0, 1.35, -36.0],
    [16.0, 1.35, -42.0],
  ] as Array<[number, number, number]>) {
    const uld = new THREE.Mesh(new THREE.BoxGeometry(3.2, 2.4, 2.6), uldMat);
    uld.position.set(x, y, z);
    uld.castShadow = true;
    root.add(uld);
  }

  // =========================================================================
  // 2. ALL 10x5 CURTAIN WALL BAYS ARE PHYSICALLY FRACTURABLE ON OBB CONTACT!
  // =========================================================================
  const cols = 10;
  const rows = 5;
  const bayW = atriumW / cols; // 4.0m
  const bayH = atriumH / rows; // 4.1m
  const startX = -atriumW * 0.5;
  let shardIdx = 0;

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const bx = startX + (c + 0.5) * bayW;
      const by = (r + 0.5) * bayH;

      // Top row (r === 4, y = 16.4..20.5m) frames the breach; central 4 bays attach to collapsibleRoofGroup!
      if (r === 4) {
        const bayKey = `bay_${c}_${r}`;
        const bayCenter = new THREE.Vector3(bx, by, facadeZ);
        const bayDist = Math.hypot(bx - impactPoint.x, (by - impactPoint.y) * 1.1);
        const pane = new THREE.Mesh(
          new THREE.BoxGeometry(bayW - 0.18, bayH - 0.18, 0.06),
          intactGlassMat
        );
        if (c >= 3 && c <= 6) {
          pane.position.set(bx, by - roofPivotY, facadeZ - roofPivotZ);
          collapsibleRoofGroup.add(pane);
        } else {
          pane.position.set(bx, by, facadeZ);
          root.add(pane);
        }
        intactBayPanes.push({
          bayKey,
          mesh: pane,
          center: bayCenter,
          halfExtents: new THREE.Vector3(bayW * 0.5, bayH * 0.5, 0.45),
          distFromImpact: bayDist,
        });
        continue;
      }

      const bayKey = `bay_${c}_${r}`;
      const bayCenter = new THREE.Vector3(bx, by, facadeZ);
      const bayDist = Math.hypot(bx - impactPoint.x, (by - impactPoint.y) * 1.1);

      const intactPane = new THREE.Mesh(
        new THREE.BoxGeometry(bayW - 0.18, bayH - 0.18, 0.05),
        intactGlassMat
      );
      intactPane.position.copy(bayCenter);
      root.add(intactPane);
      intactBayPanes.push({
        bayKey,
        mesh: intactPane,
        center: bayCenter,
        halfExtents: new THREE.Vector3(bayW * 0.5, bayH * 0.5, 0.45),
        distFromImpact: bayDist,
      });

      // Pre-generate 7 crisp Voronoi shards per bay (7 x 40 = 280 glass shards!)
      const innerW = bayW - 0.2;
      const innerH = bayH - 0.2;
      const hw = innerW * 0.5;
      const hh = innerH * 0.5;
      const numSites = 7;
      const sites: Array<[number, number]> = [];
      for (let i = 0; i < numSites; i++) {
        const seed = c * 31 + r * 17 + i * 53 + 7;
        const rx = Math.sin(seed * 12.9898) * 43758.5453;
        const ry = Math.sin(seed * 78.233) * 43758.5453;
        sites.push([((rx - Math.floor(rx)) * 0.88 + 0.06 - 0.5) * innerW, ((ry - Math.floor(ry)) * 0.88 + 0.06 - 0.5) * innerH]);
      }

      const clipPoly = (poly: Array<[number, number]>, px: number, py: number, nx: number, ny: number) => {
        const out: Array<[number, number]> = [];
        for (let i = 0; i < poly.length; i++) {
          const a = poly[i];
          const b = poly[(i + 1) % poly.length];
          const da = (a[0] - px) * nx + (a[1] - py) * ny;
          const db = (b[0] - px) * nx + (b[1] - py) * ny;
          if (da <= 0) {
            out.push(a);
            if (db > 0) {
              const t = da / (da - db);
              out.push([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])]);
            }
          } else if (db <= 0) {
            const t = da / (da - db);
            out.push([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])]);
          }
        }
        return out;
      };

      for (let i = 0; i < numSites; i++) {
        let poly: Array<[number, number]> = [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]];
        const [sx, sy] = sites[i];
        for (let j = 0; j < numSites; j++) {
          if (i === j) continue;
          const [ox, oy] = sites[j];
          poly = clipPoly(poly, (sx + ox) * 0.5, (sy + oy) * 0.5, ox - sx, oy - sy);
          if (poly.length < 3) break;
        }
        if (poly.length < 3) continue;

        let cx = 0;
        let cy = 0;
        for (const pt of poly) { cx += pt[0]; cy += pt[1]; }
        cx /= poly.length;
        cy /= poly.length;

        let maxDx = 0.1;
        let maxDy = 0.1;
        const shape = new THREE.Shape();
        poly.forEach((pt, idx) => {
          const lx = (pt[0] - cx) * 0.94;
          const ly = (pt[1] - cy) * 0.94;
          maxDx = Math.max(maxDx, Math.abs(lx));
          maxDy = Math.max(maxDy, Math.abs(ly));
          if (idx === 0) shape.moveTo(lx, ly);
          else shape.lineTo(lx, ly);
        });
        shape.closePath();

        const geo = new THREE.ExtrudeGeometry(shape, { depth: 0.022, bevelEnabled: false });
        geo.translate(0, 0, -0.011);
        const mesh = new THREE.Mesh(geo, shardGlassMat);
        const px = bx + cx;
        const py = by + cy;
        mesh.position.set(px, py, facadeZ);
        mesh.visible = false;

        shards.push({
          id: `glass_${shardIdx++}`,
          mesh,
          bayKey,
          initialPosition: mesh.position.clone(),
          initialQuaternion: new THREE.Quaternion(),
          halfExtents: [maxDx * 0.6, maxDy * 0.6, 0.03],
          mass: Math.max(1.8, maxDx * maxDy * 8.0),
          kind: 'glass',
          distFromImpact: Math.hypot(px - impactPoint.x, (py - impactPoint.y) * 1.1),
        });
      }
    }
  }

  // ALL 11 vertical curtain-wall steel I-beams (c = 0..10) are SHEARABLE (bend -> snap into 3 pieces!)
  for (let c = 0; c <= cols; c++) {
    const mx = startX + c * bayW;
    addShearableColumn(`col_atrium_${c}`, mx, facadeZ, atriumH);
  }

  // Horizontal transoms (rows 1..3 detach on contact!)
  for (let r = 1; r <= rows; r++) {
    const my = r * bayH;
    for (let c = 0; c < cols; c++) {
      const mx = startX + (c + 0.5) * bayW;
      const transom = new THREE.Mesh(new THREE.BoxGeometry(bayW - 0.1, 0.24, 0.34), darkSteelMat);
      transom.position.set(mx, my, facadeZ);
      if (r >= 4) {
        if (c >= 3 && c <= 6) {
          transom.position.set(mx, my - roofPivotY, facadeZ - roofPivotZ);
          collapsibleRoofGroup.add(transom);
        } else {
          root.add(transom);
        }
      } else {
        shards.push({
          id: `steel_h_${c}_${r}`,
          mesh: transom,
          bayKey: `bay_${c}_${r - 1}`,
          initialPosition: transom.position.clone(),
          initialQuaternion: new THREE.Quaternion(),
          halfExtents: [(bayW - 0.14) * 0.48, 0.12, 0.17],
          mass: 65,
          kind: 'steel',
          distFromImpact: Math.hypot(mx - impactPoint.x, my - impactPoint.y),
        });
      }
    }
  }

  // =========================================================================
  // 3. FLANKING LEFT & RIGHT HANGARS WITH REAL WING-SLICE BREACHABLE WALLS!
  // =========================================================================
  const buildSideHangarWithWingZone = (side: -1 | 1) => {
    const g = new THREE.Group();
    const frontZ = facadeZ + 1.5; // z = -18.5
    const height = 22.5;
    const depth = 48.0;
    const wingZoneW = 16.0; // x = 20..36 (where the 66m 747 wing slices straight in!)
    const outerW = 40.0;    // x = 36..76 (solid outer hangar structure)

    // 1. Solid outer hangar section (outside wingspan)
    const outerCenterX = side * (20.5 + wingZoneW + outerW * 0.5);
    const outerBody = new THREE.Mesh(new THREE.BoxGeometry(outerW, height, depth), corrugatedMat);
    outerBody.position.set(outerCenterX, height * 0.5, frontZ - depth * 0.5);
    outerBody.castShadow = true;
    outerBody.receiveShadow = true;
    g.add(outerBody);

    // 2. Dark interior cavity behind the wing-slice wall (so when wings carve open the wall, you see real dark interior!)
    const innerCenterX = side * (20.5 + wingZoneW * 0.5);
    const innerRoof = new THREE.Mesh(new THREE.BoxGeometry(wingZoneW, height - 13.5, depth), corrugatedMat);
    innerRoof.position.set(innerCenterX, 13.5 + (height - 13.5) * 0.5, frontZ - depth * 0.5);
    g.add(innerRoof);

    const innerBack = new THREE.Mesh(new THREE.BoxGeometry(wingZoneW, 13.5, 1.0), corrugatedMat);
    innerBack.position.set(innerCenterX, 6.75, frontZ - depth + 0.5);
    g.add(innerBack);

    const innerFloor = new THREE.Mesh(new THREE.BoxGeometry(wingZoneW, 0.3, depth), concreteMat);
    innerFloor.position.set(innerCenterX, 0.15, frontZ - depth * 0.5);
    g.add(innerFloor);

    // 3. Tall gabled industrial roof spanning the full 56m side hangar + roofline floodlight bank
    const totalW = wingZoneW + outerW;
    const totalCenterX = side * (20.5 + totalW * 0.5);
    const gableShape = new THREE.Shape();
    gableShape.moveTo(-totalW * 0.5, 0);
    gableShape.lineTo(totalW * 0.5, 0);
    gableShape.lineTo(0, 6.2);
    gableShape.closePath();
    const gableGeo = new THREE.ExtrudeGeometry(gableShape, { depth, bevelEnabled: false });
    gableGeo.translate(0, 0, -depth);
    const gable = new THREE.Mesh(gableGeo, darkSteelMat);
    gable.position.set(totalCenterX, height, frontZ);
    g.add(gable);

    for (let i = 1; i <= 4; i++) {
      const lx = totalCenterX - totalW * 0.42 + (i / 5) * (totalW * 0.84);
      const ly = height + (1 - Math.abs(lx - totalCenterX) / (totalW * 0.5)) * 5.2 + 0.3;
      const bulb = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.45, 0.25), floodBulbMat);
      bulb.position.set(lx, ly, frontZ + 0.35);
      g.add(bulb);
    }

    // 4. WING-SLICEABLE FRONT CORRUGATED STEEL WALL PANELS (4 cols x 3 rows = 12 tearable panels per side!)
    const pCols = 4;
    const pRows = 3;
    const pw = wingZoneW / pCols; // 4.0m
    const ph = 13.5 / pRows;      // 4.5m
    for (let pr = 0; pr < pRows; pr++) {
      for (let pc = 0; pc < pCols; pc++) {
        const px = side * (20.5 + (pc + 0.5) * pw);
        const py = (pr + 0.5) * ph;
        const panelMesh = new THREE.Mesh(
          new THREE.BoxGeometry(pw - 0.12, ph - 0.12, 0.24),
          panelCorrugatedMat
        );
        panelMesh.position.set(px, py, frontZ);
        panelMesh.castShadow = true;
        panelMesh.receiveShadow = true;
        root.add(panelMesh);

        shards.push({
          id: `wall_${side > 0 ? 'R' : 'L'}_${pc}_${pr}`,
          mesh: panelMesh,
          initialPosition: panelMesh.position.clone(),
          initialQuaternion: new THREE.Quaternion(),
          halfExtents: [pw * 0.46, ph * 0.46, 0.15],
          mass: 95,
          kind: 'wall',
          distFromImpact: Math.hypot(px, py - 6.0),
        });
      }
    }

    // 5. Shearable steel pilasters inside the wing-slice zone (bend & snap when wings slice through!)
    for (let pc = 1; pc <= pCols; pc++) {
      const colX = side * (20.5 + pc * pw);
      addShearableColumn(`col_wing_${side > 0 ? 'R' : 'L'}_${pc}`, colX, frontZ + 0.1, 13.5);
    }

    root.add(g);
  };

  buildSideHangarWithWingZone(-1);
  buildSideHangarWithWingZone(1);

  // =========================================================================
  // 4. HUMAN-SCALE APRON PROPS
  // =========================================================================
  const buildTowTug = (x: number, z: number, rotY: number) => {
    const tug = new THREE.Group();
    tug.position.set(x, 0, z);
    tug.rotation.y = rotY;
    const body = new THREE.Mesh(new THREE.BoxGeometry(4.2, 1.25, 2.2), yellowHazardMat);
    body.position.y = 0.95;
    body.castShadow = true;
    tug.add(body);
    const cab = new THREE.Mesh(new THREE.BoxGeometry(1.7, 1.0, 1.85), darkSteelMat);
    cab.position.set(0.5, 1.95, 0);
    tug.add(cab);
    const wGeo = new THREE.CylinderGeometry(0.45, 0.45, 0.35, 14);
    wGeo.rotateX(Math.PI / 2);
    const tMat = new THREE.MeshStandardMaterial({ color: '#14171c', roughness: 0.9 });
    for (const wx of [-1.3, 1.3]) {
      for (const wz of [-1.05, 1.05]) {
        const w = new THREE.Mesh(wGeo, tMat);
        w.position.set(wx, 0.45, wz);
        tug.add(w);
      }
    }
    root.add(tug);
  };
  buildTowTug(-36.5, -10.0, 0.35);
  buildTowTug(36.5, -10.0, -0.45);

  const blueLampMat = new THREE.MeshBasicMaterial({ color: '#38bdf8' });
  const amberLampMat = new THREE.MeshBasicMaterial({ color: '#f59e0b' });
  for (let z = -8; z <= 85; z += 16) {
    for (const side of [-24, 24]) {
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.08, 0.45, 8), darkSteelMat);
      post.position.set(side, 0.22, z);
      root.add(post);
      const globe = new THREE.Mesh(new THREE.SphereGeometry(0.14, 10, 10), side < 0 ? blueLampMat : amberLampMat);
      globe.position.set(side, 0.5, z);
      root.add(globe);
    }
  }

  // Real-time plastic bending before ultimate shear snap!
  const bendColumn = (col: ShearableSteelColumn, bendAmount: number, contactY: number) => {
    const b = THREE.MathUtils.clamp(bendAmount, 0, 1);
    const posAttr = col.intactMesh.geometry.attributes.position as THREE.BufferAttribute;
    for (let i = 0; i < posAttr.count; i++) {
      const rx = col.restPos[i * 3];
      const ry = col.restPos[i * 3 + 1];
      const rz = col.restPos[i * 3 + 2];
      const worldY = ry + col.height * 0.5;
      const profile = Math.exp(-Math.pow((worldY - contactY) / 4.2, 2));
      const anchor = THREE.MathUtils.smoothstep(worldY, col.height - 0.5, col.height - 3.5);
      const fold = profile * anchor;
      posAttr.setXYZ(i, rx + col.bendDirX * b * fold * 1.4, ry, rz - b * fold * 3.6);
    }
    posAttr.needsUpdate = true;
    col.intactMesh.geometry.computeVertexNormals();
  };

  const resetColumns = () => {
    for (const col of steelColumns) {
      col.stress = 0;
      col.snapped = false;
      col.intactMesh.visible = true;
      col.lowerStubMesh.visible = false;
      col.upperStubMesh.visible = false;
      col.flyingBeamMesh.visible = false;
      col.flyingBeamMesh.position.copy(col.flyingInitialPos);
      col.flyingBeamMesh.quaternion.identity();
      const posAttr = col.intactMesh.geometry.attributes.position as THREE.BufferAttribute;
      (posAttr.array as Float32Array).set(col.restPos);
      posAttr.needsUpdate = true;
      col.intactMesh.geometry.computeVertexNormals();
    }
  };

  const resetRoof = () => {
    collapsibleRoofGroup.position.set(0, roofPivotY, roofPivotZ);
    collapsibleRoofGroup.rotation.set(0, 0, 0);
  };

  return {
    root,
    shards,
    intactBayPanes,
    steelColumns,
    staticColliders,
    impactPoint,
    collapsibleRoofGroup,
    bendColumn,
    resetColumns,
    resetRoof,
  };
}
