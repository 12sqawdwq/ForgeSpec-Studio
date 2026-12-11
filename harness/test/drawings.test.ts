import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { checkTable, confirm, contentDigest, parseCallout, readDrawingSet, resolve, type DrawingTable } from "../src/core/drawings.ts";

const dir = join(import.meta.dirname, "fixtures/drawings");
const FIXTURE = join(import.meta.dirname, "../../geometry/tests/fixtures/drawing_table_synthetic.json");
const sheets = ["syn-100-assembly", "syn-101-bushing", "syn-102-pin"];
// The PNGs are committed because rasterizing the SVGs depends on installed fonts, and image hashes feed the digest.
// After editing an SVG, regenerate its PNG with sharp and then the fixture with UPDATE_FIXTURES=1.
const images = sheets.map(name => ({ name: `${name}.png`, mime: "image/png" as const, data: readFileSync(join(dir, `${name}.png`)) }));
const vision = { key: "test", url: "https://example.invalid", model: "fixture" };

const row = (view: string, feature: string, label: string, text: string, extra: object = {}) =>
  ({ view, feature, label, text, box: [100, 100, 200, 140], legible: true, confidence: 0.95, ...extra });
const REPLIES: Record<string, any> = {
  "syn-100-assembly": {
    drawing: { number: "SYN-100", name: "导套组件", material: null, scale: "1:2", sheet: { index: 1, count: 2 }, generalTolerance: { linear: 0.2 }, notes: ["1. 钢球与导套沟道配合后转动灵活。", "2. 未注尺寸公差±0.2。"] },
    rows: [row("main", "length", "overall length", "80±0.2"), row("main", "bore_diameter", "housing bore", "φ32"), row("parts list", "ball_diameter", "steel ball", "φ6")],
    bom: [
      { item: "1", code: "SYN-101", name: "导套", quantity: "1", material: "45" },
      { item: "2", code: "SYN-102", name: "导销", quantity: "1", material: "40Cr" },
      { item: "3", code: "SYN-103", name: "挡圈", quantity: "1", material: "65Mn" },
      { item: "4", code: "GB/T 308.1", name: "钢球 φ6 G10", quantity: "4×2", material: "GCr15" },
    ],
  },
  "syn-101-bushing": {
    drawing: { number: "SYN-101", name: "导套", material: "45 GB/T 699", scale: "1:1", sheet: { index: 1, count: 1 }, generalTolerance: { linear: 0.1, angular: 1 }, notes: ["1. 未注尺寸公差±0.1，未注角度公差±1°。"] },
    rows: [row("section", "length", "length", "25±0.1"), row("section", "outer_diameter", "outside diameter", "φ32 0/-0.016"),
      row("section", "bore_diameter", "bore", "φ20 +0.021/0"), row("section", "raceway_radius", "ball groove radius", "R3.1±0.02"), row("section", "chamfer", "edge chamfer", "C0.5", { confidence: 0.4 })],
    bom: [],
  },
  "syn-102-pin": {
    drawing: { number: "SYN-102", name: "导销", material: "40Cr GB/T 3077", scale: "1:1", sheet: { index: 1, count: 1 }, generalTolerance: { linear: 0.1 }, notes: ["1. 未注尺寸公差±0.1。"] },
    rows: [row("main", "length", "length", "40"), row("main", "outer_diameter", "pin diameter", "φ20 -0.007/-0.020"), row("main", "hole_diameter", "cross holes", "2-φ4±0.05")],
    bom: [],
  },
};

/** Answers each image with its reply after `edit`, and records which images were sent. */
function fakeVision(t: { mock: { method: Function } }, edit: (name: string, reply: any) => any = (_, r) => r) {
  const byUrl = new Map(images.map((img, i) => [`data:image/png;base64,${Buffer.from(img.data).toString("base64")}`, sheets[i]]));
  return t.mock.method(globalThis, "fetch", async (_url: string, init: RequestInit) => {
    const name = byUrl.get(JSON.parse(String(init.body)).messages[0].content[0].image_url.url)!;
    return Response.json({ choices: [{ message: { content: JSON.stringify(edit(name, structuredClone(REPLIES[name]))) } }] });
  });
}

function decideFirstRun(draft: DrawingTable) {
  const at = "2026-12-11T00:00:00.000Z", by = "reviewer";
  let t = resolve(draft, "unreadable:SYN-101:chamfer:0.5", { action: "drop", by, at, note: "not used by the model" });
  t = resolve(t, "fit:SYN-100:bore_diameter:32~SYN-101:outer_diameter:32", { action: "accept", by, at, note: "housing bore is the customer's part" });
  return resolve(t, "sheet:SYN-100", { action: "gap", by, at, note: "sheet 2 not supplied" });
}

test("parseCallout keeps stacked deviations, pattern counts and references apart", () => {
  assert.deepEqual(parseCallout("φ52 +0.03/+0.01", "outer_diameter").tolerance, { upper: 0.03, lower: 0.01, source: "printed" });
  assert.deepEqual(parseCallout("φ40 -0.016/0", "bore_diameter").tolerance, { upper: 0, lower: -0.016, source: "printed" });
  assert.deepEqual(parseCallout("12-0.1", "length"), { nominal: 12, unit: "mm", quantity: 1, tolerance: { upper: 0, lower: -0.1, source: "printed" }, reference: false });
  assert.deepEqual(parseCallout("4-M10x1.25-6H", "thread"), { nominal: 10, unit: "mm", quantity: 4, tolerance: null, reference: false, thread: { size: 10, pitch: 1.25 }, fit: "6H" });
  assert.deepEqual([parseCallout("(φ70±0.1)", "outer_diameter").reference, parseCallout("(φ70±0.1)", "outer_diameter").tolerance], [true, null]);
  assert.equal(parseCallout("12×2", "ball_count").nominal, 24);
  assert.deepEqual(parseCallout("0~0.020 mm", "requirement"), { nominal: 0, unit: "mm", quantity: 1, tolerance: { upper: 0.02, lower: 0, source: "printed" }, reference: false });
  assert.equal(parseCallout("about 20", "length").nominal, null);
});

test("a read set reports fits, missing drawings and sheets, and what a person must decide", async t => {
  fakeVision(t);
  const draft = await readDrawingSet(vision, images, { now: "2026-12-11T00:00:00.000Z" });
  assert.equal(draft.status, "draft");
  const bore = draft.rows.find(r => r.id === "SYN-101:bore_diameter:20")!;
  assert.deepEqual([bore.view, bore.text, bore.source.box], ["section", "φ20 +0.021/0", [119, 84, 238, 118]]);
  assert.deepEqual(draft.rows.find(r => r.id === "SYN-102:length:40")!.tolerance, { upper: 0.1, lower: -0.1, source: "general" });
  assert.deepEqual(draft.fits, [{ hole: "SYN-101:bore_diameter:20", shaft: "SYN-102:outer_diameter:20", nominal: 20, minClearance: 0.007, maxClearance: 0.041, kind: "clearance" }]);
  // The ball is a standard part; only the retaining ring lacks a drawing.
  assert.deepEqual(draft.gaps.map(g => g.id), ["drawing:SYN-103"]);
  assert.equal(draft.bom.find(b => b.item === "4")!.quantity, 8);
  assert.deepEqual(draft.clarifications.map(c => c.id).sort(), [
    "fit:SYN-100:bore_diameter:32~SYN-101:outer_diameter:32", "sheet:SYN-100", "unreadable:SYN-101:chamfer:0.5"]);
  assert.throws(() => confirm(draft, "reviewer"), /unresolved clarifications/);
});

test("misreads seen with a live model go to clarification, and corrections are re-parsed and attributed", async t => {
  // A live Qwen run read the pin diameter as a width and left the general tolerance only in the notes.
  fakeVision(t, (name, r) => {
    if (name === "syn-101-bushing") r.rows[3].text = "R31±0.02";
    if (name === "syn-102-pin") {
      r.rows[1].feature = "width";
      r.drawing.generalTolerance = null;
    }
    return r;
  });
  let draft = decideFirstRun(await readDrawingSet(vision, images));
  assert.deepEqual(draft.rows.find(r => r.id === "SYN-102:length:40")!.tolerance, { upper: 0.1, lower: -0.1, source: "general" });
  assert.deepEqual(draft.fits, []);
  const raceway = draft.clarifications.find(c => c.kind === "raceway")!;
  assert.match(raceway.message, /R31±0.02 is 5.167 of ball φ6/);
  assert.equal(draft.clarifications.find(c => c.kind === "feature")?.id, "feature:SYN-102:width:20");
  const at = "2026-12-11T00:00:00.000Z";
  draft = resolve(draft, raceway.id, { action: "set", text: "R3.1±0.02", by: "reviewer", at });
  draft = resolve(draft, "feature:SYN-102:width:20", { action: "set", feature: "outer_diameter", by: "reviewer", at });
  const confirmed = confirm(draft, "reviewer");
  const fixed = confirmed.rows.find(r => r.feature === "raceway_radius")!;
  assert.deepEqual([fixed.id, fixed.tolerance, fixed.source.editedBy], ["SYN-101:raceway_radius:3.1", { upper: 0.02, lower: -0.02, source: "printed" }, "reviewer"]);
  assert.deepEqual(confirmed.fits.map(f => [f.hole, f.shaft, f.kind]), [["SYN-101:bore_diameter:20", "SYN-102:outer_diameter:20", "clearance"]]);
});

test("three runs that read the set differently confirm to the same table", async t => {
  let variation = (_: string, r: any) => r;
  fakeVision(t, (name, r) => variation(name, r));
  const first = confirm(decideFirstRun(await readDrawingSet(vision, images, { now: "2026-12-11T00:00:00.000Z" })), "reviewer", "2026-12-11T00:00:00.000Z");
  // Regenerate with UPDATE_FIXTURES=1 after an intended format change; #175 and #176 read this file.
  if (process.env.UPDATE_FIXTURES) writeFileSync(FIXTURE, JSON.stringify(first, null, 2) + "\n");
  assert.deepEqual(JSON.parse(readFileSync(FIXTURE, "utf8")), first);
  assert.equal(first.confirmation!.contentDigest, contentDigest(first));
  assert.deepEqual(first.gaps.map(g => g.id), ["drawing:SYN-103", "sheet:SYN-100"]);

  // Run 2: other order, views, boxes and spacing. Run 3 also misreads the bushing length.
  const variations: ((name: string, r: any) => any)[] = [
    (_: string, r: any) => ({ ...r, rows: r.rows.reverse().map((x: any) => ({ ...x, view: `${x.view} view`, box: [0, 0, 10, 10], text: x.text.replace("±", " ± ").replace("φ", "Ø") })) }),
    (name: string, r: any) => (name === "syn-101-bushing" ? { ...r, rows: r.rows.map((x: any) => x.text === "25±0.1" ? { ...x, text: "25±0.01" } : x) } : r),
  ];
  const digests = [first.confirmation!.contentDigest];
  for (variation of variations) {
    let draft = await readDrawingSet(vision, images, { reference: first, resolutions: first.clarifications });
    const open = draft.clarifications.filter(c => !c.resolution);
    if (variation === variations[0]) assert.deepEqual(open, []);
    else {
      assert.deepEqual(open.map(c => [c.id, c.expected?.text]), [["changed:SYN-101:length:25", "25±0.1"]]);
      for (const c of open) draft = resolve(draft, c.id, { action: "reference", by: "reviewer", at: "2026-12-11T00:00:00.000Z" });
    }
    digests.push(confirm(draft, "reviewer").confirmation!.contentDigest);
  }
  assert.equal(new Set(digests).size, 1);
});

test("a check after confirmation still sees an edited value", () => {
  const confirmed: DrawingTable = JSON.parse(readFileSync(FIXTURE, "utf8"));
  const tampered = { ...confirmed, rows: confirmed.rows.map(r => r.id === "SYN-102:outer_diameter:20" ? { ...r, tolerance: { ...r.tolerance!, lower: -0.03 } } : r) };
  assert.notEqual(contentDigest(tampered), confirmed.confirmation!.contentDigest);
  assert.deepEqual(checkTable(tampered).fits[0], { hole: "SYN-101:bore_diameter:20", shaft: "SYN-102:outer_diameter:20", nominal: 20, minClearance: 0.007, maxClearance: 0.051, kind: "clearance" });
});

test("a drawing number punctuated differently from the parts list is a question, not a missing drawing", () => {
  const confirmed: DrawingTable = JSON.parse(readFileSync(FIXTURE, "utf8"));
  const renamed = { ...confirmed, drawings: confirmed.drawings.map(d => d.number === "SYN-102" ? { ...d, number: "SYN.102" } : d) };
  const checked = checkTable(renamed);
  assert.deepEqual(checked.gaps.map(g => g.id), ["drawing:SYN-103"]);
  assert.equal(checked.clarifications.find(c => c.id === "bom:SYN.102")?.message, "The title block prints SYN.102; the parts list of SYN-100 has SYN-102.");
});

test("the same feature toleranced differently on two drawings is a conflict", () => {
  const confirmed: DrawingTable = JSON.parse(readFileSync(FIXTURE, "utf8"));
  const groove = confirmed.rows.find(r => r.id === "SYN-101:raceway_radius:3.1")!;
  const onAssembly = { ...groove, id: "SYN-100:raceway_radius:3.1", drawing: "SYN-100", text: "R3.1±0.05", tolerance: { upper: 0.05, lower: -0.05, source: "printed" as const } };
  const open = (t: DrawingTable) => checkTable(t).clarifications.filter(c => !c.resolution && c.kind === "conflict").map(c => c.id);
  assert.deepEqual(open({ ...confirmed, rows: [...confirmed.rows, onAssembly] }), ["conflict:SYN-100:raceway_radius:3.1~SYN-101:raceway_radius:3.1"]);
  assert.deepEqual(open({ ...confirmed, rows: [...confirmed.rows, { ...onAssembly, text: "R3.1±0.02", tolerance: groove.tolerance }] }), []);
  // Two different parts can share a size by coincidence.
  const shell = confirmed.rows.find(r => r.id === "SYN-101:outer_diameter:32")!;
  assert.deepEqual(open({ ...confirmed, rows: [...confirmed.rows, { ...shell, id: "SYN-102:outer_diameter:32", drawing: "SYN-102", text: "φ32 0/-0.02", tolerance: { upper: 0, lower: -0.02, source: "printed" } }] }), []);
});
