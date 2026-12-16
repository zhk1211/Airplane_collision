# Phase 2: Taichi 3D MLS-MPM Physics Solver

Implements the Phase 2 continuum-mechanics upgrade outlined in `midterm_report.pdf` and `midterm_report_v3_zh.md`:

- **`aircraft_sdf.py`**: 8-part Boeing 747 OBB Signed Distance Field (SDF) aligned 1:1 with `src/physics/StructuralCollisionSystem.ts` (`nose_cone`, `main_fuselage`, `port_wing`, `starboard_wing`, 4 turbofans) with two-way momentum/impulse accumulation.
- **`mpm_solver.py`**: 3D Moving Least Squares MPM (`Hu et al., SIGGRAPH 2018`) in Taichi (`ti.metal` / `ti.cpu`) featuring:
  - Elastoplastic steel I-beams & rebar (Hencky logarithmic strain + 3×3 SVD **von Mises return mapping** + ductile damage snapping).
  - Brittle curtain-wall glass (**Rankine maximum principal tensile stress** fracture + tension/compression stress split, `Wolper et al., SIGGRAPH 2019`).
  - Two-way rigid SDF contact with Coulomb friction.
- **`geometry.py`**: Procedural single I-beam + rebar specimen and Oslo Freeport Hangar 04 hero impact zone (`z = -20.0 m`, 7 steel I-beams, 10 vertical rebar rods, 3 transoms, 4×3 Voronoi glass bays = 84 shards, and corrugated wing-zone panels).
- **`exporter.py`**: Centerline extraction & Bishop-frame swept I-beam/rebar `.obj` exporter (splits cleanly at snapped breaks), Kabsch SVD Voronoi glass shard `.obj` exporter, colored `.ply` point clouds, and Blender Cycles import script generator (`import_phase2_to_blender.py`).
- **`glass_fracture.py` & `glass_visualize.py`**: Dedicated **Section 3.1 CD-MPM + Impact-Adaptive Voronoi Glass Fracture** pipeline combining Wolper et al. (2019) non-local AT2 phase-field Rankine brittle fracture with Müller et al. (2013) Voronoi shard detachment, momentum-conserving linear/angular velocity transfer, 3D faceted polygon rendering, animated GIF preview, and Blender Cycles glass export.
- **`rebar_structure.py` & `rebar_visualize.py`**: Dedicated **Section 3.2 Building Steel & Rebar Skeleton** pipeline (H/I-columns, 4-bar longitudinal rebar cages + closed stirrups, spandrel ring beams, 3D tie-beams, Warren roof trusses, and Drucker-Prager/Rankine spalling concrete pier covers).
- **`visualize.py`**: Multi-panel diagnostic PNG renders for the 3-regime beam benchmark and 6-shot hero crash storyboard + metrics.

## Setup & Usage

```bash
# 1. Run automated physics & exporter verification tests
.venv/bin/pytest -v phase2_mpm/tests/test_mpm_physics.py phase2_mpm/tests/test_glass_cdmpm.py phase2_mpm/tests/test_rebar_structure.py

# 2. Run 3-regime single I-beam benchmark (Elastic vs. Plastic Bend vs. Ductile Snap)
.venv/bin/python -m phase2_mpm.run_beam_benchmark --arch auto

# 3. Run Section 3.1 CD-MPM + Voronoi glass shattering & 3D faceted GIF/Blender export
.venv/bin/python -m phase2_mpm.run_glass_fracture --arch auto --frames 48

# 4. Run Section 3.2 Building Steel & Rebar collapse + concrete spalling
.venv/bin/python -m phase2_mpm.run_rebar_collapse --arch auto --frames 48

# 5. Run coupled Oslo Freeport Hero Impact Zone 747 crash simulation
.venv/bin/python -m phase2_mpm.run_hero_crash --arch auto --frames 48
```

## Importing into Blender Cycles

After running `run_hero_crash.py`, open `phase2_mpm/outputs/hero_crash/import_phase2_to_blender.py` in Blender (or run `blender --background --python phase2_mpm/outputs/hero_crash/import_phase2_to_blender.py`) to assemble the swept steel, Voronoi glass shards, PBR shaders, and 747 trajectory keyframes for Cycles offline rendering.
