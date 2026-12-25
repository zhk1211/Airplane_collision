# Rivet8 steel surface and VFX reconstruction

These scripts are the offline Blender/Python helpers cited by the final individual report. They read frozen trajectory/output data and reconstruct the steel surface, fracture caps, end plates, cold debris, and one-way spark effects. They do not feed visual artifacts back into the mechanics solver.

| Script | Role in the report |
|---|---|
| `sweep.py` | 20-point continuous I-section sweep along rod centerlines |
| `crease.py` | Ear-clipped I-profile fracture caps |
| `macro.py` | Fracture shading and shutter-safe velocity setup |
| `hardware.py` | Four-hole beam-end plates |
| `witness.py` | Cold coating flakes and representative released hardware |
| `filefire.py` | One-way frictional spark screening |

The production local counterparts are under `Apron17/Rivet8/` in the full workspace. The public copies here are provided so each filename mentioned in the report can be inspected directly from the repository.
