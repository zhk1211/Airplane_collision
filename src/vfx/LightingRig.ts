import * as THREE from 'three';

export interface LightingRig {
  root: THREE.Group;
  impactFireLight: THREE.PointLight;
  update(time: number, fireIntensity: number): void;
}

/**
 * Creates a moody Christopher Nolan / Tenet night lighting setup:
 * - Procedural stormy midnight sky dome shader with subtle horizon airport glow
 * - Cool moonlight directional shadow caster
 * - Warm tungsten hangar atrium interior lighting (backlights shattering glass!)
 * - Crisp cool-white exterior floodlights on side hangars & apron mast
 * - Dynamic flickering orange impact fire point light
 */
export function buildLightingRig(scene: THREE.Scene): LightingRig {
  const root = new THREE.Group();
  root.name = 'CinematicLightingRig';

  // Atmospheric night mist
  scene.fog = new THREE.FogExp2('#070d18', 0.0105);

  // 1. Procedural Night Sky Dome
  const skyGeo = new THREE.SphereGeometry(220, 32, 20);
  const skyMat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    uniforms: {
      uTopColor: { value: new THREE.Color('#040812') },
      uMidColor: { value: new THREE.Color('#0e1c30') },
      uHorizonColor: { value: new THREE.Color('#1d2e44') },
      uWarmGlow: { value: new THREE.Color('#2d2520') },
    },
    vertexShader: /* glsl */ `
      varying vec3 vWorldPos;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: /* glsl */ `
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
        float a = hash(i);
        float b = hash(i + vec2(1.0, 0.0));
        float c = hash(i + vec2(0.0, 1.0));
        float d = hash(i + vec2(1.0, 1.0));
        return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
      }

      void main() {
        vec3 dir = normalize(vWorldPos);
        float h = clamp(dir.y, 0.0, 1.0);
        vec3 col = mix(uHorizonColor, uMidColor, smoothstep(0.0, 0.25, h));
        col = mix(col, uTopColor, smoothstep(0.22, 0.78, h));

        // Subtle moonlit storm cloud bands
        vec2 uv = dir.xz / (dir.y + 0.22) * 1.4;
        float n = noise(uv * 2.2) * 0.6 + noise(uv * 5.0) * 0.4;
        float cloud = smoothstep(0.45, 0.85, n) * smoothstep(0.02, 0.25, h) * (1.0 - smoothstep(0.55, 0.95, h));
        col += vec3(0.06, 0.09, 0.14) * cloud;

        // Subtle warm airport horizon glow near ground
        float horizonGlow = exp(-abs(dir.y) * 14.0);
        col += uWarmGlow * horizonGlow * 0.45;

        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  const skyDome = new THREE.Mesh(skyGeo, skyMat);
  root.add(skyDome);

  // 2. Ambient & Hemisphere Night Fill
  const hemi = new THREE.HemisphereLight('#5c82b8', '#141923', 0.75);
  root.add(hemi);

  // 3. Cool Moonlight Directional Key Light with Shadows
  const moonLight = new THREE.DirectionalLight('#9cc2f5', 1.65);
  moonLight.position.set(-28, 38, 24);
  moonLight.castShadow = true;
  moonLight.shadow.mapSize.set(2048, 2048);
  moonLight.shadow.camera.near = 5;
  moonLight.shadow.camera.far = 110;
  moonLight.shadow.camera.left = -45;
  moonLight.shadow.camera.right = 45;
  moonLight.shadow.camera.top = 35;
  moonLight.shadow.camera.bottom = -20;
  moonLight.shadow.bias = -0.0005;
  root.add(moonLight);

  // Subtle rim light from behind-right to outline fuselage & tail fin
  const rimLight = new THREE.DirectionalLight('#60a5fa', 0.75);
  rimLight.position.set(30, 18, -32);
  root.add(rimLight);

  // 4. Warm Tungsten Interior Hangar Atrium Lights (dramatic warm-vs-cool contrast!)
  const atriumLightPositions: Array<[number, number, number, number]> = [
    [-3.5, 9.8, -23.0, 95],
    [2.2, 9.8, -23.0, 120],
    [7.8, 9.8, -23.0, 95],
    [2.0, 9.5, -32.0, 85],
  ];
  for (const [x, y, z, intensity] of atriumLightPositions) {
    const pt = new THREE.PointLight('#ffbe6b', intensity, 34, 1.55);
    pt.position.set(x, y, z);
    root.add(pt);
  }

  // 5. Cool-White Exterior Apron Floodlights (mounted on side hangars & right mast)
  const addFlood = (px: number, py: number, pz: number, tx: number, ty: number, tz: number, intensity: number) => {
    const spot = new THREE.SpotLight('#d8ecff', intensity, 65, Math.PI / 3.2, 0.7, 1.45);
    spot.position.set(px, py, pz);
    const target = new THREE.Object3D();
    target.position.set(tx, ty, tz);
    root.add(target);
    spot.target = target;
    root.add(spot);
  };

  addFlood(-13.5, 8.3, -16.5, -10, 0, -4, 38);
  addFlood(17.5, 7.9, -15.9, 10, 0, -4, 42);
  addFlood(27.0, 15.2, -6.2, 4, 2, -16, 65);

  // 6. Dynamic Impact Fire / Ignition Point Light
  const impactFireLight = new THREE.PointLight('#ff5a14', 0, 28, 1.85);
  impactFireLight.position.set(2.5, 3.2, -16.5);
  root.add(impactFireLight);

  scene.add(root);

  return {
    root,
    impactFireLight,
    update(time: number, fireIntensity: number) {
      if (fireIntensity <= 0.001) {
        impactFireLight.intensity = 0;
        return;
      }
      // Organic multi-frequency fire flicker
      const flicker =
        0.78 +
        0.14 * Math.sin(time * 27.0) +
        0.08 * Math.sin(time * 43.7 + 1.3) +
        0.06 * Math.cos(time * 13.3);
      impactFireLight.intensity = fireIntensity * 85 * flicker;
    },
  };
}
