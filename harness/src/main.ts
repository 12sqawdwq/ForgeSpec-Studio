import { join } from "node:path";
import { serve } from "@hono/node-server";
import { GeometryClient } from "./geometry.ts";
import { modelFromEnv } from "./model.ts";
import { createApp } from "./server.ts";
import { Store } from "./store.ts";

const port = Number(process.env.PORT || 8787);
const dataDir = process.env.FORGESPEC_DATA_DIR || join(import.meta.dirname, "..", "data");
const geo = new GeometryClient(process.env.FORGESPEC_GEOMETRY_URL || "http://127.0.0.1:8788");
const model = modelFromEnv();
const { app } = createApp({ geo, model, store: new Store(join(dataDir, "sessions.db")) });

serve({ fetch: app.fetch, port, hostname: process.env.HOST || "0.0.0.0" }, () => {
  console.log(`forgespec harness on :${port} (model ${model.name}, geometry ${geo.baseUrl})`);
});
