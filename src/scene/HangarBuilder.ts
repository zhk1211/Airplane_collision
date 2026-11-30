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
  kind: 'glass' | 'steel';
  distFromImpact: number;
}

export interface IntactBayPane {
  bayKey: string;
  mesh: THREE.Mesh;
  distFromImpact: number;
}

export interface HangarBuildResult {
  root: THREE.Group;
  shards: FractureShardSpec[];
  intactBayPanes: IntactBayPane[];
  staticColliders: Array<{
    id: string;
    position: THREE.Vector3;
    halfExtents: [number, number, number];
  }>;
  impactPoint: THREE.Vector3;
  applySteelBending: (bendProgress: number) => void;
}

/**
 * True Real-World Aviation Scale Oslo Freeport Hangar Complex:
 * - Central Illuminated Glass Atrium: 40m wide x 20.5m tall x 46m deep (x: -20..+20, z: -20..-66)
 *   with 10x5 steel curtain wall, seamless intact glass before impact, ductile bending 20m I-beams,
 *   overhead roof trusses, glowing high-bay pendant lamps, and human-scale ULD freight containers!
 * - Flanking Left & Right Corrugated Aviation Hangars: 56m wide x 23m tall with roofline floodlight banks
 * - True human-scale apron props (2m tow tugs, bollards, taxiway lights) for colossal 747 scale!
 */
export function buildHangarComplex(): HangarBuildResult {
  const root = new THREE.Group();
  root.name = 'OsloFreeportHangar_RealScale';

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

  const warmPanelMat = new THREE.MeshStandardMaterial({
    color: '#7c6246',
    roughness: 0.52,
    metalness: 0.25,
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

  // Head-on 90-degree impact center at x = 0, y = 6.2m (747 nose height!), z = -20.0
  const facadeZ = -20.0;
  const impactPoint = new THREE.Vector3(0.0, 6.2, facadeZ);

  // =========================================================================
  // 1. CENTRAL GLASS ATRIUM MEGASTRUCTURE (40m wide x 20.5m tall x 46m deep)
  // =========================================================================
  const atriumW = 40.0;
  const atriumH = 20.5;
  const atriumD = 46.0;
  const atriumBackZ = facadeZ - atriumD;

  // Interior concrete floor
  const floor = new THREE.Mesh(new THREE.BoxGeometry(atriumW, 0.3, atriumD), concreteMat);
  floor.position.set(0, 0.15, facadeZ - atriumD * 0.5);
  floor.receiveShadow = true;
  root.add(floor);

  // Back & side interior walls
  const backWall = new THREE.Mesh(new THREE.BoxGeometry(atriumW, atriumH, 0.8), corrugatedMat);
  backWall.position.set(0, atriumH * 0.5, atriumBackZ);
  backWall.receiveShadow = true;
  root.add(backWall);
  staticColliders.push({
    id: 'atrium_back_wall',
    position: new THREE.Vector3(0, atriumH * 0.5, atriumBackZ),
    halfExtents: [atriumW * 0.5, atriumH * 0.5, 0.6],
  });

  for (const sx of [-20.0, 20.0]) {
    const sideWall = new THREE.Mesh(new THREE.BoxGeometry(0.8, atriumH, atriumD), corrugatedMat);
    sideWall.position.set(sx, atriumH * 0.5, facadeZ - atriumD * 0.5);
    sideWall.receiveShadow = true;
    root.add(sideWall);
    staticColliders.push({
      id: `atrium_side_${sx}`,
      position: new THREE.Vector3(sx, atriumH * 0.5, facadeZ - atriumD * 0.5),
      halfExtents: [0.5, atriumH * 0.5, atriumD * 0.5],
    });
  }

  // Heavy Cantilevered Roof Fascia & Steel Truss Overhang
  const roof = new THREE.Mesh(new THREE.BoxGeometry(atriumW + 3.0, 1.5, atriumD + 3.5), darkSteelMat);
  roof.position.set(0, atriumH + 0.75, facadeZ - atriumD * 0.5 + 1.0);
  roof.castShadow = true;
  root.add(roof);

  // Glowing "OSLO FREEPORT // HANGAR 04" Signage on front roof fascia
  const signMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(18.5, 2.4),
    new THREE.MeshBasicMaterial({ map: signTex })
  );
  signMesh.position.set(0, atriumH + 0.75, facadeZ + 2.82);
  root.add(signMesh);

  // =========================================================================
  // 2. CAVERNOUS INTERIOR ATRIUM (20m Steel H-Columns, Trusses, Pendant Lamps, ULD Containers)
  // =========================================================================
  // Elevated back mezzanine catwalk
  const mezz = new THREE.Mesh(new THREE.BoxGeometry(atriumW - 2.0, 0.45, 8.5), darkSteelMat);
  mezz.position.set(0, 9.2, atriumBackZ + 5.0);
  root.add(mezz);
  const rail = new THREE.Mesh(new THREE.BoxGeometry(atriumW - 2.2, 0.12, 0.12), yellowHazardMat);
  rail.position.set(0, 10.6, atriumBackZ + 9.2);
  root.add(rail);

  // Tall interior structural H-columns
  for (const cx of [-12.0, 12.0]) {
    for (const cz of [-31.0, -45.0, -58.0]) {
      const col = new THREE.Mesh(new THREE.BoxGeometry(0.75, atriumH, 0.75), darkSteelMat);
      col.position.set(cx, atriumH * 0.5, cz);
      col.castShadow = true;
      root.add(col);
    }
  }

  // Overhead open-web steel trusses & glowing warm pendant bay lamps (homage to Tenet_clip 00:17!)
  for (let bz = facadeZ - 5.5; bz > atriumBackZ + 3; bz -= 7.5) {
    const truss = new THREE.Mesh(new THREE.BoxGeometry(atriumW - 1.5, 0.75, 0.45), darkSteelMat);
    truss.position.set(0, atriumH - 1.1, bz);
    root.add(truss);

    for (const lx of [-12.0, -4.0, 4.0, 12.0]) {
      const dome = new THREE.Mesh(new THREE.ConeGeometry(0.65, 0.55, 12), darkSteelMat);
      dome.position.set(lx, atriumH - 2.0, bz);
      root.add(dome);
      const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.42, 10, 10), warmLampMat);
      bulb.position.set(lx, atriumH - 2.35, bz);
      root.add(bulb);
    }
  }

  // Human-scale ULD Aviation Freight Containers inside the hall (scale anchors!)
  const uldMat = new THREE.MeshStandardMaterial({ color: '#9ea8b4', roughness: 0.45, metalness: 0.55 });
  const uldPositions: Array<[number, number, number]> = [
    [-15.5, 1.35, -28.0],
    [-15.5, 1.35, -33.0],
    [15.2, 1.35, -27.5],
    [15.2, 1.35, -32.5],
    [15.0, 1.35, -39.0],
    [-15.0, 1.35, -40.5],
  ];
  for (const [x, y, z] of uldPositions) {
    const uld = new THREE.Mesh(new THREE.BoxGeometry(3.2, 2.4, 2.6), uldMat);
    uld.position.set(x, y, z);
    uld.castShadow = true;
    uld.receiveShadow = true;
    root.add(uld);
  }

  // =========================================================================
  // 3. 10x5 CURTAIN WALL: SEAMLESS INTACT GLASS BEFORE IMPACT -> VORONOI SHATTER!
  // =========================================================================
  const cols = 10;
  const rows = 5;
  const bayW = atriumW / cols; // 4.0m
  const bayH = atriumH / rows; // 4.1m
  const startX = -atriumW * 0.5;

  let shardIdx = 0;

  // Impact zone for head-on 747 (cols 2..7, rows 0..3 -> 24m wide x 16.4m tall breach!)
  const isFractureBay = (c: number, r: number): boolean => {
    return c >= 2 && c <= 7 && r <= 3;
  };

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const bx = startX + (c + 0.5) * bayW;
      const by = (r + 0.5) * bayH;

      const isAccentPanel = !isFractureBay(c, r) && (c === 0 || c === 9) && (r % 2 === 1);

      if (!isFractureBay(c, r)) {
        const pane = new THREE.Mesh(
          new THREE.BoxGeometry(bayW - 0.18, bayH - 0.18, 0.08),
          isAccentPanel ? warmPanelMat : intactGlassMat
        );
        pane.position.set(bx, by, facadeZ);
        root.add(pane);
      } else {
        // 1. SEAMLESS INTACT GLASS PANE (ZERO cracks before impact!)
        const bayKey = `bay_${c}_${r}`;
        const bayDist = Math.hypot(bx - impactPoint.x, (by - impactPoint.y) * 1.1);
        const intactPane = new THREE.Mesh(
          new THREE.BoxGeometry(bayW - 0.18, bayH - 0.18, 0.05),
          intactGlassMat
        );
        intactPane.position.set(bx, by, facadeZ);
        root.add(intactPane);
        intactBayPanes.push({ bayKey, mesh: intactPane, distFromImpact: bayDist });

        // 2. HIDDEN VORONOI SHARDS (10 crisp irregular shards per bay -> 240 glass shards!)
        const innerW = bayW - 0.2;
        const innerH = bayH - 0.2;
        const hw = innerW * 0.5;
        const hh = innerH * 0.5;
        const numSites = 10;
        const sites: Array<[number, number]> = [];
        for (let i = 0; i < numSites; i++) {
          const seed = c * 31 + r * 17 + i * 53 + 7;
          const rx = Math.sin(seed * 12.9898) * 43758.5453;
          const ry = Math.sin(seed * 78.233) * 43758.5453;
          const ux = (rx - Math.floor(rx)) * 0.88 + 0.06;
          const uy = (ry - Math.floor(ry)) * 0.88 + 0.06;
          sites.push([(ux - 0.5) * innerW, (uy - 0.5) * innerH]);
        }

        const clipPolygon = (
          poly: Array<[number, number]>,
          px: number,
          py: number,
          nx: number,
          ny: number
        ): Array<[number, number]> => {
          const out: Array<[number, number]> = [];
          const len = poly.length;
          if (len === 0) return out;
          for (let i = 0; i < len; i++) {
            const a = poly[i];
            const b = poly[(i + 1) % len];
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
          let poly: Array<[number, number]> = [
            [-hw, -hh],
            [hw, -hh],
            [hw, hh],
            [-hw, hh],
          ];
          const [sx, sy] = sites[i];
          for (let j = 0; j < numSites; j++) {
            if (i === j) continue;
            const [ox, oy] = sites[j];
            poly = clipPolygon(poly, (sx + ox) * 0.5, (sy + oy) * 0.5, ox - sx, oy - sy);
            if (poly.length < 3) break;
          }
          if (poly.length < 3) continue;

          let cx = 0;
          let cy = 0;
          for (const pt of poly) {
            cx += pt[0];
            cy += pt[1];
          }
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
  }

  // Ductile Bending 20.5m Vertical Steel I-Beams in the Impact Zone (c = 3..7)
  const bendingBeams: Array<{
    mesh: THREE.Mesh;
    restPos: Float32Array;
    colX: number;
    bendDirX: number;
  }> = [];

  for (let c = 0; c <= cols; c++) {
    const mx = startX + c * bayW;
    const inZone = c >= 3 && c <= 7;
    if (!inZone) {
      const post = new THREE.Mesh(new THREE.BoxGeometry(0.28, atriumH, 0.42), darkSteelMat);
      post.position.set(mx, atriumH * 0.5, facadeZ);
      post.castShadow = true;
      root.add(post);
    } else {
      const beamGeo = new THREE.BoxGeometry(0.3, atriumH, 0.42, 1, 20, 1);
      const posAttr = beamGeo.attributes.position as THREE.BufferAttribute;
      const restPos = new Float32Array(posAttr.array.length);
      restPos.set(posAttr.array as Float32Array);

      const beam = new THREE.Mesh(beamGeo, darkSteelMat);
      beam.position.set(mx, atriumH * 0.5, facadeZ);
      beam.castShadow = true;
      root.add(beam);

      bendingBeams.push({
        mesh: beam,
        restPos,
        colX: mx,
        bendDirX: mx >= impactPoint.x ? 1.0 : -1.0,
      });
    }
  }

  // Horizontal Transoms
  for (let r = 1; r <= rows; r++) {
    const my = r * bayH;
    for (let c = 0; c < cols; c++) {
      const mx = startX + (c + 0.5) * bayW;
      const inZone = c >= 2 && c <= 7 && r <= 3;
      const transom = new THREE.Mesh(new THREE.BoxGeometry(bayW - 0.1, 0.24, 0.34), darkSteelMat);
      transom.position.set(mx, my, facadeZ);
      if (!inZone) {
        root.add(transom);
      } else {
        shards.push({
          id: `steel_h_${c}_${r}`,
          mesh: transom,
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
  // 4. COLOSSAL FLANKING LEFT & RIGHT AVIATION HANGARS (56m wide x 23m tall!)
  // =========================================================================
  const buildSideHangar = (centerX: number, width: number, height: number, depth: number, frontZ: number) => {
    const g = new THREE.Group();

    const body = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), corrugatedMat);
    body.position.set(centerX, height * 0.5, frontZ - depth * 0.5);
    body.castShadow = true;
    body.receiveShadow = true;
    g.add(body);

    // Tall gabled industrial aviation roof (matching Tenet_clip 00:04!)
    const gableShape = new THREE.Shape();
    gableShape.moveTo(-width * 0.5, 0);
    gableShape.lineTo(width * 0.5, 0);
    gableShape.lineTo(0, 6.2);
    gableShape.closePath();
    const gableGeo = new THREE.ExtrudeGeometry(gableShape, { depth, bevelEnabled: false });
    gableGeo.translate(0, 0, -depth);
    const gable = new THREE.Mesh(gableGeo, darkSteelMat);
    gable.position.set(centerX, height, frontZ);
    g.add(gable);

    // Massive vertical structural pilasters
    const numCols = 8;
    for (let i = 0; i <= numCols; i++) {
      const px = centerX - width * 0.5 + (i / numCols) * width;
      const pilaster = new THREE.Mesh(new THREE.BoxGeometry(0.42, height, 0.4), darkSteelMat);
      pilaster.position.set(px, height * 0.5, frontZ + 0.12);
      g.add(pilaster);
    }

    // Blazing high-mounted airport floodlight bank along the roofline (just like Tenet_clip 00:04!)
    for (let i = 1; i <= 4; i++) {
      const lx = centerX - width * 0.42 + (i / 5) * (width * 0.84);
      const ly = height + (1 - Math.abs(lx - centerX) / (width * 0.5)) * 5.2 + 0.3;
      const bulb = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.45, 0.25), floodBulbMat);
      bulb.position.set(lx, ly, frontZ + 0.35);
      g.add(bulb);
    }

    staticColliders.push({
      id: `side_hangar_${centerX}`,
      position: new THREE.Vector3(centerX, height * 0.5, frontZ - depth * 0.5),
      halfExtents: [width * 0.5, height * 0.5, depth * 0.5],
    });
    root.add(g);
  };

  buildSideHangar(-48.5, 56.0, 22.5, 48.0, facadeZ + 1.5);
  buildSideHangar(48.5, 56.0, 22.5, 48.0, facadeZ + 1.5);

  // =========================================================================
  // 5. HUMAN-SCALE AIRPORT APRON PROPS (Scale Anchors!)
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
  buildTowTug(-24.5, -12.0, 0.35);
  buildTowTug(26.5, -10.5, -0.45);

  // Taxiway edge lights lining the straight head-on approach apron
  const blueLampMat = new THREE.MeshBasicMaterial({ color: '#38bdf8' });
  const amberLampMat = new THREE.MeshBasicMaterial({ color: '#f59e0b' });
  for (let z = -10; z <= 85; z += 16) {
    for (const side of [-22, 22]) {
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.08, 0.45, 8), darkSteelMat);
      post.position.set(side, 0.22, z);
      root.add(post);
      const globe = new THREE.Mesh(
        new THREE.SphereGeometry(0.14, 10, 10),
        side < 0 ? blueLampMat : amberLampMat
      );
      globe.position.set(side, 0.5, z);
      root.add(globe);
    }
  }

  // Real-time plastic bending of the 20.5m steel I-beams around the 60m 747 fuselage!
  const applySteelBending = (bendProgress: number) => {
    const b = THREE.MathUtils.clamp(bendProgress, 0, 1);
    for (const item of bendingBeams) {
      const posAttr = item.mesh.geometry.attributes.position as THREE.BufferAttribute;
      const distFactor = Math.max(0.25, 1.0 - Math.abs(item.colX - impactPoint.x) / 14.0);
      const strength = b * distFactor;

      for (let i = 0; i < posAttr.count; i++) {
        const rx = item.restPos[i * 3];
        const ry = item.restPos[i * 3 + 1];
        const rz = item.restPos[i * 3 + 2];

        const worldY = ry + atriumH * 0.5;
        const impactProfile = Math.exp(-Math.pow((worldY - 6.2) / 5.4, 2));
        const roofAnchor = THREE.MathUtils.smoothstep(worldY, atriumH - 0.6, atriumH - 5.0);
        const floorTear = THREE.MathUtils.smoothstep(worldY, 0.0, 1.2);
        const fold = impactProfile * roofAnchor * (0.45 + 0.55 * floorTear);

        const dz = -strength * fold * 8.2;
        const dx = item.bendDirX * strength * fold * 4.2;
        const kink = Math.sin(worldY * 1.4) * strength * fold * 0.28;

        posAttr.setXYZ(i, rx + dx + kink, ry, rz + dz);
      }
      posAttr.needsUpdate = true;
      item.mesh.geometry.computeVertexNormals();
    }
  };

  return {
    root,
    shards,
    intactBayPanes,
    staticColliders,
    impactPoint,
    applySteelBending,
  };
}
