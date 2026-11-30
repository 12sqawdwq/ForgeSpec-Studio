# ForgeSpec Studio

**Describe a part or an assembly in plain language. Get a 3D model, a 2D drawing and a BOM in which every dimension says where it came from.**

[![Inline-4 engine built from a one-line brief, then shown as a 2D drawing sheet](docs/media/forgespec-showcase-preview.gif)](docs/media/forgespec-showcase.mp4)

▶ [Watch the 3-minute demo](docs/media/forgespec-showcase.mp4): a bearing seat built live, then a hub bearing unit (9 part types, 24 pieces) and an inline-4 engine, each with its 2D drawing.

## What it does

- **Splits the brief into parts.** Standard parts (ISO screws, nuts, washers, pins, keys, circlips, bearings) take their dimensions from standard tables only. Custom parts come from parametric families: plates, blocks, flanges, shafts, spacers, brackets, casings, bladed disks, engine blocks, crankshafts, pistons, connecting rods, camshafts, wheels, motors, gimbals and five-bar legs.
- **Asks before it guesses.** When a required dimension is missing or two dimensions conflict, it asks up to 3 questions with a recommended answer each. It does not build until every required parameter is known.
- **Checks its own work.** Valid solids, size against parameters, interference between parts, screw against hole and counterbore, screw length against clamp thickness, fastener counts, BOM.
- **Exports** STEP, GLB, STL, a 2D drawing sheet (SVG: three views, isometric view, overall dimensions, parts list, title block) and a JSON report with the source of every value: user, standard, derived, default or missing.

> Generated dimensions, materials, tolerances, fits and loads still need review by an engineer.

## Screenshots

| | |
| --- | --- |
| ![Hub bearing unit: 9 part types, 24 pieces, 29 checks passed](docs/images/hub-bearing-unit-3d.png) | ![Questions with recommended answers before the first build](docs/images/clarify-questions.png) |
| Hub bearing unit, built and checked | Questions before the first build |
| ![Inline-4 engine: block, crankshaft, 4 rods, 4 pistons, camshaft](docs/images/inline4-3d.png) | ![Generated 2D drawing sheet of the inline-4 engine](docs/images/inline4-drawing.png) |
| Inline-4 engine | Its generated 2D drawing |

## How it works

```text
brief ─► decompose into an assembly of standard and custom parts
      ─► parameters, each with a source ─► gap analysis
      ─► questions with recommended answers ─► answers become user parameters
      ─► build (STEP, GLB, STL, 2D drawing) ─► self-checks ─► up to 2 repair rounds ─► report
```

A language model (DeepSeek by default) only decomposes the brief and talks to the user. Deterministic Python code decides what is missing, looks up standards, places parts from their mates, builds the geometry with build123d and runs the checks.

| Directory | What it is |
| --- | --- |
| [`web/`](web/README.md) | React workbench: assembly tree, 3D viewer and 2D drawing, parameter sources, questions, checks, downloads |
| [`harness/`](harness/README.md) | Node service that runs the loop on `pi-agent-core` |
| [`geometry/`](geometry/README.md) | Python service: standards, part families, gap analysis, placement, geometry, checks, drawings |
| [`contract/api.ts`](contract/api.ts) | REST + SSE contract shared by `web/` and `harness/` |

[`docs/architecture.md`](docs/architecture.md) describes the design model, the loop and its limits.

The [five-layer handbook review inventory](docs/handbook-review/README.md) tracks extracted candidate tables, source references and unresolved quality flags. These materials are awaiting source review; they are not approved runtime rules.

## Quick start

Requirements: Python 3.11 with [uv](https://docs.astral.sh/uv/), Node.js 24 or newer, pnpm, and a DeepSeek API key.

```bash
# 1. Geometry service (port 8788)
cd geometry && uv sync && uv run uvicorn forgespec_geo.server:app --host 127.0.0.1 --port 8788

# 2. Harness (port 8787), in a second terminal
cd harness && npm ci && DEEPSEEK_API_KEY=... npm start

# 3. Workbench, in a third terminal
cd web && pnpm install && FORGESPEC_MOCK=0 pnpm dev
```

Open the URL Vite prints and try:

```text
直列四缸发动机：缸径 80、缸心距 90、行程 80，缸体高 230、宽 180；曲轴主轴颈 Ø55、连杆轴颈 Ø45；连杆中心距 140、厚 20；活塞直径 79、高 60、销径 20；顶置凸轮轴 Ø25、长 400、8 个凸轮
```

Plain `pnpm dev` runs the workbench against a built-in mock, without the backend.

Tests: `cd geometry && uv run pytest`, `cd harness && npm test`, `cd web && pnpm test:e2e`. GitHub Actions runs them on every push (`.github/workflows/ci.yml`); the handbook suite runs end to end on demand (`eval.yml`, needs the `DEEPSEEK_API_KEY` secret).

## Status

This is a prototype. Results from real model runs vary: complex assemblies sometimes finish with a failing interference check, which the workbench reports instead of hiding. Involute gears (spur, helical, internal, rack, worm, bevel) mesh by construction; seals, timing pulleys, linear rails and most bearing series are not covered yet.

## Legacy prototype

The first prototype (`app.py`, `planner.py`, `cad_engine.py`, `static/index.html`) still runs with `./run.sh` on port 8000. The new stack does not depend on it; see the earlier [roadmap](docs/architecture-roadmap.md).

## License

[MIT](LICENSE).
