# ForgeSpec Studio architecture

ForgeSpec Studio turns a CAD brief into a parametric assembly whose every dimension has a recorded source. A language model decomposes the brief and asks about missing information; deterministic Python code decides what is missing, builds the geometry and checks it.

![Workbench after building a hub bearing unit](images/hub-bearing-unit-3d.png)

A 3-minute recording of the loop, two assemblies and their 2D drawings is in [`media/forgespec-showcase.mp4`](media/forgespec-showcase.mp4).

## Services

```text
web/ (React workbench) ──REST + SSE (contract/api.ts)──► harness/ (Node, pi-agent-core) ──HTTP──► geometry/ (Python, build123d)
                                                                │
                                                                └─► DeepSeek via @earendil-works/pi-ai
```

| Directory | Role | Port |
| --- | --- | --- |
| `contract/` | `api.ts`: the REST + SSE contract and the `DesignSpec` types shared by web and harness | |
| `geometry/` | Standards table, custom part families, gap analysis, placement from mates, self-checks, GLB/STEP/STL export. No model calls. | 8788, localhost only |
| `harness/` | One agent per design session, the phase machine, tool gates, SQLite session store, SSE bridge | 8787 |
| `web/` | Workbench UI; can run against an in-process mock of the contract | any |

The original prototype (`app.py`, `planner.py`, `cad_engine.py`, `static/index.html`) is still in the repository and still runs; the new stack does not import it.

## Design model

- An **assembly** is part instances plus mates (`fastened`, `coincident`, `coaxial`). Placement comes from the mates, not from coordinates written by the model.
- A **standard part** is a standard number, a designation and attributes (`ISO 4762`, `M6x20`, grade). Its dimensions come only from `geometry/forgespec_geo/data/standards.json`.
- A **custom part** has a function, a family (`block`, `plate`, `flange`, `shaft`, `spacer`, `bracket`), a process, a material and interfaces.
- Every dimension is a **param** with a source: `user`, `standard`, `derived` (with its rule, for example `ISO 273 medium: M6 -> 6.6`), `default` or `missing`.

## The design loop

The harness drives the phases in code: decompose → parametrize → clarify → build → check. In each phase the model sees only that phase's tools.

- `analyze_gaps` (deterministic) lists missing required params, conflicts and high-impact assumptions.
- While a required gap is open, `beforeToolCall` refuses `build`.
- `ask_user` may ask up to three questions per round, only about gaps the analysis returned, each with options and a recommended value. A question that covers several params must give each option as a JSON mapping of param to value. Asking ends the run; the answers come back as a new turn.
- A free-text message during clarify moves the session back to parametrize, so the model can write the values it contains.
- Briefs that name only a standard part (for example `M10x50 六角头螺栓 8.8 级`) are looked up and built in code without calling the model.
- After a build, part checks (valid BRep, bbox against params) and assembly checks (interference, screw and hole fit, screw length against clamp length plus engagement, BOM) run in `geometry/`.

## Why pi-agent-core and not the full pi coding agent

The harness uses only `@earendil-works/pi-agent-core` (the agent loop, tool hooks and events) and `@earendil-works/pi-ai` (the DeepSeek provider, imported by subpath). The coding-agent package adds file and shell tools, skill and extension discovery, JSONL sessions, compaction and a TUI, none of which this service needs. Measured on one machine, importing the two packages took 36–47 ms and 66 MB RSS against 492–566 ms and 141 MB for the coding agent.

## Known limits

- Custom families cover prismatic and turned parts with hole patterns. Engines, turbines and legged robots need new families (revolved profiles, blade arrays, crankshafts, wheels, joints) before they can be modelled beyond rough blocks.
- Placement handles fastened screws, ±Z coincident faces and centred coaxial parts; unconstrained parts are laid out along +X with a warning.
- Counterbore rules cover ISO 4762 only.
- STEP product names are ASCII; Chinese part names fall back to the part id.
- The model's closing summary is free text and can misstate facts; the check results and the report are authoritative.
- Generated parts still need engineering review before manufacture.
