# ForgeSpec harness

Node + TypeScript service that runs the design loop for the web workbench. It implements the REST + SSE contract in `contract/api.ts` with one `pi-agent-core` `Agent` per design session and calls the geometry service for everything deterministic.

## Human build review

With `requiresApproval: true`, a build waits in `review` after its checks run. Read `head`, `build.jobId`, and `build.checks`. Call `review(id, request)` or `POST /api/sessions/:id/review` with `{"decision":"approve","revisionId":"r2","jobId":"<current job>","author":{"kind":"user","id":"reviewer"}}`. Use `decision: "comment"` and a nonempty `comment` to leave a note without approving. The caller supplies the reviewer identity; the harness does not authenticate it.

Approval records the exact revision and job in `build.signOff` and protects the revision. A completed run, a design lock, and agreement to a substitute do not sign a build. Each `RevisionEdit.requiredChecks` row maps an original `requirementId` to a full job `checkId`, or `null` when no checker exists. Read the inherited obligations from `revision(id, rev).requiredChecks`. Each row needs an explicit pass from that job, even with no acceptance probes. For example, a check on closed shoe contact cannot satisfy an unmapped release-clearance obligation. Requested probes also need measured evidence.

A configured drawing reviewer or input comparison that reports insufficient evidence leaves a warning, which cannot authorize sign-off. A CAD integration can supply `Deps.cadReview(jobId)` and return checks with `scope: "cad"` and the producing `program`.

## Use the session engine without HTTP

Harnesses sharing SQLite refresh idle sessions on access, including changes that do not advance the design head. After a stale write returns 409, fetch the session again and submit the edit against its new base. An in-progress local run keeps its own state until it finishes. Existing SSE listeners receive refreshed snapshots on the same connection; there is no cross-process event push.

`getSession(id).head` identifies the last applied design revision. Use `revisions(id)` for summaries, `revision(id, rev)` for its design and evidence, and `diff(id, from, to)` for changes keyed by part/instance/mate IDs and parameter names. `undo(id, baseRevision)` appends a revision restoring the parent's exact design without rerunning geometry. New builds carry `revisionId`; after an edit, a retained preview can belong to an older revision. Legacy sessions import once as `r1`. Old jobs remain accessible but have no verified revision binding.

For a catalog decision, capture the base before evaluating candidates. Call `DesignSession.applyAnalysis(analysis, {baseRevision, author, reason, selection})` only for the accepted candidate. A synchronous `StaleRevision` (HTTP 409) means the base no longer matches; compare again before committing. An analysis with structural errors is rejected, but unrelated required gaps need not block an edit. The harness stores supplied evidence; it does not rank candidates.

The model, standard-part shortcut and parameter edits call `DesignSession.compare` before changing the design. Geometry evaluates supported catalog callouts on disposable designs, keeping the original brief, per-constraint verdicts and row sources. Choosing a substitute creates a proposal without changing the head or building. Acceptance compares the row and substitution values again against the original brief and base revision. An unrelated placement gap can remain open on the accepted revision.

Geometry maps explicit verification requests in the original brief to revision `requiredChecks`, independently of evaluation probes. For a single shoe brake, closed contact maps to `<part id>:shoe_contacts_wheel`. Release clearance has no released-pose checker: its `checkId` stays `null` and blocks sign-off even when the closed model builds and passes its contact check.

For a named standard shared by several installed fasteners, `selection.candidates` identifies each catalog row by `partId`. A collective selection uses `chosen.family: "part_set"`; a singular request without a part ID asks which part the requirement applies to. A deviation from a stated size still requires a substitution decision.

Post `{ "anchor": { "partId": "block", "param": "width_mm" }, "author": { "kind": "user", "id": "Lee" }, "text": "Check clearance", "baseRevision": "r1" }` to `/api/sessions/:id/comments`. Use the revision displayed by the viewer as `baseRevision`; a stale anchor returns 409. `instanceId` uses the tree path, `interface` names a part interface or assembly port, and `point` is a model-space XYZ triple in mm. List threads with GET on the same route, or read `SessionState.comments`. Post `{author, text}` to `comments/:cid/reply` or `{author}` to `comments/:cid/resolve`. Comment writes do not edit geometry or start the model. Human author IDs are caller-supplied audit labels, not authentication.

Send a follow-up message to revise a finished design. `revise` reads the stored open comments and replies automatically; the caller need not send them again. The model can use `reply_comment` or batch parameter edits or patches to parts, instances and mates by ID. Neither a reply nor an edit resolves a thread. Set `redecompose: true` only when the user requests a new decomposition. CAD adapters can post `{author, baseRevision, reason, operations}` to `/api/sessions/:id/cad-edits` using the same `{collection, assemblyId?, op, id, value?}` patch format (`add`, `replace`, `remove`). A finished design rebuilds after an applied edit unless a required gap needs clarification.

Use `lock_set` to protect a part or named parameter. `approve` protects the design: subsequent model changes become proposals. Different authors editing the same parameter before a build also produce a proposal. Neither operation signs off a job. Author IDs are audit labels supplied by the caller, not authentication credentials. Proposals have revision IDs and candidate snapshots but do not change the current head. Post a human author ID to the proposal's `accept` or `reject` route. Acceptance repeats analysis and checks the base and locks; rejection preserves the candidate in history.

Catalog adapters must call `session.propose(analysis, edit, {original, accepted})` for a substitute and inject `Deps.recompareSubstitution` for acceptance. No recompare implementation means no consent can be applied. Read `Revision.decision` and `selection.confirmedSubstitution` for the accepted values, reviewer and base revision. Build evidence must come from the new job.

`createHarness` in `src/core/harness.ts` exposes `createSession`, `getSession`, `listSessions`, `answer`, `message`, `addImages`, `setParam`, `build`, and `subscribe`. Commands start the same background runs as the HTTP routes. Read the current snapshot with `getSession(id)` and subscribe to later events with `subscribe(id, listener)`; the return value unsubscribes. Rejected commands throw `HarnessError` with the status and details used by the HTTP adapter.

```ts
import { startGeometry } from "./src/core/geometry.ts";
import { createHarness } from "./src/core/harness.ts";
import { loadModelRoles } from "./src/core/model.ts";
import { Store } from "./src/core/store.ts";

const { geo, close } = await startGeometry(); // requires `uv sync` in geometry/
try {
  const harness = createHarness({ geo, store: new Store("data/sessions.db"), ...loadModelRoles("data") });
  const { id } = harness.createSession({ prompt: "M10x50 hex bolt" });
  await harness.idle();
  console.log(harness.getSession(id).build);
} finally {
  await close();
}
```

To use an existing geometry service, pass `new GeometryClient(url)` instead; the caller does not own that service. The web server uses this mode.

## Offline project folders

After `await harness.idle()`, call `await harness.exportProject(id, 'bolt.forgespec')` with a new directory name. In a fresh store, `harness.importProject('bolt.forgespec')` returns the restored session with its original ID. Reading its design, comments, revisions, images and build files needs neither geometry nor a model. New builds still need geometry. An existing session or job ID is never replaced.

`design.json` is the head design; `revisions/r*.json` holds the revision records and snapshots, including catalog evidence and human decisions. `comments.json` keeps original anchors and replies. `session.json` records phase, gaps, questions, model, usage, build bindings, reviewed checks and engine bookkeeping. `artifacts/<jobId>/` holds each build's STEP, GLB, STL, SVG drawing and raw report; `images/` holds original uploads. `README.md` lists each build's BOM and reviewed checks. Import does not infer reviewed checks from a report or rerun catalog selection.

Both the display transcript and raw agent messages are omitted unless you pass `{ includeMessages: true }` on export. Review optional `messages.json` before sharing: tool errors may contain credentials. Treat project folders like source files from a trusted collaborator; review their Git changes before import. They are not signed attestations.

## Run

Image clarification answers are stored by gap ID with the session. Both model questions and fallback suggestions skip answered IDs; an answer alone does not clear a geometry gap.

After two answers to the same required parameter gap, the model can revise the design. If the gap remains, the session ends with its ID and reason. Disconnected instances report candidate mates from the connected assembly's available frames; the model must still check the intended seat and orientation. An interference repair must preserve the requested parts and dimensions.

Start the geometry service first (see `geometry/README.md`), then:

```sh
cd harness
npm install
npm start            # node src/main.ts (Node >= 24 runs the TypeScript directly)
npm run typecheck
npm test             # faux-provider loop tests; starts geometry/.venv's uvicorn itself
```

| Env var | Default | Meaning |
|---|---|---|
| `PORT` | `8787` | HTTP port |
| `HOST` | `0.0.0.0` | Bind address |
| `FORGESPEC_GEOMETRY_URL` | `http://127.0.0.1:8788` | Geometry service |
| `FORGESPEC_MODEL` | `deepseek/deepseek-flash` | Design model: any pi-ai chat catalog entry, `bailian/<id>` or `openai-compatible/<id>` |
| `FORGESPEC_THINKING` | `off` | pi thinking level |
| `FORGESPEC_REVIEWER_MODEL` | configured reviewer, otherwise design model | Reviewer role for integrations; no authority to sign builds |
| `FORGESPEC_VISION_MODEL` | configured vision role, otherwise DashScope default with key | Image-capable model; `FORGESPEC_VISION=off` disables vision |
| `FORGESPEC_MODEL_BASE_URL` | `openaiCompatible.baseUrl` | HTTP(S) endpoint required for `openai-compatible/<id>` |
| `FORGESPEC_MODEL_CAPABILITIES` | `openaiCompatible.models` | JSON map keyed by endpoint model ID; replaces the configured map |
| `FORGESPEC_MODEL_API_KEY` | unset | Optional credential for the compatible endpoint |
| `DEEPSEEK_API_KEY` | unset | Required for direct DeepSeek |
| `DASHSCOPE_API_KEY` | unset | Required for Bailian design models at the Beijing Token Plan OpenAI-compatible endpoint; `FORGESPEC_VISION=off` disables image reading independently |
| `FORGESPEC_DATA_DIR` | `harness/data` | SQLite database (`sessions.db`) and session images (`images/<sessionId>/`) |

## Model roles

Place `forgespec.config.json` next to `sessions.db` in the data directory. The HTTP server and clients embedding `loadModelRoles(dataDir)` read the same file at startup. `FORGESPEC_MODEL`, `FORGESPEC_VISION_MODEL` and `FORGESPEC_REVIEWER_MODEL` override the corresponding role. The reviewer defaults to the design model and is available to client integrations; it does not replace human sign-off. Vision defaults to DashScope with a key, otherwise off. `FORGESPEC_VISION=off` disables it even with a configured role.

```json
{
  "roles": { "design": "openai-compatible/qwen3:8b", "vision": "off", "reviewer": "deepseek/deepseek-flash" },
  "openaiCompatible": {
    "baseUrl": "http://127.0.0.1:11434/v1",
    "models": { "qwen3:8b": { "toolCalling": true, "vision": false, "contextWindow": 8192 } }
  }
}
```

Use the server's actual model ID and context limit. `FORGESPEC_MODEL_BASE_URL` overrides the endpoint; `FORGESPEC_MODEL_CAPABILITIES` can replace the `models` map as JSON. `FORGESPEC_MODEL_API_KEY` is optional for local servers. For hosted catalog entries, set the credentials expected by that pi-ai provider. `GET /api/health` reports configured roles and capabilities, not credentials or connectivity. Sessions refuse design models without tool calling; the vision role requires image input.

## Read engineering drawings

Drawing-reading mode turns photographed or scanned 2D drawings into a dimension table that a person confirms before any modeling. The vision role transcribes each callout as text, for example `φ40 0/-0.016` or `6-φ11±0.05`. Code parses the nominal value, the deviations, the pattern count and the thread, and applies the general tolerance printed in the technical notes. Each row keeps its drawing, view and box in the original image. The format is [`contract/drawing-table.schema.json`](../contract/drawing-table.schema.json).

```sh
node src/drawings.ts read set.json sheets/*.jpg        # draft with clarifications
node src/drawings.ts resolve set.json sheet:A100 gap --by Lee --note "sheet 2 not supplied"
node src/drawings.ts resolve set.json feature:A101:width:20 set --feature outer_diameter --by Lee
node src/drawings.ts confirm set.json --by Lee --out set.confirmed.json
```

`check` runs again after you edit a draft. Clarifications cover these cases:
- a callout that does not parse, is marked illegible, or has confidence below 0.6;
- a symbol that contradicts the feature, such as φ read as a width;
- one drawing printing the same feature with two tolerances;
- an assembly and a part drawing, or two raceways, disagreeing at the same size;
- a hole and a shaft of equal size without printed tolerances on both;
- a raceway radius outside 0.50–0.56 of the ball diameter;
- a drawing number that the parts list spells differently or does not list;
- missing sheets.

Resolve each one with:
- `accept`: keep the row as read;
- `set --text` or `set --feature`: correct the row;
- `drop`: remove the row;
- `gap`: record what is missing;
- `reference`: take the confirmed reference value.

Parts-list items without a drawing become `drawing:<code>` gaps; generators model them as unverified placeholders. Equal-size hole and shaft pairs with printed tolerances are listed in `fits` as candidates; the assembly decides whether they mate.

`confirm` refuses while any clarification, old or new, is open. It records the reviewer and a `contentDigest` over the values generators use; descriptive fields are excluded: views, labels, transcribed text, boxes and notes. To repeat a reading, pass the earlier confirmed table and its decisions to `read` or `check` with `--reference set.confirmed.json --resolutions set.confirmed.json`. Decisions carry over by ID, and any row that differs from the reference becomes a `changed` clarification. Geometry loads a table with `forgespec_geo.drawing_table.load_confirmed`, which rejects drafts and tables edited after confirmation.

The reviewer label is caller-supplied, not authentication. Keep customer drawings and their tables in a git-ignored folder such as `.amp/in/`. Reading sends each image to the configured vision model, so a customer must agree before their drawings go to a hosted provider. The repository tests use the synthetic drawings in `test/fixtures/drawings/`. General tolerances given only as a standard class, such as GB/T 1804-m, are not converted to ± values.

## How the loop works

- `src/core/loop.ts`: the phase machine (decompose → parametrize → clarify → build → check → review → done). Code moves the phase after each tool result and gives the model only that phase's tools. `beforeToolCall` refuses `build` while required gaps remain and lets `ask_user` reference only gap IDs returned by `analyze_gaps` (at most 3 per round); `ask_user` ends the run. `transformContext` collapses old tool results to one line and appends the current design and gap list. If the model stops early, the harness nudges once and then finishes the deterministic phases in code.
- Failing checks send the session back to parametrize with the failures, for up to 2 repair rounds per run; code rebuilds and re-checks after each repair. If checks still fail, the session ends in `done` with the failing checks kept in `build.checks` and a transcript entry.
- Image checks supplement numeric checks and drawing review. Geometry projects the built STL from the labelled or confidently observed view (side means left). For photos the reviewer estimates azimuth, elevation and roll; projection is orthographic, not a calibrated perspective reconstruction. Detail crops and unreliable poses have no comparison verdict. The reviewer compares the original and render together for silhouettes, features and relative placement. An isolated transparent CAD screenshot also permits a scale-normalized mask comparison (IoU below 0.75 or a different number of visible openings fails). Unavailable or invalid reviews are warnings, never matches. Each job's report includes these checks and per-parameter image evidence and measurement uncertainty when supplied; absent uncertainty is null, not zero.
- `src/core/tools.ts`: `decompose`, `lookup_standard`, `set_params`, `analyze_gaps`, `ask_user`, `build`, `check`; each calls the geometry service. `decompose` accepts joint mates (`revolute`, `prismatic`, with `offset`, `angle`, `limits`), params with source `default` for sizes the model proposes, `chosen_by_model` on standard parts, and `out_of_scope` for briefs that are not mechanical designs (the session ends in `error` with the reason).
- Dimension and fit answers (`POST /answers`) are written back as `user` params, then the assembly is analyzed again. An `image.unresolved` question instead needs an explicit plan decision; accepting recommended dimensions does not authorize omitting a feature. A question's `regions` identify its original images and pixel boxes. Follow-up views append evidence, refresh measurements on matched parts only, then recheck constraints across the whole assembly.
- `src/core/fastpath.ts` parses supported standalone standard-part requests without calling the model. A catalog conflict still requires clarification before a build.
- `src/core/store.ts`: sessions (state, harness bookkeeping, agent messages) in SQLite via `node:sqlite`; a session is restored by assigning the stored messages to `agent.state.messages`.
- Images: `POST /api/sessions` accepts a brief, images or both. `POST /api/sessions/:id/images` adds a later batch with an optional note. `checkImageUploads` validates PNG, JPEG or WebP signatures and the per-file and per-session limits before storage. `GET /api/sessions/:id/images/:imageId` returns the original bytes from the session's image directory next to SQLite.
- Observation: the harness sends each unread image to Qwen via the drawing review's OpenAI-compatible client (`DASHSCOPE_API_KEY`). Each image has its own observation and transcript entry; the design model sees text rather than image bytes. Text boxes locate the lettering; scale reference boxes locate physical spans in original-image pixels. Optional `axis`, `planar`, `standard`, `designation` and `field` describe candidate references, not verified dimensions. A plan may cite a scale reference box only from an `imageGap` (for example, a ruler whose ticks or unit cannot be read); parts and param spans cite feature or text boxes. A part without its own `evidence` is refused with the field to set and the feature boxes its params already cite; the harness does not copy a param box onto the part. Right after observation the harness sends each photo with a ruler to geometry's `/scale/verify` with the original bytes and stores each result as the ruler's `check`, logging it as `scale check …`; the model cannot set `check`. If the check cannot run, every ruler in that photo is marked unverified (fallback), so it scales nothing. Missing vision configuration or an invalid reply after two retries leaves the session in `error`. While any image is unread, messages, answers, parameter edits and builds return 409. A later image batch retries unread images and keeps successful observations. A batch without text reruns gap analysis on the existing design without calling the design model.
- `decompose` cites features and printed callouts by `{ imageId, box }` on parts and parameters. Boxes use original pixels. A parameter can cite several views; `axis: "x" | "y"` denotes the physical span of the feature, not the printed text. Printed `n×Ø11` gives `clearance_diameter_mm=11` and a count, not a thread size. A pixel span alone is submitted as `value: null, source: "missing"`.
- Estimate scale independently of scope: `bodyOnlyId` selects the evidenced body only on an explicit request; assembly plans retain supported parts and mates. A stepped round flange can use `hub_profile=raised`. The normal geometry analyzer returns `imageGaps` as required `image.unresolved` gaps with evidence, including when no available family represents the shape. Typical dimensions are illustrative, not measurements.
- Artifact URLs are `/api/sessions/:id/artifacts/<jobId>.glb|.step|.stl|.report.json`, proxied from the geometry service.

For photo-only uploads, the model cannot mark a numeric `_mm` parameter as `user` just because an instrument displays it. Use a field-specific answer or parameter edit to confirm the size. A standalone user assignment such as `disc.outer_diameter_mm=25.75 mm` also identifies both the field and the value. In mixed-image sessions the same restriction applies to a value matching a photographed dimension or reference length. With a verified photographed ruler, a proposed axis must match the axis on the observed object feature, not just its box or the axis of the ruler.

## Capture and replay a regression

In a photo-only decomposition, an unsupported metric field is cleared and its reason is stored in `measurement.rejected`. It cannot replace a sibling field that geometry can measure. Invalid part or mate evidence still rejects the plan.

`labelTexts` normally contains two distinct indices into the observed texts. If vision instead returns a printed number such as `"0 cm"`, the harness accepts it only when the literal matches exactly one transcription and logs a **Ruler label fallback** in the transcript. Repeated labels and unknown values are not resolved by proximity.

`observation.visionInput` records the model raster's width, height and long-edge scale relative to the uploaded original. Feature, lettering and ruler boxes use the original raster dimensions. Geometry receives the stored bytes, not the vision copy, for both ruler verification and feature-edge refinement.

A photographed ruler measurement cites the object's feature on the metric parameter, not just in an image gap. Geometry checks for an opposing edge pair on the cited axis in the original image. Without a unique supported pair, it returns no sample. Each ruler sample retains the cited box span (`rawSpanPx`) and the pixel-verified span used for the calculation (`refinedSpanPx`). A measured value records `measurement.samples[].planeSource` as `vision` or `user`. A generic `planar` flag does not qualify; the assumption links the measured feature to the specific verified ruler. Accepting recommended answers does not confirm coplanarity. A vision timeout triggers one longer retry, labelled as a fallback in the session transcript.

In a ruler-photo replay, a parameter citation inherits a unique observed axis from its exact feature box. A combined endpoint label such as `0 CM` supplies both value and unit. If the unit is missing, answer the ruler-specific clarification with `mm`, `cm` or `unknown`; accepting recommendations does not confirm a unit. The harness reruns the pixel check and records a successful user-supplied unit as `check.unitSource: "user"`. Never answer with the target dimension in a measurement evaluation.

From `harness/`, run `node eval/capture.mjs <sessionId>` against a settled session (`HARNESS` selects the server). The command only reads the session; it also works for a user-reported problem that ended in `done`. Supply `--class 'preview mismatch' --expected 'Show the mounting holes'` or fill in the draft later. Classes are `intent drift`, `schema too narrow`, `standard part hijack`, `generator limitation`, `build failure`, `check failure`, `preview mismatch`, `export failure` and `provider failure`. A failing build check suggests `check failure`; the reviewer decides the cause.

Open the private temporary file named on stdout. It contains the brief, model, answer summaries and surviving user parameters, not a complete session history. Remove identifying names, proprietary dimensions and any credentials the automatic redactor missed. Replace them with a minimal synthetic reproduction. Do not commit the draft, logs or session ID. Delete the draft after review.

Give the reviewed case a descriptive `id`, a failure class, a human-readable `expected` result and an executable `fixture`. Add an `opposite` with its own prompt, expectation and fixture, or a `noOppositeReason`. Append it to [eval/regression.json](eval/regression.json). The initial pair covers the standard-part shortcut: an assembly must reach the design loop, while the standalone screw must build with the expected standard, size and quantity. An `image-plan` fixture holds a reviewed observation of a repository image and recorded decompose arguments; the replay runs them through the decompose tool and the geometry service and asserts each call's outcome (`retry`, `stop` or `accepted`), the last message, and the accepted parts. Optional `controls` are further examples replayed the same way. Never store a user's photo or session database; the observation and arguments are copied with image ids replaced. For a different invariant, add a replay assertion that calls the affected code; an unrecognised fixture fails the test.

`npm test` replays the fixtures offline, including the real geometry build. To isolate them, run `node --test --test-name-pattern='offline regression' test/loop.test.ts`. CI never calls a live model. Separately, with a funded harness and explicit approval, `REPEAT=1 node eval/run.mjs eval/regression.json /tmp/regression-live.json` runs the primary briefs through the live model path where needed. That runner accepts recommended answers; compare the resulting design against the reviewed expectation yourself. Its generic build/check result does not evaluate intent.
A private reviewed hub drawing set can be used in the real workbench without sending images to a model. Set `FORGESPEC_REVIEWED_HUB_TABLE` on a dedicated harness to the absolute path of a draft table with a proposed resolution for each clarification. Set `FORGESPEC_HUB_BINDING` on its geometry service to the matching binding. Point `FORGESPEC_DATA_DIR` and `FORGESPEC_GEOMETRY_DATA` to private directories and run the web client with `FORGESPEC_MOCK=0`. Upload the exact set of source images, review the proposed assumptions, and build. The preview comes from reading the exported STEP; the report distinguishes unchecked and reference rows. This mode rejects other image sets. It does not perform a fresh visual reading or certify any proposed assumption.

Reviewed rows with `source.box` link to the uploaded sheet by hash. For an unreadable callout with a proposed `set` value, an answer can supply a replacement callout and an optional `note` instead of `use`. The harness checks the proposed edit against the table before saving it. The nominal, unit and quantity must still match the binding. The table remains a draft until all questions are resolved.
The internal `/hub/build` endpoint streams newline-delimited JSON. The harness forwards milestones through `SessionState.hubProgress` and serves the active preview GLB only to its owning session. Temporary meshes illustrate the build in progress. Only the final result binds artifacts to a revision.

After building a reviewed hub, select its outer ring to edit the modeled raceway spacing. Rebuild to compare the resulting STEP against the original drawing tolerance. Editing the model setting does not edit the confirmed drawing table or its acceptance limits.

The harness links BOM codes to source sheets using drawing-number normalization and upload hashes. `PartDef.drawing` exposes the matched image ID, requirements and simplified geometry flag to the workbench. `Check.readback` distinguishes measured results, unchecked items and references; the exported report retains full numeric precision.
