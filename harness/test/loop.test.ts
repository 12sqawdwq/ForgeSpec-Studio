// Deterministic loop tests: pi-ai's faux provider plays the model, the real geometry service runs.
import assert from "node:assert/strict";
import { spawn, type ChildProcess } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { createModels } from "@earendil-works/pi-ai";
import { fauxAssistantMessage, fauxProvider, fauxText, fauxToolCall } from "@earendil-works/pi-ai/providers/faux";
import type { SessionState } from "../../contract/api.ts";
import { parseStandardBrief } from "../src/fastpath.ts";
import { GeometryClient } from "../src/geometry.ts";
import { MAX_TOOL_CALLS } from "../src/loop.ts";
import { createApp } from "../src/server.ts";
import { Store } from "../src/store.ts";

const GEO_PORT = 18788 + Math.floor(Math.random() * 1000);
const tmp = mkdtempSync(join(tmpdir(), "forgespec-harness-"));
let geoProc: ChildProcess;

before(async () => {
  geoProc = spawn(join(import.meta.dirname, "../../geometry/.venv/bin/uvicorn"), ["forgespec_geo.server:app", "--port", String(GEO_PORT)], {
    cwd: join(import.meta.dirname, "../../geometry"),
    env: { ...process.env, FORGESPEC_GEOMETRY_DATA: join(tmp, "geo") },
    stdio: "ignore",
  });
  for (let i = 0; i < 100; i++) {
    try {
      if ((await fetch(`http://127.0.0.1:${GEO_PORT}/health`)).ok) return;
    } catch {}
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error("geometry service did not start");
});
after(() => geoProc?.kill());

function setup(dbName: string) {
  const faux = fauxProvider();
  const models = createModels();
  models.setProvider(faux.provider);
  const store = new Store(join(tmp, dbName));
  const deps = { geo: new GeometryClient(`http://127.0.0.1:${GEO_PORT}`), model: { models, model: faux.getModel(), name: "faux/test", thinkingLevel: "off" as const }, store };
  return { faux, store, deps, ...createApp(deps) };
}

const json = (body: unknown) => ({ method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
const call = (name: string, args: object = {}) => fauxAssistantMessage(fauxToolCall(name, args as any), { stopReason: "toolUse" });

const BLOCK_DECOMPOSITION = {
  name: "安装块",
  parts: [
    { id: "block", name: "安装块", kind: "custom", family: "block", params: [
      { name: "length_mm", value: 100 }, { name: "width_mm", value: 60 }, { name: "height_mm", value: 20 },
      { name: "hole_pattern", value: "corners" }, { name: "hole_size", value: "M6" }, { name: "hole_type", value: "counterbore" }] },
    { id: "screw", name: "内六角螺钉", kind: "standard", standard: { standard: "ISO 4762", designation: "M6" } },
  ],
  instances: [{ id: "block", partId: "block", qty: 1 }, { id: "screws", partId: "screw", qty: 4 }],
  mates: [{ id: "m1", a: { instanceId: "screws", interface: "head_seat" }, b: { instanceId: "block", interface: "holes" }, type: "fastened" }],
};
const GAPS = ["block:edge_distance_mm:missing", "screw:thread_into:missing"];

test("mounting block: clarify with recommended answers, then build with passing checks", async () => {
  const { faux, app, idle, deps } = setup("e2e.db");
  let shapedContext = "";
  faux.setResponses([
    call("decompose", BLOCK_DECOMPOSITION),
    (context) => {
      shapedContext = JSON.stringify(context.messages.at(-1));
      return call("build"); // not a parametrize tool: the phase gate rejects it
    },
    call("analyze_gaps"),
    call("ask_user", { questions: [{ gapIds: ["no-such-gap"], text: "?" }] }),
    call("ask_user", { questions: GAPS.map((id) => ({ gapIds: [id], text: `问题 ${id}` })) }),
    call("build"),
    call("check"),
    fauxAssistantMessage(fauxText("完成：4 x M6x20，检查全部通过。")),
  ]);

  const created = (await (await app.request("/api/sessions", json({ prompt: "生成一个 100x60x20mm 安装块，四角 M6 沉孔" }))).json()) as SessionState;
  await idle();
  let s = (await (await app.request(`/api/sessions/${created.id}`)).json()) as SessionState;

  assert.match(shapedContext, /harness state/);
  assert.equal(s.phase, "clarify");
  assert.deepEqual(s.gaps.filter((g) => g.required).map((g) => g.id).sort(), GAPS);
  const block = s.design!.parts.find((p) => p.id === "block")!;
  const p = (name: string) => block.params.find((x) => x.name === name)!;
  assert.deepEqual([p("clearance_diameter_mm").value, p("counterbore_diameter_mm").value, p("counterbore_depth_mm").value], [6.6, 11, 6.5]);
  const tools = s.transcript.filter((t) => t.role === "tool").map((t) => `${t.tool}${t.text.includes("rejected") ? "!" : ""}`);
  assert.deepEqual(tools, ["decompose", "build!", "analyze_gaps", "ask_user!", "ask_user"]);
  assert.equal(s.questions.length, 2);
  const rec = s.questions.map((q) => q.options.find((o) => o.recommended)?.value).sort();
  assert.deepEqual(rec, ["10", "steel"]);

  const conflict = await app.request(`/api/sessions/${s.id}/build`, { method: "POST" });
  assert.equal(conflict.status, 409);

  assert.equal((await app.request(`/api/sessions/${s.id}/answers`, json({ answers: [], acceptRecommended: true }))).status, 202);
  await idle();
  s = (await (await app.request(`/api/sessions/${s.id}`)).json()) as SessionState;
  assert.equal(s.phase, "done");
  assert.equal(s.questions.length, 0);
  const screw = s.design!.parts.find((x) => x.id === "screw")!;
  assert.equal(screw.standard!.designation, "M6x20");
  assert.equal(screw.params.find((x) => x.name === "length_mm")!.source, "derived");
  assert.ok(s.build && s.build.checks.length > 5);
  assert.deepEqual(s.build.checks.filter((c) => c.status !== "pass"), []);
  assert.equal(faux.getPendingResponseCount(), 0);

  const glb = await app.request(s.build.artifacts.glb);
  assert.equal(glb.status, 200);
  assert.equal(Buffer.from(await glb.arrayBuffer()).subarray(0, 4).toString(), "glTF");
  assert.equal((await app.request(`/api/sessions/other/artifacts/${s.build.jobId}.glb`)).status, 404);

  // Restore from SQLite in a fresh app: state and transcript survive.
  const restored = createApp(deps);
  const again = (await (await restored.app.request(`/api/sessions/${s.id}`)).json()) as SessionState;
  assert.equal(again.phase, "done");
  assert.equal(again.build?.jobId, s.build.jobId);
  assert.ok(restored.sessions.get(s.id));
});

test("standard-part brief builds in code without calling the model", async () => {
  const { faux, app, idle } = setup("bolt.db");
  const created = (await (await app.request("/api/sessions", json({ prompt: "生成一个 M10x50 六角头螺栓 8.8 级" }))).json()) as SessionState;
  await idle();
  const s = (await (await app.request(`/api/sessions/${created.id}`)).json()) as SessionState;
  assert.equal(faux.state.callCount, 0);
  assert.equal(s.phase, "done");
  assert.equal(s.running, false);
  assert.equal(s.design!.parts[0].standard!.standard, "ISO 4017");
  assert.equal(s.design!.parts[0].standard!.attributes?.grade, "8.8");
  assert.deepEqual(s.build!.checks.filter((c) => c.status !== "pass"), []);
});

const regressions = JSON.parse(readFileSync(new URL("../eval/regression.json", import.meta.url), "utf8"));
assert.ok(regressions.length, "no reviewed regression cases");
for (const scenario of regressions) {
  test(`offline regression: ${scenario.id}`, async () => {
    assert.ok(scenario.id && scenario.expected && scenario.failureClass && scenario.model && Array.isArray(scenario.answers));
    assert.ok(scenario.opposite || scenario.noOppositeReason, "include an opposite or explain why none applies");
    for (const example of [scenario, ...(scenario.opposite ? [scenario.opposite] : [])]) {
      assert.ok(example.expected && example.prompt);
      const expected = example.fixture;
      if (expected.route === "design-loop") {
        assert.equal(parseStandardBrief(example.prompt), null, example.expected);
      } else {
        assert.equal(expected.route, "standard-build", "no offline replay for this fixture");
        const { app, idle, faux } = setup(`${scenario.id}-standard.db`);
        const created = await (await app.request("/api/sessions", json({ prompt: example.prompt }))).json();
        await idle();
        const s = await (await app.request(`/api/sessions/${created.id}`)).json() as SessionState;
        assert.equal(faux.state.callCount, 0);
        assert.equal(s.phase, "done", example.expected);
        assert.ok(s.build?.jobId);
        assert.deepEqual(s.build.checks.filter(c => c.status === "fail"), []);
        assert.deepEqual(s.design?.parts.map(p => [p.standard?.standard, p.standard?.designation]), [[expected.standard, expected.designation]]);
        assert.deepEqual(s.design?.assembly.instances.map(i => i.qty), [expected.qty]);
      }
    }
  });
}

test("fast path only takes standard-part-only briefs", () => {
  assert.equal(parseStandardBrief("M8x30 内六角螺钉 12.9级 10个")?.assembly.instances[0].qty, 10);
  assert.equal(parseStandardBrief("M6 螺母")?.parts[0].standard?.standard, "ISO 4032");
  assert.equal(parseStandardBrief("生成一个 100x60x20mm 安装块，四角 M6 沉孔"), null);
  assert.equal(parseStandardBrief("设计一个电机支架，用 4 个 M6x20 螺栓固定在底板上"), null);
  assert.equal(parseStandardBrief("M6 螺栓"), null); // no length: let the agent ask
});

test("gate refuses build while required gaps remain, and ask_user only takes analyzed gap ids", async () => {
  const { app, idle, sessions, faux } = setup("gate.db");
  faux.setResponses([call("decompose", BLOCK_DECOMPOSITION), call("analyze_gaps"), call("ask_user", { questions: [{ gapIds: [GAPS[0]], text: "孔心距边？" }] })]);
  const created = (await (await app.request("/api/sessions", json({ prompt: "安装块" }))).json()) as SessionState;
  await idle();
  const s = sessions.get(created.id)!;
  // one question per round: the other gap is asked next round
  assert.equal(s.state.questions.length, 1);
  assert.match(s.gate("analyze_gaps", {})?.reason ?? "", /questions are pending/);
  s.internal.askedThisRun = false;
  s.state.phase = "build";
  assert.match(s.gate("build", {})?.reason ?? "", /required gaps remain: block:edge_distance_mm:missing, screw:thread_into:missing/);
  s.state.phase = "clarify";
  assert.match(s.gate("ask_user", { questions: [{ gapIds: ["x"] }] })?.reason ?? "", /unknown gap ids x/);
  assert.match(s.gate("ask_user", { questions: [1, 2, 3, 4].map(() => ({ gapIds: [GAPS[0]] })) })?.reason ?? "", /at most 3/);
  assert.equal(s.gate("ask_user", { questions: [{ gapIds: [GAPS[1]] }] }), undefined);
});

test("a question covering several gaps writes each param from a JSON option, and hands free text to the model", async () => {
  const { app, idle, faux, sessions } = setup("multi.db");
  const noSize = structuredClone(BLOCK_DECOMPOSITION);
  noSize.parts[0].params = noSize.parts[0].params!.filter((p) => p.name !== "length_mm" && p.name !== "width_mm");
  const SIZE = ["block:length_mm:missing", "block:width_mm:missing"];
  const ask = (options: object[]) => call("ask_user", { questions: [{ gapIds: SIZE, text: "长 × 宽？", options }] });
  faux.setResponses([
    call("decompose", noSize),
    call("analyze_gaps"),
    ask([{ label: "300 × 300", value: "300x300", recommended: true }]), // rejected: one value cannot fill two params
    ask([{ label: "120 × 80", value: '{"length_mm":120,"width_mm":80}', recommended: true }]),
    call("ask_user", { questions: GAPS.map((id) => ({ gapIds: [id], text: id })) }),
  ]);
  const created = (await (await app.request("/api/sessions", json({ prompt: "安装块，四角 M6 沉孔" }))).json()) as SessionState;
  await idle();
  let s = (await (await app.request(`/api/sessions/${created.id}`)).json()) as SessionState;
  assert.ok(s.transcript.some((t) => t.tool === "ask_user" && /rejected.*JSON object/.test(t.text)));
  assert.deepEqual(s.questions.map((q) => q.gapIds), [SIZE]);

  await app.request(`/api/sessions/${s.id}/answers`, json({ answers: [], acceptRecommended: true }));
  await idle();
  s = (await (await app.request(`/api/sessions/${s.id}`)).json()) as SessionState;
  const block = s.design!.parts.find((p) => p.id === "block")!;
  assert.deepEqual(["length_mm", "width_mm"].map((n) => block.params.find((x) => x.name === n)?.value), [120, 80]);
  assert.equal(s.phase, "clarify");
  assert.deepEqual(s.questions.map((q) => q.gapIds[0]).sort(), GAPS);

  // Free text for a question covering several gaps is not copied into each param; the model splits it.
  const live = sessions.get(s.id)!;
  const q = live.state.questions.find((x) => x.gapIds[0] === GAPS[0])!;
  live.state.questions = [{ ...q, gapIds: [GAPS[0], "block:height_mm:conflict"] }];
  live.state.gaps.push({ id: "block:height_mm:conflict", partId: "block", param: "height_mm", kind: "conflict", message: "", required: true });
  faux.setResponses([
    call("set_params", { changes: [{ partId: "block", name: "edge_distance_mm", value: 10 }, { partId: "block", name: "height_mm", value: 25 }] }),
    call("analyze_gaps"),
    call("ask_user", { questions: [{ gapIds: [GAPS[1]], text: "拧进什么？" }] }),
  ]);
  await live.answer([{ questionId: q.id, value: "距边 10，高 25" }]);
  await idle();
  assert.notEqual(live.state.phase, "error");
  const userTurn = live.state.transcript.filter((t) => t.role === "user").at(-1)!.text;
  assert.match(userTurn, /拆分成各个参数/);
  const b = live.state.design!.parts.find((p) => p.id === "block")!;
  assert.deepEqual(["edge_distance_mm", "height_mm"].map((n) => b.params.find((x) => x.name === n)?.value), [10, 25]);
  assert.deepEqual(live.state.questions.map((x) => x.gapIds[0]), [GAPS[1]]);
});

test("a free-text message during clarify can set the asked params", async () => {
  const { app, idle, faux, sessions } = setup("freetext.db");
  faux.setResponses([
    call("decompose", BLOCK_DECOMPOSITION),
    call("analyze_gaps"),
    call("ask_user", { questions: GAPS.map((id) => ({ gapIds: [id], text: id })) }),
  ]);
  const created = (await (await app.request("/api/sessions", json({ prompt: "安装块" }))).json()) as SessionState;
  await idle();
  const s = sessions.get(created.id)!;
  assert.equal(s.state.phase, "clarify");
  faux.setResponses([
    call("set_params", { changes: [{ partId: "block", name: "edge_distance_mm", value: 12 }] }),
    call("analyze_gaps"),
    call("ask_user", { questions: [{ gapIds: [GAPS[1]], text: "拧进什么？" }] }),
  ]);
  await app.request(`/api/sessions/${s.state.id}/messages`, json({ text: "孔心距边 12 mm" }));
  await idle();
  const block = s.state.design!.parts.find((p) => p.id === "block")!;
  assert.equal(block.params.find((x) => x.name === "edge_distance_mm")?.value, 12);
  assert.ok(!s.state.transcript.some((t) => t.tool === "set_params" && /rejected/.test(t.text)));
  assert.deepEqual(s.state.questions.map((q) => q.gapIds[0]), [GAPS[1]]);
});

async function clarifySession(db: string) {
  const ctx = setup(db);
  ctx.faux.setResponses([
    call("decompose", BLOCK_DECOMPOSITION),
    call("analyze_gaps"),
    call("ask_user", { questions: GAPS.map((id) => ({ gapIds: [id], text: id })) }),
  ]);
  const created = (await (await ctx.app.request("/api/sessions", json({ prompt: "安装块" }))).json()) as SessionState;
  await ctx.idle();
  return { ...ctx, s: ctx.sessions.get(created.id)! };
}

test("a structural analysis error replaces stale gaps and goes back to the model, not to the user", async () => {
  const { s, faux, idle } = await clarifySession("structure.db");
  s.state.design!.assembly.mates[0].b.interface = "no_such_face";
  faux.setResponses([
    call("decompose", BLOCK_DECOMPOSITION),
    call("analyze_gaps"),
    call("ask_user", { questions: [{ gapIds: [GAPS[1]], text: "拧进什么？" }] }),
  ]);
  await s.answer([{ questionId: s.state.questions.find((q) => q.gapIds[0] === GAPS[0])!.id, value: "10" }]);
  await idle();
  const prompt = s.state.transcript.filter((t) => t.role === "user").at(-1)!.text;
  assert.match(prompt, /装配结构有错误/);
  assert.match(prompt, /no_such_face/);
  assert.equal(s.state.transcript.filter((t) => t.tool === "decompose").length, 2);
  assert.deepEqual(s.state.questions.map((q) => q.gapIds[0]), [GAPS[1]]);
  s.internal.askedThisRun = false;
  s.state.phase = "clarify";
  s.internal.analyzedGapIds.push("assembly:structure:0");
  assert.match(s.gate("ask_user", { questions: [{ gapIds: ["assembly:structure:0"], text: "?" }] })?.reason ?? "", /not questions for the user/);
});

test("ask_user needs options, and a gap answered twice is not asked a third time", async () => {
  const { s } = await clarifySession("stuck.db");
  s.internal.askedThisRun = false;
  s.internal.suggestions = [];
  assert.match(s.gate("ask_user", { questions: [{ gapIds: [GAPS[0]], text: "孔距？" }] })?.reason ?? "", /has no options/);
  s.internal.answerCounts = { [GAPS[0]]: 2 };
  assert.match(s.gate("ask_user", { questions: [{ gapIds: [GAPS[0]], text: "孔距？", options: [{ label: "10", value: "10" }] }] })?.reason ?? "", /already answered 2 times/);
});

test("mappings are keyed by gap id when params repeat across parts, and a single-gap mapping also writes sibling params", async () => {
  const { s, faux, idle } = await clarifySession("keys.db");
  const edge = s.state.questions.find((q) => q.gapIds[0] === GAPS[0])!;
  s.state.questions = [{ ...edge, options: [{ label: "12", value: JSON.stringify({ edge_distance_mm: 12, hole_size: "M8", not_a_param: 1 }), recommended: true }] }];
  faux.setResponses([call("ask_user", { questions: [{ gapIds: [GAPS[1]], text: "拧进什么？" }] })]);
  await s.answer([], true);
  await idle();
  const block = s.state.design!.parts.find((p) => p.id === "block")!;
  assert.equal(block.params.find((p) => p.name === "edge_distance_mm")?.value, 12);
  assert.equal(block.params.find((p) => p.name === "hole_size")?.value, "M8");
  assert.ok(!block.params.some((p) => p.name === "not_a_param"));
  // Two gaps with the same param on different parts need gap-id keys.
  s.state.phase = "clarify";
  s.internal.askedThisRun = false;
  s.state.gaps.push(
    { id: "a:diameter_mm:missing", partId: "a", param: "diameter_mm", kind: "missing", message: "", required: true },
    { id: "b:diameter_mm:missing", partId: "b", param: "diameter_mm", kind: "missing", message: "", required: true },
  );
  s.internal.analyzedGapIds.push("a:diameter_mm:missing", "b:diameter_mm:missing");
  const ask = (value: object) => ({ questions: [{ gapIds: ["a:diameter_mm:missing", "b:diameter_mm:missing"], text: "两根轴径？", options: [{ label: "x", value: JSON.stringify(value), recommended: true }] }] });
  assert.match(s.gate("ask_user", ask({ diameter_mm: 10 }))?.reason ?? "", /keyed by gap id/);
  assert.equal(s.gate("ask_user", ask({ "a:diameter_mm:missing": 10, "b.diameter_mm": 12 })), undefined);
});

test("a model that loops on set_params runs out of tool budget and code asks the suggested questions", async () => {
  const { app, idle, faux } = setup("budget.db");
  const spin = call("set_params", { changes: [{ partId: "block", name: "height_mm", value: 20 }] });
  faux.setResponses([call("decompose", BLOCK_DECOMPOSITION), ...Array.from({ length: MAX_TOOL_CALLS + 5 }, () => spin)]);
  const created = (await (await app.request("/api/sessions", json({ prompt: "安装块" }))).json()) as SessionState;
  await idle();
  const s = (await (await app.request(`/api/sessions/${created.id}`)).json()) as SessionState;
  assert.ok(faux.state.callCount <= MAX_TOOL_CALLS + 1, `model called ${faux.state.callCount} times`);
  assert.ok(s.transcript.some((t) => /tool budget of \d+ calls used up/.test(t.text)));
  assert.equal(s.phase, "clarify");
  assert.deepEqual(s.questions.map((q) => q.gapIds[0]).sort(), GAPS);
});
