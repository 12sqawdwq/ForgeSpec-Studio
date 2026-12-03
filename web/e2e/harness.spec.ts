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
