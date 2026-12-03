// REST + SSE routes from contract/api.ts.
import { randomUUID } from "node:crypto";
import { Hono } from "hono";
import { bodyLimit } from "hono/body-limit";
import { streamSSE } from "hono/streaming";
import { type AcceptanceRequest, checkImageUploads, MAX_IMAGE_BYTES, MAX_IMAGES_PER_SESSION, type SessionEvent } from "../../contract/api.ts";
import { parseStandardBrief } from "./fastpath.ts";
import { type Deps, DesignSession, newInternal, newState } from "./loop.ts";

const ARTIFACT = /^([A-Za-z0-9_-]+)\.(glb|step|stl|report\.json|drawing\.svg)$/;
// Every image at the size limit, base64-encoded, plus room for the rest of the body.
const IMAGE_BODY_LIMIT = Math.ceil((MAX_IMAGES_PER_SESSION * MAX_IMAGE_BYTES * 4) / 3) + 1024 * 1024;
const GEOMETRY_FILE: Record<string, string> = { glb: "model.glb", step: "model.step", stl: "model.stl", "report.json": "report.json", "drawing.svg": "drawing.svg" };

const pendingObservation = (s: DesignSession) => s.state.images.some((i) => !i.observation);
const observationConflict = { error: "all images must be observed before continuing the design" };

export const imagesOnlyPrompt = (n: number) => `按附图（${n} 张）反求这个零件`;

const acceptanceError = "acceptance must be { caseId: string; probes: { requirementId: string; measure: object }[] }";
/** undefined when absent, null when malformed. Probes carry what to measure, never expected values. */
function acceptanceRequest(v: unknown): AcceptanceRequest | undefined | null {
  if (v === undefined) return undefined;
  const a = v as AcceptanceRequest;
  const ok = typeof a?.caseId === "string" && a.caseId.length > 0 && Array.isArray(a.probes) &&
    a.probes.every((p) => typeof p?.requirementId === "string" && p.measure !== null && typeof p.measure === "object" && !("expected" in p));
  return ok ? { caseId: a.caseId, probes: a.probes.map(({ requirementId, measure }) => ({ requirementId, measure })) } : null;
}

export function createApp(deps: Deps) {
  const sessions = new Map<string, DesignSession>();
  const background = new Set<Promise<unknown>>();
  const track = (p: Promise<unknown>) => {
    const t = p.catch((err) => console.error("session run failed:", err)).finally(() => background.delete(t));
    background.add(t);
  };

  const get = (id: string): DesignSession | undefined => {
    let s = sessions.get(id);
    if (!s) {
      const row = deps.store.load(id);
      if (!row) return undefined;
      s = new DesignSession(deps, row.state, row.internal, row.messages);
      sessions.set(id, s);
    }
    return s;
  };

  async function start(s: DesignSession) {
    const images = s.state.images;
    if (images.length) {
      s.log({ role: "user", text: s.state.prompt, images: images.map((i) => i.id) });
      await s.observe(images);
      s.setPhase("decompose");
    }
    const spec = parseStandardBrief(s.state.prompt);
    if (spec) {
      const a = await deps.geo.analyze(spec);
      if (a.ready) {
        if (!images.length) s.state.transcript.push({ role: "user", text: s.state.prompt, at: new Date().toISOString() });
        s.state.transcript.push({ role: "tool", tool: "lookup_standard", text: `lookup_standard: ${a.design.parts[0].standard?.standard} ${a.design.parts[0].standard?.designation} from the standards table (no agent run)`, at: new Date().toISOString() });
        s.applyAnalysis(a);
        await s.buildNow("standard-part brief: built in code without the agent");
        const failed = s.state.build?.checks.filter((c) => c.status === "fail").length ?? 0;
        const p = a.design.parts[0];
        s.state.running = false;
        s.state.transcript.push({ role: "assistant", text: `已按 ${p.standard?.standard} 生成 ${p.standard?.designation}（${Object.entries(p.standard?.attributes ?? {}).map(([k, v]) => `${k} ${v}`).join("，")}），尺寸全部取自标准表；${failed ? `${failed} 项检查未通过` : "检查全部通过"}。`, at: new Date().toISOString() });
        s.save();
        s.emitState();
        return;
      }
    }
    await s.run(s.state.prompt, { log: !images.length });
  }

  const app = new Hono();

  app.get("/api/health", (c) => c.json({ ok: true, model: deps.model.name }));

  const imageBodyLimit = bodyLimit({
    maxSize: IMAGE_BODY_LIMIT,
    onError: (c) => c.json({ error: `request body larger than ${IMAGE_BODY_LIMIT} bytes` }, 413),
  });

  app.post("/api/sessions", imageBodyLimit, async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const acceptance = acceptanceRequest(body?.acceptance);
    if (acceptance === null) return c.json({ error: acceptanceError }, 400);
    const checked = checkImageUploads(body?.images);
    if (!checked.ok) return c.json({ error: checked.error, image: checked.image }, checked.status);
    // A session may start from images alone; the brief then asks for the part they show.
    const prompt = String(body?.prompt ?? "").trim() || (checked.images.length ? imagesOnlyPrompt(checked.images.length) : "");
    if (!prompt) return c.json({ error: "prompt or images are required" }, 400);
    const s = new DesignSession(deps, newState(randomUUID(), prompt, deps.model.name), { ...newInternal(), ...(acceptance ? { acceptance } : {}) });
    s.state.images = deps.store.addImages(s.state.id, checked.images);
    sessions.set(s.state.id, s);
    s.state.running = true;
    s.save();
    track(
      start(s).catch((err) => {
        Object.assign(s.state, { phase: "error", running: false, error: err instanceof Error ? err.message : String(err) });
        s.save();
        s.emitState();
      }),
    );
    return c.json(s.state);
  });

  app.get("/api/sessions", (c) => c.json({ sessions: deps.store.list() }));

  app.get("/api/sessions/:id", (c) => {
    const s = get(c.req.param("id"));
    return s ? c.json(s.state) : c.json({ error: "not found" }, 404);
  });

  app.post("/api/sessions/:id/answers", async (c) => {
    const s = get(c.req.param("id"));
    if (!s) return c.json({ error: "not found" }, 404);
    if (s.state.running) return c.json({ error: "session is running" }, 409);
    const body = await c.req.json().catch(() => ({}));
    if (pendingObservation(s)) return c.json(observationConflict, 409);
    track(s.answer(Array.isArray(body?.answers) ? body.answers : [], Boolean(body?.acceptRecommended)));
    return c.body(null, 202);
  });

  app.post("/api/sessions/:id/messages", async (c) => {
    const s = get(c.req.param("id"));
    if (!s) return c.json({ error: "not found" }, 404);
    const text = String((await c.req.json().catch(() => ({})))?.text ?? "").trim();
    if (pendingObservation(s)) return c.json(observationConflict, 409);
    if (!text) return c.json({ error: "text is required" }, 400);
    track(s.message(text));
    return c.body(null, 202);
  });

  app.post("/api/sessions/:id/images", imageBodyLimit, async (c) => {
    const s = get(c.req.param("id"));
    if (!s) return c.json({ error: "not found" }, 404);
    const body = await c.req.json().catch(() => ({}));
    if (s.state.running) return c.json({ error: "session is running" }, 409);
    const checked = checkImageUploads(body?.images, s.state.images.length);
    if (!checked.ok) return c.json({ error: checked.error, image: checked.image }, checked.status);
    if (!checked.images.length) return c.json({ error: "images is required" }, 400);
    track(s.addImages(checked.images, String(body?.text ?? "").trim()));
    return c.body(null, 202);
  });

  app.get("/api/sessions/:id/images/:imageId", (c) => {
    const id = c.req.param("id");
    const file = get(id) && deps.store.imageFile(id, c.req.param("imageId"));
    if (!file) return c.json({ error: "not found" }, 404);
    return new Response(new Uint8Array(file.data), {
      headers: {
        "content-type": file.ref.mime,
        "content-length": String(file.data.length),
        "x-content-type-options": "nosniff",
        "content-disposition": `inline; filename*=UTF-8''${encodeURIComponent(file.ref.name)}`,
        "cache-control": "private, max-age=31536000, immutable",
      },
    });
  });

  app.post("/api/sessions/:id/params", async (c) => {
    const s = get(c.req.param("id"));
    if (!s) return c.json({ error: "not found" }, 404);
    const body = await c.req.json().catch(() => ({}));
    if (pendingObservation(s)) return c.json(observationConflict, 409);
    if (!body?.partId || !body?.name || body?.value === undefined) return c.json({ error: "partId, name and value are required" }, 400);
    const errors = await s.setParam(String(body.partId), String(body.name), body.value);
    return errors.length ? c.json({ error: errors.join("; ") }, 400) : c.body(null, 202);
  });

  app.post("/api/sessions/:id/build", async (c) => {
    const s = get(c.req.param("id"));
    if (!s) return c.json({ error: "not found" }, 404);
    if (pendingObservation(s)) return c.json(observationConflict, 409);
    if (s.state.running) return c.json({ error: "session is running" }, 409);
    if (!s.state.design) return c.json({ gaps: [], error: "no design yet" }, 409);
    const acceptance = acceptanceRequest((await c.req.json().catch(() => ({})))?.acceptance);
    if (acceptance === null) return c.json({ error: acceptanceError }, 400);
    if (acceptance) s.internal.acceptance = acceptance;
    await s.reanalyze();
    const gaps = s.state.gaps.filter((g) => g.required);
    if (gaps.length) return c.json({ gaps }, 409);
    track(s.buildNow());
    return c.body(null, 202);
  });

  app.get("/api/sessions/:id/artifacts/:file", async (c) => {
    const id = c.req.param("id");
    const m = c.req.param("file").match(ARTIFACT);
    if (!m || deps.store.buildSession(m[1]) !== id) return c.json({ error: "not found" }, 404);
    const res = await deps.geo.file(m[1], GEOMETRY_FILE[m[2]]);
    if (!res.ok) return c.json({ error: "not found" }, 404);
    if (m[2] === "report.json") {
      const report = await res.json();
      return c.json({ ...report, checks: deps.store.reviewedChecks(m[1]) ?? report.checks }, 200, { "cache-control": "private, no-store" });
    }
    return new Response(res.body, {
      headers: {
        "content-type": res.headers.get("content-type") ?? "application/octet-stream",
        "content-disposition": `inline; filename="${c.req.param("file")}"`,
        "cache-control": "private, max-age=31536000, immutable",
      },
    });
  });

  app.get("/api/sessions/:id/events", (c) => {
    const s = get(c.req.param("id"));
    if (!s) return c.json({ error: "not found" }, 404);
    return streamSSE(c, async (stream) => {
      const queue: SessionEvent[] = [{ type: "state", state: s.state }];
      let wake: (() => void) | undefined;
      const off = s.subscribe((e) => {
        queue.push(e.type === "state" ? { type: "state", state: structuredClone(e.state) } : e);
        wake?.();
      });
      stream.onAbort(() => {
        off();
        wake?.();
      });
      while (!stream.aborted) {
        while (queue.length) await stream.writeSSE({ data: JSON.stringify(queue.shift()) });
        await new Promise<void>((r) => {
          wake = r;
          setTimeout(r, 15000);
        });
        if (!queue.length && !stream.aborted) await stream.writeSSE({ event: "ping", data: "{}" });
      }
      off();
    });
  });

  return { app, sessions, idle: () => Promise.all([...background]) };
}
