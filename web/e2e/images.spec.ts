import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { MAX_IMAGE_BYTES } from "../../contract/api.ts";

const repo = new URL("../../", import.meta.url);
const png = { name: "front.png", mimeType: "image/png", buffer: readFileSync(new URL("docs/images/gallery/arrangements.png", repo)) };
const webp = { name: "shaft.webp", mimeType: "image/webp", buffer: readFileSync(new URL("web/public/library/structural--shaft.webp", repo)) };

/** A real JPEG drawn by the browser, so the thumbnail has something to decode. */
async function jpeg(page: Page, name: string) {
  const b64 = await page.evaluate(() => {
    const c = document.createElement("canvas");
    c.width = 64;
    c.height = 48;
    const g = c.getContext("2d")!;
    g.fillStyle = "#3a6ea5";
    g.fillRect(0, 0, 64, 48);
    return c.toDataURL("image/jpeg").split(",")[1];
  });
  return { name, mimeType: "image/jpeg", buffer: Buffer.from(b64, "base64") };
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem("gencad_lang", "en");
    localStorage.setItem("gencad_theme", "night");
  });
});

test("images: pick with roles and errors -> strip and full view -> add more in the follow-up box", async ({ page, request }) => {
  await page.goto("/");
  await page.locator("#brief").fill("Reverse-survey this bracket, 100x60x20mm block with four M6 counterbores");
  const picker = page.locator(".composer [data-testid=image-input]");

  // Wrong type, too large and too many are refused in the browser, with one line each.
  const gif = { name: "anim.gif", mimeType: "image/gif", buffer: Buffer.from("GIF89a" + "\0".repeat(64)) };
  const huge = { name: "huge.png", mimeType: "image/png", buffer: Buffer.alloc(MAX_IMAGE_BYTES + 1) };
  png.buffer.copy(huge.buffer, 0, 0, 8);
  await picker.setInputFiles([gif, huge, png]);
  await expect(page.locator(".composer .img-errors li")).toHaveText(["anim.gif: not a PNG, JPEG or WebP image", `huge.png: larger than ${MAX_IMAGE_BYTES / 1024 ** 2} MB`]);
  await expect(page.locator(".composer .img-draft")).toHaveCount(1);
  await picker.setInputFiles(Array.from({ length: 8 }, (_, i) => ({ ...webp, name: `${i}.webp` })));
  await expect(page.locator(".composer .img-errors")).toHaveText("At most 8 images per session; 1 not added");
  await expect(page.locator(".composer .img-draft")).toHaveCount(8);
  for (let i = 6; i >= 0; i--) await page.getByRole("button", { name: `Remove ${i}.webp`, exact: true }).click();
  await expect(page.locator(".composer .img-draft")).toHaveCount(1);

  // A pasted image joins the picked one.
  const side = await jpeg(page, "side.jpg");
  await page.locator("#brief").evaluate((el, b64) => {
    const dt = new DataTransfer();
    dt.items.add(new File([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], "side.jpg", { type: "image/jpeg" }));
    el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
  }, side.buffer.toString("base64"));
  await expect(page.locator(".composer .img-draft")).toHaveCount(2);
  await page.getByLabel("View: front.png").selectOption("front");
  await page.getByLabel("View: side.jpg").selectOption("side");
  await page.getByRole("button", { name: "Decompose" }).click();

  // Workbench: strip with roles, served bytes decode, observe ran before decompose.
  const wb = page.locator(".wb");
  await expect(wb).toHaveAttribute("data-phase", "clarify", { timeout: 15_000 });
  const thumbs = page.locator(".img-strip .img-thumb");
  await expect(thumbs).toHaveCount(2);
  await expect(page.locator(".img-strip .img-role-tag")).toHaveText(["Front", "Side"]);
  await expect.poll(() => thumbs.locator("img").evaluateAll((imgs) => imgs.map((i) => (i as HTMLImageElement).naturalWidth > 0))).toEqual([true, true]);
  await expect(page.locator('[data-step="observe"]')).toHaveClass(/step-done/);
  const id = new URL(page.url()).hash.split("/").pop()!;
  const state = await (await request.get(`/api/sessions/${id}`)).json();
  expect(state.images.map((i: { name: string; mime: string; role: string }) => [i.name, i.mime, i.role])).toEqual([["front.png", "image/png", "front"], ["side.jpg", "image/jpeg", "side"]]);
  const served = await request.get(`/api/sessions/${id}/images/${state.images[0].id}`);
  expect(served.headers()["content-type"]).toBe("image/png");
  expect(Buffer.compare(await served.body(), png.buffer)).toBe(0);
  expect(state.transcript.slice(0, 2).map((t: { role: string; tool?: string }) => t.tool ?? t.role)).toEqual(["user", "observe"]);

  // Full view: opens on click, steps with the arrow keys, closes with Escape.
  await thumbs.nth(0).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toHaveAccessibleName("front.png");
  await page.keyboard.press("ArrowRight");
  await expect(dialog).toHaveAccessibleName("side.jpg");
  await expect(dialog.locator("figcaption")).toContainText("2 / 2");
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);

  // Follow-up box: an image and a note go through the add-images endpoint, then observe again.
  await page.locator(".activity-bar").click();
  await page.locator(".activity").evaluate((el, b64) => {
    const dt = new DataTransfer();
    dt.items.add(new File([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], "shaft.webp", { type: "image/webp" }));
    el.dispatchEvent(new DragEvent("drop", { dataTransfer: dt, bubbles: true, cancelable: true }));
  }, webp.buffer.toString("base64"));
  await page.getByLabel("View: shaft.webp").selectOption("top");
  await page.getByPlaceholder("Add a note for the agent…").fill("Top view attached");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(thumbs).toHaveCount(3);
  await expect(wb).toHaveAttribute("data-phase", "parametrize");
  await expect(wb).toHaveAttribute("data-running", "false");
  await expect(page.locator(".activity .img-draft")).toHaveCount(0);
  const entry = page.locator(".log-user", { hasText: "Top view attached" });
  await expect(entry.locator(".log-thumb")).toHaveCount(1);
  await expect(page.locator(".log-tool", { hasText: "shaft.webp (top)" })).toContainText("observe");
  await entry.locator(".log-thumb").click();
  await expect(dialog).toHaveAccessibleName("shaft.webp");
});

test("image endpoints reject what the contract does not allow", async ({ request }) => {
  const img = (name: string, mime: string, buffer: Buffer) => ({ name, mime, data: buffer.toString("base64") });
  const bad = await request.post("/api/sessions", { data: { prompt: "block", images: [img("x.png", "image/png", webp.buffer)] } });
  expect(bad.status()).toBe(415);
  expect((await bad.json()).error).toBe("x.png: declared image/png but the content is image/webp");
  const created = await (await request.post("/api/sessions", { data: { prompt: "block 100x60x20mm", images: [img("a.webp", "image/webp", webp.buffer)] } })).json();
  expect(created.images).toHaveLength(1);
  expect((await request.get(`/api/sessions/${created.id}/images/nope`)).status()).toBe(404);
  await expect.poll(async () => { const s = await (await request.get(`/api/sessions/${created.id}`)).json(); return `${s.phase}:${s.running}`; }, { timeout: 15_000 }).toBe("clarify:false");
  const many = await request.post(`/api/sessions/${created.id}/images`, { data: { images: Array.from({ length: 8 }, (_, i) => img(`${i}.webp`, "image/webp", webp.buffer)) } });
  expect(many.status()).toBe(400);
});
