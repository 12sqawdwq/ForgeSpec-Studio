# Local Docker development and acceptance

Use Docker Engine with the Compose and Buildx plugins. From the repository root:

```sh
docker compose up --build -d --wait
docker compose ps
```

Open `http://127.0.0.1:8080`. Set `WORKBENCH_PORT` before startup to select another local port. Only the workbench publishes a port, on loopback. These services have no authentication; do not expose them on a shared network.

Compose automatically loads `compose.override.yaml` for development. Vite serves `web/src` and `web/public` with hot updates and proxies `/api/` to the real harness. Node watches the harness source and its imported contract modules; Uvicorn watches the geometry package for Python and JSON changes. Source mounts are read-only inside the containers. The geometry library compiles its SQLite cache under `/tmp`; sessions and generated artifacts stay in named volumes. No host `node_modules` or Python virtual environment is mounted. After changing dependency manifests, lockfiles or unmounted build configuration, rerun the build/start command above.

## Compiled acceptance stack

```sh
docker compose down
docker compose -f compose.yaml up --build -d --wait
```

Specifying the base file skips the development override. Nginx serves the compiled frontend and proxies the same API, event stream and artifact downloads. All three services run from images without source mounts. Both modes use the same local port and data volumes. To return to development, run `docker compose -f compose.yaml down`, then the default build/start command.

The initial image build downloads dependencies. Base images are pinned by digest and application dependencies use `web/pnpm-lock.yaml`, `harness/package-lock.json` and `geometry/uv.lock`. The legacy prototype is not part of this stack.

## Smoke check without model access

Start without provider keys. Enter `M10x50 六角头螺栓 8.8 级` in the workbench and submit. The harness handles this standard-part brief without a model and sends the design to geometry. Wait for the completed session, confirm a single M10×50 bolt in the parts list and download the STEP model. A successful health request alone does not exercise this path.

For model-backed briefs, set `DEEPSEEK_API_KEY` in the shell or in a local untracked `.env` file. For Bailian, set `DASHSCOPE_API_KEY` and `FORGESPEC_MODEL` instead; see the [harness settings](../harness/README.md#run). Run `docker compose up -d --wait` to apply changed settings. Compose passes these variables only to the harness at runtime. Do not pass keys as build arguments, commit the local file or share expanded Compose configuration.

## Stop and resume

```sh
docker compose down
docker compose up -d --wait
```

The two named volumes preserve harness sessions and uploaded images, and geometry jobs and exports, respectively. Keep both to reopen an old session and download its artifacts. `docker compose down` keeps them; adding `-v` deletes the data.
