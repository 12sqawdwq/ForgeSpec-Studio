// Deterministic loop tests: pi-ai's faux provider plays the model, the real geometry service runs.
import assert from "node:assert/strict";
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import sharp from "sharp";
import { createModels } from "@earendil-works/pi-ai";
import { fauxAssistantMessage, fauxProvider, fauxText, fauxToolCall } from "@earendil-works/pi-ai/providers/faux";
import { MAX_IMAGE_BYTES, type SessionState } from "../../contract/api.ts";
import { parseStandardBrief } from "../src/core/fastpath.ts";
import { GeometryClient } from "../src/core/geometry.ts";
import { DesignSession, MAX_TOOL_CALLS, newInternal, newState } from "../src/core/loop.ts";
import { createTools } from "../src/core/tools.ts";
import { createApp } from "../src/server.ts";
import { Store } from "../src/core/store.ts";
import { compareInput, imageCamera, reviewDrawing, type VisionConfig } from "../src/core/vision.ts";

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

function setup(dbName: string, vision?: VisionConfig) {
  const faux = fauxProvider();
  const models = createModels();
  models.setProvider(faux.provider);
  const store = new Store(join(tmp, dbName));
  const deps = { geo: new GeometryClient(`http://127.0.0.1:${GEO_PORT}`), model: { models, model: faux.getModel(), name: "faux/test", thinkingLevel: "off" as const }, store, vision };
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

test("unscaled views retain the selected stepped body or the evidenced assembly and its unresolved lug", async () => {
  const { deps } = setup("scope.db");
  for (const bodyOnly of [true, false]) {
    const state = newState(`scope-${bodyOnly}`, bodyOnly ? "Body only" : "Whole assembly", "faux/test");
    for (const view of ["front", "side"] as const) state.images.push({ id: view, name: view, mime: "image/jpeg", bytes: 100, observation: {
      model: "fixture", kind: "photo", width: 240, height: 180, view: { value: view, confidence: 1 }, texts: [], scaleRefs: [], summary: "Stepped hub with a journal and an unidentified ear",
      features: [{ kind: "body", box: [20, 10, 120, 115] }, { kind: "lug", box: [5, 30, 21, 48] }, { kind: "body", box: [72, 64, 90, 92] }],
    } });
    const s = new DesignSession(deps, state, newInternal());
    const evidence = state.images.map(i => ({ imageId: i.id, box: i.observation!.features[0].box }));
    const lug = [{ imageId: "side", box: [5, 30, 21, 48] }];
    const mate = { id: "seat", type: "coaxial", a: { instanceId: "journal", interface: "axis" }, b: { instanceId: "rim", interface: "bore" }, evidence };
    await createTools(s).decompose!.execute("survey", { name: "Hub", ...(bodyOnly ? { bodyOnlyId: "rim" } : {}), parts: [
      { id: "journal", name: "Journal", kind: "custom", family: "shaft", evidence: [{ imageId: "side", box: [72, 64, 90, 92] }] },
      { id: "rim", name: "Stepped rim", kind: "custom", family: "flange", evidence, params: [{ name: "hub_profile", value: "raised", evidence }] },
    ], instances: ["journal", "rim"].map(id => ({ id, partId: id, qty: 1 })), mates: [mate], imageGaps: [{ id: "ear", partId: "rim", message: "The mounting ear is not represented; exclude it or supply its profile?", evidence: lug }] });
    assert.deepEqual(state.design?.parts.map(p => p.id), bodyOnly ? ["rim"] : ["journal", "rim"]);
    assert.deepEqual(state.design.assembly.mates, bodyOnly ? [] : [mate]);
    assert.deepEqual(state.design.assembly.instances.map(i => i.partId), bodyOnly ? ["rim"] : ["journal", "rim"]);
    const rim = state.design.parts.find(p => p.id === "rim")!;
    assert.deepEqual(rim.evidence, evidence);
    assert.equal(state.design.estimated, true);
    assert.ok(Number(rim.params.find(p => p.name === "hub_height_mm")!.value) > 0);
    assert.deepEqual(state.gaps.find(g => g.ruleId === "image.unresolved")?.evidence, lug);
    assert.equal((await deps.geo.build(state.design)).ok, false);
  }
});

test("a requested plate beside a ruler stays in scope without holes or other details", async () => {
  const { deps } = setup("plate-scope.db");
  const state = newState("plate-scope", "Model the plate envelope, excluding the ruler.", "faux/test");
  const box: [number, number, number, number] = [10, 40, 80, 95];
  state.images.push({ id: "photo", name: "input.jpg", mime: "image/jpeg", bytes: 1, observation: {
    model: "fixture", kind: "photo", width: 100, height: 100, view: { value: "top", confidence: 1 }, summary: "Plate and ruler", texts: [],
    features: [{ kind: "body", box }], scaleRefs: [{ kind: "ruler", box: [0, 0, 100, 20], description: "ruler" }] } });
  const tool = createTools(new DesignSession(deps, state, newInternal())).decompose!;
  const attempt = () => tool.execute("scope", { out_of_scope: "Only the plate is requested; the ruler is excluded." });
  assert.equal((await attempt()).terminate, undefined);
  const evidence = [{ imageId: "photo", box }];
  await tool.execute("plan", { name: "Plate", parts: [{ id: "plate", name: "Plate", kind: "custom", family: "plate", evidence }], instances: [{ id: "p", partId: "plate", qty: 1 }], mates: [] });
  assert.equal(state.design?.parts[0].family, "plate");
  state.images[0].observation!.features[0].box = [0, 0, 100, 20];
  assert.equal((await attempt()).terminate, true);
});

test("a ruler-unit answer verifies pixels without writing a user dimension", async () => {
  const { deps, faux } = setup("ruler-unit.db");
  const state = newState("ruler-unit", "Measure the selected width", "faux/test");
  // Add an isolated 200 px calibration target outside the ruler for this answer-flow test.
  const data = execFileSync(join(import.meta.dirname, "../../geometry/.venv/bin/python"), ["-c",
    "import sys; from PIL import Image,ImageDraw; im=Image.open(sys.argv[1]); d=ImageDraw.Draw(im); d.rectangle((150,150,450,260),fill='white'); d.rectangle((200,190,399,239),fill='black'); im.save(sys.stdout.buffer,'PNG')",
    join(import.meta.dirname, "../eval/images/caliper.jpg")], { maxBuffer: 8 * 1024 * 1024 });
  state.images = deps.store.addImages(state.id, [{ name: "input.png", mime: "image/png", data }]);
  const [image] = state.images;
  const box: [number, number, number, number] = [200, 190, 400, 240];
  image.observation = { model: "fixture", kind: "photo", width: 1978, height: 752, view: { value: "top", confidence: 1 }, features: [{ kind: "body", box, axis: "x" }],
    texts: [{ text: "2", dimension: false, box: [354, 278, 366, 293] }, { text: "7", dimension: false, box: [751, 278, 761, 293] }],
    scaleRefs: [{ kind: "ruler", description: "main scale", box: [368, 296, 766, 308], axis: "x", labelTexts: [0, 1] }], summary: "Scale without unit" };
  const ref = image.observation.scaleRefs[0];
  ref.check = (await deps.geo.verifyScale(data, image.observation)).checks[0]!;
  const s = new DesignSession(deps, state, newInternal());
  const evidence = [{ imageId: image.id, box }];
  await createTools(s).decompose!.execute("plan", { name: "Block", parts: [{ id: "block", name: "Block", kind: "custom", family: "block", evidence, params: [{ name: "width_mm", value: null, evidence }] }], instances: [{ id: "i", partId: "block", qty: 1 }], mates: [] });
  const [q] = s.recordQuestions([]);
  assert.ok(q.id.startsWith("ruler-unit:"));
  await s.answer([], true);
  await s.answer([{ questionId: q.id, value: "25 mm" }]);
  assert.equal(ref.confirmedUnit, undefined);
  assert.equal(state.questions[0].id, q.id);
  faux.setResponses([fauxAssistantMessage(fauxText("Additional dimensions are unknown."))]);
  await s.answer([{ questionId: q.id, value: "the ruler is in cm" }]);
  assert.ok(ref.check?.ok && ref.check.unitSource === "user");
  const width = state.design!.parts[0].params.find(p => p.name === "width_mm")!;
  assert.ok(Math.abs(width.measurement!.samples[0].valueMm - 25) < 0.3);
  assert.equal(width.source, "missing");
  const plane = s.recordQuestions([])[0];
  assert.ok(plane.id.startsWith("ruler-plane:"));
  await s.answer([], true);
  assert.equal(ref.userPlaneFeatureBoxes, undefined);
  faux.setResponses([fauxAssistantMessage(fauxText("Thickness remains unknown."))]);
  await s.answer([{ questionId: plane.id, value: "yes" }]);
  const measured = state.design!.parts[0].params.find(p => p.name === "width_mm")!;
  assert.equal(measured.source, "measured");
  assert.equal(measured.measurement!.samples[0].planeSource, "user");
  assert.equal(measured.value, measured.measurement!.samples[0].valueMm);
});

test("the caliper display is not a user dimension in either model write path", async () => {
  const { deps } = setup("photo-reading.db");
  const state = newState("caliper", "Reconstruct the disc", "faux/test");
  const box: [number, number, number, number] = [122, 227, 209, 317];
  state.images.push({ id: "v", name: "input.jpg", bytes: 1, mime: "image/jpeg", observation: {
    model: "replay", kind: "photo", width: 512, height: 384, view: { value: "front", confidence: 0.95 },
    features: [{ kind: "body", box }], texts: [{ text: "25.75", dimension: true, box: [262, 94, 344, 128] }], scaleRefs: [], summary: "LCD reading",
  } });
  const session = new DesignSession(deps, state, newInternal());
  const tools = createTools(session);
  const plan = (value: number | null) => ({ name: "Disc", parts: [{ id: "disc", name: "Disc", kind: "custom", family: "spacer", evidence: [{ imageId: "v", box }], params: [{ name: "outer_diameter_mm", value }] }], instances: [{ id: "i", partId: "disc", qty: 1 }], mates: [] });
  assert.ok(!(await tools.decompose!.execute("plan", plan(25.75))).isError);
  assert.deepEqual(state.design!.parts[0].params.filter(p => p.name === "outer_diameter_mm").map(p => [p.source, p.value ?? null]), [["missing", null]]);
  await tools.decompose!.execute("plan", plan(null));
  const change = { partId: "disc", name: "outer_diameter_mm", value: 25.75 };
  assert.equal((await tools.set_params!.execute("set", { changes: [change] })).isError, true);
  const param = () => state.design!.parts[0].params.find(p => p.name === change.name)!;
  assert.notEqual(param().source, "user");
  assert.deepEqual(session.writeParams([change]), []); // Same write path as a field-specific answer.
  assert.deepEqual([param().source, param().value], ["user", 25.75]);
});

test("the same image-plan rejection five times in a row ends the run instead of guessing a box", async () => {
  const { deps } = setup("plan-repeat.db");
  const state = newState("plan-repeat", "按附图反求", "faux/test");
  state.images.push({ id: "s", name: "s", mime: "image/png", bytes: 100, observation: {
    model: "fixture", kind: "sketch", width: 1500, height: 900, view: { value: "top", confidence: 1 }, scaleRefs: [], summary: "Block",
    features: [{ kind: "body", box: [114, 139, 525, 367] }], texts: [{ text: "100", dimension: true, measures: "overall length", box: [290, 77, 320, 104] }],
  } });
  const s = new DesignSession(deps, state, newInternal());
  const decompose = createTools(s).decompose!;
  const plan = (box: number[]) => ({ name: "Block", parts: [{ id: "block", name: "Block", kind: "custom", family: "block", evidence: [{ imageId: "s", box: [114, 139, 525, 367] }],
    params: [{ name: "length_mm", value: 100, evidence: [{ imageId: "s", box: [290, 77, 320, 104] }, { imageId: "s", box, axis: "x" }] }] }],
    instances: [{ id: "block", partId: "block", qty: 1 }], mates: [] });
  const drawn = [119, 88, 524, 92]; // the dimension line, which observation did not report
  const outcomes = [];
  for (const box of [drawn, drawn, drawn, drawn, [120, 86, 525, 95], drawn, drawn, drawn, drawn, drawn]) {
    const r: any = await decompose.execute("plan", plan(box));
    outcomes.push(r.terminate ? "stop" : r.isError ? "retry" : "ok");
    if (r.terminate) break;
  }
  assert.deepEqual(outcomes, [...Array(9).fill("retry"), "stop"]); // the different box resets the count
  assert.match(state.error ?? "", /连续 5 次.*119,88,524,92 axis x.*Observed regions: s: features body \[114,139,525,367\]/);
  assert.equal(state.design, null);
});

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

  // An eval driver sends what to measure, never the expected value; the model does not see it.
  const screws = { standard: "ISO 4762" }, base = { family: "block" };
  const acceptance = { caseId: "block", probes: [
    { requirementId: "edge", measure: { kind: "edgeDistance", part: screws, from: base, axis: "x", index: 1 } },
    { requirementId: "fit", measure: { kind: "check", suffix: ":fit", part: screws } },
  ] };
  const created = (await (await app.request("/api/sessions", json({ prompt: "生成一个 100x60x20mm 安装块，四角 M6 沉孔", acceptance }))).json()) as SessionState;
  await idle();
  let s = (await (await app.request(`/api/sessions/${created.id}`)).json()) as SessionState;

  assert.match(shapedContext, /harness state/);
  assert.doesNotMatch(shapedContext, /edgeDistance|ISO 4762"/);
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
  const observed = (b: SessionState["build"]) => b?.acceptanceEvidence?.evidence.map((e) => "observed" in e ? [e.requirementId, e.observed, e.source.split(" ")[0]] : [e.requirementId, e.missing]);
  const first = s.build.jobId;
  assert.deepEqual(observed(s.build), [["edge", 10, first], ["fit", "pass", first]]);

  // Evidence belongs to the job it measured: a changed design drops it until the next build measures again.
  assert.equal((await app.request(`/api/sessions/${s.id}/params`, json({ partId: "block", name: "edge_distance_mm", value: 15 }))).status, 202);
  s = (await (await app.request(`/api/sessions/${s.id}`)).json()) as SessionState;
  assert.equal(s.build?.jobId, first);
  assert.equal(s.build?.acceptanceEvidence, undefined);
  assert.equal((await app.request(`/api/sessions/${s.id}/build`, { method: "POST" })).status, 202);
  await idle();
  s = (await (await app.request(`/api/sessions/${s.id}`)).json()) as SessionState;
  assert.ok(s.build && s.build.jobId !== first);
  assert.deepEqual(observed(s.build), [["edge", 15, s.build.jobId], ["fit", "pass", s.build.jobId]]);
  assert.equal((await app.request(`/api/sessions/${s.id}/build`, json({ acceptance: { caseId: "x", probes: [{ requirementId: "edge", measure: {}, expected: 10 }] } }))).status, 400);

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
    for (const [n, example] of [scenario, ...(scenario.opposite ? [scenario.opposite] : []), ...(scenario.controls ?? [])].entries()) {
      assert.ok(example.expected && example.prompt);
      const expected = example.fixture;
      if (expected.route === "design-loop") {
        assert.equal(parseStandardBrief(example.prompt), null, example.expected);
      } else if (expected.route === "image-plan") {
        // Recorded decompose arguments against a reviewed observation of a repository image; no model call.
        const { deps } = setup(`${scenario.id}-${n}.db`);
        const state = newState(scenario.id, example.prompt, "faux/test");
        // A third-party photo that is not redistributed in the repository is replayed from its reviewed observation alone.
        const bytes = expected.image ? readFileSync(new URL(`../eval/${expected.image}`, import.meta.url)).length : 0;
        state.images.push({ id: "view", name: expected.image ?? "photo.jpg", mime: expected.image ? "image/png" : "image/jpeg", bytes, observation: { model: "reviewed fixture", ...expected.observation } });
        const decompose = createTools(new DesignSession(deps, state, newInternal())).decompose!;
        const outcomes: string[] = [];
        let last = "";
        for (const plan of expected.plans) {
          const r: any = await decompose.execute("replay", structuredClone(plan));
          last = r.content.map((c: { text: string }) => c.text).join(" ");
          outcomes.push(r.terminate ? "stop" : r.isError ? "retry" : "accepted");
        }
        assert.deepEqual(outcomes, expected.outcomes, example.expected);
        if (expected.message) assert.ok(last.includes(expected.message), `${example.expected}\n${last}`);
        if (expected.parts) assert.deepEqual(state.design?.parts.map(p => {
          const qty = state.design!.assembly.instances.filter(i => i.partId === p.id).reduce((n, i) => n + i.qty, 0);
          return [p.kind, p.standard?.standard ?? p.family, qty];
        }), expected.parts, example.expected);
        if (outcomes.at(-1) === "stop") assert.equal(state.design, null);
        if (expected.requiredGaps) assert.deepEqual(state.gaps.filter(g => g.required).map(g => g.id).sort(), expected.requiredGaps, example.expected);
        if (expected.measured) assert.deepEqual(state.design!.parts.flatMap(p => p.params.filter(x => x.source === "measured" || (x.source === "derived" && x.measurement?.samples.length)).map(x => `${p.id}.${x.name}`)), expected.measured, example.expected);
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

test("a photo whose ruler has no readable span reaches an answerable clarify through the session API without a measured size", async () => {
  // Replays the reviewed observation of session 5a9ca88f as the vision reply. The first decompose is the recorded
  // plan; the second is a simulated correction (part evidence added), not a recorded model reply.
  const scenario = regressions.find((c: { id: string }) => c.id === "photo-ruler-part-evidence-loop");
  const o = scenario.fixture.observation;
  // The vision model answers in 0-1000 coordinates; these map back to the reviewed pixel boxes exactly.
  const norm = (b: number[]) => [b[0] * 1000 / o.width, b[1] * 1000 / o.height, b[2] * 1000 / o.width, b[3] * 1000 / o.height];
  const content = JSON.stringify({ ...o, features: o.features.map((f: { box: number[] }) => ({ ...f, box: norm(f.box) })), scaleRefs: o.scaleRefs.map((r: { box: number[] }) => ({ ...r, box: norm(r.box) })) });
  const url = `data:application/json,${encodeURIComponent(JSON.stringify({ choices: [{ message: { content } }] }))}`;
  const { app, idle, faux, sessions } = setup("ruler-clarify.db", { url, key: "test", model: "fixture" });
  let imageId = "";
  const withId = (plan: object) => JSON.parse(JSON.stringify(plan).replaceAll('"view"', JSON.stringify(imageId)));
  faux.setResponses([
    (ctx) => {
      imageId = /imageId=([^ ]+)/.exec(JSON.stringify(ctx.messages))![1];
      return call("decompose", withId(scenario.fixture.plans[4]));
    },
    () => call("decompose", withId(scenario.opposite.fixture.plans[0])),
    call("analyze_gaps"),
    call("ask_user", { questions: [{ gapIds: ["image:scale_unreadable"], text: "比例尺两个刻度的像素位置和它们代表的长度？", options: [{ label: "补一张带可读刻度的照片", value: "new_photo" }] }] }),
  ]);
  const ihdr = Buffer.alloc(16);
  ihdr.writeUInt32BE(13, 0);
  ihdr.write("IHDR", 4);
  ihdr.writeUInt32BE(1280, 8);
  ihdr.writeUInt32BE(960, 12);
  const image = Buffer.concat([png(0), ihdr, Buffer.alloc(32)]);
  const created = (await (await app.request("/api/sessions", json({ prompt: scenario.prompt, images: [upload("photo.png", "image/png", image)] }))).json()) as SessionState;
  await idle();
  const s = sessions.get(created.id)!;
  const decomposes = s.state.transcript.filter((t) => t.tool === "decompose").map((t) => t.text);
  // The ruler was checked against the uploaded pixels (an undecodable stub here), so it stays unverified.
  const check = s.state.images[0].observation!.scaleRefs[0].check;
  assert.ok(check && !check.ok && /image could not be read/.test(check.reason));
  assert.ok(s.state.transcript.some((t) => t.tool === "observe" && t.text.startsWith("scale check photo.png: ") && t.text.includes("unverified")));
  assert.match(decomposes[0], /rejected — parts\[0\] \(disc\) has no "evidence".*Its params cite/);
  assert.doesNotMatch(decomposes[1], /rejected/);
  assert.equal(s.state.phase, "clarify");
  assert.deepEqual(s.state.questions.map((q) => q.gapIds), [["image:scale_unreadable"]]);
  // The simulated plan keeps the model's rectangular plate family, which has no outer diameter; no param is measured.
  assert.deepEqual(s.state.design!.parts[0].params.filter((p) => p.source === "measured" || p.measurement), []);
  assert.equal((await app.request(`/api/sessions/${s.state.id}/build`, { method: "POST" })).status, 409);
});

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

test("a recommended dimension cannot authorize dropping an unmapped shape", async () => {
  const { s, app, faux } = await clarifySession("plan-gap.db");
  s.state.design!.imageGaps = [{ id: "ears", message: "Four mounting ears are not represented by the flange family.", evidence: [] }];
  const analysis = await s.reanalyze();
  s.recordQuestions(analysis.questions.map((q) => q.gapIds.includes("image:ears")
    ? { ...q, options: [{ label: "Exclude ears", value: "exclude", recommended: true }] } : q));
  await s.answer([], true);
  assert.deepEqual(s.state.questions.map((q) => q.gapIds), [["image:ears"]]);
  assert.equal(s.state.questions[0].options.some((o) => o.recommended), false);
  assert.equal(s.state.running, false);
  assert.equal((await app.request(`/api/sessions/${s.state.id}/build`, {method: "POST"})).status, 409);
  faux.setResponses([call("analyze_gaps"), call("ask_user", { questions: [{ gapIds: ["image:ears"], text: "Exclude ears again?" }] }), fauxAssistantMessage(fauxText("Unable to revise this geometry."))]);
  await s.answer([{ questionId: s.state.questions[0].id, value: "exclude" }]);
  assert.deepEqual(s.state.questions, []);
  assert.match(s.state.error ?? "", /image:ears/);
  assert.equal((await app.request(`/api/sessions/${s.state.id}/build`, {method: "POST"})).status, 409);
});

test("choosing an option that accepts the modeled shape clears that image gap without another planning round", async () => {
  const { s, app } = await clarifySession("plan-accept.db");
  s.state.design!.imageGaps = [
    { id: "ears", partId: "block", message: "Ear thickness is not dimensioned.", evidence: [] },
    { id: "socket", partId: "block", message: "Socket height is hidden.", evidence: [] },
  ];
  await s.reanalyze();
  s.recordQuestions([
    { gapIds: ["image:ears"], text: "Ears?", options: [{ label: "Illustrative", value: "ok", accepts: true }, { label: "I will add a view", value: "view" }] },
    { gapIds: ["image:socket"], text: "Socket?", options: [{ label: "Illustrative", value: "ok", accepts: true }, { label: "I will add a view", value: "view" }] },
  ]);
  const [ears, socket] = s.state.questions;
  await s.answer([{ questionId: ears.id, value: "ok" }, { questionId: socket.id, value: "view" }]);
  assert.deepEqual(s.state.design!.imageGaps?.map((g) => g.id), ["socket"]);
  assert.ok(!s.state.gaps.some((g) => g.id === "image:ears"));
  assert.ok(s.state.gaps.some((g) => g.id === "image:socket" && g.required));
  assert.match(s.state.design!.parts.find((p) => p.id === "block")!.function ?? "", /Ear thickness/);
  assert.equal((await app.request(`/api/sessions/${s.state.id}/build`, { method: "POST" })).status, 409);
});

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
  await s.driveInCode();
  assert.deepEqual(s.state.questions, []);
  assert.match(s.state.error ?? "", /Unsupported with the confirmed parameters/);
  assert.ok(s.state.error?.includes(GAPS[0]));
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

const png = (n?: number) => n === undefined ? readFileSync(join(import.meta.dirname, "fixtures/raised-hub-front.png"))
  : Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), Buffer.alloc(n, 7)]);
const jpeg = (n = 64) => Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0]), Buffer.alloc(n, 3)]);
const upload = (name: string, mime: string, data: Buffer, role?: string) => ({ name, mime, data: data.toString("base64"), ...(role ? { role } : {}) });

test("large upload: only vision sees the downscale; storage and geometry retain the original pixels", async t => {
  const width = 3001, height = 1513;
  const bounds = [711, 311, 2203, 1231];
  const pixels = Buffer.alloc(width * height * 3, 255);
  for (let y = bounds[1]; y < bounds[3]; y++) pixels.fill(0, (y * width + bounds[0]) * 3, (y * width + bounds[2]) * 3);
  const original = await sharp(pixels, { raw: { width, height, channels: 3 } }).png({ compressionLevel: 0 }).toBuffer();
  assert.ok(original.length > 13_000_000 && original.length <= MAX_IMAGE_BYTES);
  const vision = { url: "https://vision.invalid", key: "test", model: "fixture" };
  const realFetch = globalThis.fetch;
  let imagesSent = 0;
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    if (url !== vision.url) return realFetch(url, init);
    const content = JSON.parse(String(init.body)).messages[0].content;
    let box: number[] = [];
    for (const part of content.slice(0, -1)) {
      const match = /^data:image\/jpeg;base64,(.+)$/.exec(part.image_url.url);
      assert.ok(match);
      const { data, info } = await sharp(Buffer.from(match[1], "base64")).greyscale().raw().toBuffer({ resolveWithObject: true });
      assert.deepEqual([info.width, info.height], [2000, 1008]);
      const row = data.subarray(500 * info.width, 501 * info.width);
      const col = Array.from({ length: info.height }, (_, y) => data[y * info.width + 1000]);
      box = [row.findIndex(v => v < 128), col.findIndex(v => v < 128), row.findLastIndex(v => v < 128) + 1, col.findLastIndex(v => v < 128) + 1]
        .map((n, i) => n * 1000 / (i % 2 ? info.height : info.width));
      imagesSent++;
    }
    const reply = { kind: "photo", view: { value: "top", confidence: 1 }, features: [{ kind: "body", box, axis: "x" }],
      texts: [{ text: "test", box, dimension: false }], scaleRefs: [{ kind: "ruler", description: "test", box }], summary: "Block",
      reliable: false, category: "match", silhouette: "same", verdict: "pass", issues: [] };
    return Response.json({ choices: [{ message: { content: JSON.stringify(content.length === 3 ? { ...reply, features: "same" } : reply) } }] });
  });
  const { app, idle, faux, deps } = setup("large-upload.db", vision);
  faux.setResponses([fauxAssistantMessage(fauxText("done"))]);
  const created = await (await app.request("/api/sessions", json({ images: [upload("original.png", "image/png", original)] }))).json() as SessionState;
  await idle();
  const image = deps.store.load(created.id)!.state.images[0];
  const obs = image.observation!;
  assert.deepEqual([obs.width, obs.height, obs.visionInput], [width, height, { width: 2000, height: 1008, scale: 2000 / width }]);
  for (const box of [obs.features[0].box, obs.texts[0].box, obs.scaleRefs[0].box!]) {
    box.forEach((v, i) => assert.ok(Math.abs(v - bounds[i]) <= (i % 2 ? height / 1008 : width / 2000)));
  }
  assert.deepEqual(obs.features[0].edgeCheck, { ok: true, ends: [bounds[0] - .5, bounds[2] - .5] });
  const served = await app.request(`/api/sessions/${created.id}/images/${image.id}`);
  assert.ok(Buffer.from(await served.arrayBuffer()).equals(original));
  await imageCamera(image, original, vision);
  await compareInput(vision, image, original, original.toString("base64"));
  await reviewDrawing(vision, original, { name: "Block", assembly: { id: "a", name: "a", instances: [], mates: [] }, parts: [] });
  assert.equal(imagesSent, 5);
  const over = await fetch(`http://127.0.0.1:${GEO_PORT}/scale/verify`, json({ image: Buffer.alloc(MAX_IMAGE_BYTES + 1).toString("base64") }));
  assert.equal(over.status, 413);
});

test("follow-up views of one dimension retain both crops and require confirmation before the assembly builds", async () => {
  const prompts: string[] = [];
  const server = createServer(async (req, res) => {
    let body = "";
    for await (const chunk of req) body += chunk;
    prompts.push(JSON.parse(body).messages[0].content[1].text);
    const content = JSON.stringify({ kind: "drawing", view: { value: "top", confidence: 1 }, summary: "Hole edge distance",
      features: [{ kind: "hole", partId: "block", param: "edge_distance_mm", axis: "x", box: [100, 100, prompts.length === 1 ? 200 : 250, 200] }],
      texts: [], scaleRefs: [{ kind: "stated_dimension", description: "10 mm span", lengthMm: 10, axis: "x", box: [500, 400, 600, 500] }] });
    res.end(JSON.stringify({ choices: [{ message: { content } }] }));
  });
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  try {
    const { app, idle, faux, sessions } = setup("supplement.db", {url: `http://127.0.0.1:${(server.address() as any).port}`, key: "test", model: "fixture"});
    faux.setResponses([call("decompose", BLOCK_DECOMPOSITION), call("analyze_gaps"), call("ask_user", { questions: GAPS.map(id => ({gapIds: [id], text: id})) })]);
    const { id } = await (await app.request("/api/sessions", json({prompt: "Mounting block"}))).json() as SessionState;
    await idle();
    const s = sessions.get(id)!;
    const add = async (name: string) => {
      const image = readFileSync(join(import.meta.dirname, "../../docs/images/gallery/arrangements.png"));
      assert.equal((await app.request(`/api/sessions/${id}/images`, json({images: [upload(name, "image/png", image)]}))).status, 202);
      await idle();
    };
    await add("first.png");
    const edge = () => s.state.design!.parts[0].params.find(p => p.name === "edge_distance_mm")!;
    assert.equal(edge().source, "measured");
    assert.deepEqual(s.state.questions.map(q => q.gapIds), [[GAPS[1]]]);
    await add("second.png");
    assert.equal(prompts.length, 2);
    assert.match(prompts[1], /"partId":"block".*"edge_distance_mm"/);
    const conflict = s.state.gaps.find(g => g.ruleId === "survey.conflict")!;
    const question = s.state.questions.find(q => q.gapIds.includes(conflict.id))!;
    assert.deepEqual(question.regions, s.state.images.map((im, i) => ({imageId: im.id, box: [130, 39, i ? 324 : 259, 78]})));
    assert.equal((await app.request(`/api/sessions/${id}/build`, {method: "POST"})).status, 409);
    await s.answer([{questionId: question.id, value: "12"}]);
    await add("third.png");
    assert.deepEqual([edge().source, edge().value], ["user", 12]);
    assert.deepEqual(s.state.questions.map(q => q.gapIds), [[GAPS[1]]]);
  } finally { server.close(); }
});

test("a geometrically valid flat flange fails the input silhouette and is rebuilt on the same repair path", async () => {
  const image = readFileSync(join(import.meta.dirname, "fixtures/raised-hub-front.png"));
  const server = createServer(async (req, res) => {
    let body = "";
    for await (const chunk of req) body += chunk;
    const parts = JSON.parse(body).messages[0].content;
    const reply = parts.length === 3 ? { category: "match", silhouette: "same outline", features: "same boss" }
      : parts[1].text.includes("attached this image") ? { kind: "cad_screenshot", view: { value: "front", confidence: 1 }, features: [{kind: "body", box: [0,0,1000,1000]}], texts: [], scaleRefs: [], summary: "Hub in front view." }
      : { verdict: "pass", issues: [], summary: "drawing matches design" };
    res.end(JSON.stringify({ choices: [{ message: { content: JSON.stringify(reply) } }] }));
  });
  await new Promise<void>(r => server.listen(0, "127.0.0.1", r));
  try {
    const { app, idle, faux } = setup("input-repair.db", { url: `http://127.0.0.1:${(server.address() as { port: number }).port}`, key: "test", model: "test" });
    let imageId = "";
    const flange = (height: number) => ({ name: "hub", parts: [{ id: "p", name: "hub", kind: "custom", family: "flange", material: "steel", evidence: [{imageId, box: [0,0,240,130]}],
      params: Object.entries({ outer_diameter_mm: 90, thickness_mm: 12, bore_diameter_mm: 30, hole_count: 6, hole_size: "M6", bolt_circle_diameter_mm: 65, hub_diameter_mm: 45, hub_height_mm: height }).map(([name, value]) => ({ name, value })) }],
      instances: [{ id: "p", partId: "p", qty: 1 }], mates: [] });
    let repair = "";
    faux.setResponses([ctx => {
      imageId = /imageId=([^ ]+)/.exec(JSON.stringify(ctx.messages))![1];
      return call("decompose", flange(0));
    }, call("analyze_gaps"), call("build"), call("check"), ctx => {
      repair = JSON.stringify(ctx.messages.slice(-3));
      return call("decompose", flange(30));
    }, call("analyze_gaps"), call("build"), call("check"), fauxAssistantMessage(fauxText("done"))]);
    const created = await (await app.request("/api/sessions", json({ prompt: "build this hub", images: [upload("front.png", "image/png", image, "front")] }))).json();
    await idle();
    const s: SessionState = await (await app.request(`/api/sessions/${created.id}`)).json();
    assert.match(repair, /silhouette IoU/);
    assert.equal(s.phase, "done");
    const report = await (await app.request(s.build!.artifacts.report)).json();
    assert.deepEqual(report.checks, s.build!.checks);
    assert.ok(report.checks.every((c: {status: string}) => c.status === "pass"));
    const ids = s.build!.checks.map(c => c.id);
    assert.ok(ids.includes(`input:${s.images[0].id}:mask`) && ids.includes(`input:${s.images[0].id}:review:match`) && ids.includes("assembly:bom"));
  } finally {
    server.close();
  }
});

test("images: stored per session, observed before decompose, served, kept out of the model's context, and added later", async () => {
  const content = JSON.stringify({ kind: "drawing", view: { value: "unknown", confidence: 0 }, features: [{kind: "body", box: [0,0,1000,1000]}], texts: [], scaleRefs: [], summary: "Block outline." });
  const url = `data:application/json,${encodeURIComponent(JSON.stringify({ choices: [{ message: { content } }] }))}`;
  const { app, idle, faux, sessions, store, deps } = setup("images.db", { url, key: "test", model: "fixture" });
  let context = "";
  faux.setResponses([
    (ctx) => {
      context = JSON.stringify(ctx.messages);
      const imageId = /imageId=([^ ]+)/.exec(context)![1];
      return call("decompose", {name: "Block", parts: [{id: "block", name: "Block", family: "block", kind: "custom", evidence: [{imageId, box: [0,0,1296,391]}]}], instances: [{id: "block", partId: "block", qty: 1}], mates: []});
    },
    call("analyze_gaps"),
    call("ask_user", { questions: [{gapIds: ["block:length_mm:missing"], text: "长度？"}] }),
  ]);
  const front = readFileSync(join(import.meta.dirname, "../../docs/images/gallery/arrangements.png"));
  const side = readFileSync(join(import.meta.dirname, "../../web/public/library/structural--shaft.webp"));
  const created = (await (await app.request("/api/sessions", json({ prompt: "按照照片做一个安装块", images: [upload("front.png", "image/png", front, "front"), upload("side.webp", "image/webp", side)] }))).json()) as SessionState;
  assert.deepEqual(created.images.map((i) => [i.name, i.mime, i.bytes, i.role]), [["front.png", "image/png", front.length, "front"], ["side.webp", "image/webp", side.length, undefined]]);
  await idle();
  const s = sessions.get(created.id)!;
  assert.equal(s.state.phase, "clarify");
  const ids = s.state.images.map((i) => i.id);
  assert.deepEqual(s.state.transcript.slice(0, 4).map((t) => [t.role, t.tool, t.images]), [["user", undefined, ids], ["tool", "observe", undefined], ["tool", "observe", undefined], ["tool", "decompose", undefined]]);
  assert.equal(s.state.transcript.filter((t) => t.role === "user").length, 1);
  assert.ok(context.includes(`front.png (user says front): imageId=${ids[0]}`));
  assert.ok(context.includes(`side.webp: imageId=${ids[1]}`));
  assert.doesNotMatch(context, /"type":"image"|image_url/);
  assert.ok(!context.includes(front.toString("base64").slice(0, 40)));

  const res = await app.request(`/api/sessions/${s.state.id}/images/${ids[0]}`);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("content-type"), "image/png");
  assert.deepEqual(Buffer.from(await res.arrayBuffer()), front);
  const other = (await (await app.request("/api/sessions", json({ prompt: "M6 螺母", images: [upload("a.png", "image/png", png())] }))).json()) as SessionState;
  await idle();
  for (const path of [`${s.state.id}/images/nope`, `${other.id}/images/${ids[0]}`, `${s.state.id}/images/..%2F..%2Fimages.db`, `${s.state.id}/images/..%2F${other.id}%2F${other.images[0].id}`])
    assert.equal((await app.request(`/api/sessions/${path}`)).status, 404, path);

  // Rejected uploads store nothing.
  // Images alone start a session; the brief asks for the part they show.
  const bare = await app.request("/api/sessions", json({ prompt: "", images: [upload("a.png", "image/png", png())] }));
  assert.equal(((await bare.json()) as SessionState).prompt, "按附图（1 张）反求这个零件");
  await idle();
  assert.equal((await app.request("/api/sessions", json({ prompt: " " }))).status, 400);
  const before = store.list().length;
  const gif = Buffer.from("GIF89a-------");
  const cases: [unknown[], number, RegExp][] = [
    [[upload("x.png", "image/png", jpeg())], 415, /declared image\/png but the content is image\/jpeg/],
    [[upload("x.gif", "image/gif", gif)], 415, /not PNG, JPEG or WebP/],
    [[upload("x.png", "image/png", gif)], 415, /content is not/],
    [[upload("big.png", "image/png", png(MAX_IMAGE_BYTES - 7))], 413, /larger than/],
    [Array.from({ length: 9 }, (_, i) => upload(`${i}.png`, "image/png", png())), 400, /at most 8 images/],
    [[{ name: "x.png", mime: "image/png", data: "@@@" }], 400, /base64/],
    [[upload("x.png", "image/png", png(), "elevation")], 400, /role must be one of/],
  ];
  for (const [images, status, error] of cases) {
    const r = await app.request("/api/sessions", json({ prompt: "安装块", images }));
    assert.equal(r.status, status);
    assert.match(((await r.json()) as any).error, error);
  }
  assert.equal(store.list().length, before);
  const tooMany = await app.request(`/api/sessions/${s.state.id}/images`, json({ images: Array.from({ length: 7 }, (_, i) => upload(`${i}.png`, "image/png", png())) }));
  assert.equal(tooMany.status, 400);
  assert.match(((await tooMany.json()) as any).error, /2 already, 7 sent/);

  // A later turn without text: observe again and re-analyze without a model call; the required gaps
  // are asked again with the analysis' suggested questions.
  const calls = faux.state.callCount;
  assert.equal((await app.request(`/api/sessions/${s.state.id}/images`, json({ images: [upload("detail.png", "image/png", png(), "detail")] }))).status, 202);
  await idle();
  assert.equal(faux.state.callCount, calls);
  assert.equal(s.state.phase, "clarify");
  assert.equal(s.state.running, false);
  assert.deepEqual(s.state.questions.flatMap((q) => q.gapIds).sort(), ["block:height_mm:missing", "block:length_mm:missing", "block:width_mm:missing"]);
  const added = s.state.images[2];
  assert.deepEqual([s.state.images.length, added.name, added.role], [3, "detail.png", "detail"]);
  assert.deepEqual(s.state.transcript.slice(-2).map((t) => [t.role, t.tool, t.images]), [["user", undefined, [added.id]], ["tool", "observe", undefined]]);
  assert.match(s.state.transcript.at(-1)!.text, /observe: detail.png: drawing/);

  // With text, the agent runs on it; the text is logged once, with the images.
  faux.setResponses([call("analyze_gaps"), call("ask_user", { questions: [{ gapIds: ["block:length_mm:missing"], text: "长度？" }] })]);
  assert.equal((await app.request(`/api/sessions/${s.state.id}/images`, json({ images: [upload("top.webp", "image/webp", side, "top")], text: "俯视图在这里" }))).status, 202);
  await idle();
  assert.equal(faux.state.callCount, calls + 2);
  assert.equal(s.state.phase, "clarify");
  assert.deepEqual(s.state.transcript.filter((t) => t.text === "俯视图在这里").map((t) => t.images), [[s.state.images[3].id]]);

  s.state.running = true;
  assert.equal((await app.request(`/api/sessions/${s.state.id}/images`, json({ images: [upload("y.png", "image/png", png())] }))).status, 409);
  s.state.running = false;

  // Metadata and files survive a restart.
  const restored = createApp(deps);
  const again = (await (await restored.app.request(`/api/sessions/${s.state.id}`)).json()) as SessionState;
  assert.deepEqual(again.images, s.state.images);
  const file = await restored.app.request(`/api/sessions/${s.state.id}/images/${ids[0]}`);
  assert.deepEqual(Buffer.from(await file.arrayBuffer()), front);
});

test("observe: each image goes to the vision model, its observation reaches the session and the digest, and a bad reply ends in error", async () => {
  const requests: any[] = [];
  const server = createServer(async (req, res) => {
    let body = "";
    for await (const c of req) body += c;
    const r = JSON.parse(body);
    requests.push(r);
    const prompt: string = r.messages[0].content[1].text;
    const content = prompt.includes("bad.png")
      ? "I see a bracket."
      : JSON.stringify({
          kind: "drawing",
          view: { value: "front", confidence: 0.8 },
          features: [{ kind: "hole", box: [[100, 200, 300, 400]], note: "4x through" }],
          texts: [{ text: "Ø90", box: [500, 0, 600, 100], dimension: true }],
          scaleRefs: [{ kind: "stated_dimension", description: "Ø90 flange", lengthMm: 90 }],
          summary: "A flange front view.",
        });
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify({ choices: [{ message: { content } }] }));
  });
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  const vision = { url: `http://127.0.0.1:${(server.address() as any).port}/chat/completions`, key: "k", model: "fake-vl" };
  try {
    const { app, idle, faux, sessions } = setup("observe.db", vision);
    let context = "";
    faux.setResponses([
      (ctx) => {
        context = JSON.stringify(ctx.messages);
        const imageId = /imageId=([^ ]+)/.exec(context)![1];
        return call("decompose", { name: "Flange", parts: [{ id: "disc", name: "Flange", kind: "custom", family: "flange", evidence: [{ imageId, box: [130,78,389,156] }] }], instances: [{ id: "disc", partId: "disc", qty: 1 }], mates: [] });
      },
      call("analyze_gaps"),
      call("ask_user", { questions: [{ gapIds: ["disc:thickness_mm:missing"], text: "厚度？" }] }),
    ]);
    const image = readFileSync(join(import.meta.dirname, "../../docs/images/gallery/arrangements.png")); // 1296x391
    const created = (await (await app.request("/api/sessions", json({ prompt: "法兰", images: [upload("front.png", "image/png", image, "front")] }))).json()) as SessionState;
    await idle();
    const s = sessions.get(created.id)!;
    assert.equal(s.state.phase, "clarify");
    assert.equal(requests.length, 1);
    assert.equal(requests[0].response_format.type, "json_object");
    assert.equal(requests[0].messages[0].content[0].image_url.url, `data:image/png;base64,${image.toString("base64")}`);
    const o = s.state.images[0].observation!;
    // Boxes come back in 0-1000 and are scaled to pixels of the 1296x391 image.
    assert.deepEqual([o.model, o.width, o.height, o.kind, o.view.value], ["fake-vl", 1296, 391, "drawing", "front"]);
    assert.deepEqual(o.features[0].box, [130, 78, 389, 156]);
    assert.deepEqual(o.texts, [{ text: "Ø90", box: [648, 0, 778, 39], dimension: true }]);
    assert.match(s.state.transcript.find((t) => t.tool === "observe")!.text, /front.png: drawing, front view \(0.80\), 1296x391px; features hole \(4x through\); text dim "Ø90"/);
    // The main model gets the observation as text, not the image.
    assert.ok(context.includes(`front.png (user says front): imageId=${s.state.images[0].id}`));
    assert.ok(context.includes("[130,78,389,156]"));
    assert.ok(!context.includes(image.toString("base64").slice(0, 40)));

    // An unparsable reply on a later image fails the step instead of guessing.
    assert.equal((await app.request(`/api/sessions/${s.state.id}/images`, json({ images: [upload("bad.png", "image/png", image)] }))).status, 202);
    await idle();
    assert.equal(s.state.phase, "error");
    assert.match(s.state.error ?? "", /observe bad.png: reply is not JSON/);
    assert.equal(s.state.images[1].observation, undefined);
    for (const route of ["messages", "answers", "params", "build"]) {
      const res = await app.request(`/api/sessions/${s.state.id}/${route}`, json({ text: "continue" }));
      assert.equal(res.status, 409, route);
    }
  } finally {
    server.close();
  }
});

test("an image upload without vision is retained but cannot trigger geometry", async () => {
  const { app, idle } = setup("no-vision.db");
  const created = await (await app.request("/api/sessions", json({ prompt: "M6 螺母", images: [upload("a.png", "image/png", png())] }))).json() as SessionState;
  await idle();
  const s = await (await app.request(`/api/sessions/${created.id}`)).json() as SessionState;
  assert.equal(s.phase, "error");
  assert.match(s.error ?? "", /a.png: no vision model configured/);
  assert.equal(s.design, null);
  assert.equal((await app.request(`/api/sessions/${s.id}/images/${s.images[0].id}`)).status, 200);
});
