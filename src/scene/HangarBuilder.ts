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
  /** Distance from impact center (used for realistic shockwave release order) */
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
  /** Real-time ductile plastic steel bending & buckling for the breached hangar girders */
  applySteelBending: (bendProgress: number) => void;
}

/**
 * Builds the Oslo Freeport Hangar Complex:
 * - Central Illuminated Glass Atrium (x: -9..+13, y: 0..12.8, z: -18..-42)
 *   with detailed interior (steel columns, mezzanine catwalk, cargo crates, glowing bays)
 *   and pre-fractured glass curtain wall + detachable steel mullions in the impact zone!
 * - Flanking Left & Right Corrugated Steel Hangars with sliding doors & floodlights
 * - Airport apron props: yellow safety bollards, taxiway lights, floodlight masts, tow tug
 */
export function buildHangarComplex(): HangarBuildResult {
  const root = new THREE.Group();
  root.name = 'OsloFreeportHangar';

  const metalTex = createCorrugatedMetalTextures();
  const signTex = createSignageTexture();

  const corrugatedMat = new THREE.MeshStandardMaterial({
    map: metalTex.map,
    bumpMap: metalTex.bumpMap,
    bumpScale: 0.04,
    roughnessMap: metalTex.roughnessMap,
    roughness: 0.55,
    metalness: 0.62,
  });

  const darkSteelMat = new THREE.MeshStandardMaterial({
    color: '#1b232e',
    roughness: 0.42,
    metalness: 0.82,
  });

  const concreteMat = new THREE.MeshStandardMaterial({
    color: '#2d3540',
    roughness: 0.85,
    metalness: 0.08,
  });

  const warmPanelMat = new THREE.MeshStandardMaterial({
    color: '#8f6c47',
    roughness: 0.48,
    metalness: 0.32,
  });

  const intactGlassMat = new THREE.MeshPhysicalMaterial({
    color: '#182b3b',
    roughness: 0.05,
    metalness: 0.08,
    transmission: 0.58,
    ior: 1.52,
    transparent: true,
    opacity: 0.62,
    reflectivity: 1.0,
    clearcoat: 1.0,
    clearcoatRoughness: 0.04,
    envMapIntensity: 1.85,
    side: THREE.DoubleSide,
  });

  // Crystal-clear high-Fresnel tempered glass shard material:
  // Nearly transparent face-on (no milky opaque cardboard look!) with razor-sharp specular/Fresnel edge glints!
  const shardGlassMat = new THREE.MeshPhysicalMaterial({
    color: '#c8e4f5',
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
  const warmLightBarMat = new THREE.MeshBasicMaterial({ color: '#ffd89b' });

  const staticColliders: HangarBuildResult['staticColliders'] = [];
  const shards: FractureShardSpec[] = [];
  const intactBayPanes: IntactBayPane[] = [];

  // Impact center on the central glass atrium facade
  const facadeZ = -18.0;
  const impactPoint = new THREE.Vector3(2.2, 3.6, facadeZ);

  // =========================================================================
  // 1. CENTRAL GLASS ATRIUM STRUCTURE (x: -9 to +13, width = 22m, height = 12.6m)
  // =========================================================================
  const atriumCenterX = 2.0;
  const atriumW = 22.0;
  const atriumH = 12.6;
  const atriumD = 24.0;
  const atriumBackZ = facadeZ - atriumD;

  // Interior floor (concrete)
  const floor = new THREE.Mesh(new THREE.BoxGeometry(atriumW, 0.25, atriumD), concreteMat);
  floor.position.set(atriumCenterX, 0.12, facadeZ - atriumD * 0.5);
  floor.receiveShadow = true;
  root.add(floor);

  // Back & side interior walls
  const backWall = new THREE.Mesh(new THREE.BoxGeometry(atriumW, atriumH, 0.6), corrugatedMat);
  backWall.position.set(atriumCenterX, atriumH * 0.5, atriumBackZ);
  backWall.receiveShadow = true;
  root.add(backWall);
  staticColliders.push({
    id: 'atrium_back_wall',
    position: new THREE.Vector3(atriumCenterX, atriumH * 0.5, atriumBackZ),
    halfExtents: [atriumW * 0.5, atriumH * 0.5, 0.5],
  });

  for (const sx of [-9.0, 13.0]) {
    const sideWall = new THREE.Mesh(new THREE.BoxGeometry(0.6, atriumH, atriumD), corrugatedMat);
    sideWall.position.set(sx, atriumH * 0.5, facadeZ - atriumD * 0.5);
    sideWall.receiveShadow = true;
    root.add(sideWall);
    staticColliders.push({
      id: `atrium_side_${sx}`,
      position: new THREE.Vector3(sx, atriumH * 0.5, facadeZ - atriumD * 0.5),
      halfExtents: [0.45, atriumH * 0.5, atriumD * 0.5],
    });
  }

  // Heavy Cantilevered Roof Fascia & Steel Truss Overhang
  const roof = new THREE.Mesh(new THREE.BoxGeometry(atriumW + 2.2, 0.95, atriumD + 2.6), darkSteelMat);
  roof.position.set(atriumCenterX, atriumH + 0.45, facadeZ - atriumD * 0.5 + 0.8);
  roof.castShadow = true;
  root.add(roof);

  // Architectural cornice trim strip
  const trim = new THREE.Mesh(new THREE.BoxGeometry(atriumW + 2.5, 0.28, 0.35), concreteMat);
  trim.position.set(atriumCenterX, atriumH + 0.92, facadeZ + 1.45);
  root.add(trim);

  // Glowing "OSLO FREEPORT // HANGAR 04" Architectural Signage on Fascia
  const signMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(11.5, 1.55),
    new THREE.MeshBasicMaterial({ map: signTex })
  );
  signMesh.position.set(atriumCenterX, atriumH + 0.45, facadeZ + 2.15);
  root.add(signMesh);

  // =========================================================================
  // 2. INTERIOR ATRIUM DEPTH (Mezzanine, Steel H-Columns, Cargo Pallets, Bay Lights)
  // =========================================================================
  // Interior mezzanine catwalk along the back
  const mezz = new THREE.Mesh(new THREE.BoxGeometry(atriumW - 1.2, 0.32, 5.5), darkSteelMat);
  mezz.position.set(atriumCenterX, 5.6, atriumBackZ + 3.2);
  root.add(mezz);

  // Mezzanine railing
  const rail = new THREE.Mesh(new THREE.BoxGeometry(atriumW - 1.4, 0.08, 0.08), yellowHazardMat);
  rail.position.set(atriumCenterX, 6.7, atriumBackZ + 5.9);
  root.add(rail);

  // Interior structural H-columns
  for (const cx of [-4.2, 8.2]) {
    for (const cz of [-25.5, -34.5]) {
      const col = new THREE.Mesh(new THREE.BoxGeometry(0.55, atriumH, 0.55), darkSteelMat);
      col.position.set(cx, atriumH * 0.5, cz);
      col.castShadow = true;
      root.add(col);
    }
  }

  // Overhead interior truss beams + warm glowing high-bay light bars
  for (let bz = facadeZ - 4.0; bz > atriumBackZ + 2; bz -= 5.2) {
    const truss = new THREE.Mesh(new THREE.BoxGeometry(atriumW - 1, 0.45, 0.35), darkSteelMat);
    truss.position.set(atriumCenterX, atriumH - 0.7, bz);
    root.add(truss);

    for (const lx of [-4.0, 2.0, 8.0]) {
      const bar = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.12, 0.28), warmLightBarMat);
      bar.position.set(lx, atriumH - 0.96, bz);
      root.add(bar);
    }
  }

  // Interior high-security cargo crates & gold-bar vault pallets (Tenet Easter egg!)
  const crateMat = new THREE.MeshStandardMaterial({ color: '#475569', roughness: 0.65, metalness: 0.35 });
  const goldMat = new THREE.MeshStandardMaterial({ color: '#eab308', roughness: 0.25, metalness: 0.9 });
  const cratePositions: Array<[number, number, number, number, number, number]> = [
    [-6.2, 1.1, -24.5, 2.4, 2.0, 2.6],
    [-6.0, 1.0, -29.0, 2.2, 1.8, 2.2],
    [9.8, 1.2, -25.2, 2.5, 2.2, 2.8],
    [10.0, 1.0, -30.5, 2.0, 1.8, 2.4],
    [2.0, 0.7, -33.5, 3.2, 1.2, 2.0],
  ];
  for (const [x, y, z, w, h, d] of cratePositions) {
    const crate = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), crateMat);
    crate.position.set(x, y, z);
    crate.castShadow = true;
    crate.receiveShadow = true;
    root.add(crate);
  }
  // Pallet of gleaming Freeport bullion crates near the back
  for (let i = 0; i < 4; i++) {
    const bar = new THREE.Mesh(new THREE.BoxGeometry(0.65, 0.35, 0.9), goldMat);
    bar.position.set(1.0 + i * 0.75, 1.48, -33.5);
    root.add(bar);
  }

  // =========================================================================
  // 3. CURTAIN WALL GRID: INTACT BAYS + PRE-FRACTURED IMPACT ZONE!
  // =========================================================================
  // 8 columns across x = -9 to +13 (bayW = 2.75m), 4 rows across y = 0 to 12.4 (bayH = 3.1m)
  const cols = 8;
  const rows = 4;
  const bayW = atriumW / cols;
  const bayH = 3.1;
  const startX = -9.0;

  let shardIdx = 0;

  // Helper to check if a bay (col, row) is in the 747 impact fracture zone
  // Aircraft nose impacts around x = 2.2 (cols 2..6, rows 0..2)
  const isFractureBay = (c: number, r: number): boolean => {
    return c >= 2 && c <= 6 && r <= 2;
  };

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const bx = startX + (c + 0.5) * bayW;
      const by = (r + 0.5) * bayH;

      // Architectural checkerboard accent panels on outer upper/side bays (nod to original design, upgraded!)
      const isAccentPanel =
        !isFractureBay(c, r) &&
        ((c === 0 && (r === 1 || r === 3)) ||
          (c === 1 && r === 2) ||
          (c === 7 && (r === 0 || r === 2)));

      if (!isFractureBay(c, r)) {
        // Static intact bay
        const pane = new THREE.Mesh(
          new THREE.BoxGeometry(bayW - 0.14, bayH - 0.14, 0.1),
          isAccentPanel ? warmPanelMat : intactGlassMat
        );
        pane.position.set(bx, by, facadeZ);
        root.add(pane);
      } else {
        // 1. SEAMLESS INTACT GLASS PANE (visible before impact — ZERO cracks before f61!)
        const bayKey = `bay_${c}_${r}`;
        const bayDist = Math.hypot(bx - impactPoint.x, (by - impactPoint.y) * 1.12);
        const intactPane = new THREE.Mesh(
          new THREE.BoxGeometry(bayW - 0.14, bayH - 0.14, 0.04),
          intactGlassMat
        );
        intactPane.position.set(bx, by, facadeZ);
        root.add(intactPane);
        intactBayPanes.push({
          bayKey,
          mesh: intactPane,
          distFromImpact: bayDist,
        });

        // 2. HIDDEN PRE-FRACTURED VORONOI SHARDS (swapped in instantaneously when bay shatters!)
        // Finer 14-shard irregular Voronoi pattern with razor-thin 2cm tempered glass
        const innerW = bayW - 0.16;
        const innerH = bayH - 0.16;
        const hw = innerW * 0.5;
        const hh = innerH * 0.5;

        const numSites = 14;
        const sites: Array<[number, number]> = [];
        for (let i = 0; i < numSites; i++) {
          const seed = (c * 31 + r * 17 + i * 53 + 7);
          const rx = Math.sin(seed * 12.9898) * 43758.5453;
          const ry = Math.sin(seed * 78.233) * 43758.5453;
          const ux = (rx - Math.floor(rx)) * 0.90 + 0.05;
          const uy = (ry - Math.floor(ry)) * 0.90 + 0.05;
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
            const mx = (sx + ox) * 0.5;
            const my = (sy + oy) * 0.5;
            poly = clipPolygon(poly, mx, my, ox - sx, oy - sy);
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

          let maxDx = 0.06;
          let maxDy = 0.06;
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

          // Razor-thin 1.8cm tempered glass shard
          const geo = new THREE.ExtrudeGeometry(shape, {
            depth: 0.018,
            bevelEnabled: false,
          });
          geo.translate(0, 0, -0.009);

          const mesh = new THREE.Mesh(geo, shardGlassMat);
          const px = bx + cx;
          const py = by + cy;
          mesh.position.set(px, py, facadeZ);
          mesh.visible = false; // Hidden until bay shatters!
          mesh.castShadow = false;

          const dist = Math.hypot(px - impactPoint.x, (py - impactPoint.y) * 1.12);

          shards.push({
            id: `glass_${shardIdx++}`,
            mesh,
            bayKey,
            initialPosition: mesh.position.clone(),
            initialQuaternion: new THREE.Quaternion(),
            halfExtents: [maxDx * 0.65, maxDy * 0.65, 0.025],
            mass: Math.max(1.2, maxDx * maxDy * 11.0),
            kind: 'glass',
            distFromImpact: dist,
          });
        }
      }
    }
  }

  // Vertical Steel Mullions:
  // In the impact zone (c = 3..6), build HIGH-SUBDIVISION DUCTILE BENDING STEEL I-BEAMS
  // that plastically bow, twist, and fold inward under the 400-ton 747 impact (instead of snapping like brittle sticks!)
  const bendingBeams: Array<{
    mesh: THREE.Mesh;
    restPos: Float32Array;
    colX: number;
    bendDirX: number;
  }> = [];

  for (let c = 0; c <= cols; c++) {
    const mx = startX + c * bayW;
    const inZone = c >= 3 && c <= 6;
    if (!inZone) {
      const post = new THREE.Mesh(new THREE.BoxGeometry(0.2, atriumH, 0.3), darkSteelMat);
      post.position.set(mx, atriumH * 0.5, facadeZ);
      post.castShadow = true;
      root.add(post);
    } else {
      // Subdivided vertical steel girder (16 vertical segments) for smooth plastic bending & buckling!
      const beamGeo = new THREE.BoxGeometry(0.22, atriumH, 0.3, 1, 18, 1);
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

  for (let r = 1; r <= rows; r++) {
    const my = r * bayH;
    for (let c = 0; c < cols; c++) {
      const mx = startX + (c + 0.5) * bayW;
      const inZone = c >= 2 && c <= 6 && r <= 2;
      const transom = new THREE.Mesh(new THREE.BoxGeometry(bayW - 0.06, 0.16, 0.24), darkSteelMat);
      transom.position.set(mx, my, facadeZ);
      transom.castShadow = true;
      if (!inZone) {
        root.add(transom);
      } else {
        shards.push({
          id: `steel_h_${c}_${r}`,
          mesh: transom,
          initialPosition: transom.position.clone(),
          initialQuaternion: new THREE.Quaternion(),
          halfExtents: [(bayW - 0.1) * 0.48, 0.08, 0.12],
          mass: 28,
          kind: 'steel',
          distFromImpact: Math.hypot(mx - impactPoint.x, my - impactPoint.y),
        });
      }
    }
  }

  // =========================================================================
  // 4. FLANKING LEFT & RIGHT CORRUGATED STEEL HANGARS
  // =========================================================================
  const buildSideHangar = (
    centerX: number,
    width: number,
    height: number,
    depth: number,
    frontZ: number,
    hasBigDoor: boolean
  ) => {
    const g = new THREE.Group();

    // Main corrugated steel shell
    const body = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), corrugatedMat);
    body.position.set(centerX, height * 0.5, frontZ - depth * 0.5);
    body.castShadow = true;
    body.receiveShadow = true;
    g.add(body);

    // Concrete foundation plinth
    const plinth = new THREE.Mesh(new THREE.BoxGeometry(width + 0.2, 0.7, depth + 0.2), concreteMat);
    plinth.position.set(centerX, 0.35, frontZ - depth * 0.5);
    g.add(plinth);

    // Low-pitched industrial gable roof
    const roofGeo = new THREE.CylinderGeometry(0.1, width * 0.72, 1.9, 4);
    roofGeo.rotateY(Math.PI / 4);
    const pitchedRoof = new THREE.Mesh(roofGeo, darkSteelMat);
    pitchedRoof.scale.set(1.0, 1.0, depth / width);
    pitchedRoof.position.set(centerX, height + 0.92, frontZ - depth * 0.5);
    g.add(pitchedRoof);

    // Massive sliding hangar door with vertical ribs
    if (hasBigDoor) {
      const doorW = width * 0.58;
      const doorH = height * 0.62;
      const door = new THREE.Mesh(new THREE.BoxGeometry(doorW, doorH, 0.25), darkSteelMat);
      door.position.set(centerX - width * 0.12, doorH * 0.5, frontZ + 0.12);
      g.add(door);

      // Yellow/black hazard stripe at base of door
      const stripe = new THREE.Mesh(new THREE.BoxGeometry(doorW, 0.28, 0.28), yellowHazardMat);
      stripe.position.set(centerX - width * 0.12, 0.22, frontZ + 0.14);
      g.add(stripe);
    }

    // Structural exterior pilaster columns on front face
    const numCols = Math.max(3, Math.floor(width / 4.5));
    for (let i = 0; i <= numCols; i++) {
      const px = centerX - width * 0.5 + (i / numCols) * width;
      const pilaster = new THREE.Mesh(new THREE.BoxGeometry(0.26, height, 0.28), darkSteelMat);
      pilaster.position.set(px, height * 0.5, frontZ + 0.08);
      g.add(pilaster);
    }

    // Exterior mounted high-intensity floodlight fixtures
    const lightXs = [centerX - width * 0.3, centerX + width * 0.3];
    for (const lx of lightXs) {
      const housing = new THREE.Mesh(new THREE.BoxGeometry(0.75, 0.3, 0.4), darkSteelMat);
      housing.position.set(lx, height - 1.1, frontZ + 0.22);
      g.add(housing);

      const bulb = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.2, 0.08), floodBulbMat);
      bulb.position.set(lx, height - 1.12, frontZ + 0.42);
      g.add(bulb);
    }

    // Static collider for physics debris bouncing off side hangars
    staticColliders.push({
      id: `side_hangar_${centerX}`,
      position: new THREE.Vector3(centerX, height * 0.5, frontZ - depth * 0.5),
      halfExtents: [width * 0.5, height * 0.5, depth * 0.5],
    });

    root.add(g);
  };

  // Left hangar (behind aircraft approach path)
  buildSideHangar(-19.5, 20.5, 9.4, 24.0, facadeZ + 1.0, true);
  // Right hangar (framing right side of shot)
  buildSideHangar(24.2, 22.0, 9.0, 24.0, facadeZ + 1.6, false);

  // =========================================================================
  // 5. AIRPORT APRON STORYTELLING PROPS (Bollards, Taxiway Edge Lights, Tow Tug)
  // =========================================================================
  // Yellow steel safety bollards protecting hangar corners
  const bollardCoords: Array<[number, number]> = [
    [-9.2, facadeZ + 1.6],
    [-8.0, facadeZ + 1.6],
    [13.2, facadeZ + 1.6],
    [14.4, facadeZ + 1.6],
    [22.5, facadeZ + 2.6],
    [-12.0, facadeZ + 2.2],
  ];
  for (const [bx, bz] of bollardCoords) {
    const bollard = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 1.05, 12), yellowHazardMat);
    bollard.position.set(bx, 0.52, bz);
    bollard.castShadow = true;
    root.add(bollard);
  }

  // Illuminated blue/amber airport taxiway edge lights along apron foreground & sides
  const blueLampMat = new THREE.MeshBasicMaterial({ color: '#38bdf8' });
  const amberLampMat = new THREE.MeshBasicMaterial({ color: '#f59e0b' });
  for (let i = -3; i <= 4; i++) {
    const lx = i * 9.5;
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.07, 0.35, 8), darkSteelMat);
    post.position.set(lx, 0.17, 6.2);
    root.add(post);

    const globe = new THREE.Mesh(
      new THREE.SphereGeometry(0.11, 10, 10),
      i % 2 === 0 ? blueLampMat : amberLampMat
    );
    globe.position.set(lx, 0.38, 6.2);
    root.add(globe);
  }

  // Tall Airport Floodlight Mast on the far right apron
  const mast = new THREE.Group();
  mast.position.set(27.5, 0, -6.5);
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.28, 15.5, 12), darkSteelMat);
  pole.position.y = 7.75;
  mast.add(pole);
  const head = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.85, 0.6), darkSteelMat);
  head.position.set(-0.3, 15.4, 0);
  head.rotation.y = 0.5;
  mast.add(head);
  const headGlow = new THREE.Mesh(new THREE.BoxGeometry(2.1, 0.55, 0.12), floodBulbMat);
  headGlow.position.set(-0.45, 15.35, 0.25);
  headGlow.rotation.y = 0.5;
  mast.add(headGlow);
  root.add(mast);

  // Parked Airport Pushback Tow Tug near right hangar
  const tug = new THREE.Group();
  tug.position.set(17.8, 0, -11.2);
  tug.rotation.y = -0.55;
  const tugBody = new THREE.Mesh(new THREE.BoxGeometry(3.8, 1.15, 2.0), yellowHazardMat);
  tugBody.position.y = 0.9;
  tugBody.castShadow = true;
  tug.add(tugBody);
  const tugCab = new THREE.Mesh(new THREE.BoxGeometry(1.5, 0.9, 1.7), darkSteelMat);
  tugCab.position.set(0.4, 1.85, 0);
  tug.add(tugCab);
  const tugBeacon = new THREE.Mesh(new THREE.SphereGeometry(0.13, 10, 10), amberLampMat);
  tugBeacon.position.set(0.4, 2.38, 0);
  tug.add(tugBeacon);
  const tugWheelGeo = new THREE.CylinderGeometry(0.42, 0.42, 0.32, 16);
  tugWheelGeo.rotateX(Math.PI / 2);
  for (const wx of [-1.2, 1.2]) {
    for (const wz of [-0.95, 0.95]) {
      const w = new THREE.Mesh(tugWheelGeo, new THREE.MeshStandardMaterial({ color: '#15181c', roughness: 0.9 }));
      w.position.set(wx, 0.42, wz);
      tug.add(w);
    }
  }
  root.add(tug);

  /**
   * Plastically bends & folds the structural steel curtain-wall girders inward
   * as the 400-ton 747 plows through the hangar breach.
   */
  const applySteelBending = (bendProgress: number) => {
    const b = THREE.MathUtils.clamp(bendProgress, 0, 1);
    for (const item of bendingBeams) {
      const posAttr = item.mesh.geometry.attributes.position as THREE.BufferAttribute;
      const distFactor = Math.max(0.25, 1.0 - Math.abs(item.colX - impactPoint.x) / 9.5);
      const strength = b * distFactor;

      for (let i = 0; i < posAttr.count; i++) {
        const rx = item.restPos[i * 3];
        const ry = item.restPos[i * 3 + 1]; // -atriumH/2 .. +atriumH/2
        const rz = item.restPos[i * 3 + 2];

        // World height 0..atriumH
        const worldY = ry + atriumH * 0.5;
        // Peak plastic bend occurs at fuselage impact height (y ≈ 3.6m), anchored at roof & floor!
        const impactProfile = Math.exp(-Math.pow((worldY - 3.6) / 3.4, 2));
        const roofAnchor = THREE.MathUtils.smoothstep(worldY, atriumH - 0.4, atriumH - 3.2);
        const floorTear = THREE.MathUtils.smoothstep(worldY, 0.0, 0.8);
        const fold = impactProfile * roofAnchor * (0.45 + 0.55 * floorTear);

        // Push deep inward (-Z) and splay sideways around the fuselage!
        const dz = -strength * fold * 4.8;
        const dx = item.bendDirX * strength * fold * 2.25;
        // Slight plastic kink/twist
        const kink = Math.sin(worldY * 2.1) * strength * fold * 0.18;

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
