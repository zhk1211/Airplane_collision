import * as THREE from 'three';
import { IPhysicsEngine, SolverType } from './physics/PhysicsEngine';
import { RapierPhysicsEngine } from './physics/RapierPhysicsEngine';
import { CustomRigidBodyEngine } from './physics/CustomRigidBodyEngine';
import { CameraDirector, CameraPreset } from './camera/CameraDirector';
import { SoundEngine } from './vfx/SoundEngine';
import { PostProcessingPipeline } from './vfx/PostProcessing';
import { exportOfflineSmoothMP4 } from './vfx/OfflineVideoExporter';
import { HangarCrashScene, TOTAL_FRAMES, TOTAL_DURATION, FPS } from './scenes/HangarCrashScene';
import { SandboxScene } from './scenes/SandboxScene';

type ActiveSceneMode = 'hangar' | 'sandbox';

async function bootstrap() {
  const container = document.getElementById('canvas-container')!;

  // 1. WebGL2 Renderer with ACES Filmic Cinema Tone Mapping
  const renderer = new THREE.WebGLRenderer({
    antialias: true,
    powerPreference: 'high-performance',
    preserveDrawingBuffer: true, // Enables crisp PNG snapshot export
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;
  container.appendChild(renderer.domElement);

  // 2. Initialize Swappable Physics Solvers
  const rapierEngine = new RapierPhysicsEngine();
  await rapierEngine.init();
  const customEngine = new CustomRigidBodyEngine();
  await customEngine.init();

  let activeSolver: SolverType = 'rapier';
  let currentEngine: IPhysicsEngine = rapierEngine;

  // 3. Camera, Audio, Scenes, and Post-Processing
  const cameraDirector = new CameraDirector(
    renderer.domElement,
    window.innerWidth / window.innerHeight
  );
  const sound = new SoundEngine();

  const hangarScene = new HangarCrashScene(renderer, currentEngine, cameraDirector, sound);
  const phase2GlassPromise = hangarScene.initPhase2Glass();
  const phase2CollapsePromise = hangarScene.initPhase2Collapse();
  const sandboxScene = new SandboxScene(customEngine);

  const postFX = new PostProcessingPipeline(
    renderer,
    hangarScene.scene,
    cameraDirector.camera,
    window.innerWidth,
    window.innerHeight
  );

  // 4. App State
  let mode: ActiveSceneMode = 'hangar';
  let isPlaying = true;
  let timeScale = 1.0;
  let accumulator = 0;
  const fixedDt = 1 / 60;

  // 5. DOM Elements
  const statFrame = document.getElementById('stat-frame')!;
  const statTime = document.getElementById('stat-time')!;
  const statBodies = document.getElementById('stat-bodies')!;
  const statSolver = document.getElementById('stat-solver')!;
  const statFps = document.getElementById('stat-fps')!;
  const slider = document.getElementById('timeline-slider') as HTMLInputElement;
  const btnPlay = document.getElementById('btn-play')!;
  const btnReplay = document.getElementById('btn-replay')!;
  const btnStep = document.getElementById('btn-step')!;
  const btnAudio = document.getElementById('btn-audio')!;
  const btnCinema = document.getElementById('btn-cinema')!;
  const btnScreenshot = document.getElementById('btn-screenshot')!;
  const btnRecord = document.getElementById('btn-record')!;
  const recIndicator = document.getElementById('rec-indicator')!;
  const recText = document.getElementById('rec-text')!;
  const btnSceneHangar = document.getElementById('btn-scene-hangar')!;
  const btnSceneSandbox = document.getElementById('btn-scene-sandbox')!;
  const btnSolverRapier = document.getElementById('btn-solver-rapier')!;
  const btnSolverCustom = document.getElementById('btn-solver-custom')!;
  const sectionVfx = document.getElementById('section-vfx')!;
  const sectionSandbox = document.getElementById('section-sandbox-controls')!;
  const timelineBar = document.getElementById('hud-timeline')!;

  const updatePlayButton = () => {
    btnPlay.textContent = isPlaying ? '⏸ Pause' : '▶ Play';
  };

  const switchSolver = (type: SolverType) => {
    activeSolver = type;
    currentEngine = type === 'rapier' ? rapierEngine : customEngine;
    btnSolverRapier.classList.toggle('active', type === 'rapier');
    btnSolverCustom.classList.toggle('active', type === 'custom');
    statSolver.textContent = currentEngine.name;

    if (mode === 'hangar') {
      hangarScene.setPhysicsEngine(currentEngine);
      isPlaying = true;
      updatePlayButton();
    } else {
      sandboxScene.setPhysicsEngine(currentEngine);
    }
  };

  const switchMode = (newMode: ActiveSceneMode) => {
    mode = newMode;
    btnSceneHangar.classList.toggle('active', mode === 'hangar');
    btnSceneSandbox.classList.toggle('active', mode === 'sandbox');
    sectionVfx.classList.toggle('hidden', mode !== 'hangar');
    sectionSandbox.classList.toggle('hidden', mode !== 'sandbox');
    timelineBar.classList.toggle('hidden', mode !== 'hangar');

    if (mode === 'hangar') {
      hangarScene.setPhysicsEngine(currentEngine);
      cameraDirector.setPreset('director', true);
      document.querySelectorAll('.cam-btn').forEach((b) => {
        b.classList.toggle('active', b.getAttribute('data-cam') === 'director');
      });
      isPlaying = true;
      updatePlayButton();
    } else {
      sandboxScene.setPhysicsEngine(currentEngine);
      cameraDirector.setSandboxView();
      isPlaying = true;
    }
  };

  // Expose debug helper on window for automated screenshot verification & scripting
  let isRecordingVideo = false;

  (window as unknown as Record<string, unknown>).__DEMO__ = {
    waitReady: async () => {
      await Promise.all([phase2GlassPromise, phase2CollapsePromise]);
      return {
        glass: hangarScene.phase2GlassLoaded,
        collapse: hangarScene.phase2CollapseLoaded,
      };
    },
    prepareOfflineRender: (width = 1280, height = 720) => {
      if (mode !== 'hangar') {
        switchMode('hangar');
      }
      isRecordingVideo = true;
      isPlaying = false;
      updatePlayButton();
      document.body.classList.add('cinema-mode');
      renderer.setPixelRatio(1);
      renderer.setSize(width, height, false);
      cameraDirector.resize(width / height);
      postFX.resize(width, height);
      hangarScene.resetSimulation();
      cameraDirector.setPreset('director', true);
    },
    renderOfflineFrame: (frameIdx: number, fps = 30) => {
      const dt = 1 / fps;
      if (frameIdx > 0) {
        hangarScene.stepSimulation(dt, true);
      }
      const pose = hangarScene.getAircraftPose();
      cameraDirector.update(dt, hangarScene.simTime, pose.pos, pose.quat);
      postFX.render(
        renderer,
        hangarScene.scene,
        cameraDirector.camera,
        hangarScene.simTime,
        cameraDirector.getShakeAmount()
      );
      return hangarScene.simTime;
    },
    seekFrame: (f: number) => {
      isPlaying = false;
      updatePlayButton();
      hangarScene.seekToFrame(f);
    },
    setCamera: (preset: CameraPreset) => {
      cameraDirector.setPreset(preset, true);
    },
    setCinemaMode: (on: boolean) => {
      document.body.classList.toggle('cinema-mode', on);
    },
    switchMode,
    switchSolver,
    play: () => {
      isPlaying = true;
      updatePlayButton();
    },
    replay: () => {
      hangarScene.resetSimulation();
      isPlaying = true;
      updatePlayButton();
    },
  };

  // 6. Wire UI Controls
  btnPlay.addEventListener('click', () => {
    if (mode === 'hangar' && hangarScene.currentFrame >= TOTAL_FRAMES) {
      hangarScene.resetSimulation();
      isPlaying = true;
    } else {
      isPlaying = !isPlaying;
    }
    updatePlayButton();
  });

  btnReplay.addEventListener('click', () => {
    hangarScene.resetSimulation();
    isPlaying = true;
    updatePlayButton();
  });

  btnStep.addEventListener('click', () => {
    isPlaying = false;
    updatePlayButton();
    hangarScene.stepSimulation(1 / FPS, true);
  });

  slider.addEventListener('input', () => {
    isPlaying = false;
    updatePlayButton();
    hangarScene.seekToFrame(Number(slider.value));
  });

  document.querySelectorAll('.speed-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      timeScale = Number(btn.getAttribute('data-speed') || '1');
      document.querySelectorAll('.speed-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
    });
  });

  document.querySelectorAll('.cam-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const preset = btn.getAttribute('data-cam') as CameraPreset;
      cameraDirector.setPreset(preset);
      document.querySelectorAll('.cam-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
    });
  });

  btnSceneHangar.addEventListener('click', () => switchMode('hangar'));
  btnSceneSandbox.addEventListener('click', () => switchMode('sandbox'));
  btnSolverRapier.addEventListener('click', () => switchSolver('rapier'));
  btnSolverCustom.addEventListener('click', () => switchSolver('custom'));

  btnAudio.addEventListener('click', () => {
    const on = sound.toggle();
    btnAudio.textContent = on ? '🔊 Audio On' : '🔇 Audio Off';
    btnAudio.classList.toggle('active', on);
  });

  const toggleCinema = () => {
    document.body.classList.toggle('cinema-mode');
  };
  btnCinema.addEventListener('click', toggleCinema);

  btnScreenshot.addEventListener('click', () => {
    const link = document.createElement('a');
    link.download = `oslo_hangar_f${String(hangarScene.currentFrame).padStart(3, '0')}.png`;
    link.href = renderer.domElement.toDataURL('image/png');
    link.click();
  });

  // True Offline Frame-Accurate 30 FPS Cinema MP4 Exporter (WebCodecs + mp4-muxer, ZERO stutter!)
  const startVideoExport = async () => {
    if (isRecordingVideo) return;

    if (mode !== 'hangar') {
      switchMode('hangar');
    }

    const wasCinemaBeforeRec = document.body.classList.contains('cinema-mode');
    document.body.classList.add('cinema-mode');
    isRecordingVideo = true;
    isPlaying = false;
    updatePlayButton();

    const exportFps = 30;
    const exportTotalFrames = Math.round(TOTAL_DURATION * exportFps); // 360 exact frames = 12.00s @ 30fps!

    // LOCK renderer, composer, and camera to exact 16:9 (1280x720) during offline export
    // so there is ZERO image stretching regardless of browser window aspect ratio!
    const prevW = window.innerWidth;
    const prevH = window.innerHeight;
    const prevDpr = renderer.getPixelRatio();
    renderer.setPixelRatio(1);
    renderer.setSize(1280, 720, false);
    cameraDirector.resize(1280 / 720);
    postFX.resize(1280, 720);

    recIndicator.classList.remove('hidden');
    recText.textContent = `RENDERING 12s 16:9 MP4 · 000 / ${exportTotalFrames}`;
    btnRecord.textContent = '⏳ Rendering...';
    btnRecord.classList.add('active');

    hangarScene.resetSimulation();
    cameraDirector.setPreset(cameraDirector.preset, true);

    try {
      await exportOfflineSmoothMP4({
        canvas: renderer.domElement,
        fps: exportFps,
        totalFrames: exportTotalFrames,
        filename: 'oslo_freeport_hangar_crash.mp4',
        onRenderFrame: (frameIdx, dt) => {
          if (frameIdx > 0) {
            hangarScene.stepSimulation(dt, true);
          }
          const pose = hangarScene.getAircraftPose();
          cameraDirector.update(dt, hangarScene.simTime, pose.pos, pose.quat);
          postFX.render(
            renderer,
            hangarScene.scene,
            cameraDirector.camera,
            hangarScene.simTime,
            cameraDirector.getShakeAmount()
          );
          statFrame.textContent = `${String(hangarScene.currentFrame).padStart(3, '0')} / ${TOTAL_FRAMES}`;
          statTime.textContent = `${hangarScene.simTime.toFixed(2)} s`;
          slider.value = String(hangarScene.currentFrame);
        },
        onProgress: (done, total) => {
          const pct = Math.round((done / total) * 100);
          recText.textContent = `RENDERING 12s 16:9 MP4 · ${String(done).padStart(3, '0')} / ${total} (${pct}%)`;
        },
      });
    } catch (err) {
      console.error('Offline MP4 export failed:', err);
      alert('Offline MP4 export failed: ' + String(err));
    } finally {
      // Restore live interactive viewport resolution & aspect ratio
      renderer.setPixelRatio(prevDpr);
      renderer.setSize(prevW, prevH, true);
      cameraDirector.resize(prevW / prevH);
      postFX.resize(prevW, prevH);

      isRecordingVideo = false;
      recIndicator.classList.add('hidden');
      btnRecord.textContent = '🎥 Export Video';
      btnRecord.classList.remove('active');
      if (!wasCinemaBeforeRec) {
        document.body.classList.remove('cinema-mode');
      }
      isPlaying = true;
      updatePlayButton();
    }
  };

  btnRecord.addEventListener('click', () => {
    void startVideoExport();
  });

  // VFX Toggles
  (document.getElementById('fx-fire') as HTMLInputElement).addEventListener('change', (e) => {
    hangarScene.vfx.toggles.fire = (e.target as HTMLInputElement).checked;
  });
  (document.getElementById('fx-sparks') as HTMLInputElement).addEventListener('change', (e) => {
    hangarScene.vfx.toggles.sparks = (e.target as HTMLInputElement).checked;
  });
  (document.getElementById('fx-smoke') as HTMLInputElement).addEventListener('change', (e) => {
    hangarScene.vfx.toggles.smoke = (e.target as HTMLInputElement).checked;
  });
  const fxRainEl = document.getElementById('fx-rain') as HTMLInputElement | null;
  if (fxRainEl) {
    fxRainEl.addEventListener('change', (e) => {
      hangarScene.vfx.toggles.rain = (e.target as HTMLInputElement).checked;
    });
  }
  (document.getElementById('fx-shake') as HTMLInputElement).addEventListener('change', (e) => {
    cameraDirector.shakeEnabled = (e.target as HTMLInputElement).checked;
  });
  (document.getElementById('fx-bloom') as HTMLInputElement).addEventListener('change', (e) => {
    postFX.setEnabled((e.target as HTMLInputElement).checked);
  });

  // Debug toggles
  (document.getElementById('dbg-vel') as HTMLInputElement).addEventListener('change', (e) => {
    const on = (e.target as HTMLInputElement).checked;
    hangarScene.setVelocityVectors(on);
    sandboxScene.setVelocityVectors(on);
  });
  (document.getElementById('dbg-wire') as HTMLInputElement).addEventListener('change', (e) => {
    const on = (e.target as HTMLInputElement).checked;
    hangarScene.setWireframe(on);
    sandboxScene.setWireframe(on);
  });

  // Sandbox actions
  const fireSandboxProjectile = () => {
    const dir = new THREE.Vector3();
    cameraDirector.camera.getWorldDirection(dir);
    sandboxScene.launchProjectile(cameraDirector.camera.position, dir);
  };
  document.getElementById('btn-sandbox-fire')!.addEventListener('click', fireSandboxProjectile);
  document.getElementById('btn-sandbox-tower')!.addEventListener('click', () => sandboxScene.loadBlockTower());
  document.getElementById('btn-sandbox-cradle')!.addEventListener('click', () => sandboxScene.loadTwoWayCollisionDemo());

  // Keyboard shortcuts
  window.addEventListener('keydown', (e) => {
    if (e.code === 'Space') {
      e.preventDefault();
      if (mode === 'sandbox') {
        fireSandboxProjectile();
      } else {
        btnPlay.click();
      }
    } else if (e.key === 'r' || e.key === 'R') {
      if (mode === 'hangar') btnReplay.click();
      else sandboxScene.loadBlockTower();
    } else if (e.key === 'h' || e.key === 'H') {
      toggleCinema();
    } else if (e.key === '.') {
      if (mode === 'hangar') btnStep.click();
    } else if (e.key >= '1' && e.key <= '6' && mode === 'hangar') {
      const map: CameraPreset[] = ['director', 'tenet', 'cockpit', 'wing', 'interior', 'orbit'];
      const p = map[Number(e.key) - 1];
      cameraDirector.setPreset(p);
      document.querySelectorAll('.cam-btn').forEach((b) => {
        b.classList.toggle('active', b.getAttribute('data-cam') === p);
      });
    }
  });

  // Resize handler
  window.addEventListener('resize', () => {
    const w = window.innerWidth;
    const h = window.innerHeight;
    renderer.setSize(w, h);
    cameraDirector.resize(w / h);
    postFX.resize(w, h);
  });

  // 7. Main Animation Loop
  let lastTime = performance.now();
  let fpsFrames = 0;
  let fpsTimer = 0;

  function animate(now: number) {
    requestAnimationFrame(animate);
    const rawDt = Math.min(0.05, (now - lastTime) / 1000);
    lastTime = now;

    // FPS counter
    fpsFrames++;
    fpsTimer += rawDt;
    if (fpsTimer >= 0.5) {
      statFps.textContent = String(Math.round(fpsFrames / fpsTimer));
      fpsFrames = 0;
      fpsTimer = 0;
    }

    if (mode === 'hangar') {
      if (isRecordingVideo) {
        // Offline WebCodecs exporter drives simulation & rendering directly!
        return;
      }
      if (isPlaying) {
        accumulator += rawDt * timeScale;
        let substeps = 0;
        while (accumulator >= fixedDt && substeps < 4) {
          hangarScene.stepSimulation(fixedDt);
          accumulator -= fixedDt;
          substeps++;
        }
      } else {
        // Keep subtle fire flicker alive while paused without faking pre-impact firelight
        hangarScene.lighting.update(
          now * 0.001,
          hangarScene.lastFireLightLevel,
          hangarScene.oilBurn
        );
      }

      const pose = hangarScene.getAircraftPose();
      cameraDirector.update(rawDt, hangarScene.simTime, pose.pos, pose.quat);
      postFX.render(
        renderer,
        hangarScene.scene,
        cameraDirector.camera,
        now * 0.001,
        cameraDirector.getShakeAmount()
      );

      // Telemetry HUD
      statFrame.textContent = `${String(hangarScene.currentFrame).padStart(3, '0')} / ${TOTAL_FRAMES}`;
      statTime.textContent = `${hangarScene.simTime.toFixed(2)} s`;
      statBodies.textContent = String(currentEngine.getActiveDynamicCount());
      slider.value = String(hangarScene.currentFrame);
    } else {
      sandboxScene.step(fixedDt);
      cameraDirector.update(rawDt, now * 0.001);
      renderer.render(sandboxScene.scene, cameraDirector.camera);
      statFrame.textContent = 'LIVE';
      statTime.textContent = `${(now * 0.001).toFixed(1)} s`;
      statBodies.textContent = String(currentEngine.getActiveDynamicCount());
    }
  }

  requestAnimationFrame(animate);
}

bootstrap().catch((err) => {
  console.error('Failed to bootstrap Hangar Crash Demo:', err);
});
