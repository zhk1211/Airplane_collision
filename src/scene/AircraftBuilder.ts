import * as THREE from 'three';
import { createAircraftTextures } from './ProceduralTextures';

export interface NoseChunkSpec {
  id: string;
  mesh: THREE.Mesh;
  localOffset: THREE.Vector3;
  halfExtents: [number, number, number];
  mass: number;
  radialDir: THREE.Vector3;
}

export interface AircraftBuildResult {
  root: THREE.Group;
  intactNoseGroup: THREE.Group;
  noseChunks: NoseChunkSpec[];
  fanRotors: THREE.Object3D[];
  beacons: THREE.Mesh[];
  landingLightTargets: THREE.Object3D[];
  exposedBulkhead: THREE.Group;
  /** Real-time ductile plastic metal deformation (0 = pristine, 1 = crumpled & buckled!) */
  applyPlasticDeformation: (noseCrush: number, wingBend: number) => void;
}

/**
 * Builds a high-detail Boeing 747-inspired 4-engine widebody cargo/passenger airliner.
 * Local coordinates:
 *   +X = forward (nose tip at x ≈ +14.8, tail at x ≈ -15.5)
 *   +Y = up (belly at y ≈ 1.45, landing gear tires touch y = 0.0)
 *   +Z = starboard (right wing)
 */
export function buildAircraft(): AircraftBuildResult {
  const root = new THREE.Group();
  root.name = 'Boeing747_Hero';

  const textures = createAircraftTextures();

  const fuselageMat = new THREE.MeshStandardMaterial({
    map: textures.map,
    bumpMap: textures.bumpMap,
    bumpScale: 0.02,
    roughnessMap: textures.roughnessMap,
    roughness: 0.42,
    metalness: 0.35,
    emissive: new THREE.Color('#ffcf86'),
    emissiveMap: textures.emissiveMap,
    emissiveIntensity: 0.9,
  });

  const satinWhiteMat = new THREE.MeshStandardMaterial({
    color: '#d4dce6',
    roughness: 0.34,
    metalness: 0.28,
  });

  const darkMetalMat = new THREE.MeshStandardMaterial({
    color: '#2a3340',
    roughness: 0.38,
    metalness: 0.78,
  });

  const chromeMat = new THREE.MeshStandardMaterial({
    color: '#b8c4d4',
    roughness: 0.16,
    metalness: 0.92,
  });

  const wingMat = new THREE.MeshStandardMaterial({
    color: '#a9b5c4',
    roughness: 0.36,
    metalness: 0.45,
  });

  const navyTailMat = new THREE.MeshStandardMaterial({
    color: '#172842',
    roughness: 0.32,
    metalness: 0.3,
  });

  const tireMat = new THREE.MeshStandardMaterial({
    color: '#16181c',
    roughness: 0.85,
    metalness: 0.05,
  });

  const cockpitGlassMat = new THREE.MeshPhysicalMaterial({
    color: '#0c1824',
    roughness: 0.06,
    metalness: 0.1,
    transparent: true,
    opacity: 0.28,
    clearcoat: 1.0,
    clearcoatRoughness: 0.04,
    emissive: new THREE.Color('#ff9d3b'),
    emissiveIntensity: 0.2,
  });

  const fuselageY = 3.25;
  const fuselageR = 1.92;

  // 1. Main cylindrical fuselage (aft section up to fracture bulkhead at x = +9.2)
  const mainBodyLen = 19.2; // x from -10.0 to +9.2
  const mainBodyGeo = new THREE.CylinderGeometry(fuselageR, fuselageR, mainBodyLen, 36, 1, false);
  mainBodyGeo.rotateZ(-Math.PI / 2);
  const mainBody = new THREE.Mesh(mainBodyGeo, fuselageMat);
  mainBody.position.set(-0.4, fuselageY, 0);
  mainBody.castShadow = true;
  mainBody.receiveShadow = true;
  root.add(mainBody);

  // 2. Tapered tail cone (x from -10.0 to -16.4, gently rising centerline like a 747)
  const tailGeo = new THREE.CylinderGeometry(0.42, fuselageR, 6.6, 28);
  tailGeo.rotateZ(Math.PI / 2);
  const tailCone = new THREE.Mesh(tailGeo, satinWhiteMat);
  tailCone.position.set(-13.2, fuselageY + 0.48, 0);
  tailCone.rotation.z = -0.14;
  tailCone.castShadow = true;
  root.add(tailCone);

  // APU exhaust nozzle at tail tip
  const apu = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.36, 0.7, 16), darkMetalMat);
  apu.rotation.z = Math.PI / 2;
  apu.position.set(-16.5, fuselageY + 0.92, 0);
  root.add(apu);

  // 3. Iconic 747 Upper-Deck Hump (behind cockpit, x = +1.8 to +9.2)
  const humpGroup = new THREE.Group();
  const humpBodyGeo = new THREE.CylinderGeometry(1.22, 1.38, 6.2, 24);
  humpBodyGeo.rotateZ(-Math.PI / 2);
  const humpBody = new THREE.Mesh(humpBodyGeo, satinWhiteMat);
  humpBody.scale.set(1, 0.85, 0.96);
  humpBody.position.set(5.9, fuselageY + 1.32, 0);
  humpBody.castShadow = true;
  humpGroup.add(humpBody);

  // Smooth aft taper of the upper deck hump
  const humpTaperGeo = new THREE.ConeGeometry(1.36, 5.2, 24);
  humpTaperGeo.rotateZ(Math.PI / 2);
  const humpTaper = new THREE.Mesh(humpTaperGeo, satinWhiteMat);
  humpTaper.scale.set(1, 0.8, 0.94);
  humpTaper.position.set(0.3, fuselageY + 1.15, 0);
  humpTaper.rotation.z = 0.08;
  humpTaper.castShadow = true;
  humpGroup.add(humpTaper);

  // Upper deck side windows
  const upperWinMat = new THREE.MeshStandardMaterial({
    color: '#111927',
    emissive: '#ffbe6b',
    emissiveIntensity: 0.9,
    roughness: 0.15,
  });
  for (let i = 0; i < 8; i++) {
    const wx = 3.6 + i * 0.65;
    for (const side of [-1, 1]) {
      const wMesh = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.24, 0.08), upperWinMat);
      wMesh.position.set(wx, fuselageY + 1.62, side * 1.18);
      humpGroup.add(wMesh);
    }
  }
  root.add(humpGroup);

  // 4. Exposed Internal Torn Bulkhead (visible at x = +9.2 once the nose shatters!)
  const exposedBulkhead = new THREE.Group();
  exposedBulkhead.position.set(9.15, fuselageY, 0);

  const bulkheadDark = new THREE.MeshStandardMaterial({
    color: '#1f2630',
    roughness: 0.72,
    metalness: 0.65,
  });
  const ribMat = new THREE.MeshStandardMaterial({
    color: '#7c8b9c',
    roughness: 0.42,
    metalness: 0.8,
  });
  const wireGlowMat = new THREE.MeshStandardMaterial({
    color: '#ff6a00',
    emissive: '#ff5500',
    emissiveIntensity: 2.5,
    roughness: 0.4,
  });

  // Recessed interior cavity wall
  const cavityDisk = new THREE.Mesh(
    new THREE.CylinderGeometry(fuselageR * 0.92, fuselageR * 0.92, 0.3, 28),
    bulkheadDark
  );
  cavityDisk.rotation.z = Math.PI / 2;
  cavityDisk.position.x = -0.35;
  exposedBulkhead.add(cavityDisk);

  // Outer jagged structural rib ring
  const ring = new THREE.Mesh(new THREE.TorusGeometry(fuselageR * 0.94, 0.11, 10, 28), ribMat);
  ring.rotation.y = Math.PI / 2;
  exposedBulkhead.add(ring);

  // Cabin floor deck slab + cargo deck crossbeams
  const floorDeck = new THREE.Mesh(new THREE.BoxGeometry(0.8, 0.12, fuselageR * 1.85), ribMat);
  floorDeck.position.set(0.05, -0.25, 0);
  exposedBulkhead.add(floorDeck);

  // Upper deck floor slab
  const upperDeckFloor = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.12, 2.1), ribMat);
  upperDeckFloor.position.set(0.0, 1.18, 0);
  exposedBulkhead.add(upperDeckFloor);

  // Exposed structural stringers / jagged ribs protruding slightly forward
  for (let i = 0; i < 12; i++) {
    const ang = (i / 12) * Math.PI * 2;
    const len = 0.55 + (i % 3) * 0.28;
    const str = new THREE.Mesh(new THREE.BoxGeometry(len, 0.08, 0.08), ribMat);
    str.position.set(len * 0.3, Math.sin(ang) * (fuselageR * 0.86), Math.cos(ang) * (fuselageR * 0.86));
    str.rotation.y = (i % 2 === 0 ? 1 : -1) * 0.15;
    exposedBulkhead.add(str);
  }

  // Glowing damaged electrical conduit / sparks core inside bulkhead
  for (let i = 0; i < 4; i++) {
    const wire = new THREE.Mesh(new THREE.BoxGeometry(0.45, 0.05, 0.05), wireGlowMat);
    wire.position.set(0.15, -0.1 + (i - 1.5) * 0.38, (i % 2 === 0 ? 0.5 : -0.5));
    wire.rotation.z = (i - 1.5) * 0.35;
    exposedBulkhead.add(wire);
  }
  root.add(exposedBulkhead);

  // 4b. High-Subdivision Ductile Deformable 747 Nose Cone & Real 3D Cockpit Interior!
  // Instead of shattering like brittle ceramic, real aircraft aluminum CRUMPLES, WRINKLES & BUCKLES plastically!
  const intactNoseGroup = new THREE.Group();
  intactNoseGroup.name = 'DeformableNose';

  // High-resolution nose profile (24 axial x 36 radial vertices) for realistic metal crumple wrinkles
  const nosePts: THREE.Vector2[] = [];
  const profileSteps = 22;
  for (let i = 0; i <= profileSteps; i++) {
    const t = i / profileSteps; // 0 = tip, 1 = fuselage join
    const y = 5.65 * (1 - t);
    const r = Math.max(0.02, fuselageR * Math.pow(Math.sin(t * Math.PI * 0.5), 0.72));
    nosePts.push(new THREE.Vector2(r, y));
  }
  const noseLatheGeo = new THREE.LatheGeometry(nosePts, 36);
  noseLatheGeo.rotateZ(-Math.PI / 2);
  // Store pristine rest vertex positions for deterministic ductile plastic crumpling!
  const nosePosAttr = noseLatheGeo.attributes.position as THREE.BufferAttribute;
  const noseRestPositions = new Float32Array(nosePosAttr.array.length);
  noseRestPositions.set(nosePosAttr.array as Float32Array);

  const deformableNoseMat = new THREE.MeshStandardMaterial({
    color: '#d4dce6',
    roughness: 0.34,
    metalness: 0.42,
  });
  const noseShell = new THREE.Mesh(noseLatheGeo, deformableNoseMat);
  noseShell.position.set(9.18, fuselageY - 0.06, 0);
  noseShell.castShadow = true;
  noseShell.receiveShadow = true;
  intactNoseGroup.add(noseShell);

  // Deformable dark weather radar radome tip cap
  const radomeCap = new THREE.Mesh(new THREE.SphereGeometry(0.62, 20, 14), darkMetalMat);
  radomeCap.scale.set(1.35, 0.9, 0.9);
  radomeCap.position.set(14.35, fuselageY - 0.08, 0);
  intactNoseGroup.add(radomeCap);

  // Iconic 747 upper-deck wrap-around cockpit brow & windshield
  const cockpitBrow = new THREE.Mesh(new THREE.SphereGeometry(1.16, 24, 16), satinWhiteMat);
  cockpitBrow.scale.set(1.65, 0.82, 0.96);
  cockpitBrow.position.set(8.85, fuselageY + 1.22, 0);
  intactNoseGroup.add(cockpitBrow);

  const windshield = new THREE.Mesh(
    new THREE.CylinderGeometry(1.06, 1.24, 0.56, 24, 1, true, -Math.PI * 0.36, Math.PI * 0.72),
    cockpitGlassMat
  );
  windshield.rotation.y = Math.PI / 2;
  windshield.rotation.z = -0.34;
  windshield.position.set(9.55, fuselageY + 1.4, 0);
  intactNoseGroup.add(windshield);

  // 3D Cockpit Interior (mounted cleanly at x=10.85 ahead of opaque brow so Cockpit POV has 100% clear view!)
  const cockpitInterior = new THREE.Group();
  cockpitInterior.position.set(10.85, fuselageY + 1.38, 0);
  const dashMat = new THREE.MeshStandardMaterial({ color: '#141921', roughness: 0.75, metalness: 0.25 });
  const gaugeMat = new THREE.MeshBasicMaterial({ color: '#ff9b38' });
  const cyanGaugeMat = new THREE.MeshBasicMaterial({ color: '#38bdf8' });

  const glareshield = new THREE.Mesh(new THREE.BoxGeometry(0.65, 0.1, 1.85), dashMat);
  glareshield.position.set(0.55, -0.05, 0);
  cockpitInterior.add(glareshield);

  const consolePanel = new THREE.Mesh(new THREE.BoxGeometry(0.45, 0.28, 1.75), dashMat);
  consolePanel.position.set(0.42, -0.22, 0);
  consolePanel.rotation.z = 0.28;
  cockpitInterior.add(consolePanel);

  // Glowing cockpit flight displays & warning annunciators
  for (let i = -3; i <= 3; i++) {
    const scr = new THREE.Mesh(
      new THREE.PlaneGeometry(0.14, 0.1),
      i === 0 ? gaugeMat : cyanGaugeMat
    );
    scr.rotation.y = -Math.PI / 2;
    scr.position.set(0.18, -0.14, i * 0.22);
    cockpitInterior.add(scr);
  }

  // Windshield center mullion & overhead brow frame (classic Tenet cockpit POV framing!)
  const centerPillar = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.78, 0.06), dashMat);
  centerPillar.position.set(0.88, 0.34, 0);
  centerPillar.rotation.z = 0.32;
  cockpitInterior.add(centerPillar);

  const overheadPanel = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.1, 1.85), dashMat);
  overheadPanel.position.set(0.32, 0.74, 0);
  cockpitInterior.add(overheadPanel);

  root.add(cockpitInterior);
  root.add(intactNoseGroup);

  // 5. Pre-Fractured Nose Cone & Forward Cockpit Assembly (x = +9.2 to +14.8)
  // Built as 28 THIN, CURVED, JAGGED aluminum skin sheets & bent structural plates (no blocky voxels!)
  const noseChunks: NoseChunkSpec[] = [];
  const noseRings = [
    { x0: 9.2, x1: 10.65, r0: 1.92, r1: 1.72, segs: 8, yOff: 0.05, hasCockpit: true },
    { x0: 10.65, x1: 12.15, r0: 1.72, r1: 1.32, segs: 8, yOff: -0.12, hasCockpit: false },
    { x0: 12.15, x1: 13.55, r0: 1.32, r1: 0.78, segs: 6, yOff: -0.32, hasCockpit: false },
    { x0: 13.55, x1: 14.75, r0: 0.78, r1: 0.18, segs: 4, yOff: -0.46, hasCockpit: false },
  ];

  const scorchedSheetMat = new THREE.MeshStandardMaterial({
    color: '#c8d2de',
    roughness: 0.34,
    metalness: 0.58,
    side: THREE.DoubleSide,
  });

  /** Builds a thin, curved, jagged-edge torn aircraft aluminum sheet */
  const buildTornHullSheet = (
    length: number,
    arcWidth: number,
    curvatureRadius: number,
    seed: number
  ): THREE.BufferGeometry => {
    const geo = new THREE.PlaneGeometry(length, arcWidth, 4, 4);
    const pos = geo.attributes.position as THREE.BufferAttribute;
    for (let i = 0; i < pos.count; i++) {
      let x = pos.getX(i);
      let y = pos.getY(i);
      // Curve along fuselage circumference
      const theta = y / Math.max(0.6, curvatureRadius);
      const zCurve = Math.cos(theta) * curvatureRadius - curvatureRadius;
      const yCurve = Math.sin(theta) * curvatureRadius;

      // Irregular jagged torn edges + crumpled sheet metal denting
      const isEdge = Math.abs(x) > length * 0.42 || Math.abs(y) > arcWidth * 0.42;
      const n1 = Math.sin(i * 17.3 + seed * 9.1);
      const n2 = Math.cos(i * 29.7 + seed * 5.3);
      if (isEdge) {
        x += n1 * length * 0.16;
        y += n2 * arcWidth * 0.14;
      }
      const dent = n1 * n2 * 0.08;
      pos.setXYZ(i, x, zCurve + dent, yCurve);
    }
    geo.computeVertexNormals();
    return geo;
  };

  let chunkIdx = 0;
  for (let rIdx = 0; rIdx < noseRings.length; rIdx++) {
    const ringSpec = noseRings[rIdx];
    const len = ringSpec.x1 - ringSpec.x0;
    const midX = (ringSpec.x0 + ringSpec.x1) * 0.5;
    const avgR = (ringSpec.r0 + ringSpec.r1) * 0.5;

    for (let s = 0; s < ringSpec.segs; s++) {
      const a0 = (s / ringSpec.segs) * Math.PI * 2;
      const a1 = ((s + 1) / ringSpec.segs) * Math.PI * 2;
      const aMid = (a0 + a1) * 0.5;
      const arcW = Math.max(0.38, (2 * Math.PI * avgR) / ringSpec.segs * 0.94);

      const geo = buildTornHullSheet(len * 0.96, arcW, avgR, chunkIdx + 1);

      let mat: THREE.Material = scorchedSheetMat;
      const sinA = Math.sin(aMid);
      if (rIdx === 3) {
        mat = darkMetalMat;
      } else if (ringSpec.hasCockpit && sinA > 0.45) {
        mat = cockpitGlassMat;
      } else if (sinA < -0.35) {
        mat = wingMat;
      }

      const mesh = new THREE.Mesh(geo, mat);
      mesh.castShadow = true;
      mesh.receiveShadow = true;

      const py = fuselageY + ringSpec.yOff + Math.sin(aMid) * avgR;
      const pz = Math.cos(aMid) * avgR;

      const slopeAngle = Math.atan2(ringSpec.r0 - ringSpec.r1, len);
      const localQuat = new THREE.Quaternion();
      const euler = new THREE.Euler(aMid - Math.PI / 2, 0, -slopeAngle * Math.sin(aMid), 'XYZ');
      localQuat.setFromEuler(euler);
      mesh.quaternion.copy(localQuat);

      const localOffset = new THREE.Vector3(midX, py, pz);
      mesh.position.copy(localOffset);

      const radialDir = new THREE.Vector3(
        0.35 + rIdx * 0.15,
        Math.sin(aMid) * 0.85 + 0.15,
        Math.cos(aMid) * 0.95
      ).normalize();

      noseChunks.push({
        id: `nose_${chunkIdx++}`,
        mesh,
        localOffset,
        halfExtents: [len * 0.42, 0.06, arcW * 0.42],
        mass: 32 + (3 - rIdx) * 14,
        radialDir,
      });
    }
  }

  // Add bent curved cockpit crown panel
  const crownGeo = buildTornHullSheet(2.1, 1.85, 1.35, 99);
  const crownMesh = new THREE.Mesh(crownGeo, cockpitGlassMat);
  crownMesh.castShadow = true;
  const crownOffset = new THREE.Vector3(9.85, fuselageY + 1.65, 0);
  crownMesh.position.copy(crownOffset);
  crownMesh.rotation.z = -0.32;
  noseChunks.push({
    id: `nose_${chunkIdx++}`,
    mesh: crownMesh,
    localOffset: crownOffset,
    halfExtents: [0.95, 0.08, 0.85],
    mass: 60,
    radialDir: new THREE.Vector3(0.45, 0.85, 0.12).normalize(),
  });

  // 6. Swept Main Wings (Starboard + Port) with Winglets & Flap Track Fairings
  const buildWing = (side: 1 | -1) => {
    const wingGroup = new THREE.Group();
    const shape = new THREE.Shape();
    // 2D planform in (x = chordwise, y = spanwise)
    shape.moveTo(4.2, 0);
    shape.lineTo(-2.6, 0);
    shape.lineTo(-9.2, 16.5);
    shape.lineTo(-7.2, 16.5);
    shape.closePath();

    const extrude = new THREE.ExtrudeGeometry(shape, {
      depth: 0.42,
      bevelEnabled: true,
      bevelThickness: 0.08,
      bevelSize: 0.08,
      bevelSegments: 2,
    });
    extrude.rotateX(side === 1 ? Math.PI / 2 : -Math.PI / 2);
    const wingMesh = new THREE.Mesh(extrude, wingMat);
    wingMesh.position.set(0.4, fuselageY - 0.65, side * 1.45);
    // Gentle dihedral upward tilt
    wingMesh.rotation.x = side * -0.06;
    wingMesh.castShadow = true;
    wingMesh.receiveShadow = true;
    wingGroup.add(wingMesh);

    // Sleek swept 747-400 blended winglet
    const winglet = new THREE.Mesh(new THREE.BoxGeometry(1.2, 1.35, 0.1), navyTailMat);
    winglet.position.set(-7.8, fuselageY + 0.75, side * 17.85);
    winglet.rotation.x = side * 0.28;
    winglet.rotation.z = 0.42;
    winglet.castShadow = true;
    wingGroup.add(winglet);

    // Wingtip Nav Light (Green starboard, Red port)
    const navColor = side === 1 ? '#22ff66' : '#ff2a2a';
    const navBulb = new THREE.Mesh(
      new THREE.SphereGeometry(0.14, 10, 10),
      new THREE.MeshBasicMaterial({ color: navColor })
    );
    navBulb.position.set(-7.1, fuselageY + 0.45, side * 17.95);
    wingGroup.add(navBulb);

    // Flap track fairings under wing
    for (let f = 0; f < 3; f++) {
      const span = 5.0 + f * 3.8;
      const fairing = new THREE.Mesh(new THREE.CapsuleGeometry(0.16, 1.6, 6, 10), satinWhiteMat);
      fairing.rotation.z = Math.PI / 2;
      fairing.position.set(-1.8 - f * 1.65, fuselageY - 0.85 + f * 0.2, side * span);
      wingGroup.add(fairing);
    }

    return wingGroup;
  };
  const starboardWing = buildWing(1);
  const portWing = buildWing(-1);
  root.add(starboardWing);
  root.add(portWing);

  // 7. Four Underwing Turbofan Engines with Spinning Fan Blades
  const fanRotors: THREE.Object3D[] = [];
  const enginePositions: Array<[number, number, number]> = [
    [1.4, fuselageY - 1.55, 6.2],
    [1.4, fuselageY - 1.55, -6.2],
    [-1.8, fuselageY - 1.25, 11.4],
    [-1.8, fuselageY - 1.25, -11.4],
  ];

  for (const [ex, ey, ez] of enginePositions) {
    const eng = new THREE.Group();
    eng.position.set(ex, ey, ez);

    // Outer nacelle cowling
    const nacelle = new THREE.Mesh(
      new THREE.CylinderGeometry(0.86, 0.78, 3.1, 24, 1, true),
      satinWhiteMat
    );
    nacelle.rotation.z = Math.PI / 2;
    nacelle.castShadow = true;
    eng.add(nacelle);

    // Polished chrome intake lip ring
    const lip = new THREE.Mesh(new THREE.TorusGeometry(0.84, 0.09, 10, 24), chromeMat);
    lip.rotation.y = Math.PI / 2;
    lip.position.x = 1.52;
    eng.add(lip);

    // Dark interior intake barrel
    const barrel = new THREE.Mesh(
      new THREE.CylinderGeometry(0.77, 0.72, 2.9, 20),
      darkMetalMat
    );
    barrel.rotation.z = Math.PI / 2;
    eng.add(barrel);

    // Exhaust core cone
    const core = new THREE.Mesh(new THREE.ConeGeometry(0.55, 1.4, 18), darkMetalMat);
    core.rotation.z = Math.PI / 2;
    core.position.x = -1.9;
    eng.add(core);

    // Spinning turbofan rotor + blades
    const rotor = new THREE.Group();
    rotor.position.x = 1.15;
    const spinner = new THREE.Mesh(new THREE.ConeGeometry(0.24, 0.55, 14), chromeMat);
    spinner.rotation.z = -Math.PI / 2;
    rotor.add(spinner);
    for (let b = 0; b < 14; b++) {
      const blade = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.68, 0.16), darkMetalMat);
      const ang = (b / 14) * Math.PI * 2;
      blade.position.set(0, Math.cos(ang) * 0.42, Math.sin(ang) * 0.42);
      blade.rotation.x = ang;
      blade.rotation.y = 0.35;
      rotor.add(blade);
    }
    eng.add(rotor);
    fanRotors.push(rotor);

    // Pylon connecting nacelle to wing
    const pylon = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.95, 0.24), wingMat);
    pylon.position.set(-0.35, 0.72, 0);
    eng.add(pylon);

    root.add(eng);
  }

  // 8. Vertical Tail Fin & Horizontal Stabilizers
  const vFinShape = new THREE.Shape();
  vFinShape.moveTo(0, 0);
  vFinShape.lineTo(-4.8, 0);
  vFinShape.lineTo(-7.8, 6.9);
  vFinShape.lineTo(-5.5, 6.9);
  vFinShape.closePath();

  const vFinGeo = new THREE.ExtrudeGeometry(vFinShape, {
    depth: 0.34,
    bevelEnabled: true,
    bevelThickness: 0.06,
    bevelSize: 0.06,
    bevelSegments: 2,
  });
  vFinGeo.translate(0, 0, -0.17);
  const vFin = new THREE.Mesh(vFinGeo, navyTailMat);
  vFin.position.set(-10.2, fuselageY + 1.65, 0);
  vFin.castShadow = true;
  root.add(vFin);

  // Amber stripe accent on tail fin
  const tailAccent = new THREE.Mesh(
    new THREE.BoxGeometry(1.1, 4.4, 0.48),
    new THREE.MeshStandardMaterial({ color: '#d99124', roughness: 0.35, metalness: 0.25 })
  );
  tailAccent.position.set(-14.2, fuselageY + 5.1, 0);
  tailAccent.rotation.z = -0.45;
  root.add(tailAccent);

  // Horizontal stabilizers
  for (const side of [-1, 1] as const) {
    const hShape = new THREE.Shape();
    hShape.moveTo(0, 0);
    hShape.lineTo(-2.8, 0);
    hShape.lineTo(-5.6, 6.4);
    hShape.lineTo(-4.1, 6.4);
    hShape.closePath();

    const hGeo = new THREE.ExtrudeGeometry(hShape, {
      depth: 0.22,
      bevelEnabled: true,
      bevelThickness: 0.04,
      bevelSize: 0.04,
    });
    hGeo.rotateX(side === 1 ? Math.PI / 2 : -Math.PI / 2);
    const hStab = new THREE.Mesh(hGeo, wingMat);
    hStab.position.set(-12.2, fuselageY + 0.95, side * 0.55);
    hStab.castShadow = true;
    root.add(hStab);
  }

  // 9. Multi-wheel Landing Gear (Nose + Main Wing/Body Bogies touching y = 0)
  const buildGearBogie = (x: number, z: number, wheelCount: number) => {
    const g = new THREE.Group();
    g.position.set(x, 0, z);
    const strut = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.12, 1.8, 12), chromeMat);
    strut.position.y = 1.15;
    g.add(strut);

    const axle = new THREE.Mesh(new THREE.BoxGeometry(wheelCount > 2 ? 1.1 : 0.25, 0.16, 0.85), darkMetalMat);
    axle.position.y = 0.45;
    g.add(axle);

    const wheelGeo = new THREE.CylinderGeometry(0.45, 0.45, 0.26, 18);
    wheelGeo.rotateX(Math.PI / 2);
    const xOffsets = wheelCount > 2 ? [-0.42, 0.42] : [0];
    for (const wx of xOffsets) {
      for (const wz of [-0.36, 0.36]) {
        const wheel = new THREE.Mesh(wheelGeo, tireMat);
        wheel.position.set(wx, 0.45, wz);
        wheel.castShadow = true;
        g.add(wheel);
      }
    }
    root.add(g);
  };
  buildGearBogie(8.4, 0, 2); // Nose gear
  buildGearBogie(-1.2, 2.7, 4); // Right main bogie
  buildGearBogie(-1.2, -2.7, 4); // Left main bogie

  // 10. Anti-Collision Red Strobe Beacons + Bright Landing Lights + Volumetric Light Cones
  const beacons: THREE.Mesh[] = [];
  const beaconMat = new THREE.MeshBasicMaterial({ color: '#ff2222' });
  const topBeacon = new THREE.Mesh(new THREE.SphereGeometry(0.18, 12, 12), beaconMat.clone());
  topBeacon.position.set(4.5, fuselageY + 2.48, 0);
  root.add(topBeacon);
  beacons.push(topBeacon);

  const bellyBeacon = new THREE.Mesh(new THREE.SphereGeometry(0.16, 12, 12), beaconMat.clone());
  bellyBeacon.position.set(-2.0, fuselageY - 1.98, 0);
  root.add(bellyBeacon);
  beacons.push(bellyBeacon);

  // Twin Wing-Root Landing Lights with Soft-Fading Volumetric Shader Cones
  const landingLightTargets: THREE.Object3D[] = [];
  const coneMat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    side: THREE.DoubleSide,
    uniforms: {
      uColor: { value: new THREE.Color('#cce4ff') },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      varying vec3 vNormal;
      varying vec3 vViewDir;
      void main() {
        vUv = uv;
        vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
        vNormal = normalize(normalMatrix * normal);
        vViewDir = normalize(-mvPos.xyz);
        gl_Position = projectionMatrix * mvPos;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uColor;
      varying vec2 vUv;
      varying vec3 vNormal;
      varying vec3 vViewDir;
      void main() {
        // Soft fresnel edge fade + longitudinal falloff so there are zero hard triangle edges!
        float edge = pow(abs(dot(vNormal, vViewDir)), 1.8);
        float along = smoothstep(0.0, 0.85, vUv.y) * smoothstep(1.0, 0.82, vUv.y);
        float alpha = edge * along * 0.065;
        gl_FragColor = vec4(uColor, alpha);
      }
    `,
  });

  for (const side of [-1, 1]) {
    const bulb = new THREE.Mesh(
      new THREE.SphereGeometry(0.22, 12, 12),
      new THREE.MeshBasicMaterial({ color: '#eef6ff' })
    );
    bulb.position.set(4.2, fuselageY - 0.65, side * 2.55);
    root.add(bulb);

    const spot = new THREE.SpotLight('#d8ecff', 52, 46, Math.PI / 6.5, 0.75, 1.65);
    spot.position.set(4.3, fuselageY - 0.65, side * 2.55);
    const target = new THREE.Object3D();
    target.position.set(28, 1.5, side * 2.0);
    root.add(target);
    spot.target = target;
    root.add(spot);
    landingLightTargets.push(target);

    // Soft volumetric beam cone
    const coneGeo = new THREE.ConeGeometry(3.2, 18, 24, 1, true);
    coneGeo.translate(0, -9, 0);
    coneGeo.rotateZ(Math.PI / 2);
    const cone = new THREE.Mesh(coneGeo, coneMat);
    cone.position.set(4.4, fuselageY - 0.65, side * 2.55);
    cone.rotation.z = -0.05;
    root.add(cone);
  }

  /**
   * Real-time ductile plastic metal deformation:
   * - Nose cone compresses, wrinkles, and buckles inward with metallic folds & scorching
   * - Port wing bends backward slightly under colossal hangar-wall shear load!
   */
  const applyPlasticDeformation = (noseCrush: number, wingBend: number) => {
    const c = THREE.MathUtils.clamp(noseCrush, 0, 1);
    const wb = THREE.MathUtils.clamp(wingBend, 0, 1);

    // 1. Plastic axial compression + radial buckling wrinkles on the nose aluminum skin
    for (let i = 0; i < nosePosAttr.count; i++) {
      const rx = noseRestPositions[i * 3];
      const ry = noseRestPositions[i * 3 + 1];
      const rz = noseRestPositions[i * 3 + 2];

      // Only crumple forward portion (rx > 0.8) progressively from nose tip backward
      const tipFactor = THREE.MathUtils.smoothstep(rx, 0.8, 5.65);
      const ang = Math.atan2(rz, ry);

      // Accordion-style metallic buckling waves + asymmetric denting
      const buckle =
        Math.sin(rx * 4.8 + ang * 2.0) * 0.16 +
        Math.cos(ang * 5.0 - rx * 3.1) * 0.11;

      // Compress X inward (crushing the nose ~1.65m flat into the steel trusses!)
      const nx = rx - c * tipFactor * 1.65 + c * tipFactor * buckle * 0.35;
      // Flare & wrinkle radially outward where metal folds
      const radialFlare = 1.0 + c * tipFactor * (0.14 + buckle * 0.55);
      const ny = ry * radialFlare - c * tipFactor * 0.24;
      const nz = rz * radialFlare;

      nosePosAttr.setXYZ(i, nx, ny, nz);
    }
    nosePosAttr.needsUpdate = true;
    noseLatheGeo.computeVertexNormals();

    // Crush radome cap backward & flatten it into the nose cone
    radomeCap.position.set(14.35 - c * 1.78, fuselageY - 0.08 - c * 0.22, c * 0.12);
    radomeCap.scale.set(1.35 * (1 - c * 0.58), 0.9 * (1 + c * 0.22), 0.9 * (1 + c * 0.22));

    // Darken/scorch crumpled nose aluminum slightly as it burns
    deformableNoseMat.color.setRGB(
      0.83 - c * 0.36,
      0.86 - c * 0.42,
      0.90 - c * 0.48
    );

    // 2. Port wing & inboard nacelle bend/twist plastically as they shear through the hangar wall!
    portWing.rotation.y = wb * 0.095;
    portWing.rotation.z = -wb * 0.045;
  };

  // Scale entire 747 to TRUE REAL-WORLD BOEING 747-400 DIMENSIONS (~60m long, ~62m wingspan, ~19m tail height!)
  // Local geometry is built at 32m length; scaling by 1.85 gives exact authentic 747 jumbo jet proportions!
  root.scale.setScalar(1.85);

  return {
    root,
    intactNoseGroup,
    noseChunks,
    fanRotors,
    beacons,
    landingLightTargets,
    exposedBulkhead,
    applyPlasticDeformation,
  };
}
