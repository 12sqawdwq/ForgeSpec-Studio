import { join } from "node:path";
import { serve } from "@hono/node-server";
import { GeometryClient } from "./core/geometry.ts";
import { loadModelRoles } from "./core/model.ts";
import { createApp } from "./server.ts";
import { Store } from "./core/store.ts";

const port = Number(process.env.PORT || 8787);
const dataDir = process.env.FORGESPEC_DATA_DIR || join(import.meta.dirname, "..", "data");
const geo = new GeometryClient(process.env.FORGESPEC_GEOMETRY_URL || "http://127.0.0.1:8788");
const roles = loadModelRoles(dataDir);
const { app } = createApp({ geo, ...roles, store: new Store(join(dataDir, "sessions.db")) });

serve({ fetch: app.fetch, port, hostname: process.env.HOST || "0.0.0.0" }, () => {
  console.log(`forgespec harness on :${port} (model ${roles.model.name}, vision ${roles.vision?.model ?? "off"}, geometry ${geo.baseUrl})`);
});
