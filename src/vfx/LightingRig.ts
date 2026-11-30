import * as THREE from 'three';

export interface LightingRig {
  root: THREE.Group;
  impactFireLight: THREE.PointLight;
  oilFireLight: THREE.PointLight;
  update(time: number, fireIntensity: number, oilBurn: number): void;
}

/**
 * Generates a high-dynamic-range procedural Night Airport IBL Environment Map
 * via PMREMGenerator so metallic aluminum, chrome turbofans, tempered glass shards,
 * and wet tarmac puddles reflect realistic night sky, floodlight strips, and horizon glow.
 */
export function buildNightEnvironmentMap(renderer: THREE.WebGLRenderer): THREE.Texture {
  const pmrem = new THREE.PMREMGenerator(renderer);
  pmrem.compileEquirectangularShader();

  const envScene = new THREE.Scene();

  // Deep stormy night sky sphere
  const skyGeo = new THREE.SphereGeometry(50, 32, 16);
  const skyMat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    vertexShader: /* glsl */ `
      varying vec3 vDir;
      void main() {
        vDir = normalize(position);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      varying vec3 vDir;
      void main() {
        float h = clamp(vDir.y, -1.0, 1.0);
        vec3 ground = vec3(0.03, 0.04, 0.06);
        vec3 horizon = vec3(0.16, 0.22, 0.32);
        vec3 zenith = vec3(0.02, 0.04, 0.09);
        vec3 col = h >= 0.0
          ? mix(horizon, zenith, pow(h, 0.55))
          : mix(horizon * 0.45, ground, pow(-h, 0.5));
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  envScene.add(new THREE.Mesh(skyGeo, skyMat));

  // Bright HDR floodlight strips & warm hangar atrium glow panels for crisp metallic specular highlights!
  const addLightCard = (
    pos: [number, number, number],
    size: [number, number],
    color: string,
    intensity: number
  ) => {
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(color).multiplyScalar(intensity),
      side: THREE.DoubleSide,
    });
    const m = new THREE.Mesh(new THREE.PlaneGeometry(size[0], size[1]), mat);
    m.position.set(...pos);
    m.lookAt(0, 0, 0);
    envScene.add(m);
  };

  // Warm atrium interior glow in -Z
  addLightCard([0, 8, -28], [26, 8], '#ffbe6b', 3.5);
  // Cool airport apron floodlight towers
  addLightCard([-24, 14, -14], [8, 3], '#c8e4ff', 4.8);
  addLightCard([24, 14, -14], [8, 3], '#c8e4ff', 4.8);
  addLightCard([28, 18, 10], [6, 3], '#e0f0ff', 5.2);
  // Subtle moonlit cloud rim overhead-left
  addLightCard([-18, 32, 18], [18, 10], '#7da8e0', 2.2);

  const rt = pmrem.fromScene(envScene, 0.02);
  pmrem.dispose();
  return rt.texture;
}

/**
 * Cinema-grade multi-shadow lighting rig:
 * - 4096x4096 cool moonlight directional shadow caster
 * - Shadow-casting warm tungsten hangar atrium spotlight
 * - Shadow-casting dynamic flickering impact & burning-oil fire lights
 * - Stormy night sky dome with animated drifting storm clouds
 */
export function buildLightingRig(scene: THREE.Scene, renderer: THREE.WebGLRenderer): LightingRig {
  const root = new THREE.Group();
  root.name = 'CinematicLightingRig';

  // Apply HDR IBL Environment Map for physically-based reflections!
  scene.environment = buildNightEnvironmentMap(renderer);
  scene.environmentIntensity = 1.15;

  // Deep atmospheric night mist
  scene.fog = new THREE.FogExp2('#060b14', 0.0095);

  // 1. Procedural Stormy Night Sky Dome
  const skyGeo = new THREE.SphereGeometry(220, 40, 24);
  const skyUniforms = {
    uTime: { value: 0 },
    uTopColor: { value: new THREE.Color('#020306') },
    uMidColor: { value: new THREE.Color('#060b14') },
    uHorizonColor: { value: new THREE.Color('#101926') },
    uWarmGlow: { value: new THREE.Color('#2e1c0e') },
  };
  const skyMat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    uniforms: skyUniforms,
    vertexShader: /* glsl */ `
      varying vec3 vWorldPos;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform vec3 uTopColor;
      uniform vec3 uMidColor;
      uniform vec3 uHorizonColor;
      uniform vec3 uWarmGlow;
      varying vec3 vWorldPos;

      float hash(vec2 p) {
        return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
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
          p *= 2.05;
          a *= 0.5;
        }
        return v;
      }

      void main() {
        vec3 dir = normalize(vWorldPos);
        float h = clamp(dir.y, 0.0, 1.0);
        vec3 col = mix(uHorizonColor, uMidColor, smoothstep(0.0, 0.28, h));
        col = mix(col, uTopColor, smoothstep(0.24, 0.80, h));

        // Layered moonlit storm clouds drifting slowly
        vec2 uv = dir.xz / (dir.y + 0.24) * 1.15 + vec2(uTime * 0.012, uTime * 0.005);
        float n = fbm(uv * 1.8);
        float cloud = smoothstep(0.38, 0.82, n) * smoothstep(0.02, 0.22, h) * (1.0 - smoothstep(0.6, 0.96, h));
        col += vec3(0.07, 0.11, 0.17) * cloud;

        // Warm airport horizon haze
        float horizonGlow = exp(-abs(dir.y) * 14.0);
        col += uWarmGlow * horizonGlow * 0.42;

        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  root.add(new THREE.Mesh(skyGeo, skyMat));

  // 2. Subtle Night Hemisphere Fill
  root.add(new THREE.HemisphereLight('#4b70a3', '#0e131b', 0.48));

  // 3. High-Resolution 4096x4096 Cool Moonlight Key Light
  const moonLight = new THREE.DirectionalLight('#9bc3f8', 1.45);
  moonLight.position.set(-28, 42, 26);
  moonLight.castShadow = true;
  moonLight.shadow.mapSize.set(4096, 4096);
  moonLight.shadow.camera.near = 5;
  moonLight.shadow.camera.far = 120;
  moonLight.shadow.camera.left = -46;
  moonLight.shadow.camera.right = 46;
  moonLight.shadow.camera.top = 36;
  moonLight.shadow.camera.bottom = -20;
  moonLight.shadow.bias = -0.00035;
  moonLight.shadow.normalBias = 0.025;
  root.add(moonLight);

  // Crisp cool cyan back-rim light separating fuselage & tail silhouette
  const rimLight = new THREE.DirectionalLight('#60a5fa', 0.85);
  rimLight.position.set(32, 18, -34);
  root.add(rimLight);

  // 4. Warm Tungsten Interior Hangar Atrium Lights (pointed straight down inside atrium so no foreground tarmac glare!)
  const atriumSpot = new THREE.SpotLight('#ffba66', 92, 30, Math.PI / 3.2, 0.72, 1.65);
  atriumSpot.position.set(2.2, 11.2, -24.0);
  atriumSpot.castShadow = true;
  atriumSpot.shadow.mapSize.set(2048, 2048);
  atriumSpot.shadow.bias = -0.0005;
  const atriumTarget = new THREE.Object3D();
  atriumTarget.position.set(2.0, 0.0, -23.0);
  root.add(atriumTarget);
  atriumSpot.target = atriumTarget;
  root.add(atriumSpot);

  const atriumFillPositions: Array<[number, number, number, number]> = [
    [-4.2, 9.8, -24.0, 48],
    [8.2, 9.8, -24.0, 48],
    [2.0, 9.5, -33.0, 62],
  ];
  for (const [x, y, z, intensity] of atriumFillPositions) {
    const pt = new THREE.PointLight('#ffbd69', intensity, 28, 1.65);
    pt.position.set(x, y, z);
    root.add(pt);
  }

  // 5. Controlled Cool-White Exterior Floodlights (no milky glare on foreground wet asphalt!)
  const addFlood = (px: number, py: number, pz: number, tx: number, ty: number, tz: number, intensity: number) => {
    const spot = new THREE.SpotLight('#d8ecff', intensity, 52, Math.PI / 3.6, 0.75, 1.7);
    spot.position.set(px, py, pz);
    const target = new THREE.Object3D();
    target.position.set(tx, ty, tz);
    root.add(target);
    spot.target = target;
    root.add(spot);
  };
  addFlood(-13.5, 8.3, -16.5, -12, 0, -10, 16);
  addFlood(17.5, 7.9, -15.9, 14, 0, -10, 18);
  addFlood(27.0, 15.2, -6.2, 6, 2, -18, 28);

  // 6. Shadow-Casting Dynamic Impact Fire Light (Tenet IMAX golden-amber explosion wash!)
  const impactFireLight = new THREE.PointLight('#ff8a1f', 0, 56, 1.45);
  impactFireLight.position.set(2.4, 4.2, -15.5);
  impactFireLight.castShadow = true;
  impactFireLight.shadow.mapSize.set(1024, 1024);
  impactFireLight.shadow.bias = -0.001;
  root.add(impactFireLight);

  // 7. Secondary Low Ground Burning-Fuel Pool Light (illuminates wet tarmac & underbelly!)
  const oilFireLight = new THREE.PointLight('#ff5e08', 0, 34, 1.55);
  oilFireLight.position.set(0.2, 1.1, -12.8);
  root.add(oilFireLight);

  scene.add(root);

  return {
    root,
    impactFireLight,
    oilFireLight,
    update(time: number, fireIntensity: number, oilBurn: number) {
      skyUniforms.uTime.value = time;

      if (fireIntensity <= 0.001) {
        impactFireLight.intensity = 0;
      } else {
        const flicker =
          0.78 +
          0.13 * Math.sin(time * 26.0) +
          0.08 * Math.sin(time * 41.3 + 1.1) +
          0.05 * Math.cos(time * 15.7);
        impactFireLight.intensity = fireIntensity * 155 * flicker;
      }

      if (oilBurn <= 0.001) {
        oilFireLight.intensity = 0;
      } else {
        const f2 = 0.8 + 0.12 * Math.sin(time * 19.0 + 2.4) + 0.08 * Math.cos(time * 33.1);
        oilFireLight.intensity = oilBurn * 95 * f2;
      }
    },
  };
}
