# Airplane Collision — Public Handoff

This repository is the cleaned public handoff for the Advanced Computer Graphics physical-simulation project. It contains the implementation, the final English individual report, and compact result tables that are suitable for review by a teaching assistant.

## Deliverables

- [`docs/final_report_en.pdf`](docs/final_report_en.pdf) — final English written report.
- [`docs/source/steel/`](docs/source/steel/) — discrete-rod XPBD steel-frame implementation and technical notes.
- [`docs/source/glass/`](docs/source/glass/) — glass-fracture and contact implementation and technical notes.
- [`docs/source/wing/`](docs/source/wing/) — final wing-fire methods and checked comparison tables.
- [`docs/results/`](docs/results/) — small CSV tables for frame provenance, motion, and study comparisons.
- [`src/`](src/) and [`phase2_mpm/`](phase2_mpm/) — interactive WebGL and Phase 2 replay code.

The final videos, the two presentation PDFs, and their checksum file are attached to the public GitHub release `ta-ready-2026-12-24`.

## Run the interactive demo

```bash
npm install
npm run dev
```

Then open the local URL printed by Vite. The demo uses the source under `src/` and the Python reference modules under `phase2_mpm/`.

## Scope of this handoff

Only final/public deliverables and review-oriented source are included. Rehearsal pages, cue sheets, guide material, draft reports, old release bundles, raw caches, and intermediate video exports are intentionally excluded.

## Project map

- `docs/source/steel` contains the custom discrete-rod and XPBD structural solver used for the steel frame.
- `docs/source/glass` contains the glass and contact solvers used for the no-flame baseline.
- `docs/source/wing` contains the final wing-fire methods, frame provenance, and comparison records.
- `src` is the browser-based visual demo and physics sandbox.
- `phase2_mpm` contains the coupled glass, steel, and replay experiments.
