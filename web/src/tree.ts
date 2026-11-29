// Subassembly helpers: the geometry service names flattened instances "<sub>/<inner>", and the
// GLB uses the same names, so the tree, the param panel and the viewer select by these paths.
import type { DesignSpec, PartInstance } from "@contract/api";

export interface FlatInstance {
  id: string; // path, e.g. "bottom/caps"
  partId: string;
  qty: number; // total copies, including enclosing subassembly qty
}

export interface TreeNode {
  id: string; // path
  name: string;
  qty: number;
  partId?: string;
  children?: TreeNode[]; // set for subassembly instances
}

const MAX_DEPTH = 3;

export function treeOf(design: DesignSpec): TreeNode[] {
  const defs = new Map((design.assemblies ?? []).map((a) => [a.id, a]));
  const walk = (instances: PartInstance[], prefix: string, depth: number): TreeNode[] =>
    instances.map((i) => {
      const id = prefix + i.id;
      const sub = i.assemblyId ? defs.get(i.assemblyId) : undefined;
      if (sub && depth < MAX_DEPTH) return { id, name: sub.name || sub.id, qty: i.qty, children: walk(sub.instances, `${id}/`, depth + 1) };
      return { id, name: i.id, qty: i.qty, partId: i.partId };
    });
  return walk(design.assembly.instances, "", 0);
}

export function flatInstances(design: DesignSpec): FlatInstance[] {
  const out: FlatInstance[] = [];
  const walk = (nodes: TreeNode[], mult: number) => {
    for (const n of nodes) {
      if (n.children) walk(n.children, mult * n.qty);
      else if (n.partId) out.push({ id: n.id, partId: n.partId, qty: n.qty * mult });
    }
  };
  walk(treeOf(design), 1);
  return out;
}
