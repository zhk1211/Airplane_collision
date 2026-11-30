import * as THREE from 'three';

function makeCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d')!;
  return [c, ctx];
}

/** Deterministic pseudo-random helper for consistent procedural textures */
function hash2(x: number, y: number): number {
  const n = Math.sin(x * 127.1 + y * 311.7) * 43758.5453123;
  return n - Math.floor(n);
}

export interface PBRTextureSet {
  map: THREE.CanvasTexture;
  bumpMap: THREE.CanvasTexture;
  roughnessMap: THREE.CanvasTexture;
  emissiveMap?: THREE.CanvasTexture;
}

export function createAircraftTextures(): PBRTextureSet {
  // Note: Three.js CylinderGeometry maps U around circumference (0..1) and V along length (0..1).
  // After rotateZ(-PI/2), V runs along fuselage length (+X), so we draw the livery rotated 90°
  // by drawing on a standard (length=X, circ=Y) canvas and rotating it cleanly into (U=circ, V=length)!
  const L = 1024; // length axis
  const C = 1024; // circumference axis

  const [cMap, ctxMap] = makeCanvas(C, L);
  const [cBump, ctxBump] = makeCanvas(C, L);
  const [cRough, ctxRough] = makeCanvas(C, L);
  const [cEmis, ctxEmis] = makeCanvas(C, L);

  // Helper: draw horizontal fuselage design (x = 0..L along length, y = 0..C around circumference)
  // On a CylinderGeometry rotated -PI/2 around Z:
  //   u = 0.25 -> top (+Y), u = 0.0 / 1.0 -> port (-Z), u = 0.5 -> starboard (+Z), u = 0.75 -> belly (-Y)
  // Let's draw directly in (u = x in 0..C, v = y in 0..L) where y=0 is forward nose join, y=L is aft tail!

  // Base metallic aluminum-white fuselage with darker metallic belly around u = 0.75
  for (let uPx = 0; uPx < C; uPx++) {
    const u = uPx / C;
    // Distance from belly center (u = 0.75)
    const bellyDist = Math.abs(((u - 0.75 + 1.5) % 1.0) - 0.5);
    const isBelly = bellyDist < 0.20;
    const isCheatline = Math.abs(bellyDist - 0.205) < 0.016;
    const isGoldStripe = Math.abs(bellyDist - 0.186) < 0.006;

    if (isGoldStripe) {
      ctxMap.fillStyle = '#c88b26';
      ctxRough.fillStyle = '#484848';
    } else if (isCheatline) {
      ctxMap.fillStyle = '#182436';
      ctxRough.fillStyle = '#404040';
    } else if (isBelly) {
      ctxMap.fillStyle = '#7b8796';
      ctxRough.fillStyle = '#343434';
    } else {
      ctxMap.fillStyle = '#d4dce6';
      ctxRough.fillStyle = '#525252';
    }
    ctxMap.fillRect(uPx, 0, 1, L);
    ctxRough.fillRect(uPx, 0, 1, L);
  }

  ctxBump.fillStyle = '#808080';
  ctxBump.fillRect(0, 0, C, L);
  ctxEmis.fillStyle = '#000000';
  ctxEmis.fillRect(0, 0, C, L);

  // Fuselage panel seams (circumferential rings along y, longitudinal stringers along x)
  ctxMap.strokeStyle = 'rgba(25, 34, 48, 0.22)';
  ctxMap.lineWidth = 1.5;
  ctxBump.strokeStyle = '#555555';
  ctxBump.lineWidth = 1.5;

  for (let y = 0; y < L; y += 36) {
    ctxMap.beginPath();
    ctxMap.moveTo(0, y);
    ctxMap.lineTo(C, y);
    ctxMap.stroke();
    ctxBump.beginPath();
    ctxBump.moveTo(0, y);
    ctxBump.lineTo(C, y);
    ctxBump.stroke();
  }
  for (let x = 0; x < C; x += 64) {
    ctxMap.beginPath();
    ctxMap.moveTo(x, 0);
    ctxMap.lineTo(x, L);
    ctxMap.stroke();
  }

  // Draw HORIZONTAL passenger windows + NORSKFREIGHT + LN-WTJK along BOTH sides of the fuselage!
  // Port side is centered near u = 0.02 / 0.98 (actually u = 0.0), Starboard near u = 0.50
  const drawSideDetails = (sideCenterU: number, flipText: boolean) => {
    const winU = Math.floor(((sideCenterU + (flipText ? -0.055 : 0.055) + 1) % 1) * C);
    for (let i = 0; i < 40; i++) {
      const y = 75 + i * 21;
      if (y > L - 80) break;
      if (i === 9 || i === 22 || i === 33) {
        // Cabin door outline
        ctxMap.strokeStyle = 'rgba(20, 28, 40, 0.6)';
        ctxMap.lineWidth = 2;
        ctxMap.strokeRect(winU - 14, y - 4, 34, 18);
        continue;
      }
      ctxMap.fillStyle = '#0c131f';
      ctxMap.fillRect(winU - 6, y, 12, 9);

      if (hash2(i, 7) > 0.28) {
        const b = Math.floor(155 + hash2(i, 19) * 90);
        ctxEmis.fillStyle = `rgb(${b}, ${Math.floor(b * 0.72)}, ${Math.floor(b * 0.34)})`;
        ctxEmis.fillRect(winU - 5, y + 1, 10, 7);
      }
    }

    // Side lettering running cleanly HORIZONTALLY along the fuselage length!
    const textU = Math.floor(((sideCenterU + (flipText ? -0.105 : 0.105) + 1) % 1) * C);
    ctxMap.save();
    ctxMap.translate(textU, 260);
    ctxMap.rotate(flipText ? -Math.PI / 2 : Math.PI / 2);
    ctxMap.fillStyle = '#141e2e';
    ctxMap.font = '900 42px -apple-system, BlinkMacSystemFont, sans-serif';
    ctxMap.fillText('NORSKFREIGHT', -120, 0);
    ctxMap.font = 'bold 28px monospace';
    ctxMap.fillText('LN-WTJK', 390, 0);
    ctxMap.restore();
  };

  drawSideDetails(0.5, false); // Starboard side
  drawSideDetails(0.0, true);  // Port side

  const map = new THREE.CanvasTexture(cMap);
  map.colorSpace = THREE.SRGBColorSpace;
  map.anisotropy = 8;

  const bumpMap = new THREE.CanvasTexture(cBump);
  const roughnessMap = new THREE.CanvasTexture(cRough);
  const emissiveMap = new THREE.CanvasTexture(cEmis);
  emissiveMap.colorSpace = THREE.SRGBColorSpace;

  return { map, bumpMap, roughnessMap, emissiveMap };
}

export function createCorrugatedMetalTextures(): PBRTextureSet {
  const W = 512;
  const H = 512;
  const [cMap, ctxMap] = makeCanvas(W, H);
  const [cBump, ctxBump] = makeCanvas(W, H);
  const [cRough, ctxRough] = makeCanvas(W, H);

  ctxMap.fillStyle = '#475261';
  ctxMap.fillRect(0, 0, W, H);
  ctxBump.fillStyle = '#808080';
  ctxBump.fillRect(0, 0, W, H);
  ctxRough.fillStyle = '#888888';
  ctxRough.fillRect(0, 0, W, H);

  // Vertical corrugated ribs
  const ribW = 16;
  for (let x = 0; x < W; x += ribW) {
    const gMap = ctxMap.createLinearGradient(x, 0, x + ribW, 0);
    gMap.addColorStop(0.0, '#36404d');
    gMap.addColorStop(0.3, '#586577');
    gMap.addColorStop(0.55, '#4b5768');
    gMap.addColorStop(0.85, '#2f3743');
    gMap.addColorStop(1.0, '#36404d');
    ctxMap.fillStyle = gMap;
    ctxMap.fillRect(x, 0, ribW, H);

    const gBump = ctxBump.createLinearGradient(x, 0, x + ribW, 0);
    gBump.addColorStop(0.0, '#404040');
    gBump.addColorStop(0.35, '#d8d8d8');
    gBump.addColorStop(0.65, '#b0b0b0');
    gBump.addColorStop(1.0, '#404040');
    ctxBump.fillStyle = gBump;
    ctxBump.fillRect(x, 0, ribW, H);
  }

  // Horizontal structural panel joints
  for (let y = 0; y < H; y += 128) {
    ctxMap.fillStyle = 'rgba(15, 20, 28, 0.45)';
    ctxMap.fillRect(0, y, W, 3);
    ctxBump.fillStyle = '#202020';
    ctxBump.fillRect(0, y, W, 3);
  }

  // Subtle grime & rain streaks from top & splash near bottom
  const grimeGrad = ctxMap.createLinearGradient(0, H * 0.72, 0, H);
  grimeGrad.addColorStop(0, 'rgba(12, 16, 22, 0)');
  grimeGrad.addColorStop(1, 'rgba(12, 16, 22, 0.48)');
  ctxMap.fillStyle = grimeGrad;
  ctxMap.fillRect(0, H * 0.72, W, H * 0.28);

  // Subtle roughness streaks (wet vertical rain trails)
  for (let i = 0; i < 90; i++) {
    const rx = hash2(i, 3) * W;
    const rw = 2 + hash2(i, 11) * 5;
    ctxRough.fillStyle = 'rgba(30, 30, 30, 0.35)';
    ctxRough.fillRect(rx, 0, rw, H);
  }

  const map = new THREE.CanvasTexture(cMap);
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(4, 2);
  map.colorSpace = THREE.SRGBColorSpace;
  map.anisotropy = 8;

  const bumpMap = new THREE.CanvasTexture(cBump);
  bumpMap.wrapS = bumpMap.wrapT = THREE.RepeatWrapping;
  bumpMap.repeat.set(4, 2);

  const roughnessMap = new THREE.CanvasTexture(cRough);
  roughnessMap.wrapS = roughnessMap.wrapT = THREE.RepeatWrapping;
  roughnessMap.repeat.set(4, 2);

  return { map, bumpMap, roughnessMap };
}

export function createWetTarmacTextures(): PBRTextureSet {
  const W = 1024;
  const H = 1024;
  const [cMap, ctxMap] = makeCanvas(W, H);
  const [cBump, ctxBump] = makeCanvas(W, H);
  const [cRough, ctxRough] = makeCanvas(W, H);

  // Dark wet concrete/asphalt base
  ctxMap.fillStyle = '#181e26';
  ctxMap.fillRect(0, 0, W, H);
  ctxBump.fillStyle = '#808080';
  ctxBump.fillRect(0, 0, W, H);
  // Low roughness = glossy wet puddles, higher = damp concrete
  ctxRough.fillStyle = '#525252';
  ctxRough.fillRect(0, 0, W, H);

  // Asphalt micro-grain & aggregate
  for (let i = 0; i < 18000; i++) {
    const x = hash2(i, 1.3) * W;
    const y = hash2(i, 2.7) * H;
    const v = Math.floor(18 + hash2(i, 5.1) * 26);
    ctxMap.fillStyle = `rgb(${v}, ${v + 4}, ${v + 9})`;
    ctxMap.fillRect(x, y, 2, 2);

    const bv = Math.floor(95 + hash2(i, 9.2) * 65);
    ctxBump.fillStyle = `rgb(${bv},${bv},${bv})`;
    ctxBump.fillRect(x, y, 2, 2);
  }

  // Large organic glossy puddle patches in roughnessMap (dark = mirror smooth)
  for (let i = 0; i < 42; i++) {
    const px = hash2(i, 13.7) * W;
    const py = hash2(i, 29.1) * H;
    const rx = 55 + hash2(i, 41.3) * 165;
    const ry = 35 + hash2(i, 53.9) * 115;

    const g = ctxRough.createRadialGradient(px, py, 6, px, py, rx);
    g.addColorStop(0.0, 'rgba(10, 10, 10, 0.92)');
    g.addColorStop(0.65, 'rgba(20, 20, 20, 0.72)');
    g.addColorStop(1.0, 'rgba(82, 82, 82, 0.0)');
    ctxRough.save();
    ctxRough.translate(px, py);
    ctxRough.scale(1, ry / rx);
    ctxRough.translate(-px, -py);
    ctxRough.fillStyle = g;
    ctxRough.beginPath();
    ctxRough.arc(px, py, rx, 0, Math.PI * 2);
    ctxRough.fill();
    ctxRough.restore();

    // Puddles are slightly darker on albedo
    const gd = ctxMap.createRadialGradient(px, py, 6, px, py, rx);
    gd.addColorStop(0.0, 'rgba(6, 9, 14, 0.42)');
    gd.addColorStop(1.0, 'rgba(6, 9, 14, 0.0)');
    ctxMap.fillStyle = gd;
    ctxMap.beginPath();
    ctxMap.arc(px, py, rx, 0, Math.PI * 2);
    ctxMap.fill();
  }

  // Concrete apron expansion joints
  ctxMap.strokeStyle = 'rgba(7, 10, 15, 0.65)';
  ctxMap.lineWidth = 3;
  ctxBump.strokeStyle = '#262626';
  ctxBump.lineWidth = 3;
  for (let k = 0; k < W; k += 128) {
    ctxMap.beginPath();
    ctxMap.moveTo(k, 0);
    ctxMap.lineTo(k, H);
    ctxMap.stroke();
    ctxMap.beginPath();
    ctxMap.moveTo(0, k);
    ctxMap.lineTo(W, k);
    ctxMap.stroke();

    ctxBump.beginPath();
    ctxBump.moveTo(k, 0);
    ctxBump.lineTo(k, H);
    ctxBump.stroke();
    ctxBump.beginPath();
    ctxBump.moveTo(0, k);
    ctxBump.lineTo(W, k);
    ctxBump.stroke();
  }

  const map = new THREE.CanvasTexture(cMap);
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(8, 8);
  map.colorSpace = THREE.SRGBColorSpace;
  map.anisotropy = 8;

  const bumpMap = new THREE.CanvasTexture(cBump);
  bumpMap.wrapS = bumpMap.wrapT = THREE.RepeatWrapping;
  bumpMap.repeat.set(8, 8);

  const roughnessMap = new THREE.CanvasTexture(cRough);
  roughnessMap.wrapS = roughnessMap.wrapT = THREE.RepeatWrapping;
  roughnessMap.repeat.set(8, 8);

  return { map, bumpMap, roughnessMap };
}

export function createSignageTexture(): THREE.CanvasTexture {
  const [c, ctx] = makeCanvas(1024, 160);
  ctx.fillStyle = '#0d1520';
  ctx.fillRect(0, 0, 1024, 160);

  // Top & bottom amber hazard accent bar
  ctx.fillStyle = '#e59a28';
  ctx.fillRect(0, 0, 1024, 8);
  ctx.fillRect(0, 152, 1024, 8);

  // Subtle industrial grid
  ctx.strokeStyle = 'rgba(130, 175, 220, 0.14)';
  ctx.lineWidth = 2;
  ctx.strokeRect(14, 18, 996, 124);

  // Glowing white/cyan text
  ctx.fillStyle = '#eaf4ff';
  ctx.font = '700 58px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
  ctx.textBaseline = 'middle';
  ctx.fillText('OSLO FREEPORT', 48, 82);

  ctx.fillStyle = '#f59e0b';
  ctx.font = '700 46px monospace';
  ctx.fillText('//  HANGAR 04', 560, 82);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}
