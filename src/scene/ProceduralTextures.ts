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
  const W = 1024;
  const H = 512;

  const [cMap, ctxMap] = makeCanvas(W, H);
  const [cBump, ctxBump] = makeCanvas(W, H);
  const [cRough, ctxRough] = makeCanvas(W, H);
  const [cEmis, ctxEmis] = makeCanvas(W, H);

  // Base satin white upper fuselage + brushed metallic silver lower belly
  const grad = ctxMap.createLinearGradient(0, 0, 0, H);
  grad.addColorStop(0.0, '#d9e0e8');
  grad.addColorStop(0.45, '#cfd8e3');
  grad.addColorStop(0.58, '#8d99a8');
  grad.addColorStop(0.75, '#687382');
  grad.addColorStop(1.0, '#4f5866');
  ctxMap.fillStyle = grad;
  ctxMap.fillRect(0, 0, W, H);

  // Roughness: glossy painted upper, metallic brushed belly
  ctxRough.fillStyle = '#5a5a5a';
  ctxRough.fillRect(0, 0, W, H * 0.56);
  ctxRough.fillStyle = '#383838';
  ctxRough.fillRect(0, H * 0.56, W, H * 0.44);

  // Neutral bump
  ctxBump.fillStyle = '#808080';
  ctxBump.fillRect(0, 0, W, H);

  // Black emissive base
  ctxEmis.fillStyle = '#000000';
  ctxEmis.fillRect(0, 0, W, H);

  // Sleek Tenet-inspired Nordic Cargo / Freeport navy + gold cheatline
  ctxMap.fillStyle = '#15253d';
  ctxMap.fillRect(0, H * 0.49, W, H * 0.055);
  ctxMap.fillStyle = '#c98a2c';
  ctxMap.fillRect(0, H * 0.545, W, H * 0.018);

  // Fuselage panel seams & subtle weathering
  ctxMap.strokeStyle = 'rgba(30, 40, 55, 0.22)';
  ctxMap.lineWidth = 1.2;
  ctxBump.strokeStyle = '#555555';
  ctxBump.lineWidth = 1.5;

  for (let x = 0; x < W; x += 32) {
    ctxMap.beginPath();
    ctxMap.moveTo(x, 0);
    ctxMap.lineTo(x, H);
    ctxMap.stroke();

    ctxBump.beginPath();
    ctxBump.moveTo(x, 0);
    ctxBump.lineTo(x, H);
    ctxBump.stroke();
  }
  for (let y = 0; y < H; y += 48) {
    ctxMap.beginPath();
    ctxMap.moveTo(0, y);
    ctxMap.lineTo(W, y);
    ctxMap.stroke();

    ctxBump.beginPath();
    ctxBump.moveTo(0, y);
    ctxBump.lineTo(W, y);
    ctxBump.stroke();
  }

  // Passenger cabin windows (both sides mapped along cylinder UV)
  const winY = H * 0.40;
  for (let i = 0; i < 42; i++) {
    const x = 110 + i * 19;
    if (x > W - 110) break;
    // Skip door gaps
    if (i === 9 || i === 22 || i === 34) {
      // Door outline
      ctxMap.strokeStyle = 'rgba(20,25,35,0.55)';
      ctxMap.lineWidth = 2;
      ctxMap.strokeRect(x - 3, winY - 14, 15, 44);
      continue;
    }
    ctxMap.fillStyle = '#0f1724';
    ctxMap.beginPath();
    ctxMap.roundRect(x, winY, 9, 14, 4);
    ctxMap.fill();

    // Warm dim cabin glow in ~65% of windows
    if (hash2(i, 7) > 0.3) {
      const bright = Math.floor(150 + hash2(i, 19) * 95);
      ctxEmis.fillStyle = `rgb(${bright}, ${Math.floor(bright * 0.72)}, ${Math.floor(bright * 0.35)})`;
      ctxEmis.beginPath();
      ctxEmis.roundRect(x + 1, winY + 1, 7, 12, 3);
      ctxEmis.fill();
    }
  }

  // Registration & airline lettering (authentic Tenet NORSKFREIGHT / LN-WTJK livery)
  ctxMap.fillStyle = '#182230';
  ctxMap.font = '900 34px -apple-system, BlinkMacSystemFont, sans-serif';
  ctxMap.fillText('NORSKFREIGHT', 195, H * 0.34);
  ctxMap.font = 'bold 22px monospace';
  ctxMap.fillStyle = '#202c3d';
  ctxMap.fillText('LN-WTJK', 745, H * 0.34);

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
