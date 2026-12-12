# ForgeSpec Studio Industrial Iteration Plan

ForgeSpec Studio is evolving from a natural-language-to-CAD-JSON prototype into
a continuously tested CAD generation platform.

Core route:

```text
natural language -> CAD brief -> typed intent -> part plan -> deterministic generator
-> STEP/STL/JSON/URDF export -> validation -> repair loop -> regression corpus
```

## Principles

- Do not patch individual prompts with one-off templates.
- Do not let LLM output become final manufacturing geometry without validation.
- Do not treat visual preview as validation.
- Keep standard parts, assemblies, robot mechanisms, and ordinary parts on
  separate auditable paths.
- Every capability improvement must add or update tests and regression prompts.

## Stages

### Stage 0: Stabilize Current MVP

Entry: current FastAPI/CadQuery service runs and exports STL/JSON.

Completion:
- API health, config generation, build, and file listing pass smoke tests.
- `.env`, outputs, caches, and local reference repos stay out of git.
- README and deployment docs avoid keys, public IPs, and personal paths.

### Stage 1: Brief + Intent Layer

Completion:
- `brief.py` extracts main object, components, outputs, dimensions, standard
  mentions, and assumptions.
- `intent.py` classifies requests into standard part, single part, multi-part
  assembly, robot description, or inspection/modification.
- LLM output is treated as a candidate, not as final truth.
- Target drift checks reject broad assemblies that collapse into one hardware
  item.

### Stage 2: Part Plan Layer

Completion:
- `planner.py` converts brief + intent into a deterministic part plan.
- Standard part expansion happens inside planning and cannot override the main
  object.
- Plans include main object, components, interfaces, assumptions, source, and
  warnings.

### Stage 3: STEP-first Export

Completion:
- STEP export exists alongside STL.
- STL remains a secondary preview/download artifact.
- `/api/build` returns export paths and validation summary.
- Build outputs include source plan snapshots for reproducibility.

### Stage 4: Geometry Validation

Completion:
- `validation.py` reports bbox, solid count, part count, standard references,
  alignment status, warnings, and export status.
- Build errors return actionable repair reasons.
- Failed prompts/specs are saved into regression records.

### Stage 5: Standard Part Database

Completion:
- `standards/` covers fasteners, nuts, washers, dowel pins, bearings, keys, and
  circlips.
- Each family has parameter tables, default selection rules, deterministic
  generators, and regression tests.

### Stage 6: Assembly + Robot Capability

Completion:
- Assembly plans support links, joints, mates, frames, and optional URDF export.
- Robot prompts produce concept CAD plus structured link/joint data.
- The system does not claim production readiness without loads, motors,
  reducers, bearings, fits, and material constraints.

### Stage 7: Self-Improving Regression Loop

Completion:
- Every user-reported failure is classified, stored, tested, fixed, and rerun.
- Opposite examples are tested as well, such as:
  - A standard screw prompt should generate a screw.
  - An assembly mentioning screws should not become only screws.

## Failure Classes

- intent drift
- schema too narrow
- standard part hijack
- generator limitation
- CAD build failure
- frontend preview mismatch
- export failure
- network/provider failure

## Workbench follow-up: solid fastener details

Keep the reviewed-table build, live stages, per-part checks, assembly playback and STEP export on the same CAD path. Wheel bolts need helical threads, straight knurl teeth and tip chamfers; outer-ring holes and ISO 4032 nuts need tapped bores with entry chamfers. ISO 4762 and ISO 4017 screws need mating external profiles. Keep assumed values visible and thread tolerance classes unverified. Next, profile meshing and interference on larger fastener patterns before increasing preview detail.

Regression workflow (synthetic inputs only):

1. From `geometry`, run `uv run pytest -q tests/test_hub_unit.py tests/test_geometry.py tests/test_piping.py::test_bolted_joint_checks_count_length_and_alignment`. Check valid STEP solids, axial flank crossings and quarter-turn phase, tooth span, tip geometry, live vs offline fingerprints and interference outside declared press fits.
2. In the workbench, confirm the synthetic hub proposal, build, isolate a stud and the outer ring, compare both pitches with the table, mark a part reviewed, play through the final assembly layer and download STEP. Record elapsed time and compare the exported nodes with the final GLB. Change groove spacing outside its tolerance and check that the assembly failure remains visible.
3. Generate `ISO 4762 M8x30 socket head cap screw`, `ISO 4017 M10x40 hex bolt` and `ISO 4032 M8 nut`. Check the socket, threaded tips and bore in the viewer and in reopened STEP. Test a matching screw and nut with a non-integral number of pitches in the clamped stack.

## Iteration Checklist

Before each commit:

```bash
python -m py_compile app.py cad_engine.py llm.py preview.py schemas.py standard_library.py templates.py alignment.py brief.py intent.py planner.py validation.py
pytest
```

Before deployment:

```bash
curl http://127.0.0.1:$PORT/api/health
```

Public verification:

- `/api/health`
- `/api/generate-config`
- `/api/build`
- frontend serves the new JS
- `.env` is still ignored
