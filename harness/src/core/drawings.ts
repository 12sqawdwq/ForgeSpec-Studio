// Drawing-reading mode: a vision model transcribes callouts from 2D engineering drawings, code parses the values and
// checks the set for consistency, and only a person's confirmation produces a table that generators accept.
// Format: contract/drawing-table.schema.json.
import { createHash } from "node:crypto";
import type { ImageMime, PixelBox } from "../../../contract/api.ts";
import { ask, imageSize, visionImage, type VisionConfig } from "./vision.ts";

export const FORMAT = "forgespec.drawing-table/1";
export const ROW_FEATURES = [
  "outer_diameter", "bore_diameter", "groove_diameter", "raceway_diameter", "raceway_radius", "raceway_position",
  "pitch_circle_diameter", "hole_diameter", "thread", "knurl_diameter",
  "spline_teeth", "spline_module", "pressure_angle", "spline_pitch_diameter", "spline_major_diameter", "spline_minor_diameter",
  "ball_diameter", "ball_count", "length", "width", "height", "thickness", "radius", "chamfer", "angle", "requirement", "other",
] as const;
export type RowFeature = typeof ROW_FEATURES[number];

export interface Tolerance { upper: number; lower: number; source: "printed" | "general" }
export interface Row {
  id: string;
  drawing: string;
  view: string;
  feature: RowFeature;
  label: string;
  text: string;
  nominal: number | null;
  unit: string;
  quantity: number;
  tolerance: Tolerance | null;
  fit?: string;
  thread?: { size: number; pitch: number | null };
  reference: boolean;
  source: { box?: PixelBox; legible: boolean; confidence: number; editedBy?: string };
}
export interface Drawing {
  number: string;
  name: string;
  material: string | null;
  scale: string | null;
  sheet: { index: number; count: number } | null;
  generalTolerance: { linear?: number; angular?: number } | null;
  notes: string[];
  image: { file: string; sha256: string; width: number; height: number };
}
export interface BomItem {
  item: string;
  code: string;
  name: string;
  quantity: number;
  quantityText?: string;
  material: string | null;
  standard: boolean;
  drawing: string;
  box?: PixelBox;
}
export interface Fit { hole: string; shaft: string; nominal: number; minClearance: number; maxClearance: number; kind: "clearance" | "interference" | "transition" }
export interface Gap { id: string; kind: "drawing" | "sheet" | "value"; drawing: string; name?: string; reason: string }
export interface Resolution { action: "accept" | "set" | "drop" | "gap" | "reference"; text?: string; feature?: RowFeature; by: string; at: string; note?: string }
export interface Clarification {
  id: string;
  kind: "unreadable" | "feature" | "duplicate" | "conflict" | "fit" | "raceway" | "bom" | "sheet" | "changed";
  rows: string[];
  drawing?: string;
  message: string;
  expected?: Row | null;
  resolution?: Resolution;
}
export interface DrawingTable {
  format: typeof FORMAT;
  status: "draft" | "confirmed";
  drawings: Drawing[];
  bom: BomItem[];
  rows: Row[];
  fits: Fit[];
  gaps: Gap[];
  clarifications: Clarification[];
  reader?: { model: string; readAt: string };
  confirmation?: { by: string; at: string; contentDigest: string };
}
/** A row before the set assigns its ID. */
export type ReadRow = Omit<Row, "id">;

const COUNT_FEATURES = new Set<RowFeature>(["spline_teeth", "ball_count"]);
const ANGLE_FEATURES = new Set<RowFeature>(["angle", "pressure_angle"]);
const HOLES = new Set<RowFeature>(["bore_diameter", "hole_diameter"]);
// The printed symbol fixes the kind of feature: a φ callout cannot be a width, an R callout cannot be a diameter.
const FORMS: [RegExp, Set<RowFeature>][] = [
  [/^S?φ/, new Set(["outer_diameter", "bore_diameter", "groove_diameter", "raceway_diameter", "pitch_circle_diameter", "hole_diameter", "knurl_diameter",
    "spline_pitch_diameter", "spline_major_diameter", "spline_minor_diameter", "ball_diameter", "other"])],
  [/^S?R\d/, new Set(["raceway_radius", "radius", "other"])],
  [/^M\d/, new Set(["thread", "other"])],
];
const SHAFTS = new Set<RowFeature>(["outer_diameter", "knurl_diameter"]);
const MIN_CONFIDENCE = 0.6;
// Ball raceway conformity: groove radius over ball diameter. Below 0.5 the ball cannot seat; above 0.56 is outside
// common bearing practice and more likely a misread.
const CONFORMITY = [0.5, 0.56] as const;

const round = (x: number) => Math.round(x * 1e6) / 1e6 || 0; // also turns -0 into 0
const NUM = String.raw`[+-]?\d+(?:\.\d+)?`;

function normalizeText(text: string) {
  return text.normalize("NFKC").replace(/[Ø⌀∅ΦΦ]/g, "φ").replace(/[−–—]/g, "-").replace(/(\d)\s*[xX*]\s*(?=\d)/g, "$1×")
    .replace(/[～〜]/g, "~").replace(/\s+/g, " ").trim();
}

/** Parses a normalized callout. nominal is null when the text does not follow the notation. */
export function parseCallout(raw: string, feature: RowFeature) {
  let t = normalizeText(raw);
  let reference = false;
  if (/^\(.*\)$/.test(t)) {
    reference = true;
    t = t.slice(1, -1).trim();
  }
  t = t.replace(/\s*\([^()\d]*\)$/, ""); // explanatory note such as (沟径)
  let quantity = 1;
  const count = /^(\d+)\s*-\s*(?=[φRSM])/.exec(t);
  if (count && Number(count[1]) >= 2) {
    quantity = Number(count[1]);
    t = t.slice(count[0].length);
  }
  const out = (nominal: number | null, unit: string, tolerance: Tolerance | null = null, extra: Partial<Pick<Row, "fit" | "thread">> = {}) =>
    ({ nominal: nominal === null ? null : round(nominal), unit, quantity, tolerance, reference, ...extra });
  if (COUNT_FEATURES.has(feature)) {
    const factors = t.split("×").map(s => s.trim());
    return factors.every(f => /^\d+$/.test(f)) ? out(factors.reduce((p, f) => p * Number(f), 1), "count") : out(null, "count");
  }
  const thread = /^M(\d+(?:\.\d+)?)(?:×(\d+(?:\.\d+)?))?(?:\s*-\s*(\d[a-hA-H]{1,2}))?$/.exec(t);
  if (thread) {
    const size = Number(thread[1]);
    return out(size, "mm", null, { thread: { size, pitch: thread[2] ? Number(thread[2]) : null }, ...(thread[3] ? { fit: thread[3] } : {}) });
  }
  if (feature === "requirement") {
    const m = new RegExp(`^(${NUM})\\s*(?:~\\s*(${NUM}))?\\s*([^\\d\\s+\\-~±].*)?$`).exec(t);
    if (!m) return out(null, "none");
    const lo = Number(m[1]);
    return out(lo, m[3]?.trim() || "none", m[2] ? { upper: round(Number(m[2]) - lo), lower: 0, source: "printed" } : null);
  }
  const m = new RegExp(`^(?:Sφ|SR|φ|R|C|m)?\\s*(${NUM})\\s*(°)?\\s*([A-Za-z]{1,2}\\d{1,2})?\\s*(.*)$`).exec(t);
  if (!m) return out(null, ANGLE_FEATURES.has(feature) ? "deg" : "mm");
  const nominal = Number(m[1]);
  const unit = m[2] || ANGLE_FEATURES.has(feature) ? "deg" : "mm";
  const fit = m[3] ? { fit: m[3] } : {};
  const rest = m[4].replace(/\s+/g, "");
  let tol: Tolerance | null = null;
  let r: RegExpExecArray | null;
  if (rest === "" || rest === "×45°") tol = null; // 1.5×45° is a chamfer, not a deviation
  else if ((r = new RegExp(`^±(${NUM})°?$`).exec(rest))) tol = { upper: Math.abs(Number(r[1])), lower: -Math.abs(Number(r[1])), source: "printed" };
  else if ((r = new RegExp(`^(${NUM})/(${NUM})$`).exec(rest))) {
    const [a, b] = [Number(r[1]), Number(r[2])];
    tol = { upper: Math.max(a, b), lower: Math.min(a, b), source: "printed" };
  } else if ((r = new RegExp(`^([+-]\\d+(?:\\.\\d+)?)$`).exec(rest))) {
    const d = Number(r[1]);
    tol = { upper: Math.max(d, 0), lower: Math.min(d, 0), source: "printed" };
  } else if ((r = new RegExp(`^~(${NUM})$`).exec(rest))) tol = { upper: Number(r[1]) - nominal, lower: 0, source: "printed" };
  else return out(null, unit, null, fit);
  // A reference dimension repeats a toleranced one for information; its tolerance does not apply.
  return out(nominal, unit, tol && !reference ? { upper: round(tol.upper), lower: round(tol.lower), source: "printed" } : null, fit);
}

/** Builds a row from a transcribed callout; untoleranced lengths and angles take the drawing's general tolerance. */
export function rowFromText(base: Pick<Row, "drawing" | "view" | "feature" | "label" | "text" | "source"> & { reference?: boolean }, drawing?: Pick<Drawing, "generalTolerance">): ReadRow {
  const p = parseCallout(base.text, base.feature);
  const reference = p.reference || !!base.reference;
  let tolerance = p.tolerance;
  const general = drawing?.generalTolerance;
  const governed = !reference && p.nominal !== null && !p.thread && !COUNT_FEATURES.has(base.feature) && base.feature !== "requirement";
  if (!tolerance && governed && general) {
    const g = p.unit === "deg" ? general.angular : p.unit === "mm" ? general.linear : undefined;
    if (g) tolerance = { upper: g, lower: -g, source: "general" };
  }
  return { drawing: base.drawing, view: base.view, feature: base.feature, label: base.label, text: normalizeText(base.text),
    nominal: p.nominal, unit: p.unit, quantity: p.quantity, tolerance,
    ...(p.fit ? { fit: p.fit } : {}), ...(p.thread ? { thread: p.thread } : {}), reference, source: base.source };
}

/** The values generators use: two rows with the same projection are the same reading. */
function rowValue(r: ReadRow) {
  return { drawing: r.drawing, feature: r.feature, nominal: r.nominal, unit: r.unit, quantity: r.quantity, tolerance: r.tolerance,
    fit: r.fit ?? null, thread: r.thread ?? null, reference: r.reference };
}

function canonical(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(canonical).join(",")}]`;
  if (v && typeof v === "object") return `{${Object.keys(v).sort().filter(k => (v as any)[k] !== undefined).map(k => `${JSON.stringify(k)}:${canonical((v as any)[k])}`).join(",")}}`;
  return JSON.stringify(v);
}

/** IDs are <drawing>:<feature>:<nominal>, numbered in value order when a drawing repeats a reading. */
export function assignIds(rows: ReadRow[]): Row[] {
  const base = (r: ReadRow) => `${r.drawing}:${r.feature}:${r.nominal ?? "?"}`;
  const sorted = [...rows].sort((a, b) => {
    const ka = `${base(a)}\u0000${canonical(rowValue(a))}\u0000${a.text}`, kb = `${base(b)}\u0000${canonical(rowValue(b))}\u0000${b.text}`;
    return ka < kb ? -1 : ka > kb ? 1 : 0;
  });
  const seen = new Map<string, number>();
  return sorted.map(r => {
    const n = (seen.get(base(r)) ?? 0) + 1;
    seen.set(base(r), n);
    const { id: _, ...rest } = r as Row;
    return { id: n === 1 ? base(r) : `${base(r)}:${n}`, ...rest };
  });
}

function fitBetween(hole: Row, shaft: Row): Fit {
  const min = round(hole.tolerance!.lower - shaft.tolerance!.upper), max = round(hole.tolerance!.upper - shaft.tolerance!.lower);
  return { hole: hole.id, shaft: shaft.id, nominal: hole.nominal!, minClearance: min, maxClearance: max,
    kind: min >= 0 ? "clearance" : max <= 0 ? "interference" : "transition" };
}

const fmt = (r: Row) => `${r.drawing} ${r.text}${r.tolerance?.source === "general" ? ` (general ±${r.tolerance.upper})` : ""}`;

// Title blocks and parts lists can punctuate the same number differently (A10/2, A10.2).
export const drawingKey = (code: string) => code.replace(/[\s./_-]/g, "").toUpperCase();

/**
 * Recomputes fits, drawing gaps and clarifications. Resolutions carry over by clarification ID from the table itself,
 * then from `resolutions` (for example a previous run of the same set). `reference` is a previously confirmed table:
 * every row that differs from it needs a decision.
 */
export function checkTable(table: DrawingTable, opts: { reference?: DrawingTable; resolutions?: Clarification[] } = {}): DrawingTable {
  const rows = table.rows;
  const found: Clarification[] = [];
  const add = (c: Clarification) => { if (!found.some(f => f.id === c.id)) found.push(c); };

  for (const r of rows) {
    if (r.nominal === null) add({ id: `unreadable:${r.id}`, kind: "unreadable", rows: [r.id], message: `${r.drawing}: cannot parse "${r.text}" (${r.label}).` });
    else if (!r.source.legible || r.source.confidence < MIN_CONFIDENCE)
      add({ id: `unreadable:${r.id}`, kind: "unreadable", rows: [r.id], message: `${r.drawing}: "${r.text}" (${r.label}) is not clearly legible (confidence ${r.source.confidence}).` });
    const callout = r.text.replace(/^\(|^\d+\s*-\s*/g, "");
    const form = FORMS.find(([re]) => re.test(callout));
    if (form && !form[1].has(r.feature))
      add({ id: `feature:${r.id}`, kind: "feature", rows: [r.id], message: `${r.drawing}: "${r.text}" (${r.label}) is read as ${r.feature}; its symbol needs one of ${[...form[1]].join(", ")}.` });
  }

  const groups = new Map<string, Row[]>();
  for (const r of rows.filter(r => !r.reference)) {
    const key = `${r.drawing}:${r.feature}:${r.nominal}`;
    groups.set(key, [...(groups.get(key) ?? []), r]);
  }
  for (const [key, group] of groups) {
    if (group[0].nominal === null) continue;
    if (new Set(group.map(r => canonical(rowValue(r)))).size > 1)
      add({ id: `duplicate:${key}`, kind: "duplicate", rows: group.map(r => r.id), message: `${group[0].drawing}: ${group.map(r => `"${r.text}"`).join(" and ")} read the same ${group[0].feature} with different tolerances or counts.` });
  }

  // The same feature at the same size must agree between an assembly and its parts, and between raceways. Two
  // different parts can share a size by coincidence, so other pairs are not compared.
  const assemblies = new Set(table.bom.map(b => b.drawing));
  for (const a of rows) for (const b of rows) {
    if (a.id >= b.id || a.drawing === b.drawing || a.feature !== b.feature || a.nominal === null || a.nominal !== b.nominal || a.unit !== b.unit) continue;
    if (!assemblies.has(a.drawing) && !assemblies.has(b.drawing) && !a.feature.startsWith("raceway_")) continue;
    if (a.tolerance?.source !== "printed" || b.tolerance?.source !== "printed" || canonical(a.tolerance) === canonical(b.tolerance)) continue;
    add({ id: `conflict:${a.id}~${b.id}`, kind: "conflict", rows: [a.id, b.id], message: `${a.feature} ${a.nominal} differs between drawings: ${a.drawing} "${a.text}", ${b.drawing} "${b.text}".` });
  }

  const fits: Fit[] = [];
  for (const hole of rows) {
    if (!HOLES.has(hole.feature) || hole.nominal === null || hole.unit !== "mm" || hole.reference) continue;
    for (const shaft of rows) {
      if (!SHAFTS.has(shaft.feature) || shaft.reference || shaft.drawing === hole.drawing || shaft.nominal !== hole.nominal || shaft.unit !== "mm") continue;
      if (hole.tolerance?.source === "printed" && shaft.tolerance?.source === "printed") fits.push(fitBetween(hole, shaft));
      else add({ id: `fit:${hole.id}~${shaft.id}`, kind: "fit", rows: [hole.id, shaft.id],
        message: `Possible fit without printed tolerances on both sides: bore ${fmt(hole)} and shaft ${fmt(shaft)}.` });
    }
  }

  const balls = [...new Set(rows.filter(r => r.feature === "ball_diameter" && r.nominal).map(r => r.nominal!))];
  for (const r of rows) {
    if (r.feature !== "raceway_radius" || r.nominal === null) continue;
    for (const d of balls) {
      const ratio = r.nominal / d;
      if (ratio <= CONFORMITY[0] || ratio > CONFORMITY[1])
        add({ id: `raceway:${r.id}`, kind: "raceway", rows: [r.id], message: `${r.drawing}: raceway radius ${r.text} is ${ratio.toFixed(3)} of ball φ${d}; expected ${CONFORMITY[0]}–${CONFORMITY[1]}.` });
    }
  }

  const numbers = new Set(table.drawings.map(d => d.number));
  const drawn = new Set([...numbers].map(drawingKey));
  const listed = new Map(table.bom.map(b => [drawingKey(b.code), b]));
  if (table.bom.length) for (const n of numbers) {
    const b = listed.get(drawingKey(n));
    if (!b && !assemblies.has(n)) add({ id: `bom:${n}`, kind: "bom", rows: [], drawing: n, message: `Drawing ${n} is not in the parts list of ${[...assemblies].join(", ")}.` });
    else if (b && b.code !== n) add({ id: `bom:${n}`, kind: "bom", rows: [], drawing: n, message: `The title block prints ${n}; the parts list of ${b.drawing} has ${b.code}.` });
  }
  const autoGaps: Gap[] = [];
  for (const b of table.bom) {
    if (b.standard || drawn.has(drawingKey(b.code)) || autoGaps.some(g => g.drawing === b.code)) continue;
    autoGaps.push({ id: `drawing:${b.code}`, kind: "drawing", drawing: b.code, name: b.name,
      reason: `No drawing in the set; item ${b.item} on ${b.drawing}, quantity ${b.quantity}. Model as an unverified placeholder.` });
  }
  for (const n of numbers) {
    const sheets = table.drawings.filter(d => d.number === n && d.sheet);
    const count = Math.max(0, ...sheets.map(d => d.sheet!.count));
    const missing = Array.from({ length: count }, (_, i) => i + 1).filter(i => !sheets.some(d => d.sheet!.index === i));
    if (missing.length) add({ id: `sheet:${n}`, kind: "sheet", rows: [], drawing: n, message: `${n}: sheet ${missing.join(", ")} of ${count} is not in the set.` });
  }

  const prior = new Map([...(opts.resolutions ?? []), ...table.clarifications].filter(c => c.resolution).map(c => [c.id, c.resolution!]));
  const decide = (c: Clarification) => prior.has(c.id) ? { ...c, resolution: prior.get(c.id) } : c;
  const clarifications = found.map(decide);
  if (opts.reference) {
    // Compare what this run would confirm, after the decisions it already carries, with the confirmed reference.
    const decided = applyResolutions({ ...table, clarifications: clarifications.filter(c => c.resolution) }).rows;
    const ref = new Map(opts.reference.rows.map(r => [r.id, r]));
    const mine = new Map(decided.map(r => [r.id, r]));
    for (const id of new Set([...ref.keys(), ...mine.keys()])) {
      const [a, b] = [ref.get(id), mine.get(id)];
      if (a && b && canonical(rowValue(a)) === canonical(rowValue(b))) continue;
      clarifications.push(decide({ id: `changed:${id}`, kind: "changed", rows: [id], expected: a ?? null,
        message: !b ? `${id} is in the confirmed reference ("${a!.text}") but was not read this time.`
          : !a ? `${id} ("${b.text}") is not in the confirmed reference.` : `${id} reads "${b.text}"; the confirmed reference has "${a.text}".` }));
    }
  }
  return { ...table, fits, gaps: autoGaps, clarifications };
}

export function resolve(table: DrawingTable, id: string, resolution: Resolution): DrawingTable {
  const c = table.clarifications.find(c => c.id === id);
  if (!c) throw new Error(`no clarification ${id}`);
  if (resolution.action === "set" && !resolution.text?.trim() && !resolution.feature) throw new Error("set needs the corrected callout text or feature");
  if (resolution.feature && !ROW_FEATURES.includes(resolution.feature)) throw new Error(`feature must be one of ${ROW_FEATURES.join(", ")}`);
  if (resolution.action === "set" && !c.rows.length) throw new Error(`${id} has no row to set`);
  if (resolution.action === "reference" && c.kind !== "changed") throw new Error("reference applies only to changed rows");
  return { ...table, clarifications: table.clarifications.map(x => x.id === id ? { ...x, resolution } : x) };
}

/** Applies resolutions to rows. Changed-row decisions refer to IDs after the other decisions, so they apply last. */
function applyResolutions(table: DrawingTable) {
  const first = apply(table.rows, table.clarifications.filter(c => c.kind !== "changed"), table.drawings);
  const last = apply(first.rows, table.clarifications.filter(c => c.kind === "changed"), table.drawings);
  return { rows: last.rows, gaps: [...first.gaps, ...last.gaps] };
}

function apply(input: Row[], decided: Clarification[], drawings: Drawing[]) {
  let rows: ReadRow[] = [...input];
  const byId = new Map(input.map(r => [r.id, r as ReadRow]));
  const gaps: Gap[] = [];
  const drawing = (n: string) => drawings.find(d => d.number === n);
  const replace = (old: ReadRow | undefined, next: ReadRow | null) => {
    rows = old ? rows.flatMap(r => r === old ? (next ? [next] : []) : [r]) : next ? [...rows, next] : rows;
  };
  for (const c of decided) {
    const res = c.resolution!;
    const first = byId.get(c.rows[0]);
    if (res.action === "set") {
      const { id: _, ...expected } = c.expected ?? ({} as Row);
      const target = first ?? (c.expected ? expected : undefined);
      if (!target) throw new Error(`${c.id}: row ${c.rows[0]} is not in the table`);
      replace(first, rowFromText({ ...target, text: res.text?.trim() || target.text, feature: res.feature ?? target.feature, reference: false, source: { ...target.source, legible: true, confidence: 1, editedBy: res.by } }, drawing(target.drawing)));
    } else if (res.action === "drop") replace(first, null);
    else if (res.action === "reference") {
      const { id: _, ...expected } = c.expected ?? ({} as Row);
      replace(first, c.expected ? expected : null);
    } else if (res.action === "gap") {
      for (const id of c.rows) replace(byId.get(id), null);
      gaps.push({ id: c.id, kind: c.kind === "sheet" ? "sheet" : c.kind === "bom" ? "drawing" : "value",
        drawing: c.drawing ?? first?.drawing ?? c.rows[0], reason: res.note || c.message });
    }
  }
  return { rows: assignIds(rows), gaps };
}

/** Applies every resolution and seals the table. Throws while any clarification, old or new, is unresolved. */
export function confirm(table: DrawingTable, by: string, at = new Date().toISOString()): DrawingTable {
  if (!by.trim()) throw new Error("confirmation needs a reviewer");
  const open = table.clarifications.filter(c => !c.resolution);
  if (open.length) throw new Error(`unresolved clarifications: ${open.map(c => c.id).join(", ")}`);
  const { rows, gaps } = applyResolutions(table);
  const rechecked = checkTable({ ...table, rows, gaps: [] });
  const fresh = rechecked.clarifications.filter(c => !c.resolution);
  if (fresh.length) throw new Error(`the corrected table raises new clarifications: ${fresh.map(c => `${c.id} (${c.message})`).join("; ")}`);
  const sealed: DrawingTable = { ...rechecked, status: "confirmed", gaps: [...rechecked.gaps, ...gaps].sort((a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0),
    clarifications: [...table.clarifications, ...rechecked.clarifications.filter(c => !table.clarifications.some(t => t.id === c.id))] };
  return { ...sealed, confirmation: { by, at, contentDigest: contentDigest(sealed) } };
}

/**
 * sha256 over the values generators use: drawing numbers, sheets, general tolerances and image hashes; BOM codes and
 * counts; row values; fits; gaps. Names, views, labels, transcribed text, boxes and notes are descriptive and excluded,
 * so different readings of the same set that a person confirmed to the same values share a digest.
 * geometry/forgespec_geo/drawing_table.py computes the same projection.
 */
export function contentDigest(t: DrawingTable): string {
  const by = <T>(key: (x: T) => string) => (a: T, b: T) => key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0;
  const content = {
    format: t.format,
    drawings: t.drawings.map(d => ({ number: d.number, sheet: d.sheet, generalTolerance: d.generalTolerance, image: d.image.sha256 }))
      .sort(by(d => `${d.number}\u0000${String(d.sheet?.index ?? 0).padStart(4, "0")}`)),
    bom: t.bom.map(b => ({ drawing: b.drawing, item: b.item, code: b.code, quantity: b.quantity, standard: b.standard })).sort(by(b => `${b.drawing}\u0000${b.item}`)),
    rows: t.rows.map(r => ({ id: r.id, ...rowValue(r) })).sort(by(r => r.id)),
    fits: [...t.fits].sort(by(f => `${f.hole}\u0000${f.shaft}`)),
    gaps: t.gaps.map(g => ({ id: g.id, kind: g.kind, drawing: g.drawing })).sort(by(g => g.id)),
  };
  return `sha256:${createHash("sha256").update(canonical(content)).digest("hex")}`;
}

export function readingPrompt(): string {
  return "This is a photographed or scanned 2D mechanical engineering drawing, usually with Chinese GB conventions. It may be rotated; read it in its own orientation. " +
    "Transcribe only what is printed. Do not compute, convert, complete or guess values.\n" +
    "Reply with JSON only:\n" +
    '{"drawing": {"number": "drawing number (图号/代号) from the title block, exactly as printed", "name": "part name (名称)", "material": "材料 or null", "scale": "比例 or null",\n' +
    '  "sheet": {"index": N from 第N页/张, "count": N from 共N页/张} or null,\n' +
    '  "generalTolerance": {"linear": ± mm for untoleranced lengths, "angular": ± degrees} from the technical notes (未注尺寸公差) or null,\n' +
    '  "notes": ["each technical requirement (技术要求) line as printed"]},\n' +
    ' "rows": [{"view": "which view: main, section A-A, detail I, spline data, technical notes", "feature": one of ' + ROW_FEATURES.join("|") + ",\n" +
    '   "label": "what it measures, in words", "text": "the callout in the notation below", "reference": true for parenthesized or boxed reference dimensions,\n' +
    '   "box": [x1, y1, x2, y2] around the printed callout, normalized 0-1000 of image width and height, origin top left, "legible": false if any character is uncertain, "confidence": 0..1}],\n' +
    ' "bom": [{"item": "序号", "code": "代号 as printed", "name": "名称", "quantity": "数量 as printed, e.g. 12×2", "material": "材料 or null", "box": [x1, y1, x2, y2]}]}\n' +
    "Notation for text: φ diameter, R radius, M thread. Write stacked deviations as upper/lower: φ40 0/-0.016, φ52 +0.03/+0.01. Symmetric: φ35.5±0.01. " +
    "Pattern count as n-: 6-φ11±0.05, 4-M10×1.25-6H. Range: 0~0.020. Angles: 30°. Requirement rows: only the number and unit, such as 12.5 kN. Counts: 24, or 12×2. " +
    "Move explanatory words such as (沟径) or (节圆直径φ90) out of text into label; a pitch circle mentioned that way is its own pitch_circle_diameter row.\n" +
    "Give one row per printed callout, including detail views, the spline data table (齿数 spline_teeth, 模数 spline_module, 压力角 pressure_angle, 分度圆直径 spline_pitch_diameter, 大径 spline_major_diameter, 小径 spline_minor_diameter) and numeric technical requirements (requirement). " +
    "Skip surface roughness, geometric tolerance frames, datum labels, balloons and the revision fields of the title block.\n" +
    "Features: raceway_diameter is the groove bottom diameter of a ball raceway (沟径, 沟底); raceway_radius its groove radius; raceway_position its axial position (沟位置); " +
    "pitch_circle_diameter a bolt or hole circle; bore_diameter an inner cylindrical surface; outer_diameter an outer cylindrical surface, including a pin or shaft diameter; knurl_diameter a knurled shank; " +
    "a callout starting with φ is always one of the *_diameter features, never length or width; R is raceway_radius or radius; M is thread. " +
    "ball_diameter and ball_count come from the parts list or notes. Use [] for bom when there is no parts list (明细表).";
}

const label = (v: unknown, what: string) => {
  if (typeof v !== "string" || !v.trim()) throw new Error(`${what} must be a nonempty string`);
  return v.trim();
};
const optional = (v: unknown) => typeof v === "string" && v.trim() && v.trim().toLowerCase() !== "null" ? v.trim() : null;

/** Strictly parses one sheet's reply; throws on anything it would otherwise have to guess. */
export function parseReading(text: string, image: Drawing["image"]): { drawing: Drawing; rows: ReadRow[]; bom: BomItem[] } {
  const body = text.replace(/^\s*```(?:json)?\s*/i, "").replace(/\s*```\s*$/, "");
  let raw: any;
  try {
    raw = JSON.parse(body);
  } catch {
    throw new Error(`reply is not JSON: ${text.slice(0, 120)}`);
  }
  const box = (v: unknown, what: string): PixelBox | undefined => {
    if (v === undefined || v === null) return undefined;
    const b = Array.isArray(v) && v.length === 1 && Array.isArray(v[0]) ? v[0] : v; // Qwen sometimes nests the box once
    if (!Array.isArray(b) || b.length !== 4 || !b.every(n => typeof n === "number" && n >= 0 && n <= 1000) || b[2] < b[0] || b[3] < b[1])
      throw new Error(`${what} must be [x1, y1, x2, y2] within 0-1000, got ${JSON.stringify(v)}`);
    return [Math.round(b[0] * image.width / 1000), Math.round(b[1] * image.height / 1000), Math.round(b[2] * image.width / 1000), Math.round(b[3] * image.height / 1000)];
  };
  const d = raw?.drawing;
  const positive = (v: unknown) => typeof v === "number" && v > 0 ? v : undefined;
  const sheet = d?.sheet && Number.isInteger(d.sheet.index) && Number.isInteger(d.sheet.count) && d.sheet.index >= 1 && d.sheet.count >= d.sheet.index
    ? { index: d.sheet.index, count: d.sheet.count } : null;
  if (!Array.isArray(d?.notes)) throw new Error("drawing.notes must be an array");
  const notes: string[] = d.notes.filter((n: unknown) => typeof n === "string" && n.trim()).map((n: string) => n.trim());
  // The printed note decides; the model's own figure is used only when no note states a ± value.
  const fromNotes = (re: RegExp) => notes.map(n => re.exec(normalizeText(n))).find(Boolean)?.[1];
  const linear = Number(fromNotes(/未注(?:线性)?(?:尺寸)?公差\s*(?:为|按)?\s*±\s*(\d+(?:\.\d+)?)/) ?? (positive(d?.generalTolerance?.linear) ? d.generalTolerance.linear : NaN));
  const angular = Number(fromNotes(/角度公差\s*(?:为|按)?\s*±\s*(\d+(?:\.\d+)?)/) ?? (positive(d?.generalTolerance?.angular) ? d.generalTolerance.angular : NaN));
  const general = linear > 0 || angular > 0 ? { ...(linear > 0 ? { linear } : {}), ...(angular > 0 ? { angular } : {}) } : null;
  const drawing: Drawing = {
    number: normalizeText(label(d?.number, "drawing.number")), name: label(d?.name, "drawing.name"),
    material: optional(d?.material), scale: optional(d?.scale), sheet, generalTolerance: general,
    notes, image,
  };
  if (!Array.isArray(raw.rows)) throw new Error("rows must be an array");
  if (!Array.isArray(raw.bom)) throw new Error("bom must be an array");
  const rows = raw.rows.map((r: any, i: number): ReadRow => {
    if (!ROW_FEATURES.includes(r?.feature)) throw new Error(`rows[${i}].feature must be one of ${ROW_FEATURES.join(", ")}, got ${JSON.stringify(r?.feature)}`);
    if (typeof r.legible !== "boolean") throw new Error(`rows[${i}].legible must be a boolean`);
    if (typeof r.confidence !== "number" || !(r.confidence >= 0 && r.confidence <= 1)) throw new Error(`rows[${i}].confidence must be 0..1`);
    const b = box(r.box, `rows[${i}].box`);
    return rowFromText({ drawing: drawing.number, view: label(r.view, `rows[${i}].view`), feature: r.feature, label: label(r.label, `rows[${i}].label`),
      text: label(r.text, `rows[${i}].text`), reference: r.reference === true, source: { ...(b ? { box: b } : {}), legible: r.legible, confidence: r.confidence } }, drawing);
  });
  const bom = raw.bom.map((b: any, i: number): BomItem => {
    const code = normalizeText(label(b?.code, `bom[${i}].code`));
    const qtyText = normalizeText(String(b?.quantity ?? ""));
    if (!/^\d+(?:\s*×\s*\d+)*$/.test(qtyText)) throw new Error(`bom[${i}].quantity must be a count such as 5 or 12×2, got ${JSON.stringify(b?.quantity)}`);
    const quantity = qtyText.split("×").reduce((p, f) => p * Number(f), 1);
    const bx = box(b.box, `bom[${i}].box`);
    return { item: label(String(b.item ?? ""), `bom[${i}].item`), code, name: label(b.name, `bom[${i}].name`), quantity,
      ...(qtyText.includes("×") ? { quantityText: qtyText } : {}), material: optional(b.material),
      standard: /^(GB|JB|ISO|DIN|JIS|ANSI|ASME|HG|QC)\b/i.test(code), drawing: drawing.number, ...(bx ? { box: bx } : {}) };
  });
  return { drawing, rows, bom };
}

export async function readSheet(cfg: VisionConfig, file: { name: string; mime: ImageMime; data: Uint8Array }, signal?: AbortSignal) {
  const { width, height } = imageSize(file.data, file.mime);
  const image = { file: file.name, sha256: createHash("sha256").update(file.data).digest("hex"), width, height };
  const input = await visionImage(file.data, file.mime);
  let reason = "";
  for (const think of [false, false, true]) {
    const prompt = readingPrompt() + (reason ? `\n\nYour previous reply was rejected (${reason}). Reply with one JSON object with exactly the keys above.` : "");
    const deadline = AbortSignal.timeout(think ? 300_000 : 180_000);
    const reply = await ask(cfg, input.url, prompt, { json: true, think, signal: signal ? AbortSignal.any([deadline, signal]) : deadline });
    try {
      return parseReading(reply, image);
    } catch (err) {
      reason = (err instanceof Error ? err.message : String(err)).slice(0, 160);
    }
  }
  throw new Error(`${file.name}: ${reason}`);
}

/** Reads every sheet and checks the set. The result is a draft: a person resolves its clarifications and confirms it. */
export async function readDrawingSet(cfg: VisionConfig, files: { name: string; mime: ImageMime; data: Uint8Array }[],
  opts: { reference?: DrawingTable; resolutions?: Clarification[]; signal?: AbortSignal; now?: string } = {}): Promise<DrawingTable> {
  const sheets = [];
  for (const f of files) sheets.push(await readSheet(cfg, f, opts.signal)); // one at a time: provider rate limits
  const hashes = sheets.map(s => s.drawing.image.sha256);
  if (new Set(hashes).size !== hashes.length) throw new Error("the same image appears twice in the set");
  const table: DrawingTable = {
    format: FORMAT, status: "draft",
    drawings: sheets.map(s => s.drawing), bom: sheets.flatMap(s => s.bom), rows: assignIds(sheets.flatMap(s => s.rows)),
    fits: [], gaps: [], clarifications: [], reader: { model: cfg.model, readAt: opts.now ?? new Date().toISOString() },
  };
  return checkTable(table, opts);
}
