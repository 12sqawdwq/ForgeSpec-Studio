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
- Every dimension is a **param** with a source: `user`, `standard`, `derived` (with its rule, for example `ISO 273 medium: M6 -> 6.6`), `measured`, `default` or `missing`.

## The design loop

The harness drives the phases in code: decompose → parametrize → clarify → build → check. In each phase the model sees only that phase's tools.

- `analyze_gaps` (deterministic) lists missing required params, conflicts and high-impact assumptions.
- While a required gap is open, `beforeToolCall` refuses `build`.
- `ask_user` may ask up to three questions per round, only about gaps the analysis returned, each with options and a recommended value. A question that covers several params must give each option as a JSON mapping of param to value. Asking ends the run; the answers come back as a new turn.
- A free-text message during clarify moves the session back to parametrize, so the model can write the values it contains.
- Briefs that name only a standard part (for example `M10x50 六角头螺栓 8.8 级`) are looked up and built in code without calling the model.
- After a build, part checks (valid BRep, bbox against params) and assembly checks (interference, screw and hole fit, screw length against clamp length plus engagement, BOM) run in `geometry/`.

## Image evidence in the design loop

1. **Observe.** The harness stores the original uploads. The vision model reads views, features, printed callouts and candidate references; the design model receives those observations. A text box locates ink, not the endpoints of a physical dimension.
2. **Design.** Decomposition proposes parts, interfaces and mates. Observations are evidence for that design, not authority to invent hidden parts, standard designations or dimensions. An unscaled estimate can use family defaults; their source remains `default`.
3. **Resolve.** Geometry analyzes physical spans in original pixels with an explicit axis. Each measurement sample records its image, target box/axis, reference box/axis, reference length, projected value and uncertainty. A unique standards lookup or size rule has its own provenance. `survey.conflict` and `survey.uncertain` go through the existing required-gap path. Accepting a recommendation is an answer, not independent evidence that the recommendation was true.
4. **Build and check.** Mates place instances. Numeric checks cover geometry, fit and interference. A drawing review against the design is distinct from a paired review against an input image. The latter's `input:<imageId>:` checks are per view: a failure means mismatch, a warning or absent `review:match` leaves the view indeterminate. Neither kind of visual review certifies dimensions.
5. **Regress.** Keep a reviewed failure and its opposite using the [image cases](../harness/eval/images/README.md) and the main harness's #100 capture/replay workflow. Evaluate end-to-end with the same runner and #101 metric definitions. A scoped fixture such as `hub_mount_interface.json` tests a mounting flange and bolts; `spindle_front_support.json` tests a journal and bearing pack. Neither fixture establishes the shape or size of a photographed hub or an entire spindle.

M8 #56 concerns separating the harness core from its HTTP adapter; M7 adds no second session engine. M8 #61 owns human review and sign-off. Later work covers assembly requirements (#122), model-requested renders (#125), brief-derived shape assertions (#126) and parameter-specific visual questions (#127). An M7 paired comparison is not any of those guarantees.

## Why pi-agent-core and not the full pi coding agent

The harness uses only `@earendil-works/pi-agent-core` (the agent loop, tool hooks and events) and `@earendil-works/pi-ai` (the DeepSeek provider, imported by subpath). The coding-agent package adds file and shell tools, skill and extension discovery, JSONL sessions, compaction and a TUI, none of which this service needs. Measured on one machine, importing the two packages took 36–47 ms and 66 MB RSS against 492–566 ms and 141 MB for the coding agent.

## Known limits

- Custom families cover prismatic and turned parts with hole patterns. Engines, turbines and legged robots need new families (revolved profiles, blade arrays, crankshafts, wheels, joints) before they can be modelled beyond rough blocks.
- Placement handles fastened screws, ±Z coincident faces and centred coaxial parts; unconstrained parts are laid out along +X with a warning.
- Counterbore rules cover ISO 4762 only.
- STEP product names are ASCII; Chinese part names fall back to the part id.
- The model's closing summary is free text and can misstate facts; the check results and the report are authoritative.
- Generated parts still need engineering review before manufacture.
