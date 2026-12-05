// Repair rounds, out-of-scope briefs, model-chosen sizes and joint mates, with the faux model
// against the real geometry service.
import assert from "node:assert/strict";
import { spawn, type ChildProcess } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { createModels } from "@earendil-works/pi-ai";
import { fauxAssistantMessage, fauxProvider, fauxText, fauxToolCall } from "@earendil-works/pi-ai/providers/faux";
import type { SessionState } from "../../contract/api.ts";
import { GeometryClient } from "../src/core/geometry.ts";
import { createApp } from "../src/server.ts";
import { Store } from "../src/core/store.ts";

const GEO_PORT = 19900 + Math.floor(Math.random() * 1000);
const tmp = mkdtempSync(join(tmpdir(), "forgespec-assembly-"));
const FIXTURES = join(import.meta.dirname, "../../geometry/tests/fixtures");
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
  const deps = {
    geo: new GeometryClient(`http://127.0.0.1:${GEO_PORT}`),
    model: { models, model: faux.getModel(), name: "faux/test", thinkingLevel: "off" as const, toolCalling: true },
    store: new Store(join(tmp, dbName)),
  };
  return { faux, ...createApp(deps) };
}

const json = (body: unknown) => ({ method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
const call = (name: string, args: object = {}) => fauxAssistantMessage(fauxToolCall(name, args as any), { stopReason: "toolUse" });
const say = (text: string) => fauxAssistantMessage(fauxText(text));

/** A geometry fixture as decompose tool arguments. */
function decomposition(name: string, edit?: (d: any) => void) {
  const d = JSON.parse(readFileSync(join(FIXTURES, `${name}.json`), "utf-8"));
  edit?.(d);
  return {
    name: d.name,
    parts: d.parts.map((p: any) => ({ ...p, params: (p.params ?? []).map((x: any) => ({ name: x.name, value: x.value })) })),
    instances: d.assembly.instances,
    mates: d.assembly.mates,
  };
}

// A negative offset along the chassis' left face normal sinks the left motor into the chassis.
const sunkMotor = (d: any) => {
  d.assembly.mates.find((m: any) => m.id === "m_ml").offset = -60;
};

async function start(app: any, idle: () => Promise<unknown>, prompt: string): Promise<SessionState> {
  const created = (await (await app.request("/api/sessions", json({ prompt }))).json()) as SessionState;
  await idle();
  return (await (await app.request(`/api/sessions/${created.id}`)).json()) as SessionState;
}

test("a failing check goes back to the model, which repairs the design, and the rebuild passes", async () => {
  const { faux, app, idle } = setup("repair.db");
  let repairContext = "";
  faux.setResponses([
    call("decompose", decomposition("balance_infantry", sunkMotor)),
    call("analyze_gaps"),
    call("build"),
    call("check"),
    (context) => {
      repairContext = JSON.stringify(context.messages.slice(-3));
      return call("decompose", decomposition("balance_infantry"));
    },
    call("analyze_gaps"),
    call("build"),
    call("check"),
    say("已把左电机移出底盘，检查全部通过。"),
  ]);
  const s = await start(app, idle, "生成一个机甲大师平衡步兵，双轮自平衡底盘加云台");
  assert.match(repairContext, /interference/);
  assert.equal(s.phase, "done");
  assert.deepEqual(s.build!.checks.filter((c) => c.status !== "pass"), []);
  assert.equal(s.transcript.filter((t) => t.tool === "check").length, 2);
  const nodes = new Set(s.design!.assembly.instances.map((i) => i.id));
  assert.ok(["chassis", "wheel_l", "wheel_r", "gimbal", "barrel"].every((n) => nodes.has(n)));
  assert.ok(s.design!.assembly.mates.some((m) => m.type === "revolute" && m.limits?.[1] === 40));
});

test("failures the model does not fix end as done after two repair rounds, with the failures kept", async () => {
  const { faux, app, idle } = setup("norepair.db");
  faux.setResponses([
    call("decompose", decomposition("balance_infantry", sunkMotor)),
    call("analyze_gaps"),
    call("build"),
    call("check"),
    ...Array.from({ length: 8 }, () => say("我不确定怎么修。")),
  ]);
  const s = await start(app, idle, "平衡步兵");
  assert.equal(s.phase, "done");
  assert.equal(s.error, undefined);
  assert.ok(s.build!.checks.some((c) => c.id === "assembly:interference" && c.status === "fail"));
  assert.match(s.transcript.filter((t) => t.tool === "check").at(-1)!.text, /finished with 1 failing check\(s\) after 2 repair round/);
  const repairs = s.transcript.filter((t) => t.role === "user" && t.text.includes("检查未通过"));
  assert.equal(repairs.length, 0); // repair prompts are harness messages, not user transcript entries
});

test("a non-mechanical brief ends as out of scope without parts", async () => {
  const { faux, app, idle } = setup("scope.db");
  faux.setResponses([call("decompose", { out_of_scope: "这是一个虚构角色，不是机械零件或装配体" })]);
  const s = await start(app, idle, "生成一个猫娘");
  assert.equal(s.phase, "error");
  assert.match(s.error ?? "", /不在设计范围内/);
  assert.equal(s.design, null);
  assert.equal(faux.state.callCount, 1);
});

test("a standard size the model picked is a default with an assumption to confirm", async () => {
  const { faux, app, idle } = setup("vague.db");
  faux.setResponses([
    call("decompose", {
      name: "螺丝",
      parts: [{ id: "screw", name: "螺丝", kind: "standard", standard: { standard: "ISO 4762", designation: "M6x10", chosen_by_model: true } }],
      instances: [{ id: "screw", partId: "screw", qty: 1 }],
      mates: [],
    }),
    call("analyze_gaps"),
    call("build"),
    call("check"),
    say("按 M6x10 生成，规格是我选的，请确认。"),
  ]);
  const s = await start(app, idle, "螺丝");
  const size = s.design!.parts[0].params.find((p) => p.name === "size")!;
  assert.equal(size.source, "default");
  assert.ok(s.gaps.some((g) => g.id === "screw:size:assumption" && !g.required));
});

test("an inline-4 decomposition with revolute joints builds with every check passing", async () => {
  const { faux, app, idle } = setup("inline4.db");
  faux.setResponses([call("decompose", decomposition("inline4")), call("analyze_gaps"), call("build"), call("check"), say("完成")]);
  const s = await start(app, idle, "生成一个直列四缸发动机，包含缸体、曲轴、4 个活塞和连杆、凸轮轴");
  assert.equal(s.phase, "done");
  assert.deepEqual(s.build!.checks.filter((c) => c.status !== "pass"), []);
  const glb = Buffer.from(await (await app.request(s.build!.artifacts.glb)).arrayBuffer());
  const nodes = JSON.parse(glb.subarray(20, 20 + glb.readUInt32LE(12)).toString()).nodes.map((n: any) => n.name);
  assert.ok(["rods#1", "rods#4", "pistons#1", "pistons#4", "crank", "cam"].every((n) => nodes.includes(n)));
});
