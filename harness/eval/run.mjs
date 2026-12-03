// Drives the real harness (DeepSeek + geometry service) through a scenario set and writes one
// JSON record per session. Usage:
//   node eval/run.mjs eval/heldout.json out.json            # REPEAT sessions per scenario (default 3)
//   REPEAT=2 ONLY=H1-reducer,H4-bench-vise CONC=4 node eval/run.mjs eval/heldout.json out.json
// Answers every clarify round with the recommended options. Summarize with eval/summarize.mjs.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { execFileSync } from "node:child_process";
import { reconcile } from "./acceptance.mjs";
import { scoreImage } from "./image-score.mjs";
import { observeDesign } from "./decomposition.mjs";

const BASE = process.env.HARNESS ?? "http://127.0.0.1:8787";
const revision = execFileSync('git', ['rev-parse', 'HEAD'], { encoding: 'utf8' }).trim();
const planOnly = process.argv[2] === "--plan";
const [setPath, outPath] = process.argv.slice(planOnly ? 3 : 2);
if (!setPath || (!planOnly && !outPath)) throw new Error("usage: node eval/run.mjs [--plan] <scenarios.json> [out.json]");
const REPEAT = Number(process.env.REPEAT ?? 3);
const CONC = Number(process.env.CONC ?? 4);
const MAX_ROUNDS = 7;
const TIMEOUT_MS = 40 * 60 * 1000; // per session; geometry jobs are serialized across sessions

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const post = (p, body) => fetch(BASE + p, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}) });
const get = async (p) => (await fetch(BASE + p)).json();

async function settle(id, deadline) {
  const t0 = Date.now();
  await sleep(2000);
  for (;;) {
    const s = await get(`/api/sessions/${id}`);
    if (!s.running && ["clarify", "done", "error"].includes(s.phase)) return s;
    if (!s.running && Date.now() - t0 > 30000) return { ...s, _stuck: true };
    if (Date.now() > deadline) return { ...s, _timeout: true };
    await sleep(3000);
  }
}

// Transcript lines the harness writes itself, not tool calls the model made.
const HARNESS_LINE = /\(harness fallback\)|tool budget of|finished with \d+ failing|^build: build requested/;

async function runSession(sc, run) {
  const t0 = Date.now();
  const deadline = t0 + TIMEOUT_MS;
  const rec = { id: sc.id, run, style: sc.style, revision };
  const images = sc.image ? [{ name: 'input' + (sc.image.endsWith('.jpg') ? '.jpg' : '.png'), mime: sc.image.endsWith('.jpg') ? 'image/jpeg' : 'image/png', data: readFileSync(resolve(dirname(setPath), sc.image)).toString('base64') }] : undefined;
  // Only what to measure goes to the harness; expected values stay in the manifest for reconcile().
  const probes = (sc.requirements ?? []).filter((r) => r.measure).map((r) => ({ requirementId: r.id, measure: r.measure }));
  const measuring = probes.length ? { caseId: sc.id, probes } : undefined;
  const res = await post("/api/sessions", { prompt: sc.prompt, images, acceptance: measuring });
  if (!res.ok) return { ...rec, outcome: "create_failed", detail: await res.text() };
  let s = await res.json();
  rec.sessionId = s.id;
  s = await settle(s.id, deadline);
  let rounds = 0;
  const asked = [];
  while (s.phase === "clarify" && !s._timeout && !s._stuck && rounds < MAX_ROUNDS) {
    const qs = s.questions ?? [];
    if (!qs.length) break;
    asked.push(...qs.map((q) => q.text));
    if (sc.truth) (rec.beforeAnswers ??= []).push({
      image: scoreImage(sc.truth, s), required: (s.gaps ?? []).filter(g => g.required).map(g => ({ id: g.id, ruleId: g.ruleId })),
    });
    rounds++;
    // Recommended values never close an image gap; a user has to accept the modeled shape explicitly.
    // The driver does that where the question offers it and records it, so scoring can discount it.
    const answers = qs.flatMap((q) => {
      const accept = q.options?.find((o) => o.accepts);
      return accept ? [{ questionId: q.id, value: accept.value }] : [];
    });
    if (answers.length) (rec.acceptedIllustrative ??= []).push(...qs.filter((q) => answers.some((a) => a.questionId === q.id)).flatMap((q) => q.gapIds));
    await post(`/api/sessions/${s.id}/answers`, { answers, acceptRecommended: true });
    s = await settle(s.id, deadline);
  }
  const tools = (s.transcript ?? []).filter((t) => t.role === "tool");
  const modelCalls = tools.filter((t) => !HARNESS_LINE.test(t.text));
  const checks = s.build?.checks ?? [];
  const failing = checks.filter((c) => c.status === "fail");
  let outcome;
  if (s._timeout) outcome = "timeout";
  else if (s.phase === "error") outcome = /Insufficient Balance|^4\d\d: |rate limit/i.test(s.error ?? "") ? "infra_error" : "error";
  else if (s.phase === "clarify") outcome = rounds >= MAX_ROUNDS ? "clarify_loop" : "stuck_clarify";
  else if (s.phase !== "done") outcome = `stuck_${s.phase}`;
  else if (!s.build) outcome = "no_build";
  else if (failing.length) outcome = "checks_fail";
  else outcome = "pass";
  const acceptance = reconcile(sc, s.build?.acceptanceEvidence ?? { caseId: sc.id, evidence: [] });
  acceptance.engineeringPass &&= outcome === "pass" && !(s.gaps ?? []).some((g) => g.required);
  return {
    ...rec,
    model: s.model,
    checksPassed: checks.filter(c => c.status === 'pass').length,
    ...(sc.truth ? { image: scoreImage(sc.truth, s), visionModels: (s.images ?? []).map(i => i.observation?.model ?? null) } : {}),
    outcome,
    pass: outcome === "pass",
    built: Boolean(s.build),
    workflowComplete: s.phase === "done",
    acceptance,
    decompositionEvidence: observeDesign(s.design),
    ms: Date.now() - t0,
    phase: s.phase,
    error: s.error ?? null,
    clarifyRounds: rounds,
    asked,
    toolCalls: modelCalls.length,
    usage: s.usage ?? null,
    toolCounts: Object.fromEntries([...new Set(modelCalls.map((t) => t.tool))].map((n) => [n, modelCalls.filter((t) => t.tool === n).length])),
    rejected: modelCalls.filter((t) => /: rejected — /.test(t.text)).map((t) => t.text.slice(0, 400)),
    budgetExhausted: tools.some((t) => /tool budget of/.test(t.text)),
    families: [...new Set((s.design?.parts ?? []).map((p) => (p.kind === "standard" ? `std:${p.standard?.standard}` : p.family)))],
    partCount: s.design?.parts?.length ?? 0,
    subassemblies: s.design?.assemblies?.length ?? 0,
    openRequired: (s.gaps ?? []).filter((g) => g.required).map((g) => `${g.id}: ${g.message}`),
    checks: checks.length,
    failing: failing.map((c) => ({ id: c.id, message: c.message })),
    warnings: checks.filter((c) => c.status === "warn").map((c) => ({ id: c.id, message: c.message.slice(0, 300) })),
    bbox: s.build?.bboxMm ?? null,
    lastAssistant: (s.transcript ?? []).filter((t) => t.role === "assistant").at(-1)?.text?.slice(0, 600) ?? null,
  };
}

const text = readFileSync(setPath, "utf8");
const scenarios = setPath.endsWith(".jsonl") ? text.split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l)) : JSON.parse(text);
const selection = process.env.ONLY || "all";
const ids = new Set(selection.split(",").map(id => id.trim()));
const selected = scenarios.filter(s => selection === "all" || (selection === "supported" ? s.support === "supported" : ids.has(s.id)));
if (!selected.length || (!["all", "supported"].includes(selection) && selected.length !== ids.size)) throw Error("empty selection or unknown case ID");
if (!Number.isSafeInteger(CONC) || CONC < 1) throw Error("invalid concurrency");
const jobs = selected.flatMap(sc => {
  const count = Number(process.env.REPEAT ?? sc.repeat ?? REPEAT);
  if (!Number.isSafeInteger(count) || count < 1) throw Error("invalid repeat count");
  return Array.from({ length: count }, (_, k) => [sc, k + 1]);
});
if (planOnly) {
  console.log(JSON.stringify({ cases: selected.length, sessions: jobs.length, parts: new Set(selected.map(s => s.part).filter(Number.isInteger)).size, ids: selected.map(s => s.id) }));
  process.exit(0);
}
// Interleave scenarios so a slow one does not hold all the concurrency slots.
jobs.sort((a, b) => a[1] - b[1]);
const results = [];
const commit = execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim();
const { model } = await get("/api/health");
if (!model) throw Error("Harness did not report a model");
let next = 0;
const save = () => writeFileSync(outPath, JSON.stringify([...results].sort((a, b) => a.id.localeCompare(b.id) || a.run - b.run), null, 1));
await Promise.all(Array.from({ length: CONC }, async () => {
  while (next < jobs.length) {
    const [sc, run] = jobs[next++];
    let r;
    try {
      r = await runSession(sc, run);
    } catch (e) {
      r = { id: sc.id, run, outcome: "driver_crash", detail: String(e) };
    }
    r.workflowComplete ??= false;
    Object.assign(r, { commit, model, part: sc.part });
    r.acceptance ??= reconcile(sc, { caseId: sc.id, evidence: [] });
    results.push(r);
    save();
    process.stdout.write(`${new Date().toISOString().slice(11, 19)} ${sc.id}#${run} ${r.outcome} tools=${r.toolCalls ?? "-"} fail=${r.failing?.length ?? "-"} ${Math.round((r.ms ?? 0) / 1000)}s\n`);
  }
}));
save();
