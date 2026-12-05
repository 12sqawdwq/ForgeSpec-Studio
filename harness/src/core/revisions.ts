import { isDeepStrictEqual } from "node:util";
import type { DesignSpec, RevisionChange } from "../../../contract/api.ts";

export class StaleRevision extends Error {}

export type StructurePatch = { collection: 'parts' | 'instances' | 'mates'; assemblyId?: string; op: 'add' | 'replace' | 'remove'; id: string; value?: { id: string } };

export function patchDesign(design: DesignSpec, operations: StructurePatch[]) {
  const next = structuredClone(design);
  if (!Array.isArray(operations) || !operations.length) throw new Error('operations are required');
  for (const { collection, assemblyId, op, id, value } of operations) {
    const assembly = assemblyId && assemblyId !== next.assembly.id ? next.assemblies?.find(a => a.id === assemblyId) : next.assembly;
    const rows: { id: string }[] | undefined = collection === 'parts' ? next.parts : collection === 'instances' ? assembly?.instances : collection === 'mates' ? assembly?.mates : undefined;
    if (!rows || !id) throw new Error('unknown collection, assembly or id');
    const i = rows.findIndex(r => r.id === id);
    if ((op === 'add') !== (i < 0) || !['add','replace','remove'].includes(op)) throw new Error(`invalid ${op} on ${collection}.${id}`);
    if (op !== 'remove' && value?.id !== id) throw new Error('replacement id must match patch id');
    if (op === 'remove') rows.splice(i, 1);
    else if (op === 'replace') rows[i] = value!;
    else rows.push(value!);
  }
  return next;
}

/** Stable entity keys keep a removed part from looking like edits to all following parts. */
export function designDiff(before: unknown, after: unknown, path: string[] = []): RevisionChange[] {
  if (isDeepStrictEqual(before, after)) return [];
  if (Array.isArray(before) && Array.isArray(after)) {
    const key = ["params", "interfaces", "ports"].includes(path.at(-1) ?? "") ? "name" : "id";
    if ([before, after].every(xs => xs.every(x => typeof x?.[key] === "string") && new Set(xs.map(x => x[key])).size === xs.length)) {
      const index = (xs: any[]) => Object.fromEntries(xs.map(x => [x[key], x]));
      const changes = designDiff(index(before), index(after), path);
      if (changes.length) return changes;
    }
  } else if (before && after && typeof before === "object" && typeof after === "object" && !Array.isArray(before) && !Array.isArray(after)) {
    const a = before as Record<string, unknown>, b = after as Record<string, unknown>;
    return [...new Set([...Object.keys(a), ...Object.keys(b)])].flatMap(k => designDiff(Object.hasOwn(a,k) ? a[k] : undefined, Object.hasOwn(b,k) ? b[k] : undefined, [...path, k]));
  }
  return [{ path, before, after }];
}
