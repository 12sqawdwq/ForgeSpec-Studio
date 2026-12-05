import { randomUUID } from "node:crypto";
import { checkImageUploads, type AcceptanceRequest, type BuildReviewRequest, type CommentAnchor, type RevisionAuthor, type DesignLock, type Gap, type SessionEvent } from "../../../contract/api.ts";
import { reply, saveComment, validAnchor } from "./comments.ts";
import { parseStandardBrief } from "./fastpath.ts";
import { archivedArtifact, exportProject, importProject } from './project.ts';
import { recompareSubstitution } from "./selection.ts";
import { designDiff, patchDesign, StaleRevision, type StructurePatch } from "./revisions.ts";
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

function human(value: unknown) {
  if (typeof value !== 'string' || !value.trim()) throw new HarnessError(400, { error: 'a human author id is required' });
  return value.trim();
}

export type Harness = ReturnType<typeof createHarness>;

function commentAuthor(author: RevisionAuthor): RevisionAuthor {
  if (author?.kind !== "user") throw new HarnessError(400, { error: "a human author is required" });
  return { kind: "user", id: human(author.id) };
}

function commentText(text: string) {
  if (typeof text !== "string" || !text.trim()) throw new HarnessError(400, { error: "comment text is required" });
  return text.trim();
}

export function createHarness(deps: Deps, sessions = new Map<string, DesignSession>()) {
  deps = { recompareSubstitution, ...deps };
  const background = new Set<Promise<unknown>>();
  const track = (p: Promise<unknown>) => {
    const t = p.catch((err) => console.error("session run failed:", err)).finally(() => background.delete(t));
    background.add(t);
  };

  const get = (id: string): DesignSession => {
    let s = sessions.get(id);
    if (s?.state.running) return s;
    const row = deps.store.load(id, s ? s.state.version ?? 0 : undefined);
    if (row && s) s.refresh(row);
    else if (row) {
      s = new DesignSession(deps, row.state, row.internal, row.messages);
      sessions.set(id, s);
    }
    if (!s) throw new HarnessError(404, { error: "not found" });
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
      const a = await s.compare(spec);
      if (a.selection && !a.selection.chosen) {
        s.state.running = false;
        s.save();
        s.emitState();
        return;
      }
      if (a.ready) {
        if (!images.length) s.state.transcript.push({ role: "user", text: s.state.prompt, at: new Date().toISOString() });
        s.state.transcript.push({ role: "tool", tool: "lookup_standard", text: `lookup_standard: ${a.design.parts[0].standard?.standard} ${a.design.parts[0].standard?.designation} from the standards table (no agent run)`, at: new Date().toISOString() });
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

  function createSession(body: { prompt?: string; images?: unknown; acceptance?: unknown; requiresApproval?: boolean }) {
    if (!deps.model.toolCalling) throw new HarnessError(409, { error: `design role requires tool calling: ${deps.model.name}` });
    if (body?.requiresApproval !== undefined && typeof body.requiresApproval !== "boolean") throw new HarnessError(400, { error: "requiresApproval must be boolean" });
    const acceptance = acceptanceRequest(body?.acceptance);
    const images = uploads(body?.images);
    // A session may start from images alone; the brief then asks for the part they show.
    const prompt = String(body?.prompt ?? "").trim() || (images.length ? imagesOnlyPrompt(images.length) : "");
    if (!prompt) throw new HarnessError(400, { error: "prompt or images are required" });
    const s = new DesignSession(deps, newState(randomUUID(), prompt, deps.model.name), { ...newInternal(), ...(acceptance ? { acceptance } : {}) });
    s.state.images = deps.store.addImages(s.state.id, images);
    if (body.requiresApproval) s.state.requiresApproval = true;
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

  function revision(id: string, rev: string) {
    const entry = deps.store.revision(id, rev);
    if (!entry) throw new HarnessError(404, { error: "revision not found" });
    return { ...entry.revision, design: entry.snapshot.design };
  }

  function openComment(id: string, cid: string) {
    const s = get(id);
    requireIdle(s);
    const comment = s.state.comments.find(c => c.id === cid);
    if (!comment) throw new HarnessError(404, { error: "comment not found" });
    if (comment.status !== "open") throw new HarnessError(409, { error: "comment is resolved" });
    return { s, comment };
  }

  return {
    createSession, idle: () => Promise.all([...background]),
    exportProject(id: string, dir: string, options?: { includeMessages?: boolean }) {
      requireIdle(get(id));
      return exportProject(deps.store, id, dir, (job, name) => deps.geo.file(job, name), options?.includeMessages);
    },
    importProject: (dir: string) => importProject(deps.store, dir),
    revision,
    comments: (id: string) => structuredClone(get(id).state.comments),
    addComment(id: string, body: { anchor: CommentAnchor; author: RevisionAuthor; text: string; baseRevision?: string }) {
      const s = get(id);
      requireIdle(s);
      if (!s.state.design || !s.state.head || (body?.baseRevision !== undefined && body.baseRevision !== s.state.head)) throw new StaleRevision("anchor requires the current design revision");
      if (!validAnchor(s.state.design, body?.anchor)) throw new HarnessError(400, { error: "invalid comment anchor for this design" });
      return saveComment(s, { id: randomUUID(), revision: s.state.head, anchor: structuredClone(body.anchor), author: commentAuthor(body.author), text: commentText(body.text), status: "open", at: new Date().toISOString(), replies: [] });
    },
    replyComment(id: string, cid: string, body: { author: RevisionAuthor; text: string }) {
      const { s, comment } = openComment(id, cid);
      return reply(s, comment, commentAuthor(body?.author), commentText(body?.text));
    },
    resolveComment(id: string, cid: string, body: { author: RevisionAuthor }) {
      const { s, comment } = openComment(id, cid);
      return saveComment(s, { ...comment, status: "resolved", resolvedBy: commentAuthor(body?.author) });
    },
    lockSet(id: string, body: DesignLock) {
      const s = get(id);
      requireIdle(s);
      const part = s.state.design?.parts.find(p => p.id === body?.partId);
      if (!part || (body.name !== undefined && !part.params.some(p => p.name === body.name)) || typeof body.reason !== 'string' || !body.reason.trim()) throw new HarnessError(400, { error: 'existing part or parameter and reason required' });
      if (s.state.locks?.some(l => l.partId === body.partId && l.name === body.name)) throw new HarnessError(409, { error: 'already locked' });
      s.state.locks = [...s.state.locks ?? [], { partId: part.id, name: body.name, author: human(body.author), reason: body.reason }];
      s.save();
      s.emitState();
      return structuredClone(s.state);
    },
    approve(id: string, author: string, baseRevision: string) {
      const s = get(id);
      requireIdle(s);
      if (!s.state.head || s.state.head !== baseRevision) throw new StaleRevision('approval requires the current baseRevision');
      s.state.approval = { author: human(author), baseRevision };
      s.save();
      s.emitState();
      return structuredClone(s.state);
    },
    async decide(id: string, rev: string, author: string, accept: boolean) {
      const s = get(id);
      requireIdle(s);
      s.state.running = true;
      try { await s.decide(rev, human(author), accept); }
      finally { s.state.running = false; s.save(); s.emitState(); }
      return structuredClone(s.state);
    },
    review(id: string, request: BuildReviewRequest) {
      const s = get(id);
      requireIdle(s);
      if (!request || typeof request.revisionId !== "string" || typeof request.jobId !== "string" ||
          request.author?.kind !== "user" || typeof request.author.id !== "string" || !request.author.id.trim() ||
          !["comment", "approve"].includes(request.decision) || (request.comment !== undefined && typeof request.comment !== "string") ||
          (request.decision === "comment" && !request.comment?.trim()))
        throw new HarnessError(400, { error: "expected revisionId, jobId, human author and approve or a non-empty comment" });
      const { revisionId, jobId, author, decision } = request;
      const next = structuredClone(s.state);
      const b = next.build;
      if (!next.requiresApproval || next.phase !== "review" || next.head !== revisionId || !b || b.revisionId !== revisionId ||
          b.jobId !== jobId || deps.store.buildRevision(jobId) !== revisionId || deps.store.buildSession(jobId) !== id)
        throw new HarnessError(409, { error: "not reviewing this revision and build" });
      const at = new Date().toISOString();
      if (decision === "approve") {
        const checks = deps.store.reviewedChecks(jobId);
        if (!checks?.length || next.gaps.some(g => g.required) || checks.some(c => c.status !== "pass"))
          throw new HarnessError(409, { error: "sign-off needs passing checks and no required gaps" });
        const obligations = revision(id, revisionId).requiredChecks ?? [];
        const unverified = obligations.filter(r => !r.checkId || !checks.some(c => c.id === r.checkId && c.status === "pass"));
        if (unverified.length) throw new HarnessError(409, { error: `unverified requirements: ${unverified.map(r => r.requirementId).join(", ")}` });
        const required = s.internal.acceptance;
        const packet = b.acceptanceEvidence;
        if (required && (packet?.caseId !== required.caseId || required.probes.some(p => !packet.evidence.some(e =>
          e.requirementId === p.requirementId && "observed" in e && e.observed != null && e.source?.trim() && e.unit?.trim()))))
          throw new HarnessError(409, { error: "sign-off needs passing checks and evidence for each required probe" });
        b.signOff = { revisionId, jobId, author, at };
        next.approval = { author: author.id, baseRevision: revisionId };
        next.phase = "done";
      }
      next.transcript.push({ role: "user", text: `${author.id}: ${decision} ${revisionId}/${jobId}${request.comment ? `: ${request.comment}` : ""}`, at });
      s.save(next);
      s.emitState();
      return structuredClone(next);
    },
    revisions(id: string) {
      const { head, revisions } = get(id).state;
      return { head, revisions: structuredClone(revisions) };
    },
    diff(id: string, from?: string, to?: string) {
      if (!from || !to) throw new HarnessError(400, { error: "from and to are required" });
      return { from, to, changes: designDiff(revision(id, from).design, revision(id, to).design) };
    },
    undo(id: string, baseRevision?: string) {
      const s = get(id);
      requireIdle(s);
      const parent = s.state.revisions.find(r => r.id === s.state.head)?.parent;
      if (!parent) throw new HarnessError(409, { error: "no parent revision" });
      s.undo(baseRevision === undefined ? s.state.head : baseRevision, parent);
      return structuredClone(s.state);
    },
    getSession: (id: string) => structuredClone(get(id).state),
    listSessions: () => deps.store.list(),
    subscribe: (id: string, listener: (e: SessionEvent) => void) => get(id).subscribe((e) => listener(structuredClone(e))),
    imageFile(id: string, imageId: string) {
      get(id);
      return deps.store.imageFile(id, imageId);
    },
    async artifact(id: string, jobId: string, name: string) {
      if (deps.store.buildSession(jobId) !== id) return undefined;
      const res = archivedArtifact(deps.store, id, jobId, name) ?? await deps.geo.file(jobId, name);
      if (!res.ok) return undefined;
      return { res, checks: name === "report.json" ? deps.store.reviewedChecks(jobId) : undefined };
    },
    answer(id: string, body: { answers?: Parameters<DesignSession["answer"]>[0]; acceptRecommended?: boolean }) {
      const s = get(id);
      requireIdle(s);
      requireObserved(s);
      const answers = Array.isArray(body?.answers) ? body.answers : [];
      if (s.internal.pendingSelection || answers.some(a => a.questionId.startsWith("selection:"))) return s.answerSelection(answers);
      track(s.answer(Array.isArray(body?.answers) ? body.answers : [], Boolean(body?.acceptRecommended)));
    },
    message(id: string, value: string, options?: { comments?: string[]; redecompose?: boolean }) {
      const s = get(id);
      requireIdle(s);
      requireObserved(s);
      const text = String(value ?? "").trim();
      if (!text) throw new HarnessError(400, { error: "text is required" });
      track(s.message(text, options));
    },
    addImages(id: string, body: { images?: unknown; text?: string }) {
      const s = get(id);
      requireIdle(s);
      const images = uploads(body?.images, s.state.images.length);
      if (!images.length) throw new HarnessError(400, { error: "images is required" });
      track(s.addImages(images, String(body?.text ?? "").trim()));
    },
    async cadEdit(id: string, body: { author: string; reason: string; baseRevision: string; operations: StructurePatch[] }) {
      const s = get(id);
      requireIdle(s);
      requireObserved(s);
      if (!s.state.design || body?.baseRevision !== s.state.head) throw new StaleRevision('CAD edit requires the current baseRevision');
      if (typeof body.reason !== 'string' || !body.reason.trim()) throw new HarnessError(400, { error: 'edit reason required' });
      let candidate;
      try { candidate = patchDesign(s.state.design, body.operations); }
      catch (err) { throw new HarnessError(400, { error: String(err) }); }
      const errors = await s.directEdit(candidate, { baseRevision: body.baseRevision, author: { kind: 'cad', id: human(body.author) }, reason: body.reason });
      if (errors.length) throw new HarnessError(400, { error: errors.join('; ') });
      return structuredClone(s.state);
    },
    async setParam(id: string, body: { partId: string; name: string; value: string | number; baseRevision?: string; author?: string }) {
      const s = get(id);
      requireIdle(s);
      requireObserved(s);
      if (body?.baseRevision !== undefined && body.baseRevision !== s.state.head) throw new StaleRevision("base revision is no longer head");
      if (!body?.partId || !body?.name || body?.value === undefined) throw new HarnessError(400, { error: "partId, name and value are required" });
      const errors = await s.setParam(String(body.partId), String(body.name), body.value, body.baseRevision, human(body.author ?? 'user'));
      if (errors.length) throw new HarnessError(400, { error: errors.join("; ") });
    },
    async build(id: string, request?: AcceptanceRequest) {
      const s = get(id);
      requireObserved(s);
      requireIdle(s);
      if (s.internal.pendingSelection) throw new HarnessError(409, { gaps: s.state.gaps });
      if (!s.state.design) throw new HarnessError(409, { gaps: [], error: "no design yet" });
      const acceptance = acceptanceRequest(request);
      if (s.state.requiresApproval && s.internal.acceptance && acceptance && JSON.stringify(acceptance) !== JSON.stringify(s.internal.acceptance)) throw new HarnessError(409, { error: "required review probes cannot be replaced" });
      if (acceptance) s.internal.acceptance = acceptance;
      await s.reanalyze();
      const gaps = s.state.gaps.filter((g) => g.required);
      if (gaps.length) throw new HarnessError(409, { gaps });
      track(s.buildNow());
    },
  };
}
