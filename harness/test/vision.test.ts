import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { DesignSpec, ImageRef } from "../../contract/api.ts";
import { applyImageEvidence, imagePlanError } from "../src/evidence.ts";
import { imageSize, parseObservation, parseReview, reviewPrompt } from "../src/vision.ts";

test("parseReview strips code fences and needs issues to fail", () => {
  assert.deepEqual(parseReview('```json\n{"verdict":"fail","issues":["飞轮悬空"],"summary":"x"}\n```'), { verdict: "fail", issues: ["飞轮悬空"], summary: "x" });
  // a "fail" without a named problem is not actionable: treat it as a pass
  assert.equal(parseReview('{"verdict":"fail","issues":[],"summary":"?"}').verdict, "pass");
});

test("reviewPrompt counts parts through nested subassemblies", () => {
  const prompt = reviewPrompt({
    name: "e",
    parts: [{ id: "rod", name: "连杆", kind: "custom", family: "connecting_rod", interfaces: [], params: [] }],
    assembly: { id: "asm", name: "e", mates: [], instances: [{ id: "t", assemblyId: "train", qty: 1 }] },
    assemblies: [
      { id: "train", name: "t", mates: [], instances: [{ id: "s", assemblyId: "set", qty: 4 }] },
      { id: "set", name: "s", mates: [], instances: [{ id: "r", partId: "rod", qty: 1 }] },
    ],
  } as any);
  assert.match(prompt, /连杆 \(connecting_rod\) x4/);
});

test("imageSize reads PNG, JPEG and WebP headers", () => {
  const repo = join(import.meta.dirname, "../..");
  assert.deepEqual(imageSize(readFileSync(join(repo, "docs/images/gallery/arrangements.png")), "image/png"), { width: 1296, height: 391 });
  assert.deepEqual(imageSize(readFileSync(join(repo, "web/public/library/structural--shaft.webp")), "image/webp"), { width: 386, height: 270 });
  // SOI, an APP0 segment to skip, then SOF0 with height 300 and width 500.
  const jpeg = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x04, 0, 0, 0xff, 0xc0, 0x00, 0x11, 0x08, 0x01, 0x2c, 0x01, 0xf4, 3, 0, 0, 0, 0, 0, 0]);
  assert.deepEqual(imageSize(jpeg, "image/jpeg"), { width: 500, height: 300 });
});

test("parseObservation is strict: wrong enums, boxes outside 0-1000 and missing confidence throw", () => {
  const ok = { kind: "photo", view: { value: "isometric", confidence: 0.5 }, features: [], texts: [], scaleRefs: [], summary: "s" };
  const size = { width: 200, height: 100 };
  const o = parseObservation("```json\n" + JSON.stringify({ ...ok, scaleRefs: [{ kind: "coin", description: "1 yuan", box: [0, 0, 500, 1000] }] }) + "\n```", size, "m");
  assert.deepEqual([o.features, o.texts, o.scaleRefs[0].box], [[], [], [0, 0, 100, 100]]);
  assert.throws(() => parseObservation(JSON.stringify({ ...ok, kind: "render" }), size, "m"), /kind must be one of/);
  assert.throws(() => parseObservation(JSON.stringify({ ...ok, features: [{ kind: "hole", box: [0, 0, 1200, 10] }] }), size, "m"), /features\[0\].box/);
  assert.throws(() => parseObservation(JSON.stringify({ ...ok, view: { value: "top" } }), size, "m"), /confidence/);
  assert.throws(() => parseObservation("no json here", size, "m"), /not JSON/);
  const ref = { kind: "standard_part", description: "bearing bore", lengthMm: 25, axis: "x", planar: false, standard: "ISO 15", designation: "6205", field: "bore", box: [100, 400, 600, 400] };
  assert.deepEqual(parseObservation(JSON.stringify({ ...ok, scaleRefs: [ref] }), size, "m").scaleRefs, [{ ...ref, box: [20, 40, 120, 40] }]);
  for (const patch of [{ features: undefined }, { view: { value: "top", confidence: null } }, { scaleRefs: [{ ...ref, planar: "true" }] }, { scaleRefs: [{ ...ref, axis: "z" }] }, { scaleRefs: [{ ...ref, field: 3 }] }, { texts: [{ text: "80", dimension: "true", box: [1, 2, 400, 200] }] }]) {
    assert.throws(() => parseObservation(JSON.stringify({ ...ok, ...patch }), size, "m"));
  }
  assert.throws(() => parseObservation(JSON.stringify([ok]), size, "m"));
});

test("corresponding spans augment one parameter across views; text boxes locate but cannot measure", () => {
  const design: DesignSpec = { name: "hub", assembly: { id: "a", name: "a", instances: [], mates: [] }, parts: [{
    id: "hub", name: "hub", family: "flange", kind: "custom", interfaces: [], params: [{ name: "hub_diameter_mm", label: "D", source: "missing", value: null, required: true }],
  }] };
  const views: ImageRef[] = ["front", "side"].map((id, i) => ({ id, name: id, bytes: 10, mime: "image/jpeg", observation: parseObservation(JSON.stringify({
    kind: "photo", view: { value: id, confidence: 1 }, features: [{ kind: "boss", partId: "hub", param: "hub_diameter_mm", axis: i ? "y" : "x", box: [100, 200, 500, 400] }],
    texts: [{ text: "Ø40", dimension: true, box: [520, 100, 620, 200] }], scaleRefs: [], summary: "Hub diameter.",
  }), { width: 200 + i * 100, height: 100 }, "fixture") }));
  assert.deepEqual(applyImageEvidence(design, views), ["hub"]);
  assert.deepEqual(applyImageEvidence(design, views), []);
  const param = design.parts[0].params[0];
  assert.deepEqual(param.evidence, [{ imageId: "front", box: [20, 20, 100, 40], axis: "x" }, { imageId: "side", box: [30, 20, 150, 40], axis: "y" }]);
  assert.equal(imagePlanError(design, views, ""), undefined);
  param.value = 40;
  assert.match(imagePlanError(design, views, "")!, /pixel span/);
  param.evidence!.push({ imageId: "front", box: [104,10,124,20], axis: "x" });
  assert.match(imagePlanError(design, views, "")!, /Invalid evidence/);
  delete param.evidence!.at(-1)!.axis;
  assert.equal(imagePlanError(design, views, ""), undefined);
});

test("a hole callout naming a fastener standard needs that fastener or a stated exclusion; a plain hole callout adds none", () => {
  const block = { id: "block", name: "block", family: "block", kind: "custom" as const, interfaces: [], params: [], evidence: [{ imageId: "sketch", box: [10, 10, 90, 50] as [number, number, number, number] }] };
  const screw = { id: "screw", name: "screw", family: "socket_head_cap_screw", kind: "standard" as const, standard: { standard: "ISO 4762", designation: "M6" }, interfaces: [], params: [], evidence: [{ imageId: "sketch", box: [10, 10, 90, 50] as [number, number, number, number] }] };
  const sketch = (callout: string): ImageRef[] => [{ id: "sketch", name: "s", bytes: 1, mime: "image/png", observation: parseObservation(JSON.stringify({
    kind: "sketch", view: { value: "top", confidence: 1 }, features: [{ kind: "body", box: [100, 100, 900, 500] }, { kind: "hole", box: [120, 120, 160, 160] }],
    texts: [{ text: callout, dimension: false, box: [500, 0, 900, 50] }], scaleRefs: [], summary: "Block with four holes.",
  }), { width: 100, height: 100 }, "fixture") }];
  const plan = (parts: DesignSpec["parts"], imageGaps?: DesignSpec["imageGaps"]): DesignSpec => ({ name: "b", assembly: { id: "a", name: "a", instances: [], mates: [] }, parts, ...(imageGaps ? { imageGaps } : {}) });
  const fasteners = [["ISO 4762", "GB/T 70.1", "DIN 912"]];
  const named = sketch("4×M6 counterbored (DIN 912)");
  assert.match(imagePlanError(plan([block]), named, "", fasteners)!, /names ISO 4762 fasteners/);
  assert.equal(imagePlanError(plan([block, screw]), named, "", fasteners), undefined);
  const why = { id: "screws", message: "ISO 4762 screws are supplied by the customer", evidence: [{ imageId: "sketch", box: [50, 0, 90, 5] as [number, number, number, number] }] };
  assert.equal(imagePlanError(plan([block], [why]), named, "", fasteners), undefined);
  assert.match(imagePlanError(plan([block], [{ ...why, evidence: [] }]), named, "", fasteners)!, /names ISO 4762/);
  // Control: the same block with a hole callout that names no fastener stays a single part.
  assert.equal(imagePlanError(plan([block]), sketch("4×Ø6.6 thru, counterbore Ø11×6.5"), "", fasteners), undefined);
  assert.equal(imagePlanError(plan([block]), sketch("4×M6 counterbored"), "", fasteners), undefined);
});
