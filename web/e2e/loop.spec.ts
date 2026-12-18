import { expect, test } from "@playwright/test";
import type { SessionState } from "../../contract/api";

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
  const solidworks = page.getByRole("link", { name: "Open in SOLIDWORKS" });
  await expect(solidworks).toHaveAttribute("href", (await page.locator('a[data-artifact="step"]').getAttribute("href"))!);
  const download = page.waitForEvent("download");
  await solidworks.click();
  expect(await (await download).failure()).toBeNull();
  for (const key of ["step", "stl", "report"]) {
    const href = await page.locator(`a[data-artifact="${key}"]`).getAttribute("href");
    expect((await request.get(href!)).ok()).toBe(true);
  }
});

test("drawing review follows selection and keeps assembly failures visible", async ({ page, request }) => {
  await page.addInitScript(() => localStorage.setItem("forgespec_theme", "industrial"));
  const { sessions } = await (await request.get("/api/sessions")).json();
  const seed = sessions.find((s: SessionState) => s.phase === "done");
  const url = `/api/sessions/${seed.id}`;
  const state: SessionState = await (await request.get(url)).json();
  const [block, screw] = state.design!.parts;
  state.head = state.build!.revisionId = "r2";
  const at = new Date().toISOString();
  state.transcript = [
    { role: "tool", tool: "observe", text: "Drawing dimensions", at },
    { role: "user", text: "Recheck clearance", at },
    { role: "tool", tool: "check", text: "Initial clearance", at },
    { role: "tool", tool: "check", text: "Revised clearance", at },
  ];
  block.drawing = { code: "B-01", standard: false, requirements: [] };
  screw.drawing = { code: "S-02", standard: true, requirements: [] };
  state.build!.checks = [
    { id: "width", scope: "part", partId: block.id, status: "pass", message: "Width", readback: { target: "80±0.1", measured: "80", status: "pass" } },
    { id: "fit", scope: "assembly", status: "fail", message: "Fit", readback: { target: "Clearance", measured: "-0.2", status: "fail" } },
  ];
  await page.route(url, route => route.fulfill({ json: state }));
  await page.route(`${url}/events`, route => route.fulfill({ contentType: "text/event-stream", body: `data: ${JSON.stringify({ type: "state", state })}\n\n` }));
  await page.goto(`/#/s/${state.id}`);
  const review = page.locator(".drawing-review");
  await expect(page.locator(".execution-result")).toContainText("1 check failed");
  await expect(page.locator(".execution-history")).toHaveCount(2);
  await expect(page.getByText("Initial clearance")).toBeHidden();
  await page.getByText("2 check runs").click();
  await expect(page.getByText("Initial clearance")).toBeVisible();
  await expect(page.getByText("Revised clearance")).toBeVisible();
  await expect(page.getByText("Drawing dimensions")).toBeHidden();
  await expect(page.locator(".activity-input")).toBeVisible();
  await expect(review).toBeVisible();
  await page.getByRole("button", { name: "Expand preview" }).click();
  await expect(review).toBeHidden();
  await page.getByRole("button", { name: "Expand preview" }).click();
  await page.getByRole("button", { name: "Engineering results" }).click();
  await expect(page.locator(".wb-viewer")).toBeHidden();
  await page.getByRole("button", { name: "Engineering results" }).click();
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await expect(page.locator('.downloads-panel a[data-artifact="step"]')).toBeVisible();
  await page.getByRole("button", { name: "Checks", exact: true }).click();
  await expect(review).toContainText("80±0.1");
  await page.getByRole("button", { name: "Isolate selected part" }).click();
  await review.getByRole("button", { name: "Mark viewed" }).click();
  await review.getByRole("button", { name: "Next part" }).click();
  await expect(page.locator(".param-panel")).toContainText("S-02");
  await expect(review).not.toContainText("80±0.1");
  await expect(review).toContainText("Clearance");
  await expect(review).toContainText("1 / 2");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Next step" }).click();
  await expect(page.locator(".viewer-layers [role=status]")).toContainText("1/2");

  const composer = page.locator(".activity-input textarea");
  await composer.fill("Check the fit.");
  await composer.press("Shift+Enter");
  await composer.pressSequentially("Keep the bore.");
  await expect(composer).toHaveValue("Check the fit.\nKeep the bore.");
  await page.route(`${url}/messages`, route => route.fulfill({ status: 202, json: {} }));
  const sent = page.waitForRequest(`${url}/messages`);
  await composer.press("Enter");
  expect((await sent).postDataJSON()).toEqual({ text: "Check the fit.\nKeep the bore." });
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
  await themes.getByRole("radio", { name: /^Industrial/ }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "industrial");
  await expect(page.locator(".topbar")).toHaveCSS("background-color", "rgb(255, 255, 255)");
  await page.getByRole("button", { name: /^Appearance/ }).click();
  await themes.getByRole("radio", { name: /^Dark Industrial/ }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "industrial-dark");
  await expect(page.locator(".topbar")).toHaveCSS("background-color", "rgb(14, 14, 14)");
  expect(await page.evaluate(() => localStorage.getItem("gencad_theme"))).toBe("night");
});

test("clicking a part inside a subassembly selects it", async ({ page, request }) => {
  await page.addInitScript(() => localStorage.setItem("forgespec_theme", "industrial-dark"));
  const { sessions } = await (await request.get("/api/sessions")).json();
  const seed = sessions.find((s: SessionState) => s.phase === "done");
  const url = `/api/sessions/${seed.id}`;
  const state: SessionState = await (await request.get(url)).json();
  // The service names nested nodes "<sub>/<inner>"; "b/k" keeps the mock GLB's byte length.
  const design = state.design!;
  const block = design.assembly.instances.find((i) => i.id === "blk")!;
  design.assemblies = [{ id: "sub", name: "Subassembly", instances: [{ ...block, id: "k" }], mates: [] }];
  design.assembly.instances = [{ id: "b", assemblyId: "sub", qty: 1 }];
  design.assembly.mates = [];
  await page.route(url, (route) => route.fulfill({ json: state }));
  await page.route(`${url}/events`, (route) => route.fulfill({ contentType: "text/event-stream", body: `data: ${JSON.stringify({ type: "state", state })}\n\n` }));
  const glb = await (await request.get(state.build!.artifacts.glb!)).body();
  await page.route(`**${state.build!.artifacts.glb}`, (route) =>
    route.fulfill({ contentType: "model/gltf-binary", body: Buffer.from(glb.toString("latin1").replace('"name":"blk"', '"name":"b/k"'), "latin1") }));
  await page.goto(`/#/s/${state.id}`);
  const viewer = page.locator(".viewer");
  await expect(viewer).toHaveAttribute("data-model-state", "ready");
  await page.keyboard.press("Escape");
  await expect(viewer).not.toHaveAttribute("data-selected", "b/k");
  await expect(async () => {
    await page.locator(".viewer-canvas").click();
    await expect(viewer).toHaveAttribute("data-selected", "b/k", { timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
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
