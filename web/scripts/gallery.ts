// Screenshots each session in a gallery manifest (harness/scripts/gallery.ts) in the real workbench
// viewer and composes one contact sheet per category with ImageMagick (8-bit PNG, small enough for the README).
// Usage: node scripts/gallery.ts <manifest.json> <out dir> [workbench url]
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { chromium } from "@playwright/test";

interface Item { category: string; title: string; slug: string; label: string; sessionId: string; ok: boolean; tilt?: number; cropPercent?: number }

const [manifestPath, outArg, base = "http://127.0.0.1:5199"] = process.argv.slice(2);
// GALLERY_ONLY=couplings,gears re-renders just those sheets.
const only = process.env.GALLERY_ONLY?.split(",");
const items: Item[] = JSON.parse(readFileSync(manifestPath, "utf8")).filter((i: Item) => !only || only.includes(i.category));
const out = resolve(outArg);
const tiles = mkdtempSync(join(tmpdir(), "gallery-tiles-"));
mkdirSync(out, { recursive: true });

const browser = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const page = await browser.newPage({ viewport: { width: 1120, height: 800 }, deviceScaleFactor: 1 });
await page.addInitScript(() => {
  localStorage.setItem("gencad_lang", "en");
  localStorage.setItem("gencad_theme", "night");
});
for (const it of items.filter((i) => i.ok)) {
  await page.goto(`${base}/#/s/${encodeURIComponent(it.sessionId)}`);
  const viewer = page.locator(".viewer");
  await viewer.and(page.locator('[data-model-state="ready"]')).waitFor({ timeout: 60_000 });
  // Presentation only: only the viewer shows, filling the page without the 3D/2D tabs, so tiles share one aspect.
  await page.addStyleTag({ content: "body *{visibility:hidden!important}.viewer,.viewer *{visibility:visible!important}" +
    ".viewer{position:fixed!important;inset:0!important;z-index:999;--inset-l:0px!important;--inset-r:0px!important;--inset-b:0px!important;--viewer-fill:var(--viewer-bg)!important}.viewer-mode{display:none!important}" });
  await page.keyboard.press("Escape"); // whole assembly selected: no part dimmed
  await page.waitForTimeout(2000); // <Bounds observe> refits after the resize
  if (it.tilt) {
    // Tall parts (e.g. multi-row bearings) hide their insides from the default eye height: drag the
    // orbit camera up so the view looks down into the bore.
    const box = (await page.locator(".viewer-canvas").boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2 + it.tilt, { steps: 8 });
    await page.mouse.up();
    await page.waitForTimeout(1200);
  }
  const tile = join(tiles, `${it.category}--${it.slug}.png`);
  await viewer.screenshot({ path: tile });
  if (it.cropPercent) execFileSync("magick", ["mogrify", "-gravity", "center", "-crop", `${it.cropPercent}%x${it.cropPercent}%+0+0`, "+repage", tile]);
  console.log(`shot ${it.category}/${it.slug}`);
}
await browser.close();

for (const category of [...new Set(items.map((i) => i.category))]) {
  const group = items.filter((i) => i.category === category && i.ok);
  const args = group.flatMap((i) => ["-label", i.label, join(tiles, `${i.category}--${i.slug}.png`)]);
  execFileSync("magick", ["montage", ...args, "-tile", `${Math.min(4, group.length)}x`, "-geometry", "420x300+6+6",
    "-background", "#0b0f1a", "-fill", "#e2e8f0", "-font", "DejaVu-Sans", "-pointsize", "17",
    "-title", group[0].title, "-strip", "-colors", "256", `PNG8:${join(out, `${category}.png`)}`]);
  console.log(`sheet ${category}.png (${group.length})`);
}
