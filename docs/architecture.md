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

The HTTP adapter and headless callers both use `createHarness` in `harness/src/core/`. The core owns the SQLite session, phase and tool gates. A new brief starts in `decompose`; `parametrize` can stop in `clarify` before `build` and `check`. A follow-up on a finished design enters `revise` with the open comments. With `requiresApproval`, the checked job goes to `review` for a human decision. Without it, `done` ends the run without signing the job.

- `analyze_gaps` (deterministic) lists missing required params, conflicts and high-impact assumptions.
- While a required gap is open, `beforeToolCall` refuses `build`.
- `ask_user` may ask up to three questions per round, only about gaps the analysis returned, each with options and a recommended value. A question that covers several params must give each option as a JSON mapping of param to value. Asking ends the run; the answers come back as a new turn.
- A free-text message during clarify moves the session back to parametrize, so the model can write the values it contains.
- The standard-part shortcut can build an unambiguous standalone part without calling the model. It uses the same catalog comparison as model-driven edits.
- After a build, part checks (valid BRep, bbox against params) and assembly checks (interference, screw and hole fit, screw length against clamp length plus engagement, BOM) run in `geometry/`.

## From a catalog hit to a reviewed job

An exact hit identifies a catalog row; an approximate hit suggests a candidate to compare. Neither says the row meets the brief. For supported callouts, geometry tries candidates on disposable designs and records the source and verdict for each constraint: `satisfied`, `contradicted` or `unknown`. A unique supported match can be applied if no unresolved alternative remains. Ambiguity, truncated results or missing part evidence require clarification; a conflicting row cannot silently replace the requested part.

For example, choosing M12 for a UCP 208 requested with M14 creates a proposal, not a design edit. Human acceptance rechecks the base revision, locks, row and changed values. The applied revision records the original and accepted values and the author. It does not prove M14 fits. A selected size 20 rail can likewise enter the design while its installed carriage offset is unknown; the required placement gap still blocks the build.

Read `head` for the applied design. Proposals keep their own snapshots without moving it. Part and parameter locks constrain edits; model edits to an approved design become proposals. Comments retain the revision and anchor they refer to even after another edit. `undo` appends a restoration rather than deleting history. A preview may outlive its revision: compare `build.revisionId` with `head` before using the job's checks.

`build.signOff` names the human reviewer, revision and job. Approval requires the current job, no required gaps, passing reviewed checks, a passing job check for each revision obligation and evidence for each requested probe. A closed brake can build with passing contact checks while released clearance has no checker. The release obligation then blocks sign-off, even if no evaluation probe was supplied. The reviewer identity is a caller-supplied audit label, not authentication.

The [harness guide](../harness/README.md) shows how to reopen a `.forgespec` folder in a fresh store. Reading saved designs, revision decisions, comments and job files needs neither geometry nor model access; import does not rebuild or revalidate them. The same guide documents the startup model registry for design, vision and reviewer roles. A configured reviewer model cannot sign a job.

The [headless gate](../eval/README.md#m8-paired-catalogue-gate-170) runs eight frozen requests through the core and HTTP with scripted model responses and real geometry. A correct clarification or refusal passes the behavior test. Engineering pass requires executed evidence for every required relationship in the original request. Neither metric measures live model reliability or certifies the full handbook inventory.

## Image evidence in the design loop

1. **Observe.** The harness stores the original uploads. The vision model reads views, features, printed callouts and candidate references; the design model receives those observations. A text box locates ink, not the endpoints of a physical dimension.
2. **Design.** Decomposition proposes parts, interfaces and mates. Observations are evidence for that design, not authority to invent hidden parts, standard designations or dimensions. An unscaled estimate can use family defaults; their source remains `default`.
3. **Resolve.** Geometry analyzes physical spans in original pixels with an explicit axis. Each measurement sample records its image, target box/axis, reference box/axis, reference length, projected value and uncertainty. A unique standards lookup or size rule has its own provenance. `survey.conflict` and `survey.uncertain` go through the existing required-gap path. Accepting a recommendation is an answer, not independent evidence that the recommendation was true.
4. **Build and check.** Mates place instances. Numeric checks cover geometry, fit and interference. A drawing review against the design is distinct from a paired review against an input image. The latter's `input:<imageId>:` checks are per view: a failure means mismatch, a warning or absent `review:match` leaves the view indeterminate. Neither kind of visual review certifies dimensions.
5. **Regress.** Keep a reviewed failure and its opposite using the [image cases](../harness/eval/images/README.md) and the main harness's #100 capture/replay workflow. Evaluate end-to-end with the same runner and #101 metric definitions. A scoped fixture such as `hub_mount_interface.json` tests a mounting flange and bolts; `spindle_front_support.json` tests a journal and bearing pack. Neither fixture establishes the shape or size of a photographed hub or an entire spindle.

An image comparison is evidence about a view, not human sign-off on the revision and job.

## Why pi-agent-core and not the full pi coding agent

The harness uses only `@earendil-works/pi-agent-core` (the agent loop, tool hooks and events) and `@earendil-works/pi-ai` (the DeepSeek provider, imported by subpath). The coding-agent package adds file and shell tools, skill and extension discovery, JSONL sessions, compaction and a TUI, none of which this service needs. Measured on one machine, importing the two packages took 36–47 ms and 66 MB RSS against 492–566 ms and 141 MB for the coding agent.

## Known limits

- Custom families cover prismatic and turned parts with hole patterns. Engines, turbines and legged robots need new families (revolved profiles, blade arrays, crankshafts, wheels, joints) before they can be modelled beyond rough blocks.
- Placement handles fastened screws, ±Z coincident faces and centred coaxial parts; unconstrained parts are laid out along +X with a warning.
- Counterbore rules cover ISO 4762 only.
- STEP product names are ASCII; Chinese part names fall back to the part id.
- The model's closing summary is free text and can misstate facts; the check results and the report are authoritative.
- Generated parts still need engineering review before manufacture.
