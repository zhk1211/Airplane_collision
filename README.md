## Rivet 7.6d · 飞机撞击钢结构机库

**[成片、实验和复核说明](Apron17/Rivet7/)** · [十部影片及离线播放器](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-films.zip) · [全部下载](https://github.com/zhk1211/Airplane_collision/releases/tag/rivet7-v7.6d)

[![8 秒碰撞剪辑，点击下载有声原片](Apron17/Rivet7/impact-preview.webp)](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-impact76.mp4)

这是独立的 Rivet 7 结果分支。上方为无声预览，点击下载 1080p 有声原片。下方是原项目说明。

---

# OSLO FREEPORT // HANGAR 04 — Physical Simulation Showcase

> **Advanced Computer Graphics 2026 · Topic 3: Physical Simulation**
> A *Tenet*-inspired real-time 3D cinematic rigid-body fracture & wet-tarmac simulation built with **Three.js (WebGL2)**, **Rapier3D (WASM)**, and a **swappable from-scratch rigid-body solver** designed for Phase 2 core-unit replacement.

## Quick Start

```bash
cd hangar-crash-demo
npm install
npm run dev
```

Then open **http://127.0.0.1:5173/** in Chrome, Safari, or Edge.

To create a standalone production build:

```bash
npm run build
npm run preview
```

## Key Features

- **Cinematic Hangar Crash Hero Shot (168 frames @ 24 fps · 7.0 s)**:
  - Detailed 4-engine Boeing 747-inspired airliner (iconic upper-deck hump, spinning turbofan blades, procedural PBR livery & warm cabin windows, blinking anti-collision beacons, soft-fading volumetric landing light cones, and multi-wheel landing gear).
  - Oslo Freeport Hangar 04 complex: illuminated glass atrium with full 3D interior depth (structural H-columns, mezzanine catwalk, overhead high-bay tungsten lights, Freeport cargo/bullion pallets), corrugated flanking hangars with floodlights, apron bollards, taxiway lights, and tow tug.
  - Multi-stage rigid-body fracture:
    - **f61**: Radial glass curtain wall shockwave (~120 jagged triangular tempered-glass shards + 22 detachable steel mullions & transoms).
    - **f67**: Seamless intact-to-fracture nose cone & cockpit shatter (29 curved structural chunks), exposing the torn ribbed fuselage bulkhead and sparking electrical conduits.
  - Real-time planar wet-tarmac reflections (`Reflector` + procedural puddle roughness/asphalt overlay + painted taxiway lines).
  - Toggleable VFX layers (Fire & Ignition Glow, Bouncing Sparks, Dust & Smoke Plume, Night Rain, Impact Camera Shake, Anamorphic Bloom & Cinema Film Grade) so you can inspect pure rigid-body fracture cleanly or play back in full cinema mode.
  - Procedural Web Audio synthesizer (ambient night rain, 4-engine turbofan roar, glass shatter cascade, deep sub-bass impact boom).
- **Interactive Rigid-Body Solver Sandbox**:
  - Built-in live demo scene for oral defense / TA verification (`Block Tower` + `Two-Way Collision Demo` + click/Space projectile launcher) with live velocity vector & wireframe debug overlays.
- **Modular Swappable Physics Core (Phase 2 Ready)**:
  - All simulation scenes talk strictly to the `IPhysicsEngine` interface (`src/physics/PhysicsEngine.ts`).
  - Switch live in the UI between `RapierPhysicsEngine` (`src/physics/RapierPhysicsEngine.ts`) and the zero-dependency from-scratch `CustomRigidBodyEngine` (`src/physics/CustomRigidBodyEngine.ts`).

## Controls & Shortcuts

| Shortcut | Action |
|---|---|
| `Space` | Play / Pause (or launch projectile in Sandbox) |
| `R` | Replay simulation from frame 0 |
| `.` | Step forward 1 frame |
| `H` | Toggle Cinema Mode (hide HUD + add letterbox bars) |
| `1`–`5` | Switch camera presets (`Tenet Low`, `Impact Close`, `Atrium Inside`, `Apron Wide`, `Free Orbit`) |

## Project Structure

```text
hangar-crash-demo/
├── index.html
├── src/
│   ├── main.ts                       # App bootstrap, renderer, HUD wiring & fixed-timestep loop
│   ├── style.css                     # Glassmorphic cinema workstation HUD
│   ├── physics/
│   │   ├── PhysicsEngine.ts          # Modular swappable physics interface (Phase 2 contract)
│   │   ├── RapierPhysicsEngine.ts    # Rapier3D WASM rigid-body backend
│   │   └── CustomRigidBodyEngine.ts  # From-scratch Symplectic Euler + impulse solver baseline
│   ├── scene/
│   │   ├── ProceduralTextures.ts     # PBR CanvasTextures (747 livery, corrugated metal, wet puddles, signage)
│   │   ├── AircraftBuilder.ts        # 747 hero asset + exposed bulkhead + pre-fractured nose chunks
│   │   ├── HangarBuilder.ts          # Oslo Freeport atrium + jagged glass shards + side hangars + props
│   │   └── TarmacBuilder.ts          # Real-time planar Reflector + wet asphalt & apron markings
│   ├── vfx/
│   │   ├── LightingRig.ts            # Stormy night sky shader, moonlight shadows, warm atrium & fire light
│   │   ├── VfxManager.ts             # Rain streaks, bouncing sparks, fire & illuminated dust/smoke
│   │   ├── PostProcessing.ts         # ACES Filmic + UnrealBloomPass + cinema vignette/grain/aberration
│   │   └── SoundEngine.ts            # Procedural Web Audio synthesizer
│   ├── camera/
│   │   └── CameraDirector.ts         # 5 camera presets + OrbitControls + exponential impact shake
│   └── scenes/
│       ├── HangarCrashScene.ts       # Main 7-second crash choreography & deterministic frame scrubbing
│       └── SandboxScene.ts           # Interactive rigid-body solver verification lab
```
