import assert from "node:assert/strict";
import { test } from "node:test";
import { parseReview, reviewPrompt } from "../src/vision.ts";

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
