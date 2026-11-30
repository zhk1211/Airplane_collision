import * as THREE from 'three';

/**
 * Animated Jet-Fuel / Petroleum Oil Slick spilling from the ruptured forward
 * fuselage and inboard wing tank across the wet tarmac:
 * - Organic FBM fluid-front spreading with viscous tendrils
 * - Pitch-black glossy petroleum core + thin-film rainbow Fresnel iridescence
 * - Igniting fuel-fire veins creeping across the spilled oil pool
 */
export class OilSlick {
  public readonly mesh: THREE.Mesh;
  private uniforms: {
    uTime: { value: number };
    uSpread: { value: number };
    uBurn: { value: number };
  };

  constructor(scene: THREE.Scene) {
    this.uniforms = {
      uTime: { value: 0 },
      uSpread: { value: 0 },
      uBurn: { value: 0 },
    };

    const geo = new THREE.PlaneGeometry(54, 38, 1, 1);
    const mat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      uniforms: this.uniforms,
      vertexShader: /* glsl */ `
        varying vec2 vUv;
        varying vec3 vWorldPos;
        void main() {
          vUv = uv;
          vec4 wp = modelMatrix * vec4(position, 1.0);
          vWorldPos = wp.xyz;
          gl_Position = projectionMatrix * viewMatrix * wp;
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uTime;
        uniform float uSpread;
        uniform float uBurn;
        varying vec2 vUv;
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
          for (int i = 0; i < 5; i++) {
            v += a * noise(p);
            p *= 2.08;
            a *= 0.5;
          }
          return v;
        }

        void main() {
          if (uSpread <= 0.002) discard;

          // Center of fuel leak (under ruptured nose & inboard wing tank)
          vec2 p = (vUv - vec2(0.56, 0.52)) * 2.0;
          p.x *= 1.15;

          // Organic liquid flow tendrils
          float flow = fbm(p * 2.6 - vec2(uTime * 0.08, uTime * 0.05));
          float fine = fbm(p * 6.5 + vec2(flow * 1.4));
          float dist = length(p) - (flow - 0.5) * 0.52 - (fine - 0.5) * 0.14;

          float radius = uSpread * 0.96;
          float mask = smoothstep(radius, radius - 0.08, dist);
          if (mask < 0.01) discard;

          // Pitch-black glossy crude/jet-fuel base
          vec3 col = vec3(0.015, 0.018, 0.024);

          // Thin-film rainbow oil iridescence driven by view angle & film thickness noise
          vec3 viewDir = normalize(cameraPosition - vWorldPos);
          float ndotv = clamp(viewDir.y, 0.0, 1.0);
          float film = fine * 5.5 + (1.0 - ndotv) * 4.0 + uTime * 0.25;
          vec3 irid = 0.5 + 0.5 * cos(film + vec3(0.0, 2.05, 4.1));
          float fresnel = pow(1.0 - ndotv, 2.2);
          col += irid * (0.14 + fresnel * 0.28) * smoothstep(0.25, 0.85, fine);

          // Wet glossy amber specular reflection from overhead explosion fire
          float fireSpec = smoothstep(0.45, 0.9, fine) * uBurn;
          col += vec3(0.95, 0.42, 0.06) * fireSpec * 0.45;

          // Ignited creeping fuel-fire veins along the inner oil slick!
          float burnRadius = uBurn * radius * 0.82;
          float burnZone = smoothstep(burnRadius + 0.06, burnRadius - 0.14, dist);
          float fireNoise = fbm(p * 5.2 - vec2(0.0, uTime * 1.35));
          float flameVein = smoothstep(0.46, 0.76, fireNoise) * burnZone * uBurn;
          vec3 flameCol = mix(vec3(0.95, 0.24, 0.02), vec3(1.0, 0.82, 0.32), smoothstep(0.58, 0.82, fireNoise));
          col = mix(col, flameCol * 1.85, flameVein);

          gl_FragColor = vec4(col, mask * 0.92);
        }
      `,
    });

    this.mesh = new THREE.Mesh(geo, mat);
    this.mesh.rotation.x = -Math.PI / 2;
    this.mesh.position.set(-4.0, 0.036, -10.5);
    this.mesh.renderOrder = 2;
    scene.add(this.mesh);
  }

  public update(time: number, spread: number, burn: number): void {
    this.uniforms.uTime.value = time;
    this.uniforms.uSpread.value = THREE.MathUtils.clamp(spread, 0, 1);
    this.uniforms.uBurn.value = THREE.MathUtils.clamp(burn, 0, 1);
    this.mesh.visible = spread > 0.002;
  }

  public reset(): void {
    this.update(0, 0, 0);
  }
}
