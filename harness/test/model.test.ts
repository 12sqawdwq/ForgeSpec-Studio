import assert from "node:assert/strict";
import test, { type TestContext } from "node:test";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createModels, fauxAssistantMessage, fauxProvider } from "@earendil-works/pi-ai";
import { loadModelRoles } from "../src/core/model.ts";
import { GeometryClient } from "../src/core/geometry.ts";
import { Store } from "../src/core/store.ts";
import { observeImage } from "../src/core/vision.ts";
import { createApp } from "../src/server.ts";

function dataDir(t: TestContext, config = {}) {
  const dir = mkdtempSync(join(tmpdir(), "forgespec-models-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  writeFileSync(join(dir, "forgespec.config.json"), JSON.stringify(config));
  return dir;
}

test("selects a Bailian Token Plan model without changing the DeepSeek default", t => {
  const dir = dataDir(t);
  assert.equal(loadModelRoles(dir, {}).model.name, "deepseek/deepseek-flash");
  for (const id of ["deepseek-v4.1-flash-1017", "qwen3.8-flash"]) {
    const { model, name } = loadModelRoles(dir, { FORGESPEC_MODEL: `bailian/${id}` }).model;
    assert.equal(name, `bailian/${id}`);
    assert.equal(model.id, id);
    assert.equal(model.provider, "bailian");
    assert.equal(model.api, "openai-completions");
    assert.equal(model.baseUrl, "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1");
  }
  assert.throws(() => loadModelRoles(dir, { FORGESPEC_MODEL: "bailian/unknown" }), /unknown model/);
});

test("roles select distinct models, gate sessions and never publish endpoint credentials", async t => {
  const name = "openai-compatible/team/writer";
  const dir = dataDir(t, { roles: { design: name, reviewer: "faux/editor", vision: "faux/eyes" }, openaiCompatible: {
    baseUrl: "http://localhost:1234/v1", models: { "team/writer": { toolCalling: false, vision: false, contextWindow: 8192 } },
  } });
  const models = createModels();
  const faux = fauxProvider({ provider: "faux", models: [{ id: "editor" }, { id: "eyes", input: ["text", "image"] }] });
  models.setProvider(faux.provider);
  const env = { FORGESPEC_MODEL_API_KEY: "private-key" };
  const roles = loadModelRoles(dir, env, models);
  const { app } = createApp({ ...roles, geo: new GeometryClient("http://unused"), store: new Store(":memory:") });
  const health = await (await app.request("/api/health")).json();
  assert.deepEqual(health.roles.design, { name, toolCalling: false, vision: false, contextWindow: 8192 });
  assert.equal(health.roles.reviewer.name, "faux/editor");
  assert.equal(health.roles.vision.name, "faux/eyes");
  assert.doesNotMatch(JSON.stringify(health), /private-key|localhost/);
  const res = await app.request("/api/sessions", { method: "POST", body: JSON.stringify({ prompt: "a cube" }) });
  assert.equal(res.status, 409);
  assert.match(await res.text(), /requires tool calling/);
  assert.throws(() => loadModelRoles(dir, { FORGESPEC_VISION_MODEL: name }, models), /requires image input/);
  assert.equal(loadModelRoles(dir, { FORGESPEC_MODEL: "faux/editor" }, models).model.name, "faux/editor");

  faux.setResponses([(ctx, _, __, model) => {
    assert.equal(model.id, "eyes");
    assert.match(JSON.stringify(ctx.messages), /image\/png/);
    return fauxAssistantMessage(JSON.stringify({ kind: "photo", view: { value: "top", confidence: 1 }, features: [], texts: [], scaleRefs: [], summary: "a screw" }));
  }]);
  const png = readFileSync(join(import.meta.dirname, "../eval/images/ruler.png"));
  const observed = await observeImage(roles.vision!, { id: "img", name: "ruler.png", mime: "image/png", bytes: png.length }, png, "read the ruler");
  assert.equal(observed.model, "faux/eyes");
  assert.equal(observed.summary, "a screw");
});

test("Ollama serves a completion through the compatible registry", async t => {
  const base = "http://127.0.0.1:11434";
  let response: Response;
  try { response = await fetch(`${base}/api/tags`, { signal: AbortSignal.timeout(3000) }); }
  catch (e) { if ((e as { cause?: { code?: string } }).cause?.code === "ECONNREFUSED") return t.skip("Ollama is not running"); throw e; }
  assert.ok(response.ok);
  const id = (await response.json()).models[0]?.name;
  if (!id) return t.skip("Ollama has no installed models");
  const dir = dataDir(t, { roles: { design: `openai-compatible/${id}` }, openaiCompatible: {
    baseUrl: `${base}/v1`, models: { [id]: { toolCalling: false, vision: false, contextWindow: 2048 } },
  } });
  const { model: c } = loadModelRoles(dir, {});
  const reply = await c.models.completeSimple(c.model, { messages: [{ role: "user", content: "Say hello.", timestamp: Date.now() }] }, { signal: AbortSignal.timeout(120000) });
  assert.equal(reply.stopReason, "stop", reply.errorMessage);
  assert.ok(reply.content.some(block => block.type === "text" && block.text.trim()));
});
