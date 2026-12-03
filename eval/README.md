# Evaluation sets

- `catalog.jsonl`: single-part acceptance catalog (standard and custom parts).
- `handbook-suite.jsonl`: 83 catalogued 3D modelling cases covering all 23 parts of the Machinery Design Handbook (6th ed.), at three levels: part, subassembly and assembly. Each case has:
  - `prompt` and `style`: the brief sent to the harness (same fields as `harness/eval/*.json`);
  - `part`: handbook part number (篇);
  - `db`: search terms that must find the handbook tables the case takes its values from; `table` pins one expected table number;
  - `expect`: values and checks the built model must satisfy;
  - `support`: whether today's part families can build it (`supported`, `partial`, `missing`).

Database tier, no model and no API key: `cd geometry && uv run pytest tests/test_handbook_suite.py`.

The database tier also audits the O-ring, V-belt and tapered-pair support labels against exact dimensions in the installed families and standards. A nearby size is partial support, not permission to change the brief. Other labels remain catalogue judgments.

End to end through the harness: `cd harness && node eval/run.mjs ../eval/handbook-suite.jsonl out.json` (`ONLY=id1,id2` selects cases). The run uses the configured model API.

For #40, preview the exact full batch offline: `ONLY=all REPEAT=1 node harness/eval/run.mjs --plan eval/handbook-suite.jsonl`. This exits before any service request. Only after funding and dispatch approval, use `cases=all`, `repeat=1` in `eval.yml`; blank selects supported cases only. The summary gives raw pass/evaluated by handbook part, separate provider errors and failure evidence by case/session. A partial artifact from an interrupted workflow is not a full-suite result.

Standard values in `expect` are review references from the published standards. The evaluator does not interpret free text as an executable threshold or promote a `support` label to an engineering result.

From `harness`, `node eval/summarize.mjs --record results.json` appends one batch row to `eval/results/history.csv` and regenerates the trend in `eval/BASELINE.md`. Run the driver and harness from the same clean revision. The gate compares the last reviewed row with the same model and case IDs/repetitions. A new cohort has no comparison. Review and commit both files from the workflow artifact to promote a baseline; CI never pushes them. Do not promote an incomplete run or compare changed prompts under reused IDs.

`core_match` is the fraction of scored sessions containing all independently listed core part families in `core-families.json`; extra families and quantities are not scored. Unlabelled cases are excluded, not failures or successes. `build_rate` counts sessions with a build (non-null bbox for the historical tuned run); `check_rate` is passing checks divided by executed checks, including warnings in the denominator. Neither is an engineering acceptance rate. `rounds`, `tools` and `usd` are session means; cost is reported model list cost, not an invoice. Missing measurements are blank, not zero. Provider failures invalidate the gate. A rate loss over 10 percentage points, a mean increase over 25%, or loss of a previously measured metric fails the comparison.

## Decomposition scoring

`harness/eval/decomposition.json` freezes **DesignSpec-level** labels from the original prompts in `eval/handbook-suite.jsonl`, `harness/eval/tuned.json` and `harness/eval/heldout.json`. Keys are scenario IDs; use the matching prompt, its reviewed catalogue notes, and the registered families/interfaces to review a label. Do not derive labels from a model response. Quantity means instances of a registered family: one `bearing_pair` models two bearings, and one `disc_spring` can model a whole stack. This metric does not inspect internal solids, accept a substitute standard, or certify that the catalogue generator meets the full brief.

For the handbook there are 111 family-presence, 108 exact quantity and 13 explicit mate labels across 81 of 83 cases. The LX3 coupling and integrated hub bearing unit have no reviewed decomposition labels. An annotated case is not necessarily fully labelled. A null quantity, an unknown engineering input, and unreviewed constraints do not earn points. `closed` means the requested family set is exhaustive; otherwise an unlisted family is unlabelled. `closedMates` makes the same distinction for an exhaustive mate set.

The driver counts installed instances (multiplying nested quantities) and resolves explicit mates through subassembly ports. A mate label tests type and unordered end families; a `.port` suffix pins the interface as well. It does not test geometry, stack placement, relative pose or DOFs. Each label is one item regardless of quantity. An unexpected family or mate in a closed set contributes one additional incorrect item per distinct unexpected family or edge. Too few or too many copies fail the quantity item. The summary reports missing, extra and wrong connections separately from unlabelled or unverified items.

`decomposition` is correct/tested, paired with `evidence_rate` (tested/required) and annotated/evaluated session counts. Required counts include the scored extras. Missing evidence is unverified and remains in required; a zero denominator yields no metric. Both rates are gated. Legacy session JSON has declared families, not an instance graph: it can score declared presence but cannot prove multiplicity or mates. Replay without services: `node harness/eval/summarize.mjs harness/eval/results/baseline-tuned.json`.

## Fixed-case engineering acceptance

See also the [decomposition scoring rules](#decomposition-scoring). A decomposition score describes a design proposal, not an inspection of its built geometry.

Freeze a manifest before generating the model. Give each required relationship a stable `id`, `target` (part/interface), `condition` (pose or operating condition), `unit`, `basis` (drawing, standard, user answer or explicit fixture assumption), and `expected`. Use `{ "min": 9.9, "max": 10.1 }` for an inclusive interval, or `{ "equals": "P" }` for an exact string, boolean or finite number. For a required but unknown input, test the presence of a confirmed input or mapping and record what is missing; never invent a nominal threshold. Split independent obligations into separate IDs. Do not derive the list from built parts, emitted mates, or checks that succeeded.

For each actual run, record observations from the final artifact at the declared target and condition, not generator settings. Supply a packet with `caseId` and `evidence`: one row per executed requirement with `requirementId`, `observed`, the matching `unit` and `source` (identify the run/artifact and how it was measured). A packet belongs to one build; never reuse a successful packet across replays. The gate compares supplied measurements; it cannot authenticate their origin. If an inspection ran and found a required stop absent, report `observed: false`; if the inspection did not run, omit its row. If input is missing, use `{ "requirementId": "…", "missing": "Which side is the locating end?" }`. Only the manifest author can declare `notApplicable`, with a nonempty reason instead of a criterion. Duplicate or foreign IDs are invalid.

From the repository root (Node 24.2+; no model, service or dependency install):

```
node harness/eval/acceptance.mjs eval/acceptance/demo.json eval/acceptance/demo-observed.json
node harness/eval/acceptance.mjs eval/acceptance/demo.json eval/acceptance/demo-missing.json
```

The synthetic observation yields `proven`, `coverage: {"tested":1,"required":1}`, `engineeringPass: true` (exit 0). Missing evidence yields `unverified`, reason `no executed evidence`, coverage 0/1 and `engineeringPass: false` (exit 1). A measured mismatch is `contradicted`: it counts as tested but cannot pass. `not_applicable` does not enter the denominator. Empty, all-inapplicable, partial and missing-support cases cannot pass. This example proves no real assembly.

`harness/eval/run.mjs` uses the same manifest fields on a scenario and the same packet under `build.acceptanceEvidence`. Without a packet it reports unverified requirements. A requirement with a `measure` probe is sent to the harness (never its expected value), which fills the packet from the built job; see `harness/eval/images/README.md`. `workflowComplete` records phase `done`, `pass` retains the legacy build/check outcome, and `acceptance` reports the relationships, observations and coverage. A live engineering pass also requires the legacy pass and no open required gaps. Historical results without the gate are excluded from its metrics. Replay packets from fixed-case checkers with the CLI; supplying a packet does not require calling the model. The catalogue (#39), model runs (#40), failure replays (#100) and per-commit metrics (#101) remain distinct.

### Assembly coverage matrix

These are scoped requirements or named deferrals, **not** nine implemented checkers. #144 supplies reconciliation; #145, #146 and #143 supply their own domain measurements and run evidence. Deferred design, process or certification work is not a geometric pass (#122).

| Review category | Fixed-case obligation or explicit dependency | What would distinguish a failure or an unknown |
| --- | --- | --- |
| Datums and retained degrees of freedom | #146: compare oriented mating-face frames and port centres against the independent valve drawing. General DOF analysis deferred (#107/#109). | A reversed face can keep the same hole count. |
| Location versus clamping | P17 housing location and six cross-split clamp paths need separate inspection; deferred to #35/#122 outside the #145 gear/support slice. | A coincident bolt count provides no evidence of pin engagement or clamp path. |
| Axial retention and thermal travel | #145: measure available travel of the specified floating ring in its cold installed pose. | Cold contact at both ends contradicts required free travel. Thermal suitability needs operating inputs. |
| Fits and tolerance stacks | Worst-case end-cover closure requires signed limit dimensions; defer to #131/#122. | Positive nominal clearance alone leaves the worst-case chain unverified. |
| Motion and power path | #145: measure gear-face overlap and shaft spacing; evaluate signed ratio with the input and sign convention frozen. | Axial displacement can remove overlap without changing the ratio. Load capacity is outside scope. |
| Stroke and clearance | Continuous swept clearance and stroke checks deferred to #112/#122; neither fixed static pose proves a sweep. | Endpoint clearance cannot exclude a mid-stroke obstruction. |
| Insertion/removal and tool access | Defer insertion-order and tool-envelope evidence to #134/#135. | A valid final solid does not show that the part or tool can reach it. |
| Seals, lubrication and functional ports | #146: trace face-to-side passages and compare external destinations to a separate P/T/A/B map. | Swapped P/T destinations can retain identical solids and mounting holes. This is not a pressure test. |
| Missing evidence and clarification | #143: link visible measurements to the image or user answer and identify unobservable hidden fits. #146: require the mating map. | Missing scale, section or destination stays unverified; a recommendation is not a measurement. |
