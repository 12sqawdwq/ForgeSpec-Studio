# ForgeSpec harness

Node + TypeScript service that runs the design loop for the web workbench. It implements the REST + SSE contract in `contract/api.ts` with one `pi-agent-core` `Agent` per design session (DeepSeek through `@earendil-works/pi-ai/providers/deepseek`) and calls the geometry service for everything deterministic.

## Run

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
| `FORGESPEC_MODEL` | `deepseek/deepseek-flash` | Model, for example `deepseek/deepseek-v4-pro` |
| `FORGESPEC_THINKING` | `off` | pi thinking level |
| `DEEPSEEK_API_KEY` | (required) | Read by the DeepSeek provider |
| `FORGESPEC_DATA_DIR` | `harness/data` | SQLite database (`sessions.db`) and session images (`images/<sessionId>/`) |

## How the loop works

- `src/loop.ts`: the phase machine (decompose → parametrize → clarify → build → check → done). Code moves the phase after each tool result and gives the model only that phase's tools. `beforeToolCall` refuses `build` while required gaps remain and lets `ask_user` reference only gap IDs returned by `analyze_gaps` (at most 3 per round); `ask_user` ends the run. `transformContext` collapses old tool results to one line and appends the current design and gap list. If the model stops early, the harness nudges once and then finishes the deterministic phases in code.
- Failing checks send the session back to parametrize with the failures, for up to 2 repair rounds per run; code rebuilds and re-checks after each repair. If checks still fail, the session ends in `done` with the failing checks kept in `build.checks` and a transcript entry.
- `src/tools.ts`: `decompose`, `lookup_standard`, `set_params`, `analyze_gaps`, `ask_user`, `build`, `check`; each calls the geometry service. `decompose` accepts joint mates (`revolute`, `prismatic`, with `offset`, `angle`, `limits`), params with source `default` for sizes the model proposes, `chosen_by_model` on standard parts, and `out_of_scope` for briefs that are not mechanical designs (the session ends in `error` with the reason).
- Answers (`POST /answers`) are written back as `user` params on the gap's part, the analysis runs again, and the agent continues.
- Standard-part-only briefs (for example `M10x50 六角头螺栓 8.8 级`) are parsed in `src/fastpath.ts` and built without calling the model.
- `src/store.ts`: sessions (state, harness bookkeeping, agent messages) in SQLite via `node:sqlite`; a session is restored by assigning the stored messages to `agent.state.messages`.
- Images (`POST /api/sessions` with `images`, `POST /api/sessions/:id/images`): validated with `checkImageUploads` from the contract (PNG, JPEG or WebP by magic bytes, `MAX_IMAGE_BYTES` each, `MAX_IMAGES_PER_SESSION` per session; 400, 413 or 415 otherwise). Files go to `<data dir>/images/<sessionId>/<imageId>`, metadata to the `images` table, and `GET /api/sessions/:id/images/:imageId` serves them by ids read from the database. A session with images starts with an `observe` step, and images added later run `observe` again and return the session to parametrize (decompose without a design); the agent runs only when text came with them. Images added without text to a session that has a design analyze it again and ask the analysis' questions for required gaps (at most 3, phase `clarify`), so a dimension the new image leaves open is asked instead of guessed. A session can start from images alone: an empty `prompt` with images becomes `按附图（n 张）反求这个零件`; with neither the request is a 400. `observe` sends each image to the vision model (`src/vision.ts`, the same OpenAI-compatible client and `DASHSCOPE_API_KEY` as the drawing review) in JSON mode and stores a structured `ImageObservation` (kind, view with confidence, features, text and dimension callouts, scale references; boxes in pixels) on the image, with one transcript line per image. The reply is parsed strictly: a wrong value or non-JSON ends the session in `error` instead of guessing. The main model sees the observations as text in the state digest, never the image content, and takes printed dimensions as the user's values (a drawn `n×Ø11` is `clearance_diameter_mm` 11, for which the analysis recommends the ISO 273 thread, M10). The vision prompt tags each dimension callout with what it `measures` (in a top view horizontal is length, vertical is width); `observe` calls the model with thinking off and retries up to twice (once with the rejection reason, once with thinking on) before it fails. Without a vision model, `observe` only records the images. When every image is a photo with no printed dimension and no scale reference (an unscaled reverse survey), `decompose` keeps only the first custom part (no fasteners, secondary parts or mates), refuses `out_of_scope`, and sends the design with `estimated: true`, so the geometry service fills typical sizes and repeated runs give the same part.
- Artifact URLs are `/api/sessions/:id/artifacts/<jobId>.glb|.step|.stl|.report.json`, proxied from the geometry service.

## Capture and replay a regression

From `harness/`, run `node eval/capture.mjs <sessionId>` against a settled session (`HARNESS` selects the server). The command only reads the session; it also works for a user-reported problem that ended in `done`. Supply `--class 'preview mismatch' --expected 'Show the mounting holes'` or fill in the draft later. Classes are `intent drift`, `schema too narrow`, `standard part hijack`, `generator limitation`, `build failure`, `check failure`, `preview mismatch`, `export failure` and `provider failure`. A failing build check suggests `check failure`; the reviewer decides the cause.

Open the private temporary file named on stdout. It contains the brief, model, answer summaries and surviving user parameters, not a complete session history. Remove identifying names, proprietary dimensions and any credentials the automatic redactor missed. Replace them with a minimal synthetic reproduction. Do not commit the draft, logs or session ID. Delete the draft after review.

Give the reviewed case a descriptive `id`, a failure class, a human-readable `expected` result and an executable `fixture`. Add an `opposite` with its own prompt, expectation and fixture, or a `noOppositeReason`. Append it to [eval/regression.json](eval/regression.json). The initial pair covers the standard-part shortcut: an assembly must reach the design loop, while the standalone screw must build with the expected standard, size and quantity. For a different invariant, add a replay assertion that calls the affected code; an unrecognised fixture fails the test.

`npm test` replays the fixtures offline, including the real geometry build. To isolate them, run `node --test --test-name-pattern='offline regression' test/loop.test.ts`. CI never calls a live model. Separately, with a funded harness and explicit approval, `REPEAT=1 node eval/run.mjs eval/regression.json /tmp/regression-live.json` runs the primary briefs through the live model path where needed. That runner accepts recommended answers; compare the resulting design against the reviewed expectation yourself. Its generic build/check result does not evaluate intent.
