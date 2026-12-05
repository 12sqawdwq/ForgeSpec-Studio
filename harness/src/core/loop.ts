// One design session: phase state machine, gate, context shaping, event bridge and run driver.
import { Agent, type AgentEvent, type AgentMessage, type AgentTool } from "@earendil-works/pi-agent-core";
import type {
  AcceptanceRequest,
  BuildResult,
  Check,
  CheckedImage,
  DesignSpec,
  Gap,
  ImageRef,
  Phase,
  Question,
  SessionEvent,
  SessionState,
  TranscriptEntry,
} from "../../../contract/api.ts";
import { applyImageEvidence } from "./evidence.ts";
import type { Analysis, BuildOut, GeometryClient } from "./geometry.ts";
import type { ModelConfig } from "./model.ts";
import { SYSTEM_PROMPT } from "./prompt.ts";
import { compareInput, describeObservation, imageCamera, observeImage, reviewDrawing, type VisionConfig } from "./vision.ts";
import type { Store } from "./store.ts";
import { createTools, PHASE_TOOLS } from "./tools.ts";

export interface Internal {
  suggestions: Question[]; // analysis' suggested questions for required gaps
  analyzedGapIds: string[]; // gap ids the model has seen from analyze_gaps
  askedThisRun: boolean;
  checkRounds: number;
  structureErrors?: string[]; // errors from the last analysis; gaps are not computed while they exist
  answerCounts?: Record<string, number>; // gap id -> times the user answered it
  imageAnswers?: Record<string, string>;
  acceptance?: AcceptanceRequest; // evaluation probes; never shown to the model
  planRejection?: { text: string; count: number }; // the last image-plan rejection and how many times in a row
  repairRounds?: number; // failed checks sent back to the model in the current run
  toolCalls?: number; // tool calls in the current run, capped by MAX_TOOL_CALLS
}

export interface Deps {
  geo: GeometryClient;
  model: ModelConfig;
  store: Store;
  vision?: VisionConfig; // drawing review after the numeric checks pass; off without a key
}

const MAX_QUESTIONS = 3;
const MAX_REPAIR_ROUNDS = 2;
// A full engine takes about 30 calls; past this the model is going in circles, so code takes over.
export const MAX_TOOL_CALLS = 48;
/** The same image-plan rejection this many times in a row ends the run instead of retrying a box the model cannot correct. */
export const MAX_SAME_PLAN_REJECTIONS = 5;
const now = () => new Date().toISOString();

const STRUCTURE_GAP = "assembly:structure:";
const MAX_ANSWERS_PER_GAP = 2;

/** Value for one gap from an option mapping: keyed by gap id, by "partId.param", or by param when unambiguous. */
function mappingValue(m: Record<string, string | number>, gap: Gap, gaps: Gap[]): string | number | undefined {
  const byId = m[gap.id] ?? m[`${gap.partId}.${gap.param}`];
  if (byId !== undefined) return byId;
  const sameParam = gaps.filter((g) => g.param === gap.param).length;
  return sameParam === 1 && gap.param ? m[gap.param] : undefined;
}

/** Parses an option value like {"length_mm":300,"width_mm":300}; returns undefined for plain values. */
export function parseMapping(value: string): Record<string, string | number> | undefined {
  if (!value.trim().startsWith("{")) return undefined;
  try {
    const m = JSON.parse(value);
    return m && typeof m === "object" && !Array.isArray(m) ? m : undefined;
  } catch {
    return undefined;
  }
}

/** Total copies of each part, through nested subassemblies. */
export function partQty(d: DesignSpec): Map<string, number> {
  const qty = new Map<string, number>();
  const defs = new Map((d.assemblies ?? []).map((a) => [a.id, a]));
  const walk = (instances: DesignSpec["assembly"]["instances"], mult: number, depth: number) => {
    for (const i of instances) {
      if (i.partId) qty.set(i.partId, (qty.get(i.partId) ?? 0) + i.qty * mult);
      else if (i.assemblyId && depth < 3) walk(defs.get(i.assemblyId)?.instances ?? [], i.qty * mult, depth + 1);
    }
  };
  walk(d.assembly.instances, 1, 0);
  return qty;
}

export class DesignSession {
  state: SessionState;
  internal: Internal;
  readonly geo: GeometryClient;
  private readonly deps: Deps;
  private readonly agent: Agent;
  private readonly tools: Record<string, AgentTool<any>>;
  private readonly listeners = new Set<(e: SessionEvent) => void>();
  private runQueue: Promise<void> = Promise.resolve();

  constructor(deps: Deps, state: SessionState, internal: Internal, messages?: AgentMessage[]) {
    this.deps = deps;
    this.geo = deps.geo;
    this.state = state;
    this.internal = internal;
    this.tools = createTools(this);
    this.agent = new Agent({
      initialState: { systemPrompt: SYSTEM_PROMPT, model: deps.model.model, tools: this.phaseTools(), thinkingLevel: deps.model.thinkingLevel },
      streamFn: deps.model.models.streamSimple.bind(deps.model.models),
      toolExecution: "sequential",
      beforeToolCall: async ({ toolCall }) => this.gate(toolCall.name, toolCall.arguments as any),
      transformContext: async (msgs) => this.shapeContext(msgs),
      prepareNextTurnWithContext: ({ context }) => ({ context: { ...context, tools: this.phaseTools() } }),
    });
    if (messages?.length) this.agent.state.messages = messages;
    this.agent.subscribe((e) => this.bridge(e));
  }

  // ---- phase machine -------------------------------------------------------------------
  phaseTools(): AgentTool<any>[] {
    return PHASE_TOOLS[this.state.phase].map((n) => this.tools[n]);
  }

  setPhase(phase: Phase) {
    this.state.phase = phase;
    this.emitState();
  }

  // ---- gate ------------------------------------------------------------------------------
  gate(name: string, args: any): { block: true; reason: string; terminate?: boolean } | undefined {
    if (this.internal.askedThisRun) return { block: true, reason: "questions are pending; stop and wait for the user", terminate: true };
    this.internal.toolCalls = (this.internal.toolCalls ?? 0) + 1;
    if (this.internal.toolCalls > MAX_TOOL_CALLS) {
      if (this.internal.toolCalls === MAX_TOOL_CALLS + 1) this.log({ role: "tool", tool: name, text: `${name}: tool budget of ${MAX_TOOL_CALLS} calls used up; the harness continues in code` });
      return { block: true, reason: `tool budget of ${MAX_TOOL_CALLS} calls for this run is used up; stop`, terminate: true };
    }
    if (!PHASE_TOOLS[this.state.phase].includes(name)) return { block: true, reason: `${name} is not available in phase ${this.state.phase}` };
    const required = this.state.gaps.filter((g) => g.required);
    if (name === "build" && required.length) {
      return { block: true, reason: `build refused: required gaps remain: ${required.map((g) => g.id).join(", ")}` };
    }
    if (name === "ask_user") {
      const qs: any[] = args?.questions ?? [];
      if (!qs.length) return { block: true, reason: "ask_user needs at least one question" };
      if (qs.length > MAX_QUESTIONS) return { block: true, reason: `at most ${MAX_QUESTIONS} questions per round` };
      const known = new Set(this.internal.analyzedGapIds);
      const bad = qs.flatMap((q) => (q.gapIds ?? []) as string[]).filter((id) => !known.has(id));
      if (bad.length) return { block: true, reason: `unknown gap ids ${bad.join(", ")}; use ids returned by analyze_gaps: ${[...known].join(", ")}` };
      const ids: string[] = qs.flatMap((q) => q.gapIds ?? []);
      const answered = ids.filter(id => Object.hasOwn(this.internal.imageAnswers ?? {}, id));
      if (answered.length) return { block: true, reason: `Apply the recorded image decisions for ${answered.join(", ")} instead of asking again. Keep unsupported geometry blocked.` };
      if (ids.some((id) => id.startsWith(STRUCTURE_GAP)))
        return { block: true, reason: "structural errors are not questions for the user; fix the assembly with decompose in parametrize" };
      const stuck = new Set(this.stuckGaps().map((g) => g.id));
      const repeated = ids.filter((id) => stuck.has(id));
      if (repeated.length)
        return {
          block: true,
          reason: `${repeated.join(", ")} were already answered ${MAX_ANSWERS_PER_GAP} times and are still open; asking again will not resolve them. Change the related params (part size, fastener size, hole count) with set_params, or explain the conflict to the user.`,
        };
      const sugOptions = new Map(this.internal.suggestions.map((q) => [q.gapIds[0], q.options.length]));
      for (const q of qs) {
        const gapIds: string[] = q.gapIds ?? [];
        if (this.isPlanQuestion(gapIds)) {
          if (gapIds.length > 1) return { block: true, reason: "Ask about the unmapped shape or interface separately from dimensions." };
          continue;
        }
        if (!(q.options ?? []).length && !(gapIds.length === 1 && sugOptions.get(gapIds[0])))
          return { block: true, reason: `question "${q.text}" has no options; give 2-4 options with exactly one marked recommended` };
        // One answer is written to every gap of a question, so a question that covers several params
        // needs option values that say which value goes to which param.
        const gaps = gapIds.map((id) => this.state.gaps.find((g) => g.id === id)).filter((g): g is Gap => !!g?.param);
        if (gaps.length < 2) continue;
        const broken = (q.options ?? []).filter((o: any) => {
          const m = parseMapping(String(o?.value ?? ""));
          return !m || gaps.some((g) => mappingValue(m, g, gaps) === undefined);
        });
        if (broken.length)
          return {
            block: true,
            reason: `question "${q.text}" covers several params; each option value must be a JSON object keyed by gap id, e.g. ${JSON.stringify(Object.fromEntries(gaps.map((g) => [g.id, 0])))}. Or ask one question per gap.`,
          };
      }
    }
    return undefined;
  }

  // ---- context shaping -------------------------------------------------------------------
  shapeContext(messages: AgentMessage[]): AgentMessage[] {
    const lastAssistant = messages.map((m) => m.role).lastIndexOf("assistant");
    const shaped = messages.map((m, i): AgentMessage => {
      if (m.role !== "toolResult" || i > lastAssistant) return m;
      const summary = (m.details as any)?.summary ?? m.content.map((c) => (c.type === "text" ? c.text : "")).join(" ");
      return { ...m, content: [{ type: "text", text: String(summary).split("\n")[0].slice(0, 200) }] };
    });
    shaped.push({ role: "user", content: `[harness state, not from the user]\n${this.stateDigest()}`, timestamp: Date.now() });
    return shaped;
  }

  stateDigest(): string {
    const lines = [`phase: ${this.state.phase}; tools now: ${PHASE_TOOLS[this.state.phase].join(", ") || "none"}`];
    // The main model gets the vision model's observations as text, never the image content.
    if (this.state.images.length) {
      const label = (i: ImageRef) => (i.role ? `${i.name} (user says ${i.role})` : i.name);
      lines.push(`images from the user (printed dimensions are the user's values; a drawn hole Ø is clearance_diameter_mm; sizes come only from printed dimensions or scale references):`);
      for (const i of this.state.images) lines.push(`- ${label(i)}: ${i.observation ? `imageId=${i.id} ${JSON.stringify(i.observation)}` : "not observed (no vision model)"}`);
    }
    lines.push(this.state.design ? `design: ${this.designSummary()}` : "design: none yet");
    lines.push(`gaps: ${this.gapSummary()}`);
    if (this.internal.imageAnswers) lines.push(`User decisions on image gaps (not measurements): ${JSON.stringify(this.internal.imageAnswers)}`);
    if (this.state.questions.length) lines.push(`open questions: ${this.state.questions.map((q) => q.id).join(", ")}`);
    if (this.state.build) lines.push(`build ${this.state.build.jobId}: ${this.state.build.checks.filter((c) => c.status === "fail").length} failing checks`);
    return lines.join("\n");
  }

  designSummary(): string {
    const d = this.state.design;
    if (!d) return "none";
    const qty = partQty(d);
    const mates = (ms: DesignSpec["assembly"]["mates"]) => ms.map((m) => `${m.a.instanceId}.${m.a.interface}-${m.type}-${m.b.instanceId}.${m.b.interface}`).join(", ") || "none";
    const subs = (d.assemblies ?? []).map((a) =>
      ` | subassembly ${a.id}: ${a.instances.map((i) => `${i.id}=${i.partId ?? `@${i.assemblyId}`}x${i.qty}`).join(" ")}; ports ${(a.ports ?? []).map((p) => `${p.name}->${p.instanceId}.${p.interface}`).join(", ") || "none"}; mates ${mates(a.mates)}`).join("");
    return d.parts
      .map((p) => {
        const head = p.kind === "standard" ? `${p.standard?.standard} ${p.standard?.designation}` : `${p.family}`;
        const params = p.params.map((x) => `${x.name}=${x.value ?? "?"}(${x.source})`).join(" ");
        return `[${p.id}] ${p.name} ${head} x${qty.get(p.id) ?? 0}: ${params}`;
      })
      .join(" | ") + ` | top: ${d.assembly.instances.map((i) => `${i.id}=${i.partId ?? `@${i.assemblyId}`}x${i.qty}`).join(" ")}; mates ${mates(d.assembly.mates)}` + subs;
  }

  gapSummary(): string {
    if (!this.state.gaps.length) return "none";
    return this.state.gaps.map((g) => `${g.id}${g.required ? " [REQUIRED]" : ""}${g.ruleId ? ` (rule ${g.ruleId})` : ""}: ${g.message}`).join("; ");
  }

  // ---- design state helpers used by tools -----------------------------------------------
  private isPlanQuestion(ids: string[]) {
    return this.state.gaps.some((g) => ids.includes(g.id) && g.ruleId === "image.unresolved");
  }

  questionRegions(gapIds: string[]): Pick<Question, "regions"> {
    const regions = new Map<string, NonNullable<Question["regions"]>[number]>();
    for (const gap of this.state.gaps.filter((g) => gapIds.includes(g.id))) {
      const part = this.state.design?.parts.find((p) => p.id === gap.partId);
      const param = part?.params.find((p) => p.name === gap.param);
      const evidence = gap.evidence?.length ? gap.evidence : param?.evidence?.length ? param.evidence : part?.evidence;
      for (const { imageId, box } of evidence ?? []) {
        if (this.state.images.some((image) => image.id === imageId && image.observation))
          regions.set(`${imageId}:${box.join()}`, { imageId, box });
      }
    }
    return regions.size ? { regions: [...regions.values()] } : {};
  }

  applyAnalysis(a: Analysis) {
    this.dropAcceptanceEvidence();
    this.state.design = a.design;
    for (const part of a.design.parts) for (const param of part.params) for (const sample of param.measurement?.samples ?? []) {
      if (!sample.lowConfidence || param.source === "user") continue;
      const image = this.state.images.find(i => i.id === sample.imageId);
      const o = image?.observation;
      if (!image || o?.kind !== "photo") continue;
      const refs = o.scaleRefs.filter(r => r.kind === "ruler" && r.check?.ok && r.box?.join() === sample.scaleBox.join());
      const fi = o.features.findIndex(f => f.axis === sample.axis && f.box.join() === sample.box.join());
      if (refs.length !== 1 || fi < 0) continue;
      const id = `ruler-plane:${image.id}:${o.scaleRefs.indexOf(refs[0])}:${fi}`;
      if (this.internal.imageAnswers?.[id] || a.gaps.some(g => g.id === id)) continue;
      const text = `For ${part.name} (${param.name}), can the highlighted object span and ruler be treated as lying in the same plane in this photograph?`;
      const evidence = [sample.box, sample.scaleBox].map(box => ({ imageId: image.id, box }));
      a.gaps.unshift({ id, kind: "missing", required: true, message: text, evidence });
      a.questions.unshift({ id, gapIds: [id], text, why: "The scale passed the pixel check. Accepting this assumption uses the projected size for a reference design, not an inspected dimension.", options: [{ label: "Confirm same plane", value: "yes" }, { label: "No or unknown", value: "unknown" }], allowOther: false });
    }
    if (a.gaps.some(g => g.required)) {
      for (const image of this.state.images) for (const [i, ref] of (image.observation?.scaleRefs ?? []).entries()) {
        const id = `ruler-unit:${image.id}:${i}`;
        if (!ref.box || ref.confirmedUnit || ref.check?.ok !== false || !ref.check.needsUnit || this.internal.imageAnswers?.[id]) continue;
        const text = `What unit do the numbered labels on this ruler use (${ref.description})?`;
        a.gaps.unshift({ id, kind: "missing", required: true, message: text, evidence: [{ imageId: image.id, box: ref.box }] });
        a.questions.unshift({ id, gapIds: [id], text, why: "The unit applies only to this ruler; its ticks and the object span are checked separately.", options: ["mm", "cm", "unknown"].map(value => ({ value, label: value })), allowOther: true });
      }
    }
    this.state.gaps = a.gaps;
    this.internal.suggestions = a.questions.filter(q => !q.gapIds.some(id => Object.hasOwn(this.internal.imageAnswers ?? {}, id))).map((q) => ({ ...q, ...this.questionRegions(q.gapIds) }));
    const open = new Set(a.gaps.filter((g) => g.required).map((g) => g.id));
    this.state.questions = this.state.questions.filter((q) => q.gapIds.some((id) => open.has(id)));
    this.emitState();
  }

  /** Evidence describes the job it measured; once the design is analyzed again it may no longer match. */
  private dropAcceptanceEvidence() {
    if (this.state.build) delete this.state.build.acceptanceEvidence;
  }

  async reanalyze(images?: ImageRef[], affectedPartIds?: string[]): Promise<Analysis> {
    this.dropAcceptanceEvidence();
    const a = await this.geo.analyze(this.state.design, images, affectedPartIds);
    if (!a.errors.length) {
      this.internal.structureErrors = [];
      this.applyAnalysis(a);
      return a;
    }
    // A structural error stops the analysis before it computes gaps; replace the old gaps instead of
    // keeping them stale, and keep them away from the user: the model fixes them with decompose.
    this.internal.structureErrors = a.errors;
    this.internal.suggestions = [];
    this.state.questions = [];
    this.state.gaps = a.errors.map((message, i) => ({ id: `${STRUCTURE_GAP}${i}`, kind: "conflict", message, required: true }));
    this.emitState();
    return a;
  }

  /** Gaps the user answered MAX_ANSWERS_PER_GAP times that are still open: asking again cannot fix them. */
  stuckGaps(): Gap[] {
    const counts = this.internal.answerCounts ?? {};
    return this.state.gaps.filter((g) => g.required && (counts[g.id] ?? 0) >= MAX_ANSWERS_PER_GAP);
  }

  writeParams(changes: { partId: string; name: string; value: number | string }[]): string[] {
    const d = this.state.design;
    if (!d) return ["no design yet; call decompose first"];
    const errors: string[] = [];
    for (const c of changes) {
      if (c.name === "qty") {
        const insts = [d.assembly, ...(d.assemblies ?? [])].flatMap((a) => a.instances).filter((i) => i.partId === c.partId);
        const qty = Math.round(Number(c.value));
        if (!insts.length) errors.push(`unknown part ${c.partId}`);
        else if (!Number.isFinite(qty) || qty < 1) errors.push(`qty must be a positive integer, got '${c.value}'`);
        else for (const i of insts) i.qty = qty;
        continue;
      }
      const part = d.parts.find((p) => p.id === c.partId);
      if (!part) {
        errors.push(`unknown part ${c.partId}`);
        continue;
      }
      const value = typeof c.value === "string" && c.value.trim() !== "" && !Number.isNaN(Number(c.value)) && /_mm$|count|holes_per/.test(c.name) ? Number(c.value) : c.value;
      const existing = part.params.find((x) => x.name === c.name);
      if (existing) Object.assign(existing, { value, source: "user", rule: undefined });
      else part.params.push({ name: c.name, label: c.name, value, source: "user", required: false });
    }
    return errors;
  }

  recordQuestions(raw: any[]): Question[] {
    const byGap = new Map(this.internal.suggestions.map((q) => [q.gapIds[0], q]));
    const units = this.internal.suggestions.filter(q => /^ruler-(unit|plane):/.test(q.id));
    if (units.length) {
      this.state.questions = units.slice(0, MAX_QUESTIONS);
      this.internal.askedThisRun = true;
      this.setPhase("clarify");
      return this.state.questions;
    }
    const questions = raw.slice(0, MAX_QUESTIONS).map((q, i): Question => {
      // The analysis' suggested options set a single param, so they only fit single-gap questions.
      const sug = q.gapIds.length === 1 ? byGap.get(q.gapIds[0]) : undefined;
      // Option values are written back as params, so the analysis' options win when it has them.
      let options = (sug?.options.length ? sug.options : q.options ?? []).map((o: any) => ({ label: String(o.label), value: String(o.value), ...(o.recommended ? { recommended: true } : {}) }));
      if (this.isPlanQuestion(q.gapIds)) options = (q.options ?? []).map((o: any) => ({ label: String(o.label), value: String(o.value), ...(o.accepts ? { accepts: true } : {}) }));
      else if (options.length && !options.some((o: any) => o.recommended)) {
        const rec = sug?.options.find((o) => o.recommended)?.value;
        options = options.map((o: any, j: number) => ((rec ? o.value === rec : j === 0) ? { ...o, recommended: true } : o));
      }
      const gap = this.state.gaps.find((g) => g.id === q.gapIds[0]);
      return { id: sug?.id ?? `q:${q.gapIds[0]}:${i}`, gapIds: q.gapIds, partId: gap?.partId, ...this.questionRegions(q.gapIds), text: q.text || sug?.text || gap?.message || "", why: q.why || sug?.why || gap?.message || "", options, allowOther: true };
    });
    this.state.questions = questions;
    this.internal.askedThisRun = true;
    this.setPhase("clarify");
    return questions;
  }

  async runBuild(): Promise<BuildOut> {
    if (!this.state.design) return { ok: false, errors: ["no design"] };
    const required = this.state.gaps.filter((g) => g.required);
    if (required.length) return { ok: false, errors: [`build refused: required gaps remain: ${required.map((g) => g.id).join(", ")}`] };
    const out = await this.geo.build(this.state.design);
    if (!out.ok) {
      this.dropAcceptanceEvidence();
      return out;
    }
    if (out.design) this.state.design = out.design;
    const base = `/api/sessions/${this.state.id}/artifacts/${out.jobId}`;
    this.state.build = {
      jobId: out.jobId!,
      artifacts: { glb: `${base}.glb`, step: `${base}.step`, stl: `${base}.stl`, report: `${base}.report.json`, drawing: `${base}.drawing.svg` },
      checks: [],
      bboxMm: out.bboxMm,
    };
    this.deps.store.saveBuild(out.jobId!, this.state.id);
    this.setPhase("check");
    return out;
  }

  async runCheck(): Promise<Check[]> {
    const b = this.state.build as BuildResult;
    const { checks } = await this.geo.check(b.jobId);
    this.internal.checkRounds += 1;
    const rounds = this.internal.repairRounds ?? 0;
    if (!checks.some((c) => c.status === "fail") && this.deps.vision && this.state.design) {
      checks.push(await this.visionCheck(b.jobId, this.inAgentRun && rounds < MAX_REPAIR_ROUNDS));
    }
    for (const image of this.state.images) checks.push(...await this.inputChecks(b.jobId, image));
    if (this.state.images.length) this.deps.store.saveReviewedChecks(b.jobId, checks);
    b.checks = checks;
    if (this.internal.acceptance) b.acceptanceEvidence = await this.acceptanceEvidence(b.jobId, this.internal.acceptance);
    const failed = checks.filter((c) => c.status === "fail");
    if (failed.length && this.inAgentRun && rounds < MAX_REPAIR_ROUNDS) {
      // Back to parametrize with the failures; the model repairs, then code rebuilds and re-checks.
      this.internal.repairRounds = rounds + 1;
      this.setPhase("parametrize");
    } else {
      if (failed.length) this.log({ role: "tool", tool: "check", text: `check: finished with ${failed.length} failing check(s) after ${rounds} repair round(s)` });
      this.setPhase("done");
    }
    return checks;
  }

  private async acceptanceEvidence(jobId: string, { caseId, probes }: AcceptanceRequest): Promise<BuildResult["acceptanceEvidence"]> {
    try {
      return { caseId, evidence: (await this.geo.measure(jobId, probes)).evidence };
    } catch (err) {
      // Fallback: a failed measurement leaves every requirement unverified instead of dropping it.
      const missing = `measurement of ${jobId} failed: ${err instanceof Error ? err.message : String(err)}`;
      return { caseId, evidence: probes.map((p) => ({ requirementId: p.requirementId, missing })) };
    }
  }

  private async inputChecks(jobId: string, image: ImageRef): Promise<Check[]> {
    const checks: Check[] = [];
    const add = (category: string, status: Check["status"], message: string) => checks.push({
      id: `input:${image.id}:${category}`, scope: category.endsWith("shape") && this.state.design?.parts.length === 1 ? "part" : "assembly",
      status, message: `${image.name}: ${message}`,
    });
    try {
      const data = this.deps.store.imageFile(this.state.id, image.id)!.data;
      const camera = await imageCamera(image, data, this.deps.vision);
      if (!camera) throw new Error("no reliable whole-object camera; provide an aligned view");
      const masked = !camera.estimated && image.observation?.kind === "cad_screenshot" && image.mime === "image/png";
      const { png, silhouette } = await this.geo.inputView(jobId, camera, masked ? data.toString("base64") : undefined);
      const pose = `${camera.estimated ? "estimated " : ""}orthographic az/el/roll ${camera.azimuth}/${camera.elevation}/${camera.roll}`;
      if (silhouette) {
        const { iou, inputHoles, renderHoles } = silhouette;
        const mismatch = iou < 0.75 || inputHoles !== renderHoles;
        add(mismatch ? "shape" : "mask", mismatch ? "fail" : "pass", `${pose}; silhouette IoU ${iou}; visible openings: input ${inputHoles}, render ${renderHoles}`);
      }
      if (!this.deps.vision) throw new Error("paired vision review unavailable");
      const r = await compareInput(this.deps.vision, image, data, png);
      add(`review:${r.category}`, r.category === "match" ? "pass" : r.category === "insufficient" ? "warn" : "fail", `${pose}; ${r.message}`);
    } catch (err) {
      // Fallback: keep independent checks, and disclose which image could not be verified.
      add("insufficient", "warn", err instanceof Error ? err.message : String(err));
    }
    return checks;
  }

  /** Secondary gate: a vision model reviews the drawing. A rejection fails only while repair
   * rounds remain; after that, or when the review itself fails, it is a warning. */
  private async visionCheck(jobId: string, canRepair: boolean): Promise<Check> {
    const id = "vision:review";
    try {
      const res = await this.geo.file(jobId, "drawing.png");
      if (!res.ok) throw new Error(`drawing.png -> ${res.status}`);
      const r = await reviewDrawing(this.deps.vision!, new Uint8Array(await res.arrayBuffer()), this.state.design!);
      if (r.verdict === "pass") return { id, scope: "assembly", status: "pass", message: `视觉评审（${this.deps.vision!.model}）通过：${r.summary}` };
      return { id, scope: "assembly", status: canRepair ? "fail" : "warn", message: `视觉评审（${this.deps.vision!.model}）发现问题：${r.issues.join("；")}` };
    } catch (err) {
      // Fallback: an unavailable or unparsable review never blocks a design the numeric checks passed.
      return { id, scope: "assembly", status: "warn", message: `视觉评审未完成：${err instanceof Error ? err.message : String(err)}` };
    }
  }

  // ---- event bridge ----------------------------------------------------------------------
  subscribe(fn: (e: SessionEvent) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  private emit(e: SessionEvent) {
    for (const fn of this.listeners) fn(e);
  }

  emitState() {
    this.emit({ type: "state", state: this.state });
  }

  log(entry: Omit<TranscriptEntry, "at">) {
    this.state.transcript.push({ ...entry, at: now() });
  }

  private bridge(e: AgentEvent) {
    if (e.type === "message_update" && e.assistantMessageEvent.type === "text_delta") {
      this.emit({ type: "text_delta", delta: e.assistantMessageEvent.delta });
    } else if (e.type === "tool_execution_start") {
      this.emit({ type: "tool", name: e.toolName, status: "start" });
    } else if (e.type === "tool_execution_end") {
      const summary = (e.result?.details as any)?.summary ?? e.result?.content?.[0]?.text?.split("\n")[0] ?? "";
      this.log({ role: "tool", tool: e.toolName, text: `${e.toolName}: ${e.isError ? "rejected — " : ""}${summary}` });
      this.emit({ type: "tool", name: e.toolName, status: "end", summary });
      this.emitState();
    } else if (e.type === "message_end" && e.message.role === "assistant") {
      const text = e.message.content.filter((c) => c.type === "text").map((c: any) => c.text).join("").trim();
      if (text) this.log({ role: "assistant", text });
      if (e.message.stopReason === "error") this.state.error = e.message.errorMessage;
      const u = e.message.usage;
      if (u) {
        const t = (this.state.usage ??= { requests: 0, input: 0, cacheRead: 0, output: 0, costUsd: 0 });
        t.requests += 1;
        t.input += u.input;
        t.cacheRead += u.cacheRead;
        t.output += u.output;
        t.costUsd += u.cost?.total ?? 0;
      }
    }
  }

  // ---- run driver ------------------------------------------------------------------------
  private async checkPhotoPixels(image: ImageRef) {
    const o = image.observation!;
    const { checks, edges } = await this.geo.verifyScale(this.deps.store.imageFile(this.state.id, image.id)!.data, o);
    checks.forEach((check, i) => { if (check) o.scaleRefs[i].check = check; });
    edges.forEach((edge, i) => { if (edge) o.features[i].edgeCheck = edge; });
  }

  /** Reads each image with the vision model into a structured observation, one transcript entry per
   * image. A failed call or an unparsable reply throws: the session ends in error instead of guessing. */
  async observe(images: ImageRef[], note = "") {
    this.setPhase("observe");
    const vision = this.deps.vision;
    // The calls run in parallel (each takes tens of seconds); results are logged in upload order.
    this.emit({ type: "tool", name: "observe", status: "start" });
    const candidates = this.state.design?.parts.map((p) => ({ partId: p.id, name: p.name, params: p.params.map((x) => x.name) }));
    const brief = [this.state.prompt, note, candidates && `Tag a visible feature with its matching partId and param from these candidates: ${JSON.stringify(candidates)}. Leave uncertain matches unassigned.`].filter(Boolean).join("\n");
    const results = await Promise.allSettled(
      images.map(async (image) => {
        if (!vision) throw new Error("no vision model configured");
        return observeImage(vision, image, this.deps.store.imageFile(this.state.id, image.id)!.data, brief, undefined,
          message => this.log({ role: "tool", tool: "observe", text: `${image.name}: ${message}` }));
      }),
    );
    const errors: string[] = [];
    const observed: ImageRef[] = [];
    results.forEach((r, i) => {
      const image = images[i];
      if (r.status === "fulfilled") {
        image.observation = r.value;
        this.log({ role: "tool", tool: "observe", text: `observe: ${describeObservation(image.name, r.value)}` });
        observed.push(image);
      } else {
        const message = `observe ${image.name}: ${r.reason instanceof Error ? r.reason.message : String(r.reason)}`;
        this.log({ role: "tool", tool: "observe", text: `observe: rejected — ${message}` });
        errors.push(message);
      }
    });
    // A photographed ruler scales nothing until geometry checks the span against the original pixels.
    for (const image of observed) {
      const o = image.observation!;
      if (o.kind !== "photo" || !o.scaleRefs.some((r) => r.kind === "ruler")) continue;
      try {
        await this.checkPhotoPixels(image);
      } catch (err) {
        // Fallback: an unavailable check leaves every ruler unverified, so none of them scales a measurement.
        for (const r of o.scaleRefs) if (r.kind === "ruler") r.check = { ok: false, reason: `pixel check unavailable: ${err instanceof Error ? err.message : String(err)}`.slice(0, 200) };
      }
      const lines = o.scaleRefs.filter((r) => r.check).map((r) => r.check!.ok ? `${r.description}: ${r.check!.lengthMm} mm (${r.check!.basis})` : `${r.description}: unverified (${r.check!.reason})`);
      this.log({ role: "tool", tool: "observe", text: `scale check ${image.name}: ${lines.join("; ")}` });
    }
    this.emit({ type: "tool", name: "observe", status: "end", summary: errors.length ? "error" : `observed ${images.length} image(s)` });
    this.save();
    this.emitState();
    if (errors.length) throw new Error(errors.join("; "));
  }

  /** Images added in a later turn: store, observe, then back to parametrize (decompose without a design);
   * the agent runs only when text came with the images. */
  async addImages(images: CheckedImage[], text: string) {
    try {
      this.state.running = true;
      const added = this.deps.store.addImages(this.state.id, images);
      this.state.images.push(...added);
      this.log({ role: "user", text: text || `added ${added.length} image(s)`, images: added.map((i) => i.id) });
      const unread = this.state.images.filter((image) => !image.observation);
      await this.observe(unread, text);
      this.state.questions = [];
      this.state.error = undefined;
      this.internal.checkRounds = 0;
      this.setPhase(this.state.design ? "parametrize" : "decompose");
      if (this.state.design) {
        const affected = applyImageEvidence(this.state.design, unread);
        if (affected.length) this.state.build = null;
        const a = await this.reanalyze(unread, affected);
        if (!text && a.errors.length) throw new Error(a.errors.join("; "));
        if (!text) {
          const stuck = new Set(this.stuckGaps().map((g) => g.id));
          this.state.questions = this.internal.suggestions.filter((q) => !q.gapIds.some((id) => stuck.has(id))).slice(0, MAX_QUESTIONS);
          if (this.state.questions.length) this.setPhase("clarify");
        }
      }
      if (text) return await this.run(text, { log: false });
      this.state.running = false;
      this.save();
      this.emitState();
    } catch (err) {
      this.fail(err);
    }
  }

  /** Serialize agent runs; resolves when this run and its fallbacks are finished. */
  run(text: string, opts: { log?: boolean } = {}): Promise<void> {
    if (opts.log !== false) this.log({ role: "user", text });
    const next = this.runQueue.then(() => this.runOnce(text));
    this.runQueue = next.catch(() => undefined);
    return next;
  }

  private async runOnce(text: string) {
    this.state.running = true;
    this.state.error = undefined;
    this.internal.askedThisRun = false;
    this.internal.repairRounds = 0;
    this.internal.toolCalls = 0;
    this.inAgentRun = true;
    this.emitState();
    try {
      await this.prompt(text);
      // Workaround: models sometimes stop with prose instead of calling the phase's tool.
      // Nudge once, then drive deterministic phases in code.
      const budget = () => (this.internal.toolCalls ?? 0) <= MAX_TOOL_CALLS;
      if (["decompose", "parametrize", "build", "check"].includes(this.state.phase) && !this.state.error && budget()) {
        const tool = PHASE_TOOLS[this.state.phase].at(-1);
        await this.prompt(`[harness] Phase ${this.state.phase} is not finished. Call ${tool} now.`);
      }
      // Failed checks put the phase back to parametrize; give the model the failures, at most
      // MAX_REPAIR_ROUNDS times, and let code rebuild and re-check after each repair.
      for (let prompts = 0; (await this.driveInCode()) === "repair" && !this.state.error && budget() && prompts < MAX_REPAIR_ROUNDS; prompts++) {
        await this.prompt(this.repairPrompt());
      }
      const failing = this.state.build?.checks.filter((c) => c.status === "fail").length ?? 0;
      if (this.state.phase === "parametrize" && failing && !this.state.error) {
        this.log({ role: "tool", tool: "check", text: `check: finished with ${failing} failing check(s) after ${this.internal.repairRounds ?? 0} repair round(s)` });
        this.setPhase("done");
      }
    } catch (err) {
      this.state.error = err instanceof Error ? err.message : String(err);
    } finally {
      this.inAgentRun = false;
      if (this.state.error) this.state.phase = "error";
      this.state.running = false;
      this.save();
      this.emitState();
    }
  }

  private async prompt(text: string) {
    this.agent.state.tools = this.phaseTools();
    await this.agent.prompt(text);
    if (this.agent.state.errorMessage) this.state.error = this.agent.state.errorMessage;
  }

  /** Fallback: finish the phases that need no model judgment. */
  async driveInCode(): Promise<"repair" | void> {
    for (let i = 0; i < 8; i++) {
      const phase = this.state.phase;
      if (phase === "decompose" && (this.internal.toolCalls ?? 0) > MAX_TOOL_CALLS) {
        this.state.error = "Decomposition did not produce a located assembly within the tool budget.";
        return;
      }
      if (phase === "clarify" && this.stuckGaps().length) {
        this.state.questions = [];
        this.state.error = `Unsupported with the confirmed parameters: ${this.stuckGaps().map(g => `${g.id}: ${g.message}`).join("; ")}`;
        return;
      }
      if (phase === "parametrize" && this.state.build?.checks.some((c) => c.status === "fail") && this.awaitingRepair()) {
        if (this.inAgentRun) return "repair"; // the model has not acted on the failures yet
        this.setPhase("done");
      } else if (phase === "parametrize" && this.state.design) {
        const a = await this.reanalyze();
        if (a.errors.length) return void (this.state.error = `装配结构有错误，模型未能修正：${a.errors.join("；")}`);
        this.setPhase(a.gaps.some((g) => g.required) ? "clarify" : "build");
      } else if (phase === "clarify" && !this.state.questions.length) {
        const required = new Set(this.state.gaps.filter((g) => g.required).map((g) => g.id));
        if (!required.size) this.setPhase("build");
        else {
          this.state.questions = this.internal.suggestions.filter((q) => q.gapIds.some((id) => required.has(id))).slice(0, MAX_QUESTIONS);
          if (!this.state.questions.length) return void (this.state.error = `无法将已确认的选择应用到模型：${this.gapSummary()}`);
          this.log({ role: "tool", tool: "ask_user", text: `ask_user: asked ${this.state.questions.length} suggested question(s) (harness fallback)` });
        }
      } else if (phase === "build") {
        const out = await this.runBuild();
        if (!out.ok) return void (this.state.error = (out.errors ?? []).join("; ") || "build refused");
      } else if (phase === "check") {
        await this.runCheck();
      } else return;
    }
  }

  /** Write answers as user params, re-run the analysis, and continue the loop. */
  async answer(answers: { questionId: string; value: string }[], acceptRecommended = false) {
    this.state.running = true;
    this.emitState();
    const chosen = new Map(answers.map((a) => [a.questionId, a.value]));
    if (acceptRecommended) {
      for (const q of this.state.questions) {
        if (this.isPlanQuestion(q.gapIds) || /^ruler-(unit|plane):/.test(q.id)) continue;
        const rec = q.options.find((o) => o.recommended) ?? q.options[0];
        if (!chosen.has(q.id) && rec) chosen.set(q.id, rec.value);
      }
    }
    const lines: string[] = [];
    const unresolved: string[] = [];
    const planAnswers: string[] = [];
    const changes: { partId: string; name: string; value: string | number }[] = [];
    const unitImages = new Set<ImageRef>();
    let planeConfirmed = false;
    for (const q of this.state.questions) {
      const value = chosen.get(q.id);
      if (value === undefined) continue;
      if (q.id.startsWith("ruler-plane:")) {
        const [, imageId, ri, fi] = q.id.split(":");
        const o = this.state.images.find(i => i.id === imageId)?.observation;
        const ref = o?.scaleRefs[Number(ri)], feature = o?.features[Number(fi)];
        if (value === "yes" && ref?.check?.ok && feature?.axis) {
          (ref.userPlaneFeatureBoxes ??= []).push(feature.box);
          planeConfirmed = true;
        } else if (value !== "unknown") { chosen.delete(q.id); continue; }
        (this.internal.imageAnswers ??= {})[q.id] = value;
        this.log({ role: "user", text: `${q.text} -> ${value}` });
        continue;
      }
      if (q.id.startsWith("ruler-unit:")) {
        const [, imageId, index] = q.id.split(":");
        const image = this.state.images.find(i => i.id === imageId);
        const ref = image?.observation?.scaleRefs[Number(index)];
        const unit = /^(?:the ruler is in\s+)?(mm|cm)[.!]?$/i.exec(value.trim())?.[1].toLowerCase();
        if (image && ref && (unit === "mm" || unit === "cm")) {
          ref.confirmedUnit = unit;
          unitImages.add(image);
          this.log({ role: "user", text: `${q.text} -> ${unit}` });
        } else if (value === "unknown") (this.internal.imageAnswers ??= {})[q.id] = "unknown";
        else chosen.delete(q.id);
        continue;
      }
      const label = q.options.find((o) => o.value === value)?.label ?? value;
      if (this.isPlanQuestion(q.gapIds)) {
        for (const id of q.gapIds) (this.internal.imageAnswers ??= {})[id] = `${q.text} -> ${label}`;
        if (q.options.find((o) => o.value === value)?.accepts && this.state.design) {
          // The user accepted the modeled shape: drop the gap here instead of relying on the model to re-plan.
          const ids = new Set(q.gapIds.map((id) => id.replace(/^image:/, "")));
          const accepted = (this.state.design.imageGaps ?? []).filter((g) => ids.has(g.id));
          this.state.design.imageGaps = (this.state.design.imageGaps ?? []).filter((g) => !ids.has(g.id));
          for (const g of accepted) {
            const part = this.state.design.parts.find((p) => p.id === g.partId);
            if (part) part.function = `${part.function ?? ""} User accepted as illustrative: ${g.message} -> ${label}`.trim();
          }
          lines.push(`${q.text} -> ${label}`);
          continue;
        }
        planAnswers.push(`${q.gapIds.join(", ")}: ${q.text} -> ${label}`);
        continue;
      }
      const gaps = q.gapIds.map((id) => this.state.gaps.find((g) => g.id === id)).filter((g) => g?.partId && g.param) as Gap[];
      const m = parseMapping(value);
      if (gaps.length <= 1) {
        // A model may also give a single-gap option as a mapping; write the value it holds, not the JSON.
        const single = m && gaps[0] ? (mappingValue(m, gaps[0], gaps) ?? (Object.keys(m).length === 1 ? Object.values(m)[0] : undefined)) : value;
        if (single === undefined) {
          unresolved.push(`${q.text}（参数 ${gaps.map((g) => `${g.partId}.${g.param}`).join(", ")}）-> 用户回答：${label}`);
          continue;
        }
        for (const g of gaps) changes.push({ partId: g.partId!, name: g.param!, value: single });
        // The option may resolve the conflict by changing sibling params too (e.g. {"size":"M6","length_mm":60});
        // write every key that names an existing param, so the gap does not come back unchanged.
        if (m && gaps[0]) for (const [k, v] of Object.entries(m)) {
          const [partId, name] = k.includes(".") ? k.split(".", 2) : [gaps[0].partId!, k];
          if (name === gaps[0].param && partId === gaps[0].partId) continue;
          if (this.state.design?.parts.find((p) => p.id === partId)?.params.some((p) => p.name === name)) changes.push({ partId, name, value: v });
        }
        lines.push(`${q.text} -> ${label}`);
        continue;
      }
      // Several params in one question: write a JSON mapping; free text goes to the model to split.
      if (m && gaps.every((g) => mappingValue(m, g, gaps) !== undefined)) {
        for (const g of gaps) changes.push({ partId: g.partId!, name: g.param!, value: mappingValue(m, g, gaps)! });
        lines.push(`${q.text} -> ${label}`);
      } else {
        unresolved.push(`${q.text}（参数 ${gaps.map((g) => `${g.partId}.${g.param}`).join(", ")}）-> 用户回答：${label}`);
      }
    }
    try {
      for (const image of unitImages) await this.checkPhotoPixels(image);
      const errors = this.writeParams(changes);
      const counts = (this.internal.answerCounts ??= {});
      for (const q of this.state.questions) if (chosen.has(q.id)) for (const id of q.gapIds) counts[id] = (counts[id] ?? 0) + 1;
      this.state.questions = this.state.questions.filter((q) => !chosen.has(q.id));
      await this.reanalyze(unitImages.size || planeConfirmed ? this.state.images : undefined);
      const stuck = this.stuckGaps();
      const structure = this.internal.structureErrors ?? [];
      if (this.state.questions.length && !planAnswers.length && !unresolved.length && !stuck.length && !structure.length) {
        this.state.running = false;
        this.save();
        this.emitState();
        return;
      }
      const required = this.state.gaps.filter((g) => g.required);
      this.internal.analyzedGapIds = this.state.gaps.map((g) => g.id);
      let prompt = lines.length ? `用户回答：\n${lines.join("\n")}\n已写入为 user 参数。` : "";
      if (structure.length) {
        this.setPhase("parametrize");
        prompt += `\n装配结构有错误，缺口分析无法进行。先用 decompose 修正，不要拿这些问题问用户：\n${structure.join("\n")}`;
      } else if (planAnswers.length) {
        this.setPhase("parametrize");
        prompt += `\nRevise the plan with decompose using these answers. Retain unresolved imageGaps, existing user values and evidence. Remove an image gap only if the feature is now mapped or the user explicitly authorized its exclusion or simplification. Record any authorized simplification in the part description.\n${planAnswers.join("\n")}`;
        if (unresolved.length || errors.length) prompt += `\nOther answers to resolve: ${unresolved.concat(errors).join("; ")}`;
      } else if (stuck.length) {
        this.setPhase("parametrize");
        prompt += `\n以下缺口已经回答过 ${MAX_ANSWERS_PER_GAP} 次仍未解决，说明问题不在这个参数本身：\n${stuck.map((g) => `${g.id}: ${g.message}`).join("\n")}\n请分析原因，用 set_params 调整相关参数（零件尺寸、螺钉规格、孔数），或者向用户说明冲突并建议怎样修改需求。`;
      } else if (unresolved.length || errors.length) {
        this.setPhase("parametrize");
        prompt += `\n以下回答需要你拆分成各个参数，再用 set_params 写入（source=user）：\n${unresolved.concat(errors).join("\n")}`;
      } else {
        this.setPhase(required.length ? "clarify" : "build");
        prompt += required.length ? `仍有必填缺口：${required.map((g) => g.id).join(", ")}，请继续提问。` : "缺口已清，请构建并检查。";
      }
      await this.run(prompt.trim());
    } catch (err) {
      this.fail(err);
    }
  }

  /** Marks the session failed so the UI shows the error instead of waiting forever. */
  fail(err: unknown) {
    this.state.error = err instanceof Error ? err.message : String(err);
    this.state.phase = "error";
    this.state.running = false;
    this.save();
    this.emitState();
  }

  gapParams(gapIds: string[]): string[] {
    return gapIds.map((id) => this.state.gaps.find((g) => g.id === id)?.param).filter((p): p is string => !!p);
  }

  async message(text: string) {
    if (this.state.phase === "done" || this.state.phase === "error") {
      this.internal.checkRounds = 0;
      this.setPhase(this.state.design ? "parametrize" : "decompose");
    } else if (this.state.phase === "clarify" && this.state.design) {
      // Free text often carries the values the open questions asked for; clarify only offers
      // ask_user, so move back to parametrize where the model can write them with set_params.
      this.state.questions = [];
      this.setPhase("parametrize");
    }
    await this.run(text);
  }

  async setParam(partId: string, name: string, value: number | string): Promise<string[]> {
    const errors = this.writeParams([{ partId, name, value }]);
    if (errors.length) return errors;
    try {
      await this.reanalyze();
    } catch (err) {
      this.fail(err);
      return [];
    }
    if (!this.state.running) this.state.phase = this.state.gaps.some((g) => g.required) ? "clarify" : "build";
    this.save();
    this.emitState();
    return [];
  }

  private inAgentRun = false;
  private repairedJob?: string;

  /** True while the failing build has not been sent to the model for repair. */
  private awaitingRepair(): boolean {
    const job = this.state.build?.jobId;
    if (job === this.repairedJob) return false;
    this.repairedJob = job;
    return true;
  }

  private repairPrompt(): string {
    const fails = (this.state.build?.checks ?? []).filter((c) => c.status === "fail").map((c) => `- ${c.id}: ${c.message}`);
    return `[harness] 检查未通过（修复第 ${this.internal.repairRounds ?? 1}/${MAX_REPAIR_ROUNDS} 轮）：\n${fails.join("\n")}\n` +
      "请用 set_params 修改相关参数，或用 decompose 重新提交装配（配合关系、offset、angle），然后调用 analyze_gaps；之后会自动重建并检查。";
  }

  /** User-triggered build: deterministic build + check without the model. */
  async buildNow(note = "build requested by user"): Promise<Gap[]> {
    await this.reanalyze();
    const required = this.state.gaps.filter((g) => g.required);
    if (required.length) return required;
    this.state.phase = "build";
    this.internal.checkRounds = 1;
    this.state.running = true; // the UI shows progress and holds inputs while build and check run
    this.log({ role: "tool", tool: "build", text: `build: ${note}` });
    try {
      await this.driveInCode();
    } catch (err) {
      this.state.error = err instanceof Error ? err.message : String(err);
    }
    this.state.running = false;
    if (this.state.error) this.state.phase = "error";
    this.save();
    this.emitState();
    return [];
  }

  save() {
    this.deps.store.save(this.state, this.internal, this.agent.state.messages);
  }

  dispose() {
    this.agent.abort();
    this.listeners.clear();
  }
}

export function newState(id: string, prompt: string, model: string): SessionState {
  return { id, prompt, phase: "decompose", running: false, model, images: [], design: null as DesignSpec | null, gaps: [], questions: [], build: null, transcript: [] };
}

export function newInternal(): Internal {
  return { suggestions: [], analyzedGapIds: [], askedThisRun: false, checkRounds: 0 };
}
