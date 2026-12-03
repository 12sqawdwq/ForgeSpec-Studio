import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { decompositionTotals, scoreDecomposition } from "./decomposition.mjs";

const gold = JSON.parse(readFileSync(new URL("core-families.json", import.meta.url)));
const metrics = ["core_match", "rounds", "build_rate", "check_rate", "tools", "usd", "decomposition", "evidence_rate"];
const fields = ["commit", "model", "cohort", "sessions", "scored", ...metrics, "annotated", "correct", "tested", "required"];
const ratio = (n, d) => d ? Number((n / d).toFixed(6)) : "";
const total = (xs) => xs.reduce((a, b) => a + b, 0);
const mean = (xs) => xs.every(Number.isFinite) ? ratio(total(xs), xs.length) : "";

export function recordHistory(all, rows, commit, model, dir) {
  if (!/^[a-f0-9]{7,40}$/.test(commit) || !/^[\w./:-]+$/.test(model) || !all.length) throw Error("missing run identity");
  const keys = all.map(r => `${r.id}#${r.run}`).sort();
  if (new Set(keys).size !== keys.length) throw Error("duplicate sessions");
  const cohort = createHash("sha256").update(JSON.stringify(keys)).digest("hex").slice(0, 16);
  const scored = rows.filter(r => gold[r.id]);
  const checked = rows.filter(r => r.checks > 0);
  const d = decompositionTotals(rows.map(scoreDecomposition));
  const current = [commit, model, cohort, all.length, scored.length,
    ratio(scored.filter(r => gold[r.id].every(f => r.families?.includes(f))).length, scored.length),
    mean(rows.map(r => r.clarifyRounds)), ratio(rows.filter(r => r.built ?? (r.bbox != null)).length, rows.length),
    ratio(total(checked.map(r => r.checks - r.failing.length - r.warnings.length)), total(checked.map(r => r.checks))),
    mean(rows.map(r => r.toolCalls)), mean(all.map(r => r.usage?.costUsd)), ratio(d.correct, d.tested), ratio(d.tested, d.required), d.annotated, d.correct, d.tested, d.required];
  const csv = new URL("results/history.csv", dir);
  const baseline = readFileSync(csv, "utf8").trimEnd().split("\n");
  if (baseline.shift() !== fields.join(",")) throw Error("unexpected history header");
  const prev = baseline.map(line => line.split(",")).findLast(r => r[1] === model && r[2] === cohort);
  const report = new URL("BASELINE.md", dir);
  const prefix = readFileSync(report, "utf8").split("\n## Metric history\n")[0].trimEnd();
  baseline.push(current.join(","));
  writeFileSync(csv, [fields.join(","), ...baseline, ""].join("\n"));
  writeFileSync(report, `${prefix}\n\n## Metric history\n\n| ${fields.join(" | ")} |\n|${fields.map(() => "---").join("|")}|\n${baseline.map(l => `| ${l.split(",").map(x => x || "n/a").join(" | ")} |`).join("\n")}\n`);
  const failures = [];
  if (all.length !== rows.length) failures.push("provider errors: incomplete cohort");
  if (prev) for (const m of metrics) {
    const j = fields.indexOf(m);
    if (prev[j] === "") continue;
    const rate = ["core_match", "build_rate", "check_rate", "decomposition", "evidence_rate"].includes(m);
    if (current[j] === "" || (rate ? +prev[j] - current[j] > 0.1000001 : current[j] > +prev[j] * 1.25 + 1e-9)) failures.push(`${m}: ${prev[j]} -> ${current[j] === "" ? "n/a" : current[j]}`);
  }
  return { comparison: prev ? `compared with ${prev[0]}` : "no matching baseline", failures };
}
