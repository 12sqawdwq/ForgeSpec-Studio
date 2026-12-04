# ForgeSpec Studio workbench (web/)

React + Vite + TypeScript frontend for the ForgeSpec design loop: brief → decompose into an assembly → parameters with sources → clarifying questions → build → self-checks → 3D model and exports. It talks to the harness only through the REST + SSE contract in [`../contract/api.ts`](../contract/api.ts).

## Commands

The studio keeps the live model on a charcoal canvas and engineering drawings on light paper. The footer counts passed, warned and failed checks from the current build; before the first build it shows “Not checked”.

The optional [CPUI](https://github.com/DEEIX-AI/cpui) console at `/studio/` draws its inspector with Rust widgets on a CPU-rendered canvas. The adjacent three.js viewport uses the same REST/SSE sessions as the full workbench. Start a brief, answer clarifications, edit custom dimensions, build, inspect checks and download the artifacts. Changing dimensions hides the previous exports until the new build finishes. If the event stream drops, the session polls until it reconnects. **Full workbench** opens the same session for image uploads and activity history.

With stable Rust installed, run `rustup target add wasm32-unknown-unknown` and `cargo install --locked wasm-bindgen-cli --version 0.2.130`. In `web/`, run `pnpm install`, `pnpm build:studio` and `pnpm dev`. Vite includes the console and shows its navigation link when its generated WASM exists at startup. A normal web-only build needs no Rust. The canvas embeds Inter and a GB2312 subset of Noto Sans CJK SC; font licenses are in `cpui/fonts/`. The inspector is English and requires WebAssembly; the built model also requires WebGL.

```sh
pnpm install
pnpm dev            # http://localhost:5173, in-process mock API by default
pnpm build          # type-check, then build to dist/
pnpm preview        # serve dist/ (the mock is available here too)
pnpm typecheck
pnpm exec playwright install chromium   # once
pnpm test:e2e       # Playwright smoke test of the full mocked loop
pnpm test:e2e:harness   # e2e/harness.spec.ts against a running harness (FORGESPEC_E2E_HARNESS_URL, default http://127.0.0.1:8787)
FORGESPEC_E2E_STUDIO=1 pnpm test:e2e           # after build:studio: clarify and edit the mock mounting block
FORGESPEC_E2E_STUDIO=1 pnpm test:e2e:harness   # after build:studio: create a bolt via REST and verify its studio drawing and exports
```

`test:e2e:harness` needs the harness and its geometry service running; it uses a standard-part brief, so it builds in code and calls no model.

## Mock vs. real harness

| Variable | Default | Effect |
| --- | --- | --- |
| `FORGESPEC_MOCK` | on | `0` or `false` turns the mock off; `/api` is then proxied to the harness |
| `FORGESPEC_HARNESS_URL` | `http://127.0.0.1:8787` | Proxy target when the mock is off |
| `FORGESPEC_MOCK_SPEED` | `1` | Multiplies mock delays (`0.15` in tests, `0` is instant) |
| `PORT` | `5173` | Dev server port |

```sh
FORGESPEC_MOCK=0 pnpm dev                                         # proxy to 127.0.0.1:8787
FORGESPEC_MOCK=0 FORGESPEC_HARNESS_URL=http://10.0.0.5:8787 pnpm dev
```

The variables can also go in `web/.env.local`.

The mock (`mock/`) is Vite middleware that implements every endpoint and the SSE stream in memory. Whatever the brief, it walks the regression case "生成一个 100x60x20mm 安装块，四角 M6 沉孔": it reads `LxWxH` from the brief, asks for the hole edge distance (recommended 10 mm) and what the screws thread into (recommended a steel tapped hole, which gives M6×20), then builds and checks. Answers and parameter edits change the generated GLB/STL and the check results. A brief written in English gets English data. A brief containing `#fail` makes decomposition fail so you can see the error state. Images sent with a brief or added later are kept in memory, checked against the same limits as the harness, and recorded by an `observe` step. Images without a brief start a session as `按附图（n 张）反求这个零件`, like the harness; the start screen enables submit once an image is attached. The GLB is generated from three.js geometry, with mesh nodes named `<instanceId>` / `<instanceId>#<n>` as the contract requires.

## Layout

- Clarifying questions can show several crops of the original uploads. The outline marks the feature the question refers to; the caption identifies the file and its view. Answer a question, accept its recommendation, or add another view in the activity panel. Required part and assembly gaps share the same build gate.
- `src/api.ts`: REST client, TanStack Query hooks, and the SSE subscription. `state` events replace the cached session; `text_delta` and `tool` events form a live layer in the activity log until the next snapshot.
- `src/components/`: top bar (stepper, Appearance menu for theme and language), history drawer, start screen (hero and example library), workbench (the GLB viewer as the stage, with the brief and assembly tree on its left, one sheet of parameters, checks and exports on its right, question cards and the activity log at the bottom), and `Backdrop.tsx`, the animated ASCII scene for each theme.
- `src/library.ts` and `public/library/`: the start screen's example library; the images are tiles cut from `docs/images/gallery/`.
- `src/prefs.tsx`: zh/en strings and the theme table (Paper, Greige, Graphite, Cobalt, Coral, Night), including the 3D viewer colours of each theme; `src/styles.css` holds their palettes. The theme is stored under `forgespec_theme`, and `gencad_lang` / `gencad_theme` (`day` or `night`) stay shared with `static/index.html`. Fonts come from Fontsource (OFL); Instrument Sans and Plus Jakarta Sans stand in for General Sans and Satoshi, whose licence does not allow redistribution.
- `src/components/Images.tsx`: image input for the start screen and the follow-up box (drop, paste or file picker, thumbnails with a view role, errors for wrong type, size and count), the workbench's image strip, and the full view.
- `e2e/`: Playwright tests against the mock (`loop.spec.ts`, `images.spec.ts`) and one against the real harness (`harness.spec.ts`).
