import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem("gencad_lang", "en");
  });
});

test("brief -> questions -> answers -> build -> checks -> GLB", async ({ page, request }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Counterbored block/ }).click();
  await page.getByRole("button", { name: "Decompose" }).click();

  // Clarify: two open questions, build blocked by required gaps.
  await expect(page.getByRole("heading", { name: "Open questions" })).toBeVisible({ timeout: 15_000 });
  await expect(page.locator(".qcard")).toHaveCount(2);
  await expect(page.locator(".opt-rec")).toHaveText([/10 mm/, /Steel tapped hole → M6×20/]);
  await expect(page.getByRole("button", { name: /^(Build|Running)$/ })).toBeDisabled();
  await expect(page.locator('tr[data-param="edge_distance_mm"] [data-source="missing"]')).toBeVisible();

  // Answer one question explicitly and accept the recommendation for the other.
  await page.getByRole("button", { name: "12 mm" }).click();
  await page.getByRole("button", { name: "Accept all recommended" }).click();

  const wb = page.locator(".wb");
  await expect(wb).toHaveAttribute("data-phase", "done", { timeout: 20_000 });
  await expect(page.locator(".qcard")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Rebuild" })).toBeEnabled();

  // The explicit answer wins over the recommendation, and its source becomes "user".
  const edge = page.locator('tr[data-param="edge_distance_mm"]');
  await expect(edge.locator(".pval")).toHaveText("12mm");
  await expect(edge.locator("[data-source]")).toHaveAttribute("data-source", "user");

  // Checks: pass and warn rows, no failures for the recommended screw.
  await expect(page.locator('.ck-count[data-status="pass"]')).toContainText(/\d+/);
  await expect(page.locator('.ck[data-status="warn"]')).toHaveCount(1);
  await expect(page.locator('.ck[data-status="fail"]')).toHaveCount(0);

  // The viewer loads the GLB, and tree selection drives the viewer and parameter table.
  const viewer = page.locator("[data-model-state]");
  await expect(viewer).toHaveAttribute("data-model-state", "ready", { timeout: 15_000 });
  await page.locator('[data-instance="scr"]').click();
  await expect(viewer).toHaveAttribute("data-selected", "scr");
  await expect(page.locator(".param-panel h3")).toHaveText("Socket head cap screw");
  await expect(page.locator(".param-panel")).toContainText("ISO 4762 M6x20");

  // Artifacts: the GLB follows the mesh-naming convention from the contract.
  const glbHref = await page.locator('a[data-artifact="glb"]').getAttribute("href");
  expect(glbHref).toBeTruthy();
  const glb = await (await request.get(glbHref!)).body();
  expect(glb.subarray(0, 4).toString("ascii")).toBe("glTF");
  const jsonLen = glb.readUInt32LE(12);
  const gltf = JSON.parse(glb.subarray(20, 20 + jsonLen).toString("utf8"));
  const names = gltf.nodes.map((n: { name: string }) => n.name);
  expect(names).toEqual(expect.arrayContaining(["blk", "scr#1", "scr#2", "scr#3", "scr#4"]));
  for (const key of ["step", "stl", "report"]) {
    const href = await page.locator(`a[data-artifact="${key}"]`).getAttribute("href");
    expect((await request.get(href!)).ok()).toBe(true);
  }
});

test("manual build is rejected while required gaps remain", async ({ page, request }) => {
  const created = await (await request.post("/api/sessions", { data: { prompt: "生成一个 100x60x20mm 安装块，四角 M6 沉孔" } })).json();
  await page.goto(`/#/s/${created.id}`);
  await expect(page.locator(".wb")).toHaveAttribute("data-phase", "clarify", { timeout: 15_000 });
  const res = await request.post(`/api/sessions/${created.id}/build`);
  expect(res.status()).toBe(409);
  expect((await res.json()).gaps.map((g: { id: string }) => g.id).sort()).toEqual(["g-edge", "g-len"]);
});

test("theme switcher persists the look and mirrors day/night for the legacy UI", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  const themes = page.getByRole("radiogroup", { name: "Theme" });
  await page.getByRole("button", { name: /^Appearance/ }).click();
  await expect(themes.getByRole("radio", { checked: true })).toHaveAccessibleName(/^Night/);
  await themes.getByRole("radio", { name: /^Cobalt/ }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "cobalt");
  expect(await page.evaluate(() => localStorage.getItem("gencad_theme"))).toBe("day");
  await page.reload();
  await page.getByRole("button", { name: /^Appearance/ }).click();
  await expect(themes.getByRole("radio", { checked: true })).toHaveAccessibleName(/^Cobalt/);
});

test("example library filters by category and fills the brief; history opens in a drawer", async ({ page, request }) => {
  await request.post("/api/sessions", { data: { prompt: "Mounting plate for the history drawer" } });
  await page.goto("/");
  const cards = page.locator(".lib-card");
  const all = await cards.count();
  await page.getByRole("button", { name: "Bearings", exact: true }).click();
  await expect(cards).toHaveCount(3);
  expect(all).toBeGreaterThan(3);
  await page.getByRole("button", { name: /Thrust ball bearing/ }).click();
  await expect(page.locator("#brief")).toHaveValue("GB/T 301 51208 thrust ball bearing");

  await page.getByRole("button", { name: /^Recent sessions/ }).first().click();
  const drawer = page.getByRole("complementary", { name: "Recent sessions" });
  await expect(drawer.getByRole("link", { name: /Mounting plate for the history drawer/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(drawer).not.toHaveClass(/is-open/);
});
