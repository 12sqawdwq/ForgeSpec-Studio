import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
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
