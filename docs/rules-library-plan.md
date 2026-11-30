# Rule library: phase 2 implementation plan

Approved on 2026-11-30. Keep this file current as the work proceeds. Coverage per principle is tracked in `docs/rules-coverage.md`.

## Status

Done (branch `rules-engine`):
- Rule format and loader: `geometry/forgespec_geo/rules/` validates `geometry/forgespec_geo/data/rules/*.json` with pydantic (`extra=forbid`), rejects duplicate ids and unknown param groups, and compiles every expression.
- Safe expression language for derivations (`rules/expr.py`): numbers, strings, `+ - * /`, unary minus, `or` fallback, `round/min/max/int/float/ceil`, and registered domain functions. A missing input derives nothing.
- The engine tables `INHERIT`, `LAYOUT_CLONES`, `THREAD_PARTNERS`, `BOLT_SIZE_PARAMS`, `TAPPED_DEPTH_PARAMS`, `LAYOUT_AXES`, `MOUNT_FACES` and `BLOCK_SHARED` now live in `data/rules/engine.json` as 23 rules of four kinds: `inherit`, `bolted_joint`, `mount_face`, `layout_axis`. The analysis reads them through `rules`. A dump of every table and every derivation on four sample inputs (including string-valued and empty ones) is identical before and after the migration.
- Provenance: derived params end their rule text with `[rule id]`, and gaps carry `ruleId`, which the harness passes to the model in its gap summary. `GET /rules` serves the catalogue.
- Self-tests: `geometry/tests/test_rules.py` runs every rule's examples and checks that each rule names existing families, params and interfaces. It found that `cap_height_mm` was in the shared block layout but not declared on `engine_block`, so it never propagated; it is now declared.

Next, in order:
1. Measure against the phase 1 baselines (held-out, tuned, dev) from the eval thread.
2. Layer 1 data. Scope (2026-11-30): every standard-based table in the handbook; a layer is done only when its coverage in `docs/handbook-coverage.md` is complete, and L2 starts after L1. The inventory of all 6046 handbook tables with a proposed layer is `geometry/tools/handbook/inventory.csv` (2093 proposed L1). Started: `forgespec_geo/data/library/` holds one JSON file per standard with its handbook source and a checked/unverified status, compiled into SQLite; GB/T 276, 196, 1095, 1800.1, 894.1 and 1357 are in. Next: fasteners (GB/T 5782/5783, 70.1, 6170, 97.1, 93, 119), fundamental deviations (GB/T 1800.2), roller chains (GB/T 1243), tapered roller bearings (GB/T 297), keys (GB/T 1096).
3. Move the remaining hard-coded rules in `analysis.py` into rule kinds (check and repair steps, not only derivations).
4. Gear and housing families, then the first layer 5 schemes and the scheme catalogue tool for the model.
5. Recommended answers validated by the rules before the user sees them.
6. GB/T drawing output.

## Goal

Replace per-case patches with external rule libraries. Code executes the rules, and the model connects to them through a parametric interface. The model only picks a scheme from layer 5 and fills in the parameters the brief states. Code then derives, checks and repairs everything else, and composes the geometry and the drawing from the rules. A skill or prompt that consists only of documentation is not enough. Acceptance runs showed that DeepSeek ignores rules that live only in prompts: it recommended a 5 mm piston and a 15 mm rod big end, used 36 tool calls guessing a screw length, and added an offset that pushed the camshaft through the valve cover. These failures stopped only when code enforced the rules.

## Five layers

Each layer is declarative data, not code. Standards basis: GB/T first. Record the equivalent ISO next to it, and use the GB/T values wherever they differ. Lookups accept both GB/T and ISO designations, and existing ISO entries keep working.

1. **Standard data.** Threads: GB/T 196 / 197 (ISO 724 / 965). Fasteners:
   - GB/T 70.1 (ISO 4762)
   - GB/T 5782 (ISO 4014)
   - GB/T 5783 (ISO 4017)
   - GB/T 6170 (ISO 4032)
   - GB/T 97.1 (ISO 7089)
   - GB/T 93 spring washer (no ISO equivalent)

   Bearings: GB/T 276 (ISO 15), GB/T 283, GB/T 297, with the designation rules in GB/T 272. Keys: GB/T 1095 and GB/T 1096. Retaining rings: GB/T 894 (shaft) and GB/T 893 (bore). Pins: GB/T 119.1 (ISO 2338) and GB/T 117 (ISO 2339). O-rings: GB/T 3452.1. Gear modules: GB/T 1357 (ISO 54). Standard sizes and preferred numbers: GB/T 2822 and GB/T 321.
2. **Standard-part rules.** Size series and preferred lengths. Thread engagement length: steel 1d, cast iron 1.25d, aluminium 2d (the values the analysis uses today), taken from design handbook practice rather than a GB clause, so label it that way. Tap drill and thread depth. Fits per GB/T 1800.1/.2 (ISO 286). Property classes per GB/T 3098.1 (ISO 898-1).
3. **Custom-part rules, by process.**
   - General: minimum wall, hole edge distance, hole spacing, minimum feature size, and general tolerances per GB/T 1804 (ISO 2768-1).
   - Holes: clearance holes per GB/T 5277 (ISO 273), countersinks and counterbores per GB/T 152.2/152.3.
   - Machining: chamfers and fillets, undercuts, and grinding-wheel overrun grooves per GB/T 6403.5.
   - Casting: draft, uniform walls.
   - Sheet metal: bend radius, minimum flange, hole-to-bend distance.
   - Printing: overhang and minimum wall.
4. **Joint patterns.** Each pattern lists the standard parts it needs, the rules it calls, and how it computes positions. Model offsets are never used. Patterns:
   - tapped joint
   - through bolt with nut
   - stud
   - dowel location
   - key
   - press fit
   - bearing seat with shoulder and ring or cover
   - gear mesh, with centre distance (z1+z2)·m/2 and module and pressure angle checked
   - belt or chain
   - slider-crank
   - hinge or pin
   - slide rail
   - axial stack on a shaft or casing
   - face mount
5. **Assembly schemes.** Reusable subassembly templates built from layers 2–4, each with fixed typed ports. First batch:
   - bearing-supported shaft
   - bolted cover or housing
   - single gear stage
   - planetary stage
   - motor + coupling
   - cylinder / piston-rod set
   - two-support rotor
   - lead-screw slide
   - hinged arm link

   Add or reorder schemes based on what the held-out baseline actually needs. The interim baseline found missing gear and housing families, and too few bearings, keys and threads above M16.

**Drawing output.** The 2D drawing must follow GB/T drawing standards:
- GB/T 14689 sheet sizes
- GB/T 10609.1 title block and GB/T 10609.2 parts list
- GB/T 4457.4 line types
- GB/T 4458.1 views and GB/T 4458.4 dimensioning
- GB/T 4459.1 simplified thread representation
- GB/T 131 surface roughness and GB/T 1182 geometric tolerances

The parts list carries the GB designation, for example "GB/T 70.1 M12×90 ×10, 12.9". The current `drawing.png` does none of this; treat it as a separate work item after the rule engine.

## Rule format

One schema for every layer, for example:

```yaml
id: joint.tapped.engagement
layer: standard_part        # standard_data | standard_part | custom_part | joint | scheme
basis: {gb: "GB/T 3098.1", iso: "ISO 898-1", clause: "table x", source: handbook|standard, confidence: 1-5}
priority: 50                # user value > scheme constraint > standard derivation > model guess
applies_to: {joint: tapped_hole}
inputs: [thread_d, tapped_material, clamp_length]
derive: {min_length: "clamp + k(material) * d"}   # overrides values whose source is default (model guess)
check:  {screw_length: ">= min_length", into_depth: "<= hole_depth"}
repair: [pick_preferred_length, bigger_size_question] # try in order; ask the user last
stage: in_process           # pre | in_process | post
message_zh: "螺钉长 {L} mm 短于所需 {need} mm"
examples: {pass: {...}, fail: {...}}               # become regression tests automatically
```

Store only values, standard numbers, edition years and table or clause numbers. Never store standard text. The official source is openstd.samr.gov.cn. Non-adopted GB/T standards are readable there. Standards adopted from ISO (many fastener standards) show only their bibliographic record there, and the published text is for personal study only. For adopted standards, take the geometry from bd_warehouse ISO data and record the GB/T differences, with a lower confidence until they are verified.

## How it plugs into the system

1. **Generic rule executor in the geometry service.** The analysis loads the rule files and runs derive → check → repair in priority order. Adding a rule adds data, not code. Migrate the hard-coded rules into this form:
   - `analysis.py`: `_piston_height_rule`, `_deck_rule`, `_crank_tail_rule`, `_tapped_depth_rule`, `_rod_big_end_fit`, `_derive_bores`, `_bore_fit_rules`, `_hole_rules`, `_shape_rules`, `_limit_rules`, `_fill_positions`, `_complete_bolted_joints`, `_inherit_params`, `_retarget_mounts`, `_layout_axis_offsets`, `_check_stack_bases`.
   - `engine.py` tables: `INHERIT`, `BLOCK_SHARED`, `LAYOUT_CLONES`, `THREAD_PARTNERS`, `BOLT_SIZE_PARAMS`, `TAPPED_DEPTH_PARAMS`, `LAYOUT_AXES`, `MOUNT_FACES`.

   Mapping:
   - `INHERIT`, `LAYOUT_CLONES` and `BLOCK_SHARED` become parameter passing through scheme ports, as a shared layout group.
   - `THREAD_PARTNERS` and `BOLT_SIZE_PARAMS` become the bolted-joint pattern.
   - `MOUNT_FACES` becomes a port-type compatibility matrix.
   - `LAYOUT_AXES` means each scheme owns its frames and ignores model offsets.
   - The piston, deck and crank tail rules become checks and repairs of the piston-set and slider-crank schemes.
   - Stack bases become an input constraint of the axial-stack pattern.

   When this is done, the inline-4 engine and the turbofan must be pure compositions of schemes, with no engine-specific code.
2. **Parametric tool interface for the model.** The model does not read rule text. Tools expose three things:
   - A scheme catalogue, one line per scheme: id, purpose, typed ports.
   - Each scheme's parameters with their allowed ranges.
   - Structured check feedback: the part, the parameter, the violated rule id, and a recommended value.

   The decompose schema uses enums for scheme ids, port names and mate types, so the model cannot invent interfaces. Port types follow AssemCAD (arXiv 2607.05123): bolt seat, shaft, bore, gear mesh, internal and external thread, press fit, flat face, clearance hole, counterbore seat, hole, snap fit. Add our existing axis, plane and multi-position hole sets. The compatibility matrix rejects mismatches during analysis. Add gear_mesh, press_fit and thread_engage mates.
3. **Short guidance doc for the model.** It covers only which scheme to choose for which need, plus a few full examples. Retrieve only the relevant entries per brief so that the context stays small for DeepSeek.

## Required behaviours

- **Repair in code first.** Code tries preferred lengths and the next size up. If that fails, the model gets the structured feedback. The user is asked last.
- **Validate recommended answers.** Every recommended answer must pass the rule checks before the user sees it. No generic scale estimate may be offered unchecked; today only the piston height has a specific recommendation.
- **Traceability.** Every derived value records its rule id and standard number. These go into the check report and into the drawing's parts list.
- **Self-testing rules.** Each rule's pass and fail examples run as tests, so conflicts between rules show up immediately.
- **Coverage list.** Keep `docs/rules-coverage.md` per layer. Each principle is marked implemented, partial or missing, with its basis. Use AssemCAD's 10 axiom categories (foundations, constraints, kinematics, bearings, gears, structural, power/shafts, sequencing, fastening, hinges) as the outline. Prioritise by frequency in the held-out failures.

## Reusable material and licences

- bd_warehouse (Apache-2.0, already used): fastener and bearing geometry.
- cq_gears (Apache-2.0): involute spur, helical, ring, planetary, bevel and rack gears. It is CadQuery-based; adapt it or port its maths.
- build123d-parts-lib (MIT): reuse its YAML style with source, confidence and last-verified fields.
- FreeCAD Fasteners WB (LGPL) and RotorMachAgent (AGPL, which has GB keys, circlips and round nuts as JSON): use them only to cross-check values. Do not copy their data.
- AssemCAD paper (CC BY 4.0): cite it and reuse its structure, but write our own rules and axioms.

## Verification already done for the worked example (M12 head bolt)

The following values were checked:
- GB/T 70.1 M12 has head Ø18, head height 12, socket 10 and pitch 1.75.
- Clamp length 57.5 mm and engagement 2d = 24 mm in A356 give a minimum length of 81.5 mm. The next GB/T 70.1 preferred length is 90, so the bolt is M12×90.
- The GB/T 5277 medium clearance hole is Ø13.5.
- The GB/T 152.3 counterbore for a socket head M12 is Ø20 × 13.

Re-check every table you add against the official text and record who verified it and when.

## Measurement

The baseline has to finish before the work starts. Report:
- Held-out pass rates per assembly before and after.
- Engine and turbofan scenarios, with no regression allowed.
- Tool calls per session.

Do not tune rules against held-out briefs. Use the dev set for tuning. Commit and push after each important change.
