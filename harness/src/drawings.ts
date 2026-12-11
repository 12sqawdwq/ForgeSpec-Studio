// Command line for the drawing-reading mode. See harness/README.md#read-engineering-drawings.
import { readFileSync, writeFileSync } from "node:fs";
import { basename, dirname, join, relative, resolve as resolvePath } from "node:path";
import { parseArgs } from "node:util";
import type { ImageMime } from "../../contract/api.ts";
import { checkTable, confirm, readDrawingSet, resolve, type DrawingTable, type Resolution } from "./core/drawings.ts";
import { loadModelRoles } from "./core/model.ts";

const USAGE = `usage:
  node src/drawings.ts read <out.json> <image>... [--reference confirmed.json] [--resolutions table.json]
  node src/drawings.ts check <table.json> [--reference confirmed.json] [--resolutions table.json]
  node src/drawings.ts resolve <table.json> <clarification id> accept|set|drop|gap|reference --by <name> [--text <callout>] [--feature <feature>] [--note <text>]
  node src/drawings.ts confirm <table.json> --by <name> --out <confirmed.json>
  node src/drawings.ts show <table.json>`;

const { values: opt, positionals: [command, ...args] } = parseArgs({
  allowPositionals: true,
  options: { reference: { type: "string" }, resolutions: { type: "string" }, by: { type: "string" }, text: { type: "string" }, feature: { type: "string" }, note: { type: "string" }, out: { type: "string" } },
});
const load = (path: string): DrawingTable => JSON.parse(readFileSync(path, "utf8"));
const save = (path: string, t: DrawingTable) => writeFileSync(path, JSON.stringify(t, null, 2) + "\n");
const context = () => ({ ...(opt.reference ? { reference: load(opt.reference) } : {}), ...(opt.resolutions ? { resolutions: load(opt.resolutions).clarifications } : {}) });
const MIMES: Record<string, ImageMime> = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp" };

const signed = (x: number) => x > 0 ? `+${x}` : String(x);

function show(t: DrawingTable) {
  console.log(`${t.status}: ${t.drawings.length} sheets, ${t.rows.length} rows, ${t.bom.length} parts-list items, ${t.fits.length} fits, ${t.gaps.length} gaps`);
  for (const r of t.rows) console.log(`  ${r.id.padEnd(44)} ${r.text.padEnd(22)} ${r.tolerance ? `${signed(r.tolerance.upper)}/${signed(r.tolerance.lower)} ${r.tolerance.source}` : "-"}  [${r.view}] ${r.label}`);
  for (const f of t.fits) console.log(`  fit ${f.hole} / ${f.shaft}: ${f.kind} ${f.minClearance}..${f.maxClearance}`);
  for (const g of t.gaps) console.log(`  gap ${g.id}: ${g.reason}`);
  const open = t.clarifications.filter(c => !c.resolution);
  for (const c of t.clarifications) console.log(`  ${c.resolution ? `[${c.resolution.action}]` : "[open]"} ${c.id}: ${c.message}`);
  if (t.confirmation) console.log(`confirmed by ${t.confirmation.by} at ${t.confirmation.at}, ${t.confirmation.contentDigest}`);
  else console.log(open.length ? `${open.length} open clarifications` : "ready to confirm");
}

try {
  if (command === "read" && args.length >= 2) {
    const [out, ...images] = args;
    const { vision } = loadModelRoles(process.env.FORGESPEC_DATA_DIR || join(import.meta.dirname, "..", "data"));
    if (!vision) throw new Error("no vision model: set DASHSCOPE_API_KEY or FORGESPEC_VISION_MODEL");
    const files = images.map(path => {
      const mime = MIMES[path.split(".").pop()!.toLowerCase()];
      if (!mime) throw new Error(`${basename(path)}: use PNG, JPEG or WebP`);
      return { name: relative(dirname(resolvePath(out)), resolvePath(path)), mime, data: readFileSync(path) };
    });
    const table = await readDrawingSet(vision, files, context());
    save(out, table);
    show(table);
  } else if (command === "check" && args.length === 1) {
    const table = checkTable(load(args[0]), context());
    save(args[0], table);
    show(table);
  } else if (command === "resolve" && args.length === 3 && opt.by) {
    const [path, id, action] = args;
    if (!["accept", "set", "drop", "gap", "reference"].includes(action)) throw new Error(`unknown action ${action}`);
    const resolution: Resolution = { action: action as Resolution["action"], by: opt.by, at: new Date().toISOString(),
      ...(opt.text ? { text: opt.text } : {}), ...(opt.feature ? { feature: opt.feature as Resolution["feature"] } : {}), ...(opt.note ? { note: opt.note } : {}) };
    save(path, resolve(load(path), id, resolution));
  } else if (command === "confirm" && args.length === 1 && opt.by && opt.out) {
    const table = confirm(load(args[0]), opt.by);
    save(opt.out, table);
    show(table);
  } else if (command === "show" && args.length === 1) show(load(args[0]));
  else {
    console.error(USAGE);
    process.exitCode = 2;
  }
} catch (err) {
  console.error(err instanceof Error ? err.message : err);
  process.exitCode = 1;
}
