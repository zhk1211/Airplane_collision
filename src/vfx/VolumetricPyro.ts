import * as THREE from 'three';

/**
 * True 3D Volumetric Raymarched Pyroclastic Explosion & Jet-Fuel Smoke Plume (v2 — Domain-Warped Houdini Style).
 *
 * Uses a 52-step 3D raymarcher inside world-space bounding volumes with:
 * - 3D Domain-Warped multi-octave FBM advection (produces crisp, billowing cauliflower pyroclastic lobes!)
 * - Beer-Lambert optical absorption + directional self-shadowing (opaque black soot folds wrapping incandescent fire!)
 * - Physical blackbody radiation ramp (charcoal soot -> crimson -> molten orange -> incandescent gold-white)
 * - Staggered Tenet-style dual eruption: nose impact breach + towering wing-root fuel tank fireball
 */
export class VolumetricPyro {
  public readonly group = new THREE.Group();
  private mainBox: THREE.Mesh;
  private wingBox: THREE.Mesh;
  private mainUniforms: Record<string, THREE.IUniform>;
  private wingUniforms: Record<string, THREE.IUniform>;

  public visible = true;

  constructor(scene: THREE.Scene) {
    this.group.name = 'VolumetricPyro';

    const createPyroVolume = (
      boxSize: [number, number, number],
      position: THREE.Vector3,
      seed: number,
      intensityScale: number
    ): { mesh: THREE.Mesh; uniforms: Record<string, THREE.IUniform> } => {
      const uniforms: Record<string, THREE.IUniform> = {
        uTime: { value: 0 },
        uAge: { value: 0 },
        uActive: { value: 0 },
        uBoxMin: { value: new THREE.Vector3(-boxSize[0] * 0.5, -boxSize[1] * 0.5, -boxSize[2] * 0.5) },
        uBoxMax: { value: new THREE.Vector3(boxSize[0] * 0.5, boxSize[1] * 0.5, boxSize[2] * 0.5) },
        uSeed: { value: seed },
        uScale: { value: intensityScale },
      };

      const geo = new THREE.BoxGeometry(boxSize[0], boxSize[1], boxSize[2]);
      const mat = new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        side: THREE.BackSide,
        uniforms,
        vertexShader: /* glsl */ `
          varying vec3 vLocalPos;
          varying vec3 vLocalCam;
          void main() {
            vLocalPos = position;
            vLocalCam = (inverse(modelMatrix) * vec4(cameraPosition, 1.0)).xyz;
            gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
          }
        `,
        fragmentShader: /* glsl */ `
          precision highp float;

          uniform float uTime;
          uniform float uAge;
          uniform float uActive;
          uniform vec3 uBoxMin;
          uniform vec3 uBoxMax;
          uniform float uSeed;
          uniform float uScale;

          varying vec3 vLocalPos;
          varying vec3 vLocalCam;

          float hash3(vec3 p) {
            p = fract(p * 0.3183099 + vec3(0.1, 0.2, 0.3));
            p *= 17.0;
            return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
          }

          float noise3(vec3 x) {
            vec3 i = floor(x);
            vec3 f = fract(x);
            f = f * f * (3.0 - 2.0 * f);
            return mix(
              mix(
                mix(hash3(i + vec3(0,0,0)), hash3(i + vec3(1,0,0)), f.x),
                mix(hash3(i + vec3(0,1,0)), hash3(i + vec3(1,1,0)), f.x),
                f.y
              ),
              mix(
                mix(hash3(i + vec3(0,0,1)), hash3(i + vec3(1,0,1)), f.x),
                mix(hash3(i + vec3(0,1,1)), hash3(i + vec3(1,1,1)), f.x),
                f.y
              ),
              f.z
            );
          }

          // Billowy cauliflower FBM
          float fbm(vec3 p) {
            float v = 0.0;
            float a = 0.52;
            for (int i = 0; i < 4; i++) {
              float n = noise3(p);
              v += a * n;
              p = p * 2.07 + vec3(11.7, -8.3, 6.1);
              a *= 0.48;
            }
            return v;
          }

          vec2 intersectBox(vec3 ro, vec3 rd, vec3 bmin, vec3 bmax) {
            vec3 invD = 1.0 / rd;
            vec3 t0s = (bmin - ro) * invD;
            vec3 t1s = (bmax - ro) * invD;
            vec3 tsm = min(t0s, t1s);
            vec3 tbg = max(t0s, t1s);
            float tNear = max(max(tsm.x, tsm.y), tsm.z);
            float tFar = min(min(tbg.x, tbg.y), tbg.z);
            return vec2(max(tNear, 0.0), tFar);
          }

          // Physical blackbody radiation palette (deep soot -> crimson -> molten orange -> blazing gold-white)
          vec3 blackbody(float temp) {
            vec3 c = vec3(0.03, 0.025, 0.028);
            c = mix(c, vec3(0.82, 0.10, 0.01), smoothstep(0.18, 0.40, temp));
            c = mix(c, vec3(1.0, 0.48, 0.03), smoothstep(0.38, 0.65, temp));
            c = mix(c, vec3(1.0, 0.86, 0.32), smoothstep(0.62, 0.86, temp));
            c = mix(c, vec3(1.0, 0.99, 0.88), smoothstep(0.86, 1.06, temp));
            return c;
          }

          // Evaluates (density, temperature) with 3D domain warping for authentic jagged cauliflower lobes!
          vec2 samplePyro(vec3 q, float age) {
            float y01 = q.y * 0.5 + 0.5;

            // Advected upward flow
            vec3 adv = vec3(0.0, -age * 1.35, 0.0) + vec3(uSeed);

            // 3D Domain Warp: breaks any spherical symmetry into curling, billowing pyroclastic lobes!
            vec3 warp = vec3(
              fbm(q * 2.1 + adv) - 0.5,
              fbm(q * 2.1 + adv + vec3(5.2, 1.3, 2.8)) - 0.5,
              fbm(q * 2.1 + adv + vec3(9.4, 7.1, 4.3)) - 0.5
            );
            vec3 qw = q + warp * 0.58;
            float fine = fbm(qw * 3.8 + adv * 1.4);

            // 1. Towering mushroom fireball head (expands fast in first 0.8s, rises high!)
            float expand = smoothstep(0.0, 0.65, age);
            float rise = min(0.85, age * 0.34);
            vec3 headCenter = vec3(0.0, -0.42 + rise * 1.08, 0.0);
            float headR = mix(0.28, 0.72, expand) * uScale;
            vec3 dHead = qw - headCenter;
            dHead.y *= 0.78; // tall towering plume like Tenet wing explosion!
            float distHead = length(dHead) - (fine - 0.48) * 0.42;
            float headDens = smoothstep(headR, headR * 0.16, distHead);

            // 2. Roaring fuel-fire stem & secondary billowing lobes feeding from the base
            float stemTop = clamp(0.35 + age * 0.48, 0.0, 0.96);
            float stemR = mix(0.56, 0.34, y01) * uScale;
            float distStem = length(qw.xz) - (fine - 0.48) * 0.34;
            float stemDens = smoothstep(stemR, stemR * 0.18, distStem)
                           * smoothstep(0.0, 0.08, y01)
                           * smoothstep(stemTop + 0.16, stemTop - 0.18, y01);

            float density = max(headDens, stemDens * 0.95);

            // Soft fade near bounding box edges
            vec3 edgeFade = smoothstep(vec3(1.0), vec3(0.76), abs(q));
            density *= edgeFade.x * edgeFade.y * edgeFade.z;
            if (density < 0.015) return vec2(0.0, 0.0);

            // Temperature:
            // - Blazing incandescent explosion core in first 2.0s
            // - Deep turbulent creases stay hot molten orange while outer cauliflower caps cool into black soot!
            // - Lower 45% stays roaring orange-gold fuel fire throughout the entire shot!
            float burstHeat = smoothstep(3.6, 0.15, age);
            float coreDist = smoothstep(headR * 1.15, 0.05, length(dHead));
            float baseFuelFire = smoothstep(0.54, 0.02, y01) * (0.68 + fine * 0.55);

            // Sharp soot-vs-fire crevice contrast (signature of real Hollywood pyro!)
            float hotCrevice = smoothstep(0.28, 0.78, fine);
            float temp = max(
              coreDist * (0.42 + burstHeat * 0.95) * (0.45 + hotCrevice * 0.78),
              baseFuelFire
            );

            // Upper plume transitions into dense opaque black aviation smoke after ~1.8s
            float smokeCool = smoothstep(0.34, 0.86, y01) * smoothstep(0.7, 2.8, age);
            temp *= mix(1.12, 0.18, smokeCool);

            return vec2(density, temp);
          }

          void main() {
            if (uActive < 0.5 || uAge <= 0.01) discard;

            vec3 ro = vLocalCam;
            vec3 rd = normalize(vLocalPos - vLocalCam);
            vec2 hit = intersectBox(ro, rd, uBoxMin, uBoxMax);
            if (hit.x >= hit.y) discard;

            vec3 boxSize = uBoxMax - uBoxMin;
            const int STEPS = 52;
            float totalDist = hit.y - hit.x;
            float dt = totalDist / float(STEPS);

            float jitter = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233)) + uTime * 1.7) * 43758.5453);
            float t = hit.x + dt * jitter;

            vec3 accumColor = vec3(0.0);
            float transmittance = 1.0;

            for (int i = 0; i < STEPS; i++) {
              vec3 pos = ro + rd * t;
              vec3 q = ((pos - uBoxMin) / boxSize) * 2.0 - 1.0;

              vec2 st = samplePyro(q, uAge);
              float dens = st.x;
              float temp = st.y;

              if (dens > 0.015) {
                // Directional self-shadowing sample toward hot fire base
                vec3 qLight = q - vec3(0.0, 0.11, 0.0);
                float dShadow = samplePyro(qLight, uAge).x;
                float underLit = exp(-dShadow * 1.65) * smoothstep(0.92, 0.05, q.y * 0.5 + 0.5);

                float isFlame = smoothstep(0.34, 0.62, temp);
                vec3 fireEmit = blackbody(temp) * (1.75 + temp * 1.65);

                // Heavy opaque black aviation-fuel soot underlit warmly by the roaring base fire
                vec3 smokeCol = mix(
                  vec3(0.025, 0.026, 0.032),
                  vec3(0.85, 0.30, 0.03),
                  underLit * 0.78
                );

                vec3 sampleCol = mix(smokeCol, fireEmit, isFlame);

                // High optical opacity (Beer-Lambert) for solid, volumetric cauliflower folds
                float sigma = mix(3.6, 5.2, isFlame) * dens * (dt * 0.38);
                float stepTrans = exp(-sigma);
                accumColor += transmittance * sampleCol * (1.0 - stepTrans);
                transmittance *= stepTrans;

                if (transmittance < 0.015) break;
              }
              t += dt;
            }

            float alpha = 1.0 - transmittance;
            if (alpha < 0.01) discard;
            gl_FragColor = vec4(accumColor, alpha);
          }
        `,
      });

      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.copy(position);
      mesh.renderOrder = 6;
      mesh.frustumCulled = false;
      return { mesh, uniforms };
    };

    // Towering Tenet-style left-wing fuel tank fireball (erupting 30m high above port wing & hangar!)
    const wingVol = createPyroVolume([25.0, 34.0, 25.0], new THREE.Vector3(-12.5, 16.5, -15.5), 7.3, 1.08);
    this.wingBox = wingVol.mesh;
    this.wingUniforms = wingVol.uniforms;
    this.group.add(this.wingBox);

    // Secondary central hangar breach & nose fireball erupting at the shattered glass atrium
    const mainVol = createPyroVolume([22.0, 30.0, 22.0], new THREE.Vector3(0.0, 14.5, -19.5), 1.7, 1.04);
    this.mainBox = mainVol.mesh;
    this.mainUniforms = mainVol.uniforms;
    this.group.add(this.mainBox);

    scene.add(this.group);
  }

  public update(simTime: number, ageSinceIgnition: number, fireEnabled: boolean): void {
    const active = fireEnabled && ageSinceIgnition > 0.01 ? 1.0 : 0.0;
    this.group.visible = active > 0.5;

    this.mainUniforms.uTime.value = simTime;
    this.mainUniforms.uAge.value = Math.max(0, ageSinceIgnition);
    this.mainUniforms.uActive.value = active;

    // Wing tank erupts 0.14s after nose breach!
    const wingAge = Math.max(0, ageSinceIgnition - 0.14);
    this.wingUniforms.uTime.value = simTime;
    this.wingUniforms.uAge.value = wingAge;
    this.wingUniforms.uActive.value = fireEnabled && wingAge > 0.01 ? 1.0 : 0.0;
  }

  public reset(): void {
    this.update(0, 0, false);
  }
}
