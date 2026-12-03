// Summarizes eval/run.mjs output: per-scenario pass rate, tool calls, and failure modes.
// Usage: node eval/summarize.mjs eval/results/a.json [eval/results/b.json ...]   (Markdown to stdout)
import { readFileSync } from "node:fs";
import { recordHistory } from "./history.mjs";
import { decompositionTotals, scoreDecomposition } from "./decomposition.mjs";

const record = process.argv[2] === "--record";
const files = process.argv.slice(record ? 3 : 2);
if (!files.length) throw new Error("usage: node eval/summarize.mjs <results.json>...");
const all = files.flatMap((f) => JSON.parse(readFileSync(f, "utf8")));
// Sessions the model provider failed (no balance, rate limits) say nothing about the harness.
const infra = all.filter((r) => r.outcome === "infra_error" || /Insufficient Balance/.test(r.error ?? ""));
const rows = all.filter((r) => !infra.includes(r));

/** Failure modes of one session: its outcome plus one tag per kind of failing check or rejection. */
export function modes(r) {
  const out = new Set();
  if (r.outcome !== "pass") out.add(`outcome:${r.outcome}`);
  if (r.outcome === "error") out.add(errorMode(r.error ?? ""));
  for (const c of r.failing ?? []) out.add(`check:${checkKind(c.id)}`);
  for (const t of r.rejected ?? []) out.add(`rejected:${rejectMode(t)}`);
  if (r.budgetExhausted) out.add("tool_budget_exhausted");
  return [...out];
}

function checkKind(id) {
  if (id.startsWith("kinematics:")) return "kinematics";
  if (id.startsWith("vision:")) return "vision";
  const tail = id.split(":").at(-1);
  return ["interference", "bom", "brep", "bbox", "fit", "length", "count", "through_bolt"].includes(tail) ? tail : "other";
}

function errorMode(e) {
  if (/不在设计范围/.test(e)) return "error:out_of_scope";
  if (/装配结构有错误/.test(e)) return "error:unfixed_structure";
  if (/geometry service error/.test(e)) return "error:geometry_service";
  if (/build refused|refused/.test(e)) return "error:build_refused";
  return "error:other";
}

function rejectMode(t) {
  if (/Validation failed for tool/.test(t)) return "schema_violation";
  if (/covers several params/.test(t)) return "ask_multi_param_options";
  if (/has qty \d+ but its mates give only/.test(t)) return "copies_without_positions";
  if (/not found/.test(t)) return "tool_not_in_phase";
  if (/不在设计范围/.test(t)) return "out_of_scope_misuse";
  if (/custom family .* is not supported/.test(t)) return "unsupported_family";
  if (/standard .* is not in the table/.test(t)) return "unsupported_standard";
  if (/not located|no mate chain/.test(t)) return "unlocated_instances";
  if (/has no instance|unknown instance|unknown part|references unknown/.test(t)) return "dangling_reference";
  if (/no port|port '/.test(t)) return "subassembly_port";
  if (/stack/.test(t)) return "stack";
  if (/interface/.test(t)) return "unknown_interface";
  if (/fastened mate .* needs exactly one standard fastener/.test(t)) return "fastened_without_fastener";
  if (/length_mm .* is derived/.test(t)) return "set_derived_length";
  if (/gap ids|unknown gap/.test(t)) return "ask_unknown_gap";
  if (/questions|options/.test(t)) return "ask_malformed";
  if (/needs name, parts/.test(t)) return "decompose_malformed";
  if (/structural errors/.test(t)) return "structure_after_edit";
  if (/budget/.test(t)) return "tool_budget";
  return "other";
}

const byScenario = new Map();
for (const r of rows) byScenario.set(r.id, [...(byScenario.get(r.id) ?? []), r]);
const median = (xs) => {
  const s = xs.filter((x) => Number.isFinite(x)).sort((a, b) => a - b);
  return s.length ? s[Math.floor((s.length - 1) / 2)] : NaN;
};

const lines = ["| scenario | style | pass | outcomes | tool calls (median, max) | clarify rounds | minutes (median) |", "|---|---|---|---|---|---|---|"];
for (const [id, rs] of [...byScenario].sort()) {
  const pass = rs.filter((r) => r.pass).length;
  const outcomes = Object.entries(rs.reduce((m, r) => ({ ...m, [r.outcome]: (m[r.outcome] ?? 0) + 1 }), {})).map(([k, v]) => `${k}×${v}`).join(", ");
  const tc = rs.map((r) => r.toolCalls ?? NaN);
  lines.push(`| ${id} | ${rs[0].style ?? ""} | ${pass}/${rs.length} | ${outcomes} | ${median(tc)}, ${Math.max(...tc.filter(Number.isFinite))} | ${median(rs.map((r) => r.clarifyRounds))} | ${(median(rs.map((r) => r.ms)) / 60000).toFixed(1)} |`);
}
const total = rows.filter((r) => r.pass).length;
const used = rows.filter((r) => r.usage);
if (used.length) {
  const sum = (k) => used.reduce((n, r) => n + r.usage[k], 0);
  const inTok = sum("input") + sum("cacheRead");
  lines.push("", `Token usage over ${used.length} sessions: ${(inTok / 1e6).toFixed(2)}M input (${((100 * sum("cacheRead")) / Math.max(1, inTok)).toFixed(0)}% cache hits), ${(sum("output") / 1e6).toFixed(2)}M output, ` +
    `$${sum("costUsd").toFixed(3)} at list (peak) price, median $${median(used.map((r) => r.usage.costUsd)).toFixed(3)} per session.`);
}
lines.push("", `**Total: ${total}/${rows.length} sessions pass (${((100 * total) / rows.length).toFixed(0)}%); scenarios with at least one pass: ${[...byScenario.values()].filter((rs) => rs.some((r) => r.pass)).length}/${byScenario.size}.**`);

const modeCount = new Map();
const imageRuns = rows.filter(r => r.image);
if (imageRuns.length) {
  lines.push('', 'Image truth by session (build/check pass is not input fidelity):', '',
    '| case | evidence | built; passing checks | parts found / expected (proposed) | features | standard + qty | mate / interference | callouts read | design max error mm (coverage) | pixel samples: max error mm | paired comparison | harness cost USD |',
    '|---|---|---|---|---|---|---|---|---|---|---|---|');
  const ratio = (xs, key) => xs.length ? `${xs.filter(x => x[key]).length}/${xs.length}` : 'n/a';
  for (const r of imageRuns) {
    const i = r.image;
    const errors = i.dimensions.map(d => d.errorMm).filter(Number.isFinite);
    const samples = i.dimensions.flatMap(d => d.samples).map(s => s.errorMm);
    const scale = i.dimensions.length ? `${errors.length ? Math.max(...errors).toFixed(3) : 'missing'} (${errors.length}/${i.dimensions.length})` : `unscaled; no measurement: ${i.noMeasuredScale ?? 'unknown'}`;
    lines.push(`| ${r.id}#${r.run} | ${r.style}${r.acceptedIllustrative ? ` (${r.acceptedIllustrative.length} accepted illustrative)` : ''} | ${r.built ? 'yes' : 'no'}; ${r.checksPassed}/${r.checks} | ${i.partsFound}/${i.partsExpected} (${i.partsProposed}) | ${ratio(i.features, 'match')} | ${ratio(i.standards, 'match')} | ${i.mate ?? 'n/a'} / ${i.interference ?? 'not checked'} | ${ratio(i.callouts, 'read')} | ${scale} | ${samples.length ? Math.max(...samples).toFixed(3) : 'no samples'} | ${i.views.map(v => v.verdict).join(', ') || 'insufficient'} | ${r.usage?.costUsd?.toFixed(4) ?? 'unknown'} |`);
  }
}
const scores = rows.map(scoreDecomposition);
const d = decompositionTotals(scores);
lines.push("", `Decomposition: ${d.correct}/${d.tested} measured items correct; evidence ${d.tested}/${d.required}; annotated sessions ${d.annotated}/${rows.length}.`);
for (const kind of ['family', 'quantity', 'mate']) {
  const sub = decompositionTotals(scores.map(s => ({ ...s, items: s.items.filter(x => x.kind === kind) })));
  lines.push(`- ${kind}: ${sub.correct}/${sub.tested} correct; ${sub.tested}/${sub.required} with evidence.`);
}
for (const [i, s] of scores.entries()) {
  if (!s.annotated) lines.push(`- ${rows[i].id}#${rows[i].run}: unlabelled case`);
  const exceptions = s.items.filter(x => x.status !== 'correct');
  if (exceptions.length) lines.push(`- ${rows[i].id}#${rows[i].run}: ${exceptions.map(x => `${x.kind} ${x.target}: ${x.status} (expected ${x.expected ?? 'n/a'}, observed ${x.actual ?? 'n/a'})`).join('; ')}`);
}
const parts = [...new Set(all.map(r => r.part).filter(Number.isInteger))].sort((a, b) => a - b);
if (parts.length) lines.push("", "| handbook part | pass / evaluated | provider errors |", "|---|---|---|");
for (const part of parts) {
  const group = rows.filter(r => r.part === part);
  lines.push(`| ${part} | ${group.filter(r => r.pass).length}/${group.length} | ${infra.filter(r => r.part === part).length} |`);
}
const gated = rows.filter((r) => r.acceptance);
if (gated.length) {
  const coverage = (field) => gated.reduce((n, r) => n + r.acceptance.coverage[field], 0);
  lines.push("", `Workflow completed: ${gated.filter((r) => r.workflowComplete).length}/${gated.length}; engineering pass: ${gated.filter((r) => r.acceptance.engineeringPass).length}/${gated.length}; required relationships tested: ${coverage("tested")}/${coverage("required")}.`);
}
for (const r of rows) for (const m of modes(r)) modeCount.set(m, [...(modeCount.get(m) ?? []), `${r.id}#${r.run}`]);
lines.push("", "| failure mode | sessions | where |", "|---|---|---|");
for (const [m, where] of [...modeCount].sort((a, b) => b[1].length - a[1].length)) lines.push(`| ${m} | ${where.length} | ${where.join(" ")} |`);

lines.push("", "Failing checks and errors per session:", "");
for (const r of rows.filter((x) => !x.pass)) {
  const detail = [
    (r.error || r.detail || "").slice(0, 300),
    ...(r.failing ?? []).map((c) => `${c.id}: ${c.message.slice(0, 220)}`),
    ...(r.openRequired ?? []).map((g) => `open gap ${g.slice(0, 200)}`),
  ].filter(Boolean);
  lines.push(`- ${r.id}#${r.run} (${r.outcome}, ${r.toolCalls} tool calls): ${detail.join(" | ") || "-"}`);
}
if (infra.length) lines.push("", `Excluded ${infra.length} session(s) the model provider failed: ${infra.map((r) => `${r.id}#${r.run}`).join(" ")}`);
console.log(lines.join("\n"));
if (record) {
  if (!all.length || all.some(r => r.commit !== all[0].commit || r.model !== all[0].model)) throw Error("record one commit and model at a time");
  const { comparison, failures } = recordHistory(all, rows, all[0].commit, all[0].model, new URL("./", import.meta.url));
  console.log(`Metric gate: ${comparison}. ${failures.join("; ")}`);
  if (failures.length) process.exitCode = 1;
}
