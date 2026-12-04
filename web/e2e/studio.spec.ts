import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 1280, height: 720 } });

test("a missing session offers a new brief", async ({ page }) => {
  await page.goto("/studio/?session=missing-session");
  await expect(page.getByRole("alert")).toContainText("Session not found");
  await page.getByText("Start a new brief").click();
  await expect(page.getByRole("heading", { name: "New design" })).toBeVisible();
});

test("a disconnected session polls and hides obsolete exports", async ({ page }) => {
  let rebuilt = false;
  await page.route("**/api/sessions/offline/events", route => route.abort());
  await page.route("**/api/sessions/offline", route => route.fulfill({ json: {
    phase: rebuilt ? "done" : "build", running: false, questions: [], gaps: [],
    build: { checks: [{ id: "fit", status: "fail" }], artifacts: { step: "/revised.step" } },
  } }));
  await page.goto("/studio/?session=offline");
  await expect(page.locator("footer")).toContainText("polling");
  await expect(page.getByText(/Ready to build/)).toBeVisible();
  await expect(page.getByRole("link", { name: "STEP" })).toHaveCount(0);
  rebuilt = true;
  await expect(page.getByRole("link", { name: "STEP" })).toHaveAttribute("href", "/revised.step", { timeout: 10_000 });
  await expect(page.locator("footer")).toContainText("1 failed");
});

test("the mock mounting block builds after both canvas answers", async ({ page, request }) => {
  test.skip(!!process.env.FORGESPEC_E2E_HARNESS_URL, "Uses the deterministic mock clarification sequence");
  await page.setViewportSize({ width: 1280, height: 1000 });
  const state = await (await request.post("/api/sessions", { data: { prompt: "100x60x20 mm mounting block with four M6 counterbores" } })).json();
  await page.goto(`/studio/?session=${state.id}`);
  await expect(page.locator("footer")).toContainText("clarify", { timeout: 20_000 });
  await expect(page.getByText("Starting controls…")).toHaveCount(0);
  await page.mouse.click(70, 650, { delay: 100 });
  await expect.poll(async () => {
    const session = await (await request.get(`/api/sessions/${state.id}`)).json();
    return [session.running, session.questions.length];
  }).toEqual([false, 1]);
  await page.mouse.click(105, 526, { delay: 100 });
  await expect(page.locator("footer")).toContainText("done", { timeout: 20_000 });
  await expect(page.getByRole("link", { name: "GLB", exact: true })).toBeVisible();
  // Parts & dimensions → Width → replace the mock's original 60 mm.
  await page.mouse.click(185, 330, { delay: 100 });
  await page.mouse.click(78, 687, { delay: 100 });
  await page.mouse.click(100, 722, { delay: 100 });
  for (const key of ["End", "Backspace", "Backspace", "7", "4"]) await page.keyboard.press(key, { delay: 60 });
  await page.mouse.click(82, 761, { delay: 100 });
  await expect.poll(async () => {
    const session = await (await request.get(`/api/sessions/${state.id}`)).json();
    return [session.phase, session.build?.bboxMm[1]];
  }, { timeout: 20_000 }).toEqual(["done", 74]);
});

test("a standard brief produces current CAD files after reload", async ({ page, request }) => {
  test.skip(!process.env.FORGESPEC_E2E_HARNESS_URL, "Requires real geometry and artifact storage");
  test.setTimeout(120_000);
  const response = await request.post("/api/sessions", { data: { prompt: "M10x50 六角头螺栓 8.8 级" } });
  expect(response.ok()).toBeTruthy();
  const { id } = await response.json();
  await page.goto(`/studio/?session=${id}`);
  await expect(page.locator("footer")).toContainText("done", { timeout: 90_000 });
  await page.reload();
  await expect(page.locator("footer")).toContainText("passed");
  await page.getByRole("tab", { name: /2D/ }).click();
  await expect.poll(() => page.locator(".viewer-drawing img").evaluate(el => (el as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  for (const [name, signature] of [["GLB", "glTF"], ["STEP", "ISO-10303-21"], ["DRAWING", "<svg"]]) {
    const href = await page.getByRole("link", { name, exact: true }).getAttribute("href");
    const file = await request.get(href!);
    expect(file.ok()).toBeTruthy();
    expect((await file.body()).subarray(0, 512).toString()).toContain(signature);
  }
});
