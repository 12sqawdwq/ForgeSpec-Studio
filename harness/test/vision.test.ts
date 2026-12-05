import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import sharp from "sharp";
import type { DesignSpec, ImageRef } from "../../contract/api.ts";
import { applyImageEvidence, grounded, imagePlanError } from "../src/core/evidence.ts";
import { imageSize, observeImage, parseObservation, parseReview, reviewPrompt } from "../src/core/vision.ts";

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
  // A ruler names its printed end values by index into texts; a check only the harness may set is dropped.
  const texts = [{ text: "2", box: [10, 10, 20, 20], dimension: false }, { text: "7", box: [60, 10, 70, 20], dimension: false }];
  const ruler = { kind: "ruler", description: "rule", box: [100, 400, 600, 500], axis: "x", labelTexts: [0, 1], check: { ok: true, lengthMm: 50 } };
  assert.deepEqual(parseObservation(JSON.stringify({ ...ok, texts, scaleRefs: [ruler] }), size, "m").scaleRefs[0], { kind: "ruler", description: "rule", box: [20, 40, 120, 50], axis: "x", labelTexts: [0, 1] });
  const literal = { ...ruler, labelTexts: ["7", "2"] };
  assert.deepEqual(parseObservation(JSON.stringify({ ...ok, texts, scaleRefs: [literal] }), size, "m").scaleRefs[0].labelTexts, [1, 0]);
  const labelled = [{ ...texts[0], text: '1' }, { ...texts[1], text: '0 cm' }];
  const parse = (refs: unknown[], labels = labelled, log?: (message: string) => void) => parseObservation(JSON.stringify({ ...ok, texts: labels, scaleRefs: [{ ...ruler, labelTexts: refs }] }), size, 'm', log).scaleRefs[0];
  const log: string[] = [];
  assert.deepEqual(parse(['0 cm', '1'], labelled, m => log.push(m)).labelTexts, [1, 0]);
  assert.match(log.join(' '), /fallback.*0 cm.*\[1,0\]/);
  assert.throws(() => parse(['0 cm', '1'], [...labelled, labelled[0]]), /labelTexts/);
  assert.throws(() => parse([1, '0 cm']), /labelTexts/);
  assert.throws(() => parseObservation(JSON.stringify({ ...ok, texts: [...texts, texts[1]], scaleRefs: [literal] }), size, "m"), /labelTexts/);
  for (const labelTexts of [[0, 2], [0], [0, 1.5], "0,1"]) assert.throws(() => parseObservation(JSON.stringify({ ...ok, texts, scaleRefs: [{ ...ruler, labelTexts }] }), size, "m"), /labelTexts/);
});

test("only per-ruler indices attest same-surface feature boxes in a top-down photo", () => {
  const features = [[100, 200, 300, 400], [600, 100, 900, 900]].map(box => ({ kind: "body", box }));
  const ruler = { kind: "ruler", description: "metric row", userPlaneFeatureBoxes: features.map(f => f.box), sameSurfaceFeatureBoxes: features.map(f => f.box) };
  const parse = (scaleRefs: unknown[], view = "top") => parseObservation(JSON.stringify({ kind: "photo", view: { value: view, confidence: 1 }, features, scaleRefs, texts: [], summary: "Objects beside rules." }), { width: 100, height: 50 }, "m").scaleRefs;
  assert.deepEqual(parse([{ ...ruler, sameSurfaceFeatureIndices: [1] }, ruler]), [
    { kind: "ruler", description: "metric row", sameSurfaceFeatureBoxes: [[60, 5, 90, 45]] }, { kind: "ruler", description: "metric row" },
  ]);
  for (const indices of [[-1], [2], [0.2], ["0"], 0]) assert.throws(() => parse([{ ...ruler, sameSurfaceFeatureIndices: indices }]), /sameSurfaceFeatureIndices/);
  assert.deepEqual(parse([{ ...ruler, sameSurfaceFeatureIndices: [0] }], "front"), [{ kind: "ruler", description: "metric row" }]);
  assert.deepEqual(parse([{ ...ruler, kind: "coin", sameSurfaceFeatureIndices: [0] }]), [{ kind: "coin", description: "metric row" }]);
});

const scene = readFileSync(join(import.meta.dirname, "fixtures/raised-hub-front.png"));
const observeArgs = [{ key: "test", url: "https://example.invalid", model: "fixture" }, { id: "v", name: "scene.png", mime: "image/png", bytes: scene.length }, scene, "Measure the target"] as const;

test("a wide image below the old byte limit reaches vision unchanged, unless it exceeds the pixel budget", async t => {
  const original = await sharp({ create: { width: 3072, height: 2304, channels: 3, background: "white" } }).jpeg().toBuffer();
  const input = { ...observeArgs[1], mime: "image/jpeg" as const, bytes: original.length };
  const fetch = t.mock.method(globalThis, "fetch", async (_url: string, init: RequestInit) => {
    const url = JSON.parse(String(init.body)).messages[0].content[0].image_url.url;
    assert.equal(url, `data:image/jpeg;base64,${original.toString("base64")}`);
    const observation = { kind: "photo", view: { value: "unknown", confidence: 0 }, features: [], texts: [], scaleRefs: [], summary: "No features." };
    return Response.json({ choices: [{ message: { content: JSON.stringify(observation) } }] });
  });
  const o = await observeImage(observeArgs[0], input, original, "test");
  assert.deepEqual(o.visionInput, { width: 3072, height: 2304, scale: 1 });
  const hugeHeader = Buffer.from(scene);
  hugeHeader.writeUInt32BE(100_000, 16);
  hugeHeader.writeUInt32BE(100_000, 20);
  await assert.rejects(observeImage(observeArgs[0], observeArgs[1], hugeHeader, "test"), /unsupported image dimensions/);
  assert.equal(fetch.mock.callCount(), 1);
});

test("one longer timeout fallback leaves both JSON repair attempts available", async t => {
  const timeout = t.mock.method(AbortSignal, "timeout", () => new AbortController().signal);
  const ok = { kind: "photo", view: { value: "unknown", confidence: 0 }, features: [], texts: [], scaleRefs: [], summary: "No features." };
  let calls = 0;
  const fetch = t.mock.method(globalThis, "fetch", async () => {
    if (++calls === 1) throw new DOMException("deadline", "TimeoutError");
    return Response.json({ choices: [{ message: { content: calls === 4 ? JSON.stringify(ok) : "[]" } }] });
  });
  const messages: string[] = [];
  const observation = await observeImage(...observeArgs, new AbortController().signal, m => messages.push(m));
  assert.equal(observation.summary, ok.summary);
  assert.deepEqual(timeout.mock.calls.map(c => c.arguments[0]), [60_000, 120_000, 60_000, 150_000]);
  assert.equal(messages.length, 1);
  assert.match(messages[0], /timeout fallback.*scene\.png/i);
  const bodies = fetch.mock.calls.map(c => JSON.parse(String(c.arguments[1]?.body)));
  assert.deepEqual(bodies.map(b => b.enable_thinking), [false, false, false, undefined]);
  assert.match(bodies[2].messages[0].content.at(-1).text, /previous reply was rejected/);
});

test("a second timeout is final; caller cancellation is never retried", async t => {
  const controller = new AbortController();
  const deadline = new DOMException("deadline", "TimeoutError");
  const fetch = t.mock.method(globalThis, "fetch", async () => { throw deadline; });
  const messages: string[] = [];
  const run = () => observeImage(...observeArgs, controller.signal, m => messages.push(m));
  await assert.rejects(run(), e => e === deadline);
  assert.equal(fetch.mock.callCount(), 2);
  fetch.mock.mockImplementation(async () => { controller.abort(deadline); throw deadline; });
  await assert.rejects(run(), e => e === deadline);
  await assert.rejects(run(), e => e === deadline);
  assert.equal(fetch.mock.callCount(), 3);
  assert.equal(messages.length, 1);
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

test("a hole callout naming a fastener standard needs that fastener or a question about it, unless the brief asks for the body alone", () => {
  const block = { id: "block", name: "block", family: "block", kind: "custom" as const, interfaces: [], params: [], evidence: [{ imageId: "sketch", box: [10, 10, 90, 50] as [number, number, number, number] }] };
  const screw = { id: "screw", name: "screw", family: "socket_head_cap_screw", kind: "standard" as const, standard: { standard: "ISO 4762", designation: "M6" }, interfaces: [], params: [], evidence: [{ imageId: "sketch", box: [10, 10, 90, 50] as [number, number, number, number] }] };
  const sketch = (callout: string): ImageRef[] => [{ id: "sketch", name: "s", bytes: 1, mime: "image/png", observation: parseObservation(JSON.stringify({
    kind: "sketch", view: { value: "top", confidence: 1 }, features: [{ kind: "body", box: [100, 100, 900, 500] }, { kind: "hole", box: [120, 120, 160, 160] }],
    texts: [{ text: callout, dimension: false, box: [500, 0, 900, 50] }], scaleRefs: [], summary: "Block with four holes.",
  }), { width: 100, height: 100 }, "fixture") }];
  const plan = (parts: DesignSpec["parts"], imageGaps?: DesignSpec["imageGaps"]): DesignSpec => ({ name: "b", assembly: { id: "a", name: "a", instances: [], mates: [] }, parts, ...(imageGaps ? { imageGaps } : {}) });
  const fasteners = [["ISO 4762", "GB/T 70.1", "DIN 912"]];
  const named = sketch("4×M6 counterbored (DIN 912)");
  assert.match(imagePlanError(plan([block]), named, "", fasteners)!, /sizes the holes for ISO 4762 fasteners.*asks whether/);
  assert.equal(imagePlanError(plan([block]), named, "只做块体，不要螺钉", fasteners), undefined);
  assert.equal(imagePlanError(plan([block]), named, "model the main body only", fasteners), undefined);
  assert.equal(imagePlanError(plan([block, screw]), named, "", fasteners), undefined);
  const why = { id: "screws", message: "Are the ISO 4762 screws part of the delivery, or only the block?", evidence: [{ imageId: "sketch", box: [50, 0, 90, 5] as [number, number, number, number] }] };
  assert.equal(imagePlanError(plan([block], [why]), named, "", fasteners), undefined);
  assert.match(imagePlanError(plan([block], [{ ...why, evidence: [] }]), named, "", fasteners)!, /sizes the holes for ISO 4762/);
  // Control: the same block with a hole callout that names no fastener stays a single part.
  assert.equal(imagePlanError(plan([block]), sketch("4×Ø6.6 thru, counterbore Ø11×6.5"), "", fasteners), undefined);
  assert.equal(imagePlanError(plan([block]), sketch("4×M6 counterbored"), "", fasteners), undefined);
});

test("a verified ruler does not verify an object's measurement axis", () => {
  const box: [number, number, number, number] = [122, 227, 209, 317];
  const o = parseObservation(JSON.stringify({ kind: "photo", view: { value: "front", confidence: 1 }, features: [{ kind: "body", box }],
    texts: [], scaleRefs: [{ kind: "ruler", description: "metric row" }], summary: "Disc beside ruler" }), { width: 1000, height: 1000 }, "fixture");
  o.scaleRefs[0].check = { ok: true, ticks: [20, 220], lengthMm: 20, intervals: 20, graduationMm: 1, basis: "test" };
  const images: ImageRef[] = [{ id: "v", name: "photo", bytes: 1, mime: "image/jpeg", observation: o }];
  assert.equal(grounded({ imageId: "v", box, axis: "x" }, images), false);
  o.features[0].axis = "y";
  assert.equal(grounded({ imageId: "v", box, axis: "x" }, images), false);
  assert.equal(grounded({ imageId: "v", box, axis: "y" }, images), true);
});

test("an empty measures on a text is absent; a missing view confidence still rejects the observation", () => {
  const size = { width: 100, height: 100 };
  const base = { kind: "sketch", view: { value: "top", confidence: 0.6 }, features: [], scaleRefs: [], summary: "Block.",
    texts: [{ text: "hand sketch, MOUNTING BLOCK", dimension: false, measures: "", box: [0, 0, 500, 50] }] };
  assert.deepEqual(parseObservation(JSON.stringify(base), size, "m").texts.map((t) => Object.hasOwn(t, "measures")), [false]);
  assert.throws(() => parseObservation(JSON.stringify({ ...base, view: { value: "top" } }), size, "m"), /view.confidence/);
});

test("an invalid evidence box is rejected with the observed regions to choose from", () => {
  const images: ImageRef[] = [{ id: "s", name: "s", bytes: 1, mime: "image/png", observation: parseObservation(JSON.stringify({
    kind: "sketch", view: { value: "top", confidence: 1 }, features: [{ kind: "body", box: [100, 100, 900, 500] }],
    texts: [{ text: "100", dimension: true, measures: "overall length", box: [400, 0, 500, 50] }], scaleRefs: [], summary: "Block.",
  }), { width: 1000, height: 1000 }, "fixture") }];
  const plan: DesignSpec = { name: "b", assembly: { id: "a", name: "a", instances: [], mates: [] }, parts: [{ id: "block", name: "block", family: "block", kind: "custom", interfaces: [],
    evidence: [{ imageId: "s", box: [100, 100, 900, 500] }],
    params: [{ name: "length_mm", label: "L", value: 100, source: "user", required: false, evidence: [{ imageId: "s", box: [400, 0, 500, 50] }, { imageId: "s", box: [100, 60, 900, 70], axis: "x" }] }] }] };
  assert.match(imagePlanError(plan, images, "")!, /Invalid evidence s:100,60,900,70 axis x\..*text box without axis.*Observed regions: s: features body \[100,100,900,500\]; texts "100" \[400,0,500,50\]/);
});
