import * as THREE from 'three';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';

const CinemaGradeShader = {
  uniforms: {
    tDiffuse: { value: null },
    uTime: { value: 0 },
    uAberration: { value: 0.0008 },
    uVignette: { value: 0.34 },
    uGrain: { value: 0.028 },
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

      // Subtle anamorphic edge chromatic aberration (boosted slightly on impact!)
      vec2 offset = dir * dist * uAberration * 3.0;
      float r = texture2D(tDiffuse, vUv + offset).r;
      float g = texture2D(tDiffuse, vUv).g;
      float b = texture2D(tDiffuse, vUv - offset).b;
      vec3 col = vec3(r, g, b);

      // Subtle cool-shadow / warm-highlight Tenet cinema color grade
      float luma = dot(col, vec3(0.299, 0.587, 0.114));
      col = mix(col, col * vec3(0.94, 0.99, 1.06), smoothstep(0.45, 0.0, luma) * 0.25);
      col = mix(col, col * vec3(1.04, 1.01, 0.95), smoothstep(0.55, 1.0, luma) * 0.22);

      // Cinema vignette
      float vig = smoothstep(0.95, 0.28, dist);
      col *= mix(1.0 - uVignette, 1.0, vig);

      // Fine 35mm film grain
      float grain = (rand(vUv * 500.0 + fract(uTime)) - 0.5) * uGrain;
      col += grain;

      gl_FragColor = vec4(max(col, 0.0), 1.0);
    }
  `,
};

export class PostProcessingPipeline {
  public readonly composer: EffectComposer;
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

    this.bloomPass = new UnrealBloomPass(
      new THREE.Vector2(width, height),
      0.28, // crisp cinema bloom without washing out the frame
      0.38, // radius
      0.92  // high threshold: only bright lights, sparks, beacons & fire cores bloom
    );
    this.composer.addPass(this.bloomPass);

    this.cinemaPass = new ShaderPass(CinemaGradeShader);
    this.composer.addPass(this.cinemaPass);

    this.composer.addPass(new OutputPass());
  }

  public setEnabled(enabled: boolean): void {
    this.enabled = enabled;
    this.bloomPass.enabled = enabled;
    this.cinemaPass.enabled = enabled;
  }

  public render(renderer: THREE.WebGLRenderer, scene: THREE.Scene, camera: THREE.Camera, time: number, impactShake: number): void {
    if (!this.enabled) {
      renderer.render(scene, camera);
      return;
    }
    this.cinemaPass.uniforms.uTime.value = time;
    this.cinemaPass.uniforms.uAberration.value = 0.0007 + impactShake * 0.0055;
    this.composer.render();
  }

  public resize(width: number, height: number): void {
    this.composer.setSize(width, height);
    this.bloomPass.setSize(width, height);
  }
}
