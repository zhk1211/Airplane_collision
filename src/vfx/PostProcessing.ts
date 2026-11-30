import * as THREE from 'three';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { GTAOPass } from 'three/examples/jsm/postprocessing/GTAOPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';

const CinemaGradeShader = {
  uniforms: {
    tDiffuse: { value: null },
    uTime: { value: 0 },
    uAberration: { value: 0.0006 },
    uVignette: { value: 0.36 },
    uGrain: { value: 0.022 },
  },
  vertexShader: /* glsl */ `
    varying vec2 vUv;
    void main() {
      vUv = uv;
      gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    }
  `,
  fragmentShader: /* glsl */ `
    uniform sampler2D tDiffuse;
    uniform float uTime;
    uniform float uAberration;
    uniform float uVignette;
    uniform float uGrain;
    varying vec2 vUv;

    float rand(vec2 co) {
      return fract(sin(dot(co, vec2(12.9898, 78.233))) * 43758.5453);
    }

    void main() {
      vec2 dir = vUv - vec2(0.5);
      float dist = length(dir);

      // Subtle anamorphic edge chromatic aberration (boosts briefly on impact)
      vec2 offset = dir * dist * uAberration * 2.8;
      float r = texture2D(tDiffuse, vUv + offset).r;
      float g = texture2D(tDiffuse, vUv).g;
      float b = texture2D(tDiffuse, vUv - offset).b;
      vec3 col = vec3(r, g, b);

      // Filmic S-curve contrast + Tenet cool-shadow / warm-highlight grade
      float luma = dot(col, vec3(0.299, 0.587, 0.114));
      col = mix(col, col * vec3(0.92, 0.98, 1.07), smoothstep(0.42, 0.0, luma) * 0.28);
      col = mix(col, col * vec3(1.06, 1.01, 0.94), smoothstep(0.52, 1.0, luma) * 0.24);

      // Subtle cinema vignette
      float vig = smoothstep(0.98, 0.30, dist);
      col *= mix(1.0 - uVignette, 1.0, vig);

      // Fine 35mm film grain
      float grain = (rand(vUv * 540.0 + fract(uTime)) - 0.5) * uGrain;
      col += grain;

      gl_FragColor = vec4(max(col, 0.0), 1.0);
    }
  `,
};

export class PostProcessingPipeline {
  public readonly composer: EffectComposer;
  public readonly gtaoPass: GTAOPass;
  public readonly bloomPass: UnrealBloomPass;
  public readonly cinemaPass: ShaderPass;
  public enabled = true;

  constructor(
    renderer: THREE.WebGLRenderer,
    scene: THREE.Scene,
    camera: THREE.Camera,
    width: number,
    height: number
  ) {
    this.composer = new EffectComposer(renderer);
    this.composer.addPass(new RenderPass(scene, camera));

    // Ground-Truth Ambient Occlusion (GTAO) for realistic contact shadows & depth!
    this.gtaoPass = new GTAOPass(scene, camera, width, height);
    this.gtaoPass.output = GTAOPass.OUTPUT.Default;
    this.gtaoPass.updateGtaoMaterial({
      radius: 1.35,
      distanceExponent: 1.8,
      thickness: 1.2,
      scale: 1.15,
      samples: 16,
    });
    this.gtaoPass.updatePdMaterial({
      lumaPhi: 10,
      depthPhi: 2,
      normalPhi: 3,
      radius: 4,
      rings: 2,
      samples: 12,
    });
    this.composer.addPass(this.gtaoPass);

    this.bloomPass = new UnrealBloomPass(
      new THREE.Vector2(width, height),
      0.26,
      0.38,
      0.94
    );
    this.composer.addPass(this.bloomPass);

    this.cinemaPass = new ShaderPass(CinemaGradeShader);
    this.composer.addPass(this.cinemaPass);

    this.composer.addPass(new OutputPass());
  }

  public setEnabled(enabled: boolean): void {
    this.enabled = enabled;
    this.gtaoPass.enabled = enabled;
    this.bloomPass.enabled = enabled;
    this.cinemaPass.enabled = enabled;
  }

  public render(
    renderer: THREE.WebGLRenderer,
    scene: THREE.Scene,
    camera: THREE.Camera,
    time: number,
    impactShake: number
  ): void {
    if (!this.enabled) {
      renderer.render(scene, camera);
      return;
    }
    this.cinemaPass.uniforms.uTime.value = time;
    this.cinemaPass.uniforms.uAberration.value = 0.0005 + impactShake * 0.005;
    this.composer.render();
  }

  public resize(width: number, height: number): void {
    this.composer.setSize(width, height);
    this.gtaoPass.setSize(width, height);
    this.bloomPass.setSize(width, height);
  }
}
