// REST + SSE routes from contract/api.ts.
import { Hono, type Context } from "hono";
import { bodyLimit } from "hono/body-limit";
import { HTTPException } from "hono/http-exception";
import { streamSSE } from "hono/streaming";
import { MAX_IMAGE_BYTES, MAX_IMAGES_PER_SESSION, type SessionEvent } from "../../contract/api.ts";
import { createHarness, HarnessError } from "./core/harness.ts";
import type { Deps, DesignSession } from "./core/loop.ts";
import { StaleRevision } from "./core/revisions.ts";
export { imagesOnlyPrompt } from "./core/harness.ts";

const ARTIFACT = /^([A-Za-z0-9_-]+)\.(glb|step|stl|report\.json|drawing\.svg)$/;
// Every image at the size limit, base64-encoded, plus room for the rest of the body.
const IMAGE_BODY_LIMIT = Math.ceil((MAX_IMAGES_PER_SESSION * MAX_IMAGE_BYTES * 4) / 3) + 1024 * 1024;
const GEOMETRY_FILE: Record<string, string> = { glb: "model.glb", step: "model.step", stl: "model.stl", "report.json": "report.json", "drawing.svg": "drawing.svg" };

const body = (c: Context) => c.req.json().catch(() => ({}));

export function createApp(deps: Deps) {
  const sessions = new Map<string, DesignSession>();
  const harness = createHarness(deps, sessions);
  const app = new Hono();
  app.onError((err, c) => {
    if (err instanceof StaleRevision) return c.json({ error: err.message }, 409);
    if (err instanceof HarnessError) return c.json(err.details, err.status);
    if (err instanceof HTTPException) return err.getResponse();
    console.error(err);
    return c.text("Internal Server Error", 500);
  });

  const describe = (m: Deps["model"]) => ({ name: m.name, toolCalling: m.toolCalling, vision: m.model.input.includes("image"), contextWindow: m.model.contextWindow });
  app.get("/api/health", (c) => c.json({ ok: true, model: deps.model.name, roles: {
    design: describe(deps.model), reviewer: describe(deps.reviewer ?? deps.model), vision: deps.vision?.registered ? describe(deps.vision.registered) : deps.vision ? { name: deps.vision.model } : null,
  } }));

  const imageBodyLimit = bodyLimit({
    maxSize: IMAGE_BODY_LIMIT,
    onError: (c) => c.json({ error: `request body larger than ${IMAGE_BODY_LIMIT} bytes` }, 413),
  });

  app.post("/api/sessions", imageBodyLimit, async (c) => {
    return c.json(harness.createSession(await body(c)));
  });

  app.get("/api/sessions", (c) => c.json({ sessions: harness.listSessions() }));

  app.get("/api/sessions/:id", (c) => c.json(harness.getSession(c.req.param("id"))));

  app.get("/api/sessions/:id/comments", c => c.json({ comments: harness.comments(c.req.param("id")) }));
  app.post("/api/sessions/:id/comments", async c => c.json(harness.addComment(c.req.param("id"), await body(c)), 201));
  app.post("/api/sessions/:id/comments/:cid/reply", async c => c.json(harness.replyComment(c.req.param("id"), c.req.param("cid"), await body(c))));
  app.post("/api/sessions/:id/comments/:cid/resolve", async c => c.json(harness.resolveComment(c.req.param("id"), c.req.param("cid"), await body(c))));

  app.post("/api/sessions/:id/review", async c => c.json(harness.review(c.req.param("id"), await body(c))));

  app.get("/api/sessions/:id/revisions", c => c.json(harness.revisions(c.req.param("id"))));
  app.post('/api/sessions/:id/lock_set', async c => c.json(harness.lockSet(c.req.param('id'), await body(c))));
  app.post('/api/sessions/:id/cad-edits', async c => c.json(await harness.cadEdit(c.req.param('id'), await body(c))));
  app.post('/api/sessions/:id/approve', async c => {
    const request = await body(c);
    return c.json(harness.approve(c.req.param('id'), request?.author, request?.baseRevision));
  });
  for (const decision of ['accept','reject'] as const) {
    app.post(`/api/sessions/:id/proposals/:rev/${decision}`, async c => c.json(await harness.decide(c.req.param('id'), c.req.param('rev'), (await body(c))?.author, decision === 'accept')));
  }
  app.get("/api/sessions/:id/revisions/:rev", c => c.json(harness.revision(c.req.param("id"), c.req.param("rev"))));
  app.get("/api/sessions/:id/diff", c => c.json(harness.diff(c.req.param("id"), c.req.query("from"), c.req.query("to"))));
  app.post("/api/sessions/:id/undo", async c => {
    const raw = await c.req.text();
    let request;
    try {
      request = raw ? JSON.parse(raw) : {};
    } catch {
      throw new HarnessError(400, { error: "invalid undo request" });
    }
    if (!request || typeof request !== "object" || Array.isArray(request) || (request.baseRevision !== undefined && typeof request.baseRevision !== "string"))
      throw new HarnessError(400, { error: "expected { baseRevision?: string }" });
    return c.json(harness.undo(c.req.param("id"), request.baseRevision));
  });

  app.post("/api/sessions/:id/answers", async (c) => {
    await harness.answer(c.req.param("id"), await body(c));
    return c.body(null, 202);
  });

  app.post("/api/sessions/:id/messages", async (c) => {
    const request = await body(c);
    harness.message(c.req.param("id"), request?.text, { comments: request?.comments, redecompose: request?.redecompose === true });
    return c.body(null, 202);
  });

  app.post("/api/sessions/:id/images", imageBodyLimit, async (c) => {
    harness.addImages(c.req.param("id"), await body(c));
    return c.body(null, 202);
  });

  app.get("/api/sessions/:id/images/:imageId", (c) => {
    const id = c.req.param("id");
    const file = harness.imageFile(id, c.req.param("imageId"));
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
    await harness.setParam(c.req.param("id"), await body(c));
    return c.body(null, 202);
  });

  app.post("/api/sessions/:id/build", async (c) => {
    await harness.build(c.req.param("id"), (await body(c))?.acceptance);
    return c.body(null, 202);
  });

  app.get("/api/sessions/:id/artifacts/:file", async (c) => {
    const id = c.req.param("id");
    const m = c.req.param("file").match(ARTIFACT);
    const artifact = m && await harness.artifact(id, m[1], GEOMETRY_FILE[m[2]]);
    if (!artifact) return c.json({ error: "not found" }, 404);
    const { res, checks } = artifact;
    if (m[2] === "report.json") {
      const report = await res.json();
      return c.json({ ...report, checks: checks ?? report.checks }, 200, { "cache-control": "private, no-store" });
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
    const id = c.req.param("id");
    const state = harness.getSession(id);
    return streamSSE(c, async (stream) => {
      const queue: SessionEvent[] = [{ type: "state", state }];
      let wake: (() => void) | undefined;
      const off = harness.subscribe(id, (e) => {
        queue.push(e);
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

  return { app, sessions, idle: harness.idle };
}
