import { readFileSync } from "node:fs";

const reference = JSON.parse(readFileSync(new URL("decomposition.json", import.meta.url)));
const edge = (a, type, b) => JSON.stringify([[a, b].sort(), type]);

// Record family instances and explicit DesignSpec mates, not the number of solids a part generator emits.
export function observeDesign(design) {
  if (!design?.assembly) return null;
  const parts = new Map(design.parts.map(p => [p.id, p.kind === "standard" ? `std:${p.standard.standard}` : p.family]));
  const assemblies = new Map((design.assemblies ?? []).map(a => [a.id, a]));
  const counts = new Map(), edges = new Map();
  let complete = true;
  function walk(asm, mult, ancestors) {
    if (!asm || ancestors.has(asm)) { complete = false; return new Map(); }
    const next = new Set([...ancestors, asm]);
    const instances = new Map();
    for (const i of asm.instances) {
      if (instances.has(i.id) || !Number.isSafeInteger(i.qty) || i.qty < 1) { complete = false; continue; }
      if (i.assemblyId) instances.set(i.id, walk(assemblies.get(i.assemblyId), mult * i.qty, next));
      else {
        const family = parts.get(i.partId);
        if (!family) { complete = false; continue; }
        counts.set(family, (counts.get(family) ?? 0) + i.qty * mult);
        instances.set(i.id, { family });
      }
    }
    function resolve(e) {
      const item = instances.get(e.instanceId);
      const leaf = item instanceof Map ? item.get(e.interface) : item && { instance: item, port: e.interface };
      if (!leaf) complete = false;
      return leaf;
    }
    for (const m of asm.mates) {
      const a = resolve(m.a), b = resolve(m.b);
      if (a && b) {
        const type = a.instance === b.instance ? `self:${m.type}` : m.type;
        const k = edge(`${a.instance.family}.${a.port}`, type, `${b.instance.family}.${b.port}`);
        edges.set(k, (edges.get(k) ?? 0) + mult);
      }
    }
    return new Map((asm.ports ?? []).map(p => [p.name, resolve(p)]));
  }
  walk(design.assembly, 1, new Set());
  return complete ? { counts: Object.fromEntries(counts), edges: Object.fromEntries(edges) } : null;
}

export function scoreDecomposition(row) {
  const spec = reference[row.id];
  const items = [];
  const add = (kind, target, expected, actual, status) => items.push({ kind, target, expected, actual, status });
  if (!spec) return { annotated: false, items };
  const graph = row.decompositionEvidence;
  // Historical rows preserved declared families, but no quantities or mate graph.
  const declared = Object.hasOwn(row, 'decompositionEvidence') ? (graph ? Object.keys(graph.counts) : null) : row.families;
  for (const [f, n] of Object.entries(spec.parts)) {
    const present = declared?.includes(f);
    add('family', f, true, present ?? null, present == null ? 'unverified' : present ? 'correct' : 'missing');
    const qty = graph ? graph.counts[f] ?? 0 : null;
    add('quantity', f, n, qty, n == null ? 'unlabelled' : qty == null ? 'unverified' : qty === n ? 'correct' : qty < n ? 'missing' : 'extra');
  }
  for (const f of declared ?? []) if (!Object.hasOwn(spec.parts, f)) add('family', f, spec.closed ? false : null, true, spec.closed ? 'extra' : 'unlabelled');
  const testedEdges = new Set();
  for (const [a, type, b] of spec.mates ?? []) {
    const matches = (actual, expected) => actual === expected || actual.startsWith(`${expected}.`);
    let count = 0, wrong = false;
    for (const [key, n] of Object.entries(graph?.edges ?? {})) {
      const [[x, y], kind] = JSON.parse(key);
      const ends = (matches(x, a) && matches(y, b)) || (matches(x, b) && matches(y, a));
      if (kind === type && ends) { testedEdges.add(key); count += n; }
      else if (ends || (kind === type && [x, y].some(f => [a, b].some(e => matches(f, e.split('.')[0]))))) wrong = true;
    }
    add('mate', edge(a, type, b), 1, graph ? count : null, !graph ? 'unverified' : count === 1 ? 'correct' : count > 1 ? 'extra' : wrong ? 'wrong_connection' : 'missing');
  }
  for (const [k, n] of Object.entries(graph?.edges ?? {})) if (!testedEdges.has(k)) add('mate', k, spec.closedMates ? 0 : null, n, spec.closedMates ? 'extra' : 'unlabelled');
  for (const gap of spec.unknown ?? []) add('input', gap, null, null, 'unverified');
  return { annotated: true, items };
}

export function decompositionTotals(scores) {
  const items = scores.flatMap(s => s.items).filter(i => i.expected !== null);
  return { annotated: scores.filter(s => s.annotated).length, correct: items.filter(i => i.status === 'correct').length,
    tested: items.filter(i => i.status !== 'unverified').length, required: items.length };
}
