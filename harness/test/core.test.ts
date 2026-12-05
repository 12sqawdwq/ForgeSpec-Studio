import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { startGeometry } from "../src/core/geometry.ts";
import { createHarness } from "../src/core/harness.ts";
import { modelFromEnv } from "../src/core/model.ts";
import { Store } from "../src/core/store.ts";

test("a headless client can subscribe to a standard-part build and reopen the completed session", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "forgespec-core-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  t.mock.property(process, "env", { ...process.env, FORGESPEC_GEOMETRY_DATA: dir });
  const { geo, close } = await startGeometry();
  try {
    const deps = { geo, store: new Store(join(dir, "sessions.db")), model: modelFromEnv({}) };
    const harness = createHarness(deps);
    const { id } = harness.createSession({ prompt: "M10x50 六角头螺栓 8.8 级" });
    let done = false;
    const off = harness.subscribe(id, (e) => { if (e.type === "state" && e.state.phase === "done") done = true; });
    await harness.idle();
    off();
    assert.ok(done);
    const saved = createHarness(deps).getSession(id);
    assert.equal(saved.design?.parts[0].standard?.designation, "M10x50");
    assert.ok(saved.build?.jobId);
  } finally {
    await close();
  }
  await assert.rejects(geo.health());
});
