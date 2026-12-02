import { readFileSync } from "node:fs";

const text = (v) => typeof v === "string" && v.trim().length > 0;
const scalar = (v) => text(v) || Number.isFinite(v) || typeof v === "boolean";

// The manifest is owned by the reviewer. Only the second argument comes from the build.
export function reconcile(manifest, packet) {
  const { id, requirements = [] } = manifest;
  if (!text(id) || packet.caseId !== id) throw new Error("caseId must match the manifest id");
  if (!Array.isArray(requirements) || !Array.isArray(packet.evidence)) throw new Error("expected requirements and evidence arrays");
  const ids = new Set(requirements.map((r) => r.id));
  if (ids.size !== requirements.length) throw new Error("duplicate requirement id");
  const observations = new Map();
  for (const e of packet.evidence) {
    if (!ids.has(e.requirementId) || observations.has(e.requirementId)) throw new Error(`unknown or duplicate evidence: ${e.requirementId}`);
    observations.set(e.requirementId, e);
  }
  const results = requirements.map((r) => {
    if (![r.id, r.target, r.condition, r.basis].every(text)) throw new Error(`incomplete requirement: ${r.id}`);
    const e = observations.get(r.id);
    if (Object.hasOwn(r, "notApplicable")) {
      if (!text(r.notApplicable) || r.expected !== undefined || e) throw new Error(`invalid non-applicability: ${r.id}`);
      return { ...r, status: "not_applicable" };
    }
    const expected = r.expected;
    const exact = expected && Object.keys(expected).length === 1 && scalar(expected.equals);
    const range = expected && Object.keys(expected).length === 2 && Number.isFinite(expected.min) && Number.isFinite(expected.max) && expected.min <= expected.max;
    if (!text(r.unit) || (!exact && !range)) throw new Error(`invalid criterion: ${r.id}`);
    const row = { ...r, evidence: e ?? null };
    if (!e || Object.hasOwn(e, "missing") || e.unit !== r.unit || !text(e.source) || !scalar(e.observed) || (range && !Number.isFinite(e.observed)) || (exact && typeof e.observed !== typeof expected.equals)) {
      return { ...row, status: "unverified", reason: text(e?.missing) ? e.missing : e ? "incomplete or incompatible observation" : "no executed evidence" };
    }
    const matches = exact ? e.observed === expected.equals : expected.min <= e.observed && e.observed <= expected.max;
    return { ...row, status: matches ? "proven" : "contradicted" };
  });
  const required = results.filter((r) => r.status !== "not_applicable").length;
  const tested = results.filter((r) => r.status === "proven" || r.status === "contradicted").length;
  const supported = manifest.support === undefined || manifest.support === "supported";
  return { caseId: id, engineeringPass: supported && required > 0 && results.filter((r) => r.status === "proven").length === required, coverage: { tested, required }, results };
}

if (import.meta.main) {
  const [manifest, packet] = process.argv.slice(2).map((path) => JSON.parse(readFileSync(path, "utf8")));
  const report = reconcile(manifest, packet);
  console.log(JSON.stringify(report, null, 2));
  if (!report.engineeringPass) process.exitCode = 1;
}
