// Runs only against a real harness: pnpm test:e2e:harness (see playwright.config.ts).
// A standard-part brief builds in code, so the main model is not called; observe calls the
// vision model when the harness has one (DASHSCOPE_API_KEY).
import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";

const repo = new URL("../../", import.meta.url);
const png = { name: "bolt-front.png", mimeType: "image/png", buffer: readFileSync(new URL("docs/images/gallery/arrangements.png", repo)) };
const webp = { name: "bolt-photo.webp", mimeType: "image/webp", buffer: readFileSync(new URL("web/public/library/fasteners--hex-bolt.webp", repo)) };

test("real harness: images with a brief are stored, observed and served; more are added in a later turn", async ({ page, request }) => {
  test.setTimeout(240_000); // with a vision model configured, observe calls it once per image
  await page.addInitScript(() => localStorage.setItem("gencad_lang", "en"));
  await page.goto("/");
  await page.locator("#brief").fill("M10x50 六角头螺栓 8.8 级");
  await page.locator(".composer [data-testid=image-input]").setInputFiles([png, webp]);
  await page.getByLabel("View: bolt-front.png").selectOption("front");
  await page.getByRole("button", { name: "Decompose" }).click();

  const wb = page.locator(".wb");
  await expect(wb).toHaveAttribute("data-phase", "done", { timeout: 150_000 });
  const thumbs = page.locator(".img-strip .img-thumb");
  await expect(thumbs).toHaveCount(2);
  await expect.poll(() => thumbs.locator("img").evaluateAll((imgs) => imgs.map((i) => (i as HTMLImageElement).naturalWidth > 0))).toEqual([true, true]);
  const id = new URL(page.url()).hash.split("/").pop()!;
  const state = await (await request.get(`/api/sessions/${id}`)).json();
  expect(state.images.map((i: { mime: string; role?: string }) => [i.mime, i.role ?? null])).toEqual([["image/png", "front"], ["image/webp", null]]);
  expect(state.transcript.slice(0, 3).map((t: { tool?: string; role: string }) => t.tool ?? t.role)).toEqual(["user", "observe", "observe"]);
  const served = await request.get(`/api/sessions/${id}/images/${state.images[1].id}`);
  expect(served.headers()["content-type"]).toBe("image/webp");
  expect(Buffer.compare(await served.body(), webp.buffer)).toBe(0);
  expect((await request.get(`/api/sessions/${id}/images/..%2F..%2Fsessions.db`)).status()).toBe(404);

  // A later turn without text: observe again and back to parametrize, without an agent run.
  await page.locator(".activity-bar").click();
  await page.locator(".activity [data-testid=image-input]").setInputFiles([{ ...png, name: "bolt-detail.png" }]);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(thumbs).toHaveCount(3);
  await expect(wb).toHaveAttribute("data-phase", "parametrize", { timeout: 90_000 });
  await expect(wb).toHaveAttribute("data-running", "false");
  await expect(page.locator(".log-tool", { hasText: "bolt-detail.png" })).toContainText("observe");
  await thumbs.nth(2).click();
  await expect(page.getByRole("dialog")).toHaveAccessibleName("bolt-detail.png");
});

test("revision ownership survives a CAD edit with required gaps", async ({ page, request }) => {
  await page.addInitScript(() => localStorage.setItem("gencad_lang", "en"));
  const session = await request.post("/api/sessions", { data: { prompt: "M10x50 六角头螺栓 8.8 级" } });
  const { id } = await session.json();
  const path = `/api/sessions/${id}`;
  await page.goto(`/#/s/${id}`);
  await expect(page.getByText("Preview · r1", { exact: true })).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".wb")).toHaveAttribute("data-running", "false", { timeout: 30_000 });
  const step = page.locator('[data-artifact="step"]');
  const original = await step.getAttribute("href");
  const edit = await request.post(`${path}/cad-edits`, { data: { baseRevision: "r1", author: "Designer", reason: "Replace bolt with undimensioned spacer", operations: [
    { op: "replace", collection: "parts", id: "iso_4017", value: { id: "iso_4017", kind: "custom", family: "block", name: "Spacer", params: [], interfaces: [] } },
  ] } });
  expect(edit.ok()).toBeTruthy();
  const revised = await edit.json();
  expect(revised.head).toBe("r2");
  expect(revised.gaps.some((g: { required: boolean }) => g.required)).toBe(true);
  await expect(page.locator(".wb-heading")).toContainText("r2");
  await expect(page.getByText("Preview · Historical build r1")).toBeVisible();
  await expect(page.locator(".viewer")).toHaveAttribute("data-model-state", "ready");
  await page.getByRole("tab").last().click();
  await expect(page.locator(".viewer-drawing img")).toBeVisible();
  await expect(page.locator(".checks-panel")).toContainText("Checks · Historical build r1");
  await expect(page.locator(".downloads-panel")).toContainText("Export · Historical build r1");
  await expect(step).toHaveAttribute("href", original!);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "STEP · Historical build r1" }).click();
  expect(await (await download).failure()).toBeNull();
});

test("a late cold-start GET cannot roll back the completed build received over SSE", async ({ page, request }) => {
  await page.addInitScript(() => localStorage.setItem("gencad_lang", "en"));
  const created = await request.post("/api/sessions", { data: { prompt: "M10x50 六角头螺栓 8.8 级" } });
  const { id } = await created.json();
  const path = `/api/sessions/${id}`;
  const early = await request.get(path);
  expect((await early.json()).build).toBeNull();
  let release!: () => void;
  const held = new Promise<void>(resolve => { release = resolve; });
  await page.route(path, async route => {
    await held;
    await route.fulfill({ response: early });
  });
  await page.goto(`/#/s/${id}`);
  await expect(page.locator('.wb[data-running="false"] .preview-owner')).toHaveText("Preview · r1");
  const received = page.waitForResponse(r => new URL(r.url()).pathname === path);
  release();
  await (await received).finished();
  await page.getByRole("tab").last().click();
  await expect(page.locator(".viewer-drawing img")).toBeVisible();
  await expect(page.locator(".preview-owner")).toHaveText("Preview · r1");
});

test("substitution decision preserves head until acceptance and never signs off", async ({ page, request }) => {
  await page.addInitScript(() => localStorage.setItem("gencad_lang", "en"));
  await page.goto("/");
  await page.locator("#brief").fill("GB/T 5782 M10x50 bolt");
  await page.getByRole("button", { name: "Decompose" }).click();
  for (const [rev, decision] of [["r1", "Reject proposal"], ["r2", "Accept and build"]] as const) {
    await page.getByRole("button", { name: /Propose substitution: ISO 4017/ }).click();
    await page.locator(".qdock-actions .btn-primary").click();
    const path = `/api/sessions/${new URL(page.url()).hash.split("/").pop()}`;
    await expect(page.getByRole("heading", { name: `Substitution proposal · ${rev}` })).toBeVisible();
    await expect(page.locator(".proposal dd")).toHaveText([/GB\/T 5782/, /ISO 4017/]);
    const state = async () => (await request.get(path)).json();
    expect(await state()).toMatchObject({ head: null, build: null, design: null });
    await page.getByRole("button", { name: decision }).click();
    if (decision === "Reject proposal") {
      await expect(page.getByText("r1 rejected. Design unchanged.")).toBeVisible();
      expect(await state()).toMatchObject({ head: null, build: null, design: null, revisions: [{ id: rev, status: "rejected" }] });
    } else {
      await expect(page.getByText("Preview · r2", { exact: true })).toBeVisible({ timeout: 30_000 });
      await expect(page.locator(".wb")).toHaveAttribute("data-running", "false", { timeout: 30_000 });
      await expect(page.getByText("Build not signed off")).toBeVisible();
      const built = await state();
      expect(built).toMatchObject({ head: rev, build: { revisionId: rev }, design: { parts: [{ standard: { standard: "ISO 4017" } }] } });
      expect(built.build.signOff).toBeUndefined();
      expect(built.approval).toBeUndefined();
    }
  }
});
