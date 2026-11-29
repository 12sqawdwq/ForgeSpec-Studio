# ForgeSpec Studio

**Describe a mechanical part or assembly in plain language and get parametric CAD in which every dimension has a recorded source.**

A language model breaks the brief into standard parts and custom parts and asks about what is missing. Deterministic Python code decides which information is missing, looks up standard dimensions, builds the geometry with build123d and checks the parts and the assembly. Building stays blocked until every required parameter is known.

> Generated dimensions, materials, tolerances, fits, loads and safety assumptions still require engineering review.

![ForgeSpec Studio workbench after building a mounting block with four ISO 4762 M6 screws](docs/images/forgespec-workbench.png)

A 38-second recording of the full loop is in [`docs/media/forgespec-demo.mp4`](docs/media/forgespec-demo.mp4).

## How it works

```text
brief ─► decompose into an assembly (standard parts + custom parts)
      ─► parameters, each with a source: user / standard / derived / default / missing
      ─► gap analysis ─► up to 3 questions per round with recommended answers ─► answers become user params
      ─► build (GLB, STEP, STL) ─► part and assembly self-checks ─► report
```

| Directory | What it is |
| --- | --- |
| [`web/`](web/README.md) | React + Vite workbench: assembly tree, 3D viewer, parameter sources, question cards, checks, exports |
| [`harness/`](harness/README.md) | Node service running the loop on `pi-agent-core`, with DeepSeek as the default model |
| [`geometry/`](geometry/README.md) | Python service: standards, custom part families, gap analysis, build123d geometry, checks |
| [`contract/api.ts`](contract/api.ts) | REST + SSE contract shared by `web/` and `harness/` |

[`docs/architecture.md`](docs/architecture.md) describes the design model, the loop and its limits.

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

Open the URL Vite prints and try `生成一个 100x60x20mm 安装块，四角 M6 沉孔`. The workbench also runs without the backend: plain `pnpm dev` uses a built-in mock of the contract.

Tests: `cd geometry && uv run pytest`, `cd harness && npm test`, `cd web && pnpm test:e2e`.

## Legacy prototype

The first prototype (`app.py`, `planner.py`, `cad_engine.py`, `static/index.html`) is still here and still runs with `./run.sh` on port 8000. It plans with keyword rules, builds with CadQuery and writes manifests and assurance reports per job. The new stack does not depend on it; see the earlier [roadmap](docs/architecture-roadmap.md).

## License

[MIT](LICENSE).
