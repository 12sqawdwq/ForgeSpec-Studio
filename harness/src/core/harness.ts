import { createHash, randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { confirm, drawingKey, parseCallout, resolve, type DrawingTable } from './drawings.ts';
import type { Check, PartDef } from "../../../contract/api.ts";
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

function drawingSource(s: DesignSession, code: string, simplified?: boolean): NonNullable<PartDef["drawing"]> {
  const table = s.internal.hubTable!;
  const drawing = table.drawings.find(d => drawingKey(d.number) === drawingKey(code));
  return {
    code, simplified,
    standard: table.bom.some(b => b.code === code && b.standard),
    imageId: drawing && s.internal.drawingImages?.[drawing.image.sha256],
    requirements: table.rows.filter(row => row.drawing === drawing?.number && !row.reference)
      .map(({ id, label, text }) => ({ id, label, text })),
  };
}

type ReadbackRow = { id: string; part: string; feature: string; text: string; assumption?: string; model: number | string | null; status: NonNullable<Check['readback']>['status'] };

function drawingCheck(row: ReadbackRow, parts: PartDef[]): Check {
  const { id, part, status, model } = row;
  const target = [row.text || row.feature || id, row.assumption].filter(Boolean).join(' · ');
  const measured = typeof model === 'number' ? String(Number(model.toFixed(6))) : String(model ?? '—');
  const result = status === 'not_checked' ? '未检查' : status === 'info' ? '参考' : `STEP: ${measured}`;
  return {
    id, partId: part, scope: parts.some(p => p.id === part) ? 'part' : 'assembly',
    status: status === 'fail' || status === 'pass' ? status : 'warn',
    message: `${target} · ${result}`, readback: { target, measured, status },
  };
}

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
    const table = s.internal.hubTable;
    if (table) {
      s.state.model = 'Reviewed drawing table';
      s.log({ role: 'user', text: s.state.prompt, images: images.map(i => i.id) });
      s.log({ role: 'assistant', text: `按原图摘要匹配人工核对的读数表：${images.length} 张图纸，${table.rows.length} 行。本次不重新调用视觉模型。以下假设输入仍待客户确认。` });
      s.state.questions = table.clarifications.map(c => {
        const proposal = c.resolution!;
        const regions = c.rows.flatMap(id => {
          const row = table.rows.find(r => r.id === id);
          const imageId = s.state.images.find(i => i.sheet?.number === row?.drawing)?.id;
          return row?.source.box && imageId ? [{ imageId, box: row.source.box }] : [];
        });
        const callout = c.kind === 'unreadable' && proposal.action === 'set' ? proposal.text : undefined;
        return { id: c.id, gapIds: [c.id], text: c.message, why: proposal.note ?? c.id, regions, callout,
          allowOther: !!callout, options: [{ label: `假设输入：${proposal.text ?? proposal.action}`, value: 'use', recommended: true }] };
      });
      s.state.gaps = table.clarifications.map(c => ({ id: c.id, kind: 'assumption', required: true, message: c.message }));
      s.state.running = false;
      s.setPhase('clarify'); s.save(); return;
    }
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
    let table: DrawingTable | undefined;
    let hashes: string[] = [];
    if (process.env.FORGESPEC_REVIEWED_HUB_TABLE && images.length) {
      const reviewed: DrawingTable = JSON.parse(readFileSync(process.env.FORGESPEC_REVIEWED_HUB_TABLE, 'utf8'));
      hashes = images.map(i => createHash('sha256').update(i.data).digest('hex'));
      if (JSON.stringify([...hashes].sort()) !== JSON.stringify(reviewed.drawings.map(d => d.image.sha256).sort())) throw new HarnessError(409, { error: 'Uploads do not match the configured reviewed drawing set' });
      if (!reviewed.clarifications.length || reviewed.clarifications.some(c => !c.resolution)) throw new HarnessError(409, { error: 'A reviewed proposal is required for each clarification' });
      table = reviewed;
    }
    // A session may start from images alone; the brief then asks for the part they show.
    const prompt = String(body?.prompt ?? "").trim() || (images.length ? imagesOnlyPrompt(images.length) : "");
    if (!prompt) throw new HarnessError(400, { error: "prompt or images are required" });
    const s = new DesignSession(deps, newState(randomUUID(), prompt, deps.model.name), { ...newInternal(), ...(acceptance ? { acceptance } : {}) });
    s.state.images = deps.store.addImages(s.state.id, images);
    if (table) {
      s.internal.hubTable = table;
      s.internal.drawingImages = Object.fromEntries(hashes.map((hash, i) => [hash, s.state.images[i].id]));
      for (const { number, image } of table.drawings) {
        s.state.images[hashes.indexOf(image.sha256)].sheet = { number, width: image.width, height: image.height };
      }
    }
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
      const state = sessions.get(id)?.state;
      const preview = name === 'model.glb' && state?.running && state.hubProgress?.preview === jobId;
      if (!preview && deps.store.buildSession(jobId) !== id) return undefined;
      const res = archivedArtifact(deps.store, id, jobId, name) ?? await deps.geo.file(jobId, name);
      if (!res.ok) return undefined;
      return { res, checks: name === "report.json" ? deps.store.reviewedChecks(jobId) : undefined };
    },
    answer(id: string, body: { answers?: { questionId: string; value: string; note?: string }[]; acceptRecommended?: boolean }) {
      const s = get(id);
      requireIdle(s);
      if (s.internal.hubTable) {
        let table = s.internal.hubTable;
        if (table.status !== 'draft') throw new HarnessError(409, { error: 'Table already confirmed' });
        const accepted = new Set<string>();
        const edits: string[] = [];
        for (const { questionId, value, note } of body.answers ?? []) {
          const q = s.state.questions.find(q => q.id === questionId);
          if (!q || accepted.has(questionId)) throw new HarnessError(400, { error: 'Invalid question' });
          if (value !== 'use') {
            const c = table.clarifications.find(c => c.id === questionId)!;
            const row = table.rows.find(r => r.id === c.rows[0]);
            if (!row || !q.callout || typeof value !== 'string' || (note != null && typeof note !== 'string'))
              throw new HarnessError(400, { error: 'Invalid drawing answer' });
            const parsed = parseCallout(value, row.feature);
            const proposed = parseCallout(q.callout, row.feature);
            // The hub binding looks up each row by drawing, feature and nominal.
            if (parsed.nominal === null || parsed.nominal !== proposed.nominal || parsed.reference || parsed.unit !== proposed.unit || parsed.quantity !== proposed.quantity || parsed.thread)
              throw new HarnessError(400, { error: `请保留图纸公称尺寸并填写公差，如 ${q.callout}。更改公称尺寸需要重新绑定图纸。` });
            table = resolve(table, questionId, { ...c.resolution!, text: value.trim(), note: note?.trim(), by: 'Workbench user', at: new Date().toISOString() });
            edits.push(`${row.drawing} · ${value.trim()}${note?.trim() ? ` · ${note.trim()}` : ''}`);
          }
          accepted.add(questionId);
        }
        const pending = s.state.questions.filter(q => !body.acceptRecommended && !accepted.has(q.id));
        if (edits.length || !pending.length) {
          try {
            const checked = confirm(table, 'Workbench user (model assumptions only)');
            s.internal.hubTable = pending.length ? table : checked;
          } catch (error) {
            throw new HarnessError(400, { error: String(error) });
          }
          for (const text of edits) s.log({ role: 'user', text });
        }
        if (!pending.length) {
          const bom = [...table.bom].sort((a, b) => a.item.localeCompare(b.item, 'en', { numeric: true }));
          const name = table.drawings[0].name;
          s.state.design = {
            name, assembly: { id: 'hub', name, mates: [], instances: bom.map(b => ({ id: b.item, partId: b.item, qty: b.quantity })) },
            parts: bom.map(b => ({ id: b.item, name: b.name, material: b.material ?? undefined, drawing: drawingSource(s, b.code), family: 'hub_unit', kind: b.standard ? 'standard' : 'custom', params: [], interfaces: [] })),
          };
          s.log({ role: 'user', text: '已采用假设输入，用于本次建模。' });
        }
        s.state.questions = pending;
        s.state.gaps = s.state.gaps.filter(g => pending.some(q => q.id === g.id));
        s.setPhase(pending.length ? 'clarify' : 'parametrize'); s.save(); return;
      }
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
      if (s.internal.hubTable) {
        if (body.baseRevision !== undefined && body.baseRevision !== s.state.head) throw new StaleRevision('Edit requires the current build');
        const param = s.state.design?.parts.find(p => p.id === 'outer')?.params.find(p => p.name === 'outer.groove_spacing');
        if (!param || body.partId !== 'outer' || body.name !== param.name || typeof body.value !== 'number' || !Number.isFinite(body.value) || body.value <= 0) throw new HarnessError(400, { error: 'Expected a positive raceway spacing' });
        param.value = body.value; param.source = 'user';
        delete s.state.hubProgress;
        deps.store.commit(s.state, s.internal, [], {baseRevision:s.state.head, author:{kind:'user', id:human(body.author ?? 'user')}, reason:'Adjust model spacing; retain drawing target'});
        s.setPhase('parametrize'); s.save(); return;
      }
      requireObserved(s);
      if (body?.baseRevision !== undefined && body.baseRevision !== s.state.head) throw new StaleRevision("base revision is no longer head");
      if (!body?.partId || !body?.name || body?.value === undefined) throw new HarnessError(400, { error: "partId, name and value are required" });
      const errors = await s.setParam(String(body.partId), String(body.name), body.value, body.baseRevision, human(body.author ?? 'user'));
      if (errors.length) throw new HarnessError(400, { error: errors.join("; ") });
    },
    async build(id: string, request?: AcceptanceRequest) {
      const s = get(id);
      if (s.internal.hubTable) {
        requireIdle(s);
        if (s.internal.hubTable.status !== 'confirmed' || s.state.gaps.length) throw new HarnessError(409, { gaps: s.state.gaps });
        delete s.state.error;
        const startedAt = Date.now();
        s.state.hubProgress = { stage: 'queued', startedAt };
        s.state.running = true; s.setPhase('build'); s.save();
        track((async () => {
          try {
            const setting = s.state.design?.parts.find(p => p.id === 'outer')?.params.find(p => p.name === 'outer.groove_spacing');
            const res = await fetch(`${s.geo.baseUrl}/hub/build${setting ? `?spacing=${Number(setting.value)}` : ''}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(s.internal.hubTable) });
            if (!res.ok || !res.body) throw new Error(`Hub build failed (${res.status})`);
            let pending = '';
            let result;
            for await (const chunk of res.body.pipeThrough(new TextDecoderStream())) {
              const lines = (pending + chunk).split('\n');
              pending = lines.pop()!;
              for (const line of lines) {
                const event = JSON.parse(line);
                if (event.jobId) {
                  result = event;
                  continue;
                }
                const preview = event.preview ?? s.state.hubProgress?.preview;
                s.state.hubProgress = { stage: event.stage, startedAt, preview };
                s.setPhase(event.stage === 'readback' ? 'check' : 'build');
              }
            }
            if (!result) throw new Error('Hub build ended without a result');
            const { jobId, rows, summary, parts, spacing, spacingTarget } = result;
            const base = `/api/sessions/${id}/artifacts/${jobId}`;
            const design = s.state.design!;
            design.parts = parts.map((p: {key:string;name:string;material:string;drawing:string;verified:boolean}) => {
              const drawing = drawingSource(s, p.drawing, !p.verified);
              return { id:p.key, name:p.name, material:p.material, drawing, family:'hub_unit', kind:drawing.standard ? 'standard' : 'custom', interfaces:[], params:[] };
            });
            design.parts.find(p => p.id === 'outer')!.params.push({name:'outer.groove_spacing', label:`滚道间距（图纸 ${spacingTarget}）`, value:spacing, unit:'mm', source:setting?.source ?? 'derived', required:true});
            design.assembly.instances = parts.flatMap((p: {key:string;qty:number;stepNames:string[]}) => p.stepNames.map(n => ({ id:n, partId:p.key, qty:p.qty / p.stepNames.length })));
            s.state.build = {jobId, artifacts:{step:`${base}.step`, glb:`${base}.glb`, report:`${base}.report.json`}, checks:rows.map((row: ReadbackRow) => drawingCheck(row, design.parts))};
            s.state.hubProgress = { stage: 'done', startedAt, elapsedMs: Date.now() - startedAt };
            deps.store.commit(s.state, s.internal, [], {baseRevision:s.state.head, author:{kind:'cad',id:'geometry'}, reason:'Build from reviewed drawings'}, jobId);
            s.state.build.revisionId = s.state.head!;
            s.log({role:'tool', tool:'check', text:`STEP 读回：通过 ${summary.pass}，不通过 ${summary.fail}，未检查 ${summary.not_checked}，参考 ${summary.info}。`});
            s.setPhase('done');
          } catch (e) { delete s.state.hubProgress; s.state.error = String(e); s.setPhase('error'); }
          finally { s.state.running = false; s.save(); s.emitState(); }
        })()); return;
      }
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
