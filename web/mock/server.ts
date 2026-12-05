// Vite middleware that implements contract/api.ts in memory, including SSE.
// Enabled by default in `pnpm dev`; set FORGESPEC_MOCK=0 to proxy /api to the real harness.
import type { IncomingMessage, ServerResponse } from "node:http";
import type { Connect, Plugin } from "vite";
import { checkImageUploads, type CheckedImage, type ImageRef, type SessionEvent, type SessionState, type TranscriptEntry } from "../../contract/api";
import { buildGlb, buildStl } from "./glb.ts";
import {
  analyzeGaps,
  applyAnswer,
  buildResult,
  detectLang,
  editParam,
  getParam,
  initialDesign,
  modelParams,
  questionsFor,
  runChecks,
  text,
  type Lang,
} from "./scenario.ts";

const MODEL = "deepseek/deepseek-flash (mock)";

interface Session {
  state: SessionState;
  lang: Lang;
  engagementD: number;
  speed: number;
  updatedAt: string;
  clients: Set<ServerResponse>;
  files: Map<string, Uint8Array>; // image id -> bytes
}

export interface MockOptions {
  // Multiplies every simulated delay. 0 makes the loop instant; tests use a small value.
  speed?: number;
}

export function forgespecMock(options: MockOptions = {}): Plugin {
  const speed = options.speed ?? 1;
  const sessions = new Map<string, Session>();
  let seq = 0;

  const sleep = (s: Session, ms: number) => new Promise((r) => setTimeout(r, ms * s.speed));
  const now = () => new Date().toISOString();

  function send(s: Session, ev: SessionEvent) {
    const line = `data: ${JSON.stringify(ev)}\n\n`;
    for (const c of s.clients) c.write(line);
  }
  function publish(s: Session) {
    s.updatedAt = now();
    send(s, { type: "state", state: s.state });
  }
  function say(s: Session, role: TranscriptEntry["role"], txt: string, tool?: string, images?: string[]) {
    s.state.transcript.push({ role, text: txt, tool, ...(images?.length ? { images } : {}), at: now() });
  }
  function store(s: Session, images: CheckedImage[]): ImageRef[] {
    return images.map((img) => {
      const ref: ImageRef = { id: `img${(seq++).toString(36)}`, name: img.name, mime: img.mime, bytes: img.data.length, ...(img.role ? { role: img.role } : {}) };
      s.files.set(ref.id, img.data);
      s.state.images.push(ref);
      return ref;
    });
  }
  // Like the harness: records the images and calls no model (the vision step is not wired yet).
  async function observe(s: Session, added: ImageRef[]) {
    phase(s, "observe", true);
    const names = added.map((i) => (i.role ? `${i.name} (${i.role})` : i.name)).join(", ");
    await tool(s, "observe", text[s.lang].tObserve(added.length, names), 500);
  }
  async function stream(s: Session, txt: string) {
    const parts = txt.match(/.{1,6}/gsu) ?? [];
    for (const p of parts) {
      send(s, { type: "text_delta", delta: p });
      await sleep(s, 45);
    }
    say(s, "assistant", txt);
  }
  async function tool(s: Session, name: string, summary: string, ms: number, apply?: () => void) {
    send(s, { type: "tool", name, status: "start" });
    await sleep(s, ms);
    apply?.();
    send(s, { type: "tool", name, status: "end", summary });
    say(s, "tool", summary, name);
    publish(s);
  }
  function phase(s: Session, p: SessionState["phase"], running = s.state.running) {
    s.state.phase = p;
    s.state.running = running;
    publish(s);
  }

  async function runDecompose(s: Session) {
    const t = text[s.lang];
    const design = initialDesign(s.lang, s.state.prompt);
    if (s.state.phase !== "decompose") phase(s, "decompose", true);
    await sleep(s, 400);
    await stream(s, t.say1);
    if (s.state.prompt.includes("#fail")) {
      send(s, { type: "tool", name: "decompose", status: "start" });
      await sleep(s, 700);
      send(s, { type: "tool", name: "decompose", status: "end", summary: "error" });
      s.state.error = t.errFail;
      say(s, "assistant", t.sayFail);
      phase(s, "error", false);
      return;
    }
    await tool(s, "decompose", t.tDecompose, 900, () => {
      s.state.design = design;
      s.state.phase = "parametrize";
    });
    await tool(s, "lookup_standard", t.tLookup, 700);
    await stream(s, t.say2);
    await tool(s, "set_params", t.tParams(design.parts.reduce((n, p) => n + p.params.length, 0)), 600);
    await afterParams(s, true);
  }

  // Gap analysis, then either ask or build.
  async function afterParams(s: Session, autoBuild: boolean) {
    const t = text[s.lang];
    const design = s.state.design!;
    const gaps = analyzeGaps(s.lang, design);
    const required = gaps.filter((g) => g.required).length;
    await tool(s, "analyze_gaps", t.tGaps(required, gaps.length - required), 600, () => {
      s.state.gaps = gaps;
    });
    if (required > 0) {
      s.state.phase = "clarify";
      const qs = questionsFor(s.lang, design, gaps);
      await tool(s, "ask_user", t.tAsk(qs.length), 400, () => {
        s.state.questions = qs;
      });
      await stream(s, t.say3);
      phase(s, "clarify", false);
      return;
    }
    if (autoBuild) await runBuild(s);
    else phase(s, s.state.build ? "done" : "parametrize", false);
  }

  async function runBuild(s: Session) {
    const t = text[s.lang];
    const design = s.state.design!;
    phase(s, "build", true);
    const jobId = `job-${Date.now().toString(36)}`;
    await tool(s, "build", t.tBuild, 1600);
    phase(s, "check");
    const checks = runChecks(s.lang, design, s.engagementD);
    await tool(s, "check", t.tCheck(checks.length), 1100, () => {
      s.state.build = buildResult(s.state.id, jobId, design, checks);
    });
    const fails = checks.filter((c) => c.status === "fail").length;
    const warns = checks.filter((c) => c.status === "warn").length;
    await stream(s, t.sayBuilt(fails, warns));
    phase(s, "done", false);
  }

  function guard(s: Session, task: () => Promise<void>) {
    task().catch((err) => {
      s.state.error = String(err);
      phase(s, "error", false);
    });
  }

  function createSession(prompt: string, images: CheckedImage[] = []): Session {
    const id = `s${Date.now().toString(36)}${(seq++).toString(36)}`;
    const s: Session = {
      lang: detectLang(prompt),
      engagementD: 1,
      speed,
      updatedAt: now(),
      clients: new Set(),
      files: new Map(),
      state: {
        id,
        head: null,
        revisions: [],
        comments: [],
        prompt,
        phase: "decompose",
        running: true,
        model: MODEL,
        images: [],
        design: null,
        gaps: [],
        questions: [],
        build: null,
        transcript: [{ role: "user", text: prompt, at: now() }],
      },
    };
    const refs = store(s, images);
    if (refs.length) s.state.transcript[0].images = refs.map((i) => i.id);
    sessions.set(id, s);
    return s;
  }

  async function answer(s: Session, answers: { questionId: string; value: string }[], acceptRecommended: boolean) {
    const t = text[s.lang];
    const design = s.state.design!;
    const chosen = new Map(answers.map((a) => [a.questionId, a.value]));
    if (acceptRecommended) {
      for (const q of s.state.questions) {
        const rec = q.options.find((o) => o.recommended);
        if (rec && !chosen.has(q.id)) chosen.set(q.id, rec.value);
      }
    }
    s.state.running = true;
    for (const [qid, value] of chosen) {
      const q = s.state.questions.find((x) => x.id === qid);
      say(s, "user", `${q?.text ?? qid} → ${q?.options.find((o) => o.value === value)?.label ?? value}`);
    }
    phase(s, "parametrize", true);
    const bad: string[] = [];
    await tool(s, "set_params", t.tParams(chosen.size), 700, () => {
      for (const [qid, value] of chosen) {
        if (qid === "q-into" && (value === "steel" || value === "aluminum")) s.engagementD = value === "steel" ? 1 : 2;
        if (!applyAnswer(s.lang, design, qid, value)) bad.push(value);
      }
      s.state.questions = [];
    });
    for (const v of bad) await stream(s, t.sayBadAnswer(v));
    if (!bad.length) await stream(s, t.sayAnswered);
    await afterParams(s, true);
  }

  // Added images: observe again, then back to parametrize (decompose before a design exists); text gets a reply.
  async function addImages(s: Session, images: CheckedImage[], txt: string) {
    s.state.running = true;
    const added = store(s, images);
    say(s, "user", txt || text[s.lang].imagesAdded(added.length), undefined, added.map((i) => i.id));
    await observe(s, added);
    s.state.questions = [];
    s.state.error = undefined;
    phase(s, s.state.design ? "parametrize" : "decompose", !!txt);
    if (txt) {
      await sleep(s, 300);
      await stream(s, text[s.lang].sayMessage(txt));
      phase(s, s.state.phase, false);
    }
  }

  async function changeParam(s: Session, partId: string, name: string, value: number | string) {
    const t = text[s.lang];
    const design = s.state.design!;
    phase(s, "parametrize", true);
    let label = name;
    await tool(s, "set_params", t.tParams(1), 500, () => {
      const p = editParam(design, partId, name, value);
      if (p) label = p.label;
    });
    const p = getParam(design, partId, name);
    await stream(s, t.sayParam(label, `${value}${p?.unit ? ` ${p.unit}` : ""}`));
    await afterParams(s, s.state.build !== null);
  }

  async function message(s: Session, txt: string) {
    say(s, "user", txt);
    const prev = s.state.phase;
    s.state.running = true;
    publish(s);
    await sleep(s, 300);
    await stream(s, text[s.lang].sayMessage(txt));
    phase(s, prev, false);
  }

  function json(res: ServerResponse, status: number, body: unknown) {
    res.statusCode = status;
    res.setHeader("content-type", "application/json; charset=utf-8");
    res.end(JSON.stringify(body));
  }

  async function readBody(req: IncomingMessage): Promise<any> {
    const chunks: Buffer[] = [];
    for await (const c of req) chunks.push(c as Buffer);
    const raw = Buffer.concat(chunks).toString("utf8");
    return raw ? JSON.parse(raw) : {};
  }

  const handler: Connect.NextHandleFunction = (req, res, next) => {
    const url = new URL(req.url ?? "/", "http://mock");
    if (!url.pathname.startsWith("/api/")) return next();
    handle(req, res, url).catch((err) => json(res, 500, { error: String(err) }));
  };

  async function handle(req: IncomingMessage, res: ServerResponse, url: URL) {
    const parts = url.pathname.split("/").filter(Boolean).slice(1); // drop "api"
    const method = req.method ?? "GET";
    if (parts[0] === "health") {
      const design = { name: MODEL, toolCalling: true, vision: false, contextWindow: 8192 };
      return json(res, 200, { ok: true, model: MODEL, roles: { design, vision: null, reviewer: design } });
    }
    if (parts[0] !== "sessions") return json(res, 404, { error: "not found" });

    if (parts.length === 1) {
      if (method === "GET") {
        const list = [...sessions.values()]
          .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
          .map((s) => ({ id: s.state.id, prompt: s.state.prompt, phase: s.state.phase, updatedAt: s.updatedAt }));
        return json(res, 200, { sessions: list });
      }
      if (method === "POST") {
        const body = await readBody(req);
        const checked = checkImageUploads(body.images);
        if (!checked.ok) return json(res, checked.status, { error: checked.error, image: checked.image });
        const prompt = String(body.prompt ?? "").trim() || (checked.images.length ? `按附图（${checked.images.length} 张）反求这个零件` : "");
        if (!prompt) return json(res, 400, { error: "prompt or images are required" });
        const s = createSession(prompt, checked.images);
        json(res, 200, s.state);
        guard(s, async () => {
          if (s.state.images.length) await observe(s, s.state.images);
          await runDecompose(s);
        });
        return;
      }
    }

    const s = sessions.get(parts[1]);
    if (!s) return json(res, 404, { error: "session not found" });
    const action = parts[2];

    if (!action && method === "GET") return json(res, 200, s.state);

    if (action === "events" && method === "GET") {
      res.writeHead(200, {
        "content-type": "text/event-stream",
        "cache-control": "no-cache",
        connection: "keep-alive",
      });
      res.write(`data: ${JSON.stringify({ type: "state", state: s.state } satisfies SessionEvent)}\n\n`);
      s.clients.add(res);
      const ping = setInterval(() => res.write(": ping\n\n"), 15000);
      req.on("close", () => {
        clearInterval(ping);
        s.clients.delete(res);
      });
      return;
    }

    if (action === "images" && method === "GET") {
      const ref = s.state.images.find((i) => i.id === parts[3]);
      const data = ref && s.files.get(ref.id);
      if (!ref || !data || parts.length !== 4) return json(res, 404, { error: "image not found" });
      res.setHeader("content-type", ref.mime);
      res.setHeader("x-content-type-options", "nosniff");
      res.setHeader("cache-control", "private, max-age=31536000, immutable");
      return res.end(data);
    }

    if (action === "artifacts" && method === "GET") {
      const file = parts[3] ?? "";
      if (!s.state.design || !s.state.build) return json(res, 404, { error: "no build yet" });
      const params = modelParams(s.state.design);
      if (file.endsWith(".glb")) {
        res.setHeader("content-type", "model/gltf-binary");
        return res.end(buildGlb(params));
      }
      if (file.endsWith(".stl")) {
        res.setHeader("content-type", "model/stl");
        res.setHeader("content-disposition", `attachment; filename="${file}"`);
        return res.end(buildStl(params));
      }
      if (file.endsWith(".step")) {
        res.setHeader("content-type", "application/step");
        res.setHeader("content-disposition", `attachment; filename="${file}"`);
        return res.end(
          `ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ForgeSpec mock STEP placeholder'),'2;1');\nFILE_NAME('${file}','${now()}',(''),(''),'forgespec-mock','','');\nFILE_SCHEMA(('AUTOMOTIVE_DESIGN'));\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n`,
        );
      }
      if (file.endsWith(".report.json")) {
        res.setHeader("content-disposition", `attachment; filename="${file}"`);
        return json(res, 200, { prompt: s.state.prompt, design: s.state.design, gaps: s.state.gaps, build: s.state.build });
      }
      return json(res, 404, { error: "unknown artifact" });
    }

    if (method !== "POST") return json(res, 404, { error: "not found" });
    if (s.state.running) return json(res, 409, { error: "session is running" });
    const body = await readBody(req);

    if (action === "images") {
      const checked = checkImageUploads(body.images, s.state.images.length);
      if (!checked.ok) return json(res, checked.status, { error: checked.error, image: checked.image });
      if (!checked.images.length) return json(res, 400, { error: "images is required" });
      json(res, 202, {});
      guard(s, () => addImages(s, checked.images, String(body.text ?? "").trim()));
      return;
    }
    if (action === "answers") {
      if (!s.state.questions.length) return json(res, 409, { error: "no open questions" });
      json(res, 202, {});
      guard(s, () => answer(s, body.answers ?? [], Boolean(body.acceptRecommended)));
      return;
    }
    if (action === "messages") {
      json(res, 202, {});
      guard(s, () => message(s, String(body.text ?? "")));
      return;
    }
    if (action === "params") {
      if (!s.state.design || !getParam(s.state.design, body.partId, body.name)) return json(res, 400, { error: "unknown param" });
      json(res, 202, {});
      guard(s, () => changeParam(s, body.partId, body.name, body.value));
      return;
    }
    if (action === "build") {
      const required = s.state.gaps.filter((g) => g.required);
      if (!s.state.design || required.length) return json(res, 409, { gaps: required });
      json(res, 202, {});
      guard(s, () => runBuild(s));
      return;
    }
    return json(res, 404, { error: "not found" });
  }

  // One finished session so the history list is not empty. It runs with no delays.
  async function seed() {
    const s = createSession("安装块 120x80x25mm，四角 M6 沉孔");
    s.speed = 0;
    await runDecompose(s);
    await answer(s, [], true);
    s.speed = speed;
    s.updatedAt = new Date(Date.now() - 1000 * 60 * 60 * 26).toISOString();
  }

  return {
    name: "forgespec-mock",
    configureServer(server) {
      server.middlewares.use(handler);
      if (!sessions.size) void seed();
    },
    configurePreviewServer(server) {
      server.middlewares.use(handler);
      if (!sessions.size) void seed();
    },
  };
}
