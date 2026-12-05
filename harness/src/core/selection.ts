import type { Revision } from "../../../contract/api.ts";
import { isDeepStrictEqual } from "node:util";
import type { Analysis } from "./geometry.ts";
import type { DesignSession } from "./loop.ts";
import { StaleRevision } from "./revisions.ts";

/** Re-evaluate a saved catalog proposal. The caller owns the final SQLite compare-and-swap. */
export async function recompareSubstitution(s: DesignSession, analysis: Analysis, proposal: Revision & { substitution?: { original: unknown; accepted: unknown } }): Promise<Analysis> {
  const saved = proposal.selection;
  if (proposal.parent !== s.state.head) throw new StaleRevision("selection is no longer current");
  if (!saved) throw new StaleRevision("catalog substitution requires selection evidence");
  const row = saved.candidates.find(c => c.family === saved.chosen.family && (c.row || c.key) === saved.chosen.row);
  const compare = (choice?: { id: string; value: string }) => s.geo.analyze(analysis.design, s.state.images, undefined, s.state.prompt, choice, s.internal.slideOffset);
  const current = await compare();
  const q = current.questions.find(q => q.id.startsWith("selection:"));
  const key = row?.key ?? saved.chosen.row;
  if (!q || typeof key !== "string" || !q.options.some(o => o.value === key) || current.selection?.catalogVersion !== saved.catalogVersion)
    throw new StaleRevision("catalog substitution no longer matches the offered evidence");
  const choice = { id: q.id, value: key };
  const checked = await compare(choice);
  if (checked.errors.length || checked.selection?.chosen?.family !== saved.chosen.family || checked.selection.chosen.row !== saved.chosen.row)
    throw new StaleRevision("catalog substitution is no longer supported");
  if (!isDeepStrictEqual(saved.requirements, checked.selection.requirements) || !isDeepStrictEqual(saved.candidates, checked.selection.candidates))
    throw new StaleRevision("catalog requirements or verdicts have changed");
  if (!proposal.substitution || !isDeepStrictEqual(checked.selection.confirmedSubstitution, proposal.substitution)) throw new StaleRevision("substitution values have changed");
  return { ...checked, catalogChoice: choice };
}
