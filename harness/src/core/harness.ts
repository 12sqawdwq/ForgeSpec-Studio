import { randomUUID } from "node:crypto";
import { checkImageUploads, type AcceptanceRequest, type Gap, type SessionEvent } from "../../../contract/api.ts";
import { parseStandardBrief } from "./fastpath.ts";
import { type Deps, DesignSession, newInternal, newState } from "./loop.ts";

export class HarnessError extends Error {
  readonly status: 400 | 404 | 409 | 413 | 415;
  readonly details: { error?: string; gaps?: Gap[]; image?: string };
  constructor(status: HarnessError["status"], details: HarnessError["details"]) {
    super(details.error ?? "required gaps remain");
    this.status = status;
    this.details = details;
  }
}

export const imagesOnlyPrompt = (n: number) => `按附图（${n} 张）反求这个零件`;

const acceptanceError = "acceptance must be { caseId: string; probes: { requirementId: string; measure: object }[] }";
/** Probes carry what to measure, never expected values. */
function acceptanceRequest(v: unknown): AcceptanceRequest | undefined {
  if (v === undefined) return undefined;
  const a = v as AcceptanceRequest;
  const ok = typeof a?.caseId === "string" && a.caseId.length > 0 && Array.isArray(a.probes) &&
    a.probes.every((p) => typeof p?.requirementId === "string" && p.measure !== null && typeof p.measure === "object" && !("expected" in p));
  if (!ok) throw new HarnessError(400, { error: acceptanceError });
  return { caseId: a.caseId, probes: a.probes.map(({ requirementId, measure }) => ({ requirementId, measure })) };
}

function uploads(raw: unknown, count = 0) {
  const checked = checkImageUploads(raw, count);
  if (!checked.ok) throw new HarnessError(checked.status, { error: checked.error, image: checked.image });
  return checked.images;
}

function requireObserved(s: DesignSession) {
  if (s.state.images.some((i) => !i.observation)) throw new HarnessError(409, { error: "all images must be observed before continuing the design" });
}

function requireIdle(s: DesignSession) {
  if (s.state.running) throw new HarnessError(409, { error: "session is running" });
}

export type Harness = ReturnType<typeof createHarness>;

export function createHarness(deps: Deps, sessions = new Map<string, DesignSession>()) {
  const background = new Set<Promise<unknown>>();
  const track = (p: Promise<unknown>) => {
    const t = p.catch((err) => console.error("session run failed:", err)).finally(() => background.delete(t));
    background.add(t);
  };

  const get = (id: string): DesignSession => {
    let s = sessions.get(id);
    if (!s) {
      const row = deps.store.load(id);
      if (!row) throw new HarnessError(404, { error: "not found" });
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

  function createSession(body: { prompt?: string; images?: unknown; acceptance?: unknown }) {
    const acceptance = acceptanceRequest(body?.acceptance);
    const images = uploads(body?.images);
    // A session may start from images alone; the brief then asks for the part they show.
    const prompt = String(body?.prompt ?? "").trim() || (images.length ? imagesOnlyPrompt(images.length) : "");
    if (!prompt) throw new HarnessError(400, { error: "prompt or images are required" });
    const s = new DesignSession(deps, newState(randomUUID(), prompt, deps.model.name), { ...newInternal(), ...(acceptance ? { acceptance } : {}) });
    s.state.images = deps.store.addImages(s.state.id, images);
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
    return structuredClone(s.state);
  }

  return {
    createSession, idle: () => Promise.all([...background]),
    getSession: (id: string) => structuredClone(get(id).state),
    listSessions: () => deps.store.list(),
    subscribe: (id: string, listener: (e: SessionEvent) => void) => get(id).subscribe((e) => listener(structuredClone(e))),
    imageFile(id: string, imageId: string) {
      get(id);
      return deps.store.imageFile(id, imageId);
    },
    async artifact(id: string, jobId: string, name: string) {
      if (deps.store.buildSession(jobId) !== id) return undefined;
      const res = await deps.geo.file(jobId, name);
      if (!res.ok) return undefined;
      return { res, checks: name === "report.json" ? deps.store.reviewedChecks(jobId) : undefined };
    },
    answer(id: string, body: { answers?: Parameters<DesignSession["answer"]>[0]; acceptRecommended?: boolean }) {
      const s = get(id);
      requireIdle(s);
      requireObserved(s);
      track(s.answer(Array.isArray(body?.answers) ? body.answers : [], Boolean(body?.acceptRecommended)));
    },
    message(id: string, value: string) {
      const s = get(id);
      requireObserved(s);
      const text = String(value ?? "").trim();
      if (!text) throw new HarnessError(400, { error: "text is required" });
      track(s.message(text));
    },
    addImages(id: string, body: { images?: unknown; text?: string }) {
      const s = get(id);
      requireIdle(s);
      const images = uploads(body?.images, s.state.images.length);
      if (!images.length) throw new HarnessError(400, { error: "images is required" });
      track(s.addImages(images, String(body?.text ?? "").trim()));
    },
    async setParam(id: string, body: { partId: string; name: string; value: string | number }) {
      const s = get(id);
      requireObserved(s);
      if (!body?.partId || !body?.name || body?.value === undefined) throw new HarnessError(400, { error: "partId, name and value are required" });
      const errors = await s.setParam(String(body.partId), String(body.name), body.value);
      if (errors.length) throw new HarnessError(400, { error: errors.join("; ") });
    },
    async build(id: string, request?: AcceptanceRequest) {
      const s = get(id);
      requireObserved(s);
      requireIdle(s);
      if (!s.state.design) throw new HarnessError(409, { gaps: [], error: "no design yet" });
      const acceptance = acceptanceRequest(request);
      if (acceptance) s.internal.acceptance = acceptance;
      await s.reanalyze();
      const gaps = s.state.gaps.filter((g) => g.required);
      if (gaps.length) throw new HarnessError(409, { gaps });
      track(s.buildNow());
    },
  };
}
