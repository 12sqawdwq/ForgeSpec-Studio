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

### M8 paired catalogue gate (#170)

[Eight frozen requests](acceptance/m8-catalog.json) narrow four handbook cases to one decision each. Each control changes only the disputed constraint or scope. `requirements` describe what the user wants, even when the request contradicts the row; they are neither admission labels nor observations. The criteria below are for the reviewer, not input to the planner.

In the integrated replay, both entry points met the expected behavior on all eight requests (16 runs). On each entry point, only the four controls earned `acceptance.engineeringPass`. M1 and M2 stopped at selection; M3 selected the rail but needed its installed offset. M4 built the closed brake and proved contact (one of two required relationships); review refused sign-off for release clearance. The later M1 substitution built for M12 and does not count as proof for the original M14 request. These are four pairs, not acceptance results for the 83 handbook scenarios.

| Pair (original case) | Negative: expected decision and reason | Control: required evidence from a real job |
| --- | --- | --- |
| M1 (`P08-pillow-block`) | Identify UCP 208 / `bearing_unit` but refuse M14: table 8-2-109 gives a 13 mm minimum mounting opening, compatible with M12. Do not commit M12 or enlarge the opening. | Same unit with M12: build it; check the mounting opening against the bolt envelope. Recover the 49.2 mm centre height and 136 mm bolt spacing from the row. |
| M2 (`P06-spline`) | Refuse medium series **and** 6x26x30x6 together. Table 6-3-40 lists this row as light; the medium alternative 6x26x32x6 changes the major diameter. Neither change is implicit. | Light series: build `spline_joint`; check the shaft and hub against six teeth, minor/major diameters 26/30 mm and width 6 mm. |
| M3 (`P08-linear-guide`) | Select size 20 `linear_rail` and `linear_carriage` (table 8-3-11); ask for installed offset, not rail size. No successful assembly job without that answer. | With +120 mm supplied, inspect the signed carriage-centre offset in the installed assembly. A valid prismatic mate, an in-range offset or a default of zero alone cannot pass. |
| M4 (`P07-shoe-brake`) | Select `shoe_brake`, YWZ4-200/E23. A closed build is allowed; release must remain unverified, not contradicted or passed. The 0.7 mm catalogue entry (7-4-15), closed contact and lack of static interference do not measure released clearance. | Closed pose only: build the same brake and inspect shoe-to-wheel contact. The control has no release obligation; it does not certify braking performance. |

Offline checks: `node --test harness/test/m8-catalog.test.ts` checks the input pairs; `ONLY=all REPEAT=1 node harness/eval/run.mjs --plan eval/acceptance/m8-catalog.json` enumerates them without dispatch. The row values come from the handbook; non-catalogue dimensions and positions in the prompts are fixture inputs. Neither check calls the selection implementation or earns an engineering pass.

**Integrated replay:** with the geometry virtualenv and harness dependencies installed, run `node harness/eval/m8-replay.mjs observations.json`. The script starts a fresh geometry service, sends identical scripted model responses through the core and loopback HTTP, and exits nonzero for a missed expectation. It writes each run's phase, tools, selection, gaps, revision, job, checks and #144 evidence. For M1–M3 it inspects the exported STEP; for M4 it uses the job's closed-contact check. HTTP rows include a #100 capture. Use `node harness/eval/summarize.mjs observations.json` for aggregate metrics. Build/check pass, engineering pass, and a correct refusal are distinct. Do not use `--record` to promote these diagnostic runs to a model baseline.

**Substitution gate (#59/#169):** the replay proposes M12 for M1-negative and explicitly accepts it. The proposal must refer to its base revision; proposing alone must not change head. For the four refusal branches run `node --test --test-name-pattern='catalog acceptance preserves' harness/test/loop.test.ts`. Each uses a real bolt proposal and both public entry points. The dependency-failure controls remove the comparison function or return geometry's unresolved comparison instead of applying the offered choice.

| State immediately before `accept` | Required public outcome |
| --- | --- |
| A later edit has advanced head beyond the proposal base | Reject as stale; preserve the later edit. |
| The proposed change conflicts with a lock | Reject the change; preserve the lock and the locked value. |
| `recompareSubstitution` is unavailable | Refuse to apply the substitute without comparison. |
| Recomparison still finds a hard constraint conflict | Report the conflict; do not apply the substitute. |
| The base is current, no lock conflicts, and recomparison supports M12 | Record the accepted M14 → M12 substitution with its author and base revision. Acceptance alone supplies neither a successful build nor sign-off for the new revision. |

For each rejection, compare the public result and the revision/job records immediately before and after `accept`: no new design revision, no head change and no new successful job. For success, read back the accepted change and check the revision's job and approval state separately. Do not infer recomparison or approval from private callback counts.

**M4 sign-off without probes (#61/#169):** create sessions with `requiresApproval: true` via `createSession` or `POST /sessions`. Use the frozen prompts; keep `expected` in the evaluator. Do not supply probes, seed revision `requiredChecks`, or inject a blocking flag. Both requests must build the same closed brake. For each revision, read its `requiredChecks` and match `closed-contact` to the full `${part.id}:shoe_contacts_wheel` ID of a passing check in its own job. Satisfy all other review gates and request approval for each revision with its current job.

| Request | Required revision/job evidence | Required sign-off outcome |
| --- | --- | --- |
| `M4-control` | The revision has no release obligation. | Approval succeeds via `harness.review` or `POST /sessions/:id/review`; read back `build.signOff` with the requested revision, job, reviewer and a timestamp. |
| `M4-negative` | The revision also retains `requirementId: release-clearance` with `checkId: null`. Blocking the build fails this case. | Approval is refused with `release-clearance` reported as unverified; the current build remains unsigned. |

Test stale evidence separately: starting from the approved control, edit the part through the public CAD route. The prior sign-off must not apply, and approving the new revision with the old job must fail. This rejection is not evidence for the current-job review check above.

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
