// One design session: phase state machine, gate, context shaping, event bridge and run driver.
import { Agent, type AgentEvent, type AgentMessage, type AgentTool } from "@earendil-works/pi-agent-core";
import type {
  BuildResult,
  Check,
  DesignSpec,
  Gap,
  Phase,
  Question,
  SessionEvent,
  SessionState,
  TranscriptEntry,
} from "../../contract/api.ts";
import type { Analysis, BuildOut, GeometryClient } from "./geometry.ts";
import type { ModelConfig } from "./model.ts";
import { SYSTEM_PROMPT } from "./prompt.ts";
import type { Store } from "./store.ts";
import { createTools, PHASE_TOOLS } from "./tools.ts";

export interface Internal {
  suggestions: Question[]; // analysis' suggested questions for required gaps
  analyzedGapIds: string[]; // gap ids the model has seen from analyze_gaps
  askedThisRun: boolean;
  checkRounds: number;
}

export interface Deps {
  geo: GeometryClient;
  model: ModelConfig;
  store: Store;
}

const MAX_QUESTIONS = 3;
const now = () => new Date().toISOString();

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
      // One answer is written to every gap of a question, so a question that covers several params
      // needs option values that say which value goes to which param.
      for (const q of qs) {
        const params = this.gapParams(q.gapIds ?? []);
        if (params.length < 2) continue;
        const broken = (q.options ?? []).filter((o: any) => {
          const m = parseMapping(String(o?.value ?? ""));
          return !m || params.some((p) => m[p] === undefined);
        });
        if (broken.length)
          return {
            block: true,
            reason: `question "${q.text}" covers params ${params.join(", ")}; each option value must be a JSON object with all of them, e.g. ${JSON.stringify(Object.fromEntries(params.map((p) => [p, 0])))}. Or ask one question per gap.`,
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
    lines.push(this.state.design ? `design: ${this.designSummary()}` : "design: none yet");
    lines.push(`gaps: ${this.gapSummary()}`);
    if (this.state.questions.length) lines.push(`open questions: ${this.state.questions.map((q) => q.id).join(", ")}`);
    if (this.state.build) lines.push(`build ${this.state.build.jobId}: ${this.state.build.checks.filter((c) => c.status === "fail").length} failing checks`);
    return lines.join("\n");
  }

  designSummary(): string {
    const d = this.state.design;
    if (!d) return "none";
    const qty = (pid: string) => d.assembly.instances.filter((i) => i.partId === pid).reduce((n, i) => n + i.qty, 0);
    return d.parts
      .map((p) => {
        const head = p.kind === "standard" ? `${p.standard?.standard} ${p.standard?.designation}` : `${p.family}`;
        const params = p.params.map((x) => `${x.name}=${x.value ?? "?"}(${x.source})`).join(" ");
        return `[${p.id}] ${p.name} ${head} x${qty(p.id)}: ${params}`;
      })
      .join(" | ") + ` | mates: ${d.assembly.mates.map((m) => `${m.a.instanceId}.${m.a.interface}-${m.type}-${m.b.instanceId}.${m.b.interface}`).join(", ") || "none"}`;
  }

  gapSummary(): string {
    if (!this.state.gaps.length) return "none";
    return this.state.gaps.map((g) => `${g.id}${g.required ? " [REQUIRED]" : ""}: ${g.message}`).join("; ");
  }

  // ---- design state helpers used by tools -----------------------------------------------
  applyAnalysis(a: Analysis) {
    this.state.design = a.design;
    this.state.gaps = a.gaps;
    this.internal.suggestions = a.questions;
    const open = new Set(a.gaps.filter((g) => g.required).map((g) => g.id));
    this.state.questions = this.state.questions.filter((q) => q.gapIds.some((id) => open.has(id)));
    this.emitState();
  }

  async reanalyze(): Promise<Analysis> {
    const a = await this.geo.analyze(this.state.design);
    if (!a.errors.length) this.applyAnalysis(a);
    return a;
  }

  writeParams(changes: { partId: string; name: string; value: number | string }[]): string[] {
    const d = this.state.design;
    if (!d) return ["no design yet; call decompose first"];
    const errors: string[] = [];
    for (const c of changes) {
      if (c.name === "qty") {
        const insts = d.assembly.instances.filter((i) => i.partId === c.partId);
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
    const questions = raw.slice(0, MAX_QUESTIONS).map((q, i): Question => {
      // The analysis' suggested options set a single param, so they only fit single-gap questions.
      const sug = q.gapIds.length === 1 ? byGap.get(q.gapIds[0]) : undefined;
      // Option values are written back as params, so the analysis' options win when it has them.
      let options = (sug?.options.length ? sug.options : q.options ?? []).map((o: any) => ({ label: String(o.label), value: String(o.value), ...(o.recommended ? { recommended: true } : {}) }));
      if (options.length && !options.some((o: any) => o.recommended)) {
        const rec = sug?.options.find((o) => o.recommended)?.value;
        options = options.map((o: any, j: number) => ((rec ? o.value === rec : j === 0) ? { ...o, recommended: true } : o));
      }
      const gap = this.state.gaps.find((g) => g.id === q.gapIds[0]);
      return { id: sug?.id ?? `q:${q.gapIds[0]}:${i}`, gapIds: q.gapIds, partId: gap?.partId, text: q.text || sug?.text || gap?.message || "", why: q.why || sug?.why || gap?.message || "", options, allowOther: true };
    });
    this.state.questions = questions;
    this.internal.askedThisRun = true;
    this.setPhase("clarify");
    return questions;
  }

  async runBuild(): Promise<BuildOut> {
    if (!this.state.design) return { ok: false, errors: ["no design"] };
    const out = await this.geo.build(this.state.design);
    if (!out.ok) return out;
    if (out.design) this.state.design = out.design;
    const base = `/api/sessions/${this.state.id}/artifacts/${out.jobId}`;
    this.state.build = {
      jobId: out.jobId!,
      artifacts: { glb: `${base}.glb`, step: `${base}.step`, stl: `${base}.stl`, report: `${base}.report.json` },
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
    b.checks = checks;
    const failed = checks.some((c) => c.status === "fail");
    this.internal.checkRounds += 1;
    this.setPhase(failed && this.internal.checkRounds < 2 ? "parametrize" : "done");
    return checks;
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

  private log(entry: Omit<TranscriptEntry, "at">) {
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
    }
  }

  // ---- run driver ------------------------------------------------------------------------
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
    this.emitState();
    try {
      await this.prompt(text);
      // Workaround: models sometimes stop with prose instead of calling the phase's tool.
      // Nudge once, then drive deterministic phases in code.
      if (["decompose", "parametrize", "build", "check"].includes(this.state.phase) && !this.state.error) {
        const tool = PHASE_TOOLS[this.state.phase].at(-1);
        await this.prompt(`[harness] Phase ${this.state.phase} is not finished. Call ${tool} now.`);
      }
      await this.driveInCode();
    } catch (err) {
      this.state.error = err instanceof Error ? err.message : String(err);
    } finally {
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
  async driveInCode() {
    for (let i = 0; i < 6; i++) {
      const phase = this.state.phase;
      if (phase === "parametrize" && this.state.build?.checks.some((c) => c.status === "fail")) {
        this.setPhase("done"); // the model did not fix the failing checks; report them instead of rebuilding
      } else if (phase === "parametrize" && this.state.design) {
        const a = await this.reanalyze();
        this.setPhase(a.gaps.some((g) => g.required) ? "clarify" : "build");
      } else if (phase === "clarify" && !this.state.questions.length) {
        const required = new Set(this.state.gaps.filter((g) => g.required).map((g) => g.id));
        if (!required.size) this.setPhase("build");
        else {
          this.state.questions = this.internal.suggestions.filter((q) => q.gapIds.some((id) => required.has(id))).slice(0, MAX_QUESTIONS);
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
    const chosen = new Map(answers.map((a) => [a.questionId, a.value]));
    if (acceptRecommended) {
      for (const q of this.state.questions) {
        const rec = q.options.find((o) => o.recommended) ?? q.options[0];
        if (!chosen.has(q.id) && rec) chosen.set(q.id, rec.value);
      }
    }
    const lines: string[] = [];
    const unresolved: string[] = [];
    const changes: { partId: string; name: string; value: string | number }[] = [];
    for (const q of this.state.questions) {
      const value = chosen.get(q.id);
      if (value === undefined) continue;
      const label = q.options.find((o) => o.value === value)?.label ?? value;
      const gaps = q.gapIds.map((id) => this.state.gaps.find((g) => g.id === id)).filter((g) => g?.partId && g.param) as Gap[];
      if (gaps.length <= 1) {
        for (const g of gaps) changes.push({ partId: g.partId!, name: g.param!, value });
        lines.push(`${q.text} -> ${label}`);
        continue;
      }
      // Several params in one question: write a JSON mapping; free text goes to the model to split.
      const m = parseMapping(value);
      if (m && gaps.every((g) => m[g.param!] !== undefined)) {
        for (const g of gaps) changes.push({ partId: g.partId!, name: g.param!, value: m[g.param!] });
        lines.push(`${q.text} -> ${label}`);
      } else {
        unresolved.push(`${q.text}（参数 ${gaps.map((g) => `${g.partId}.${g.param}`).join(", ")}）-> 用户回答：${label}`);
      }
    }
    try {
      const errors = this.writeParams(changes);
      this.state.questions = this.state.questions.filter((q) => !chosen.has(q.id));
      await this.reanalyze();
      if (this.state.questions.length && !unresolved.length) return this.save();
      const required = this.state.gaps.filter((g) => g.required);
      this.internal.analyzedGapIds = this.state.gaps.map((g) => g.id);
      let prompt = lines.length ? `用户回答：\n${lines.join("\n")}\n已写入为 user 参数。` : "";
      if (unresolved.length || errors.length) {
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

  /** User-triggered build: deterministic build + check without the model. */
  async buildNow(note = "build requested by user"): Promise<Gap[]> {
    await this.reanalyze();
    const required = this.state.gaps.filter((g) => g.required);
    if (required.length) return required;
    this.state.phase = "build";
    this.internal.checkRounds = 1;
    this.log({ role: "tool", tool: "build", text: `build: ${note}` });
    try {
      await this.driveInCode();
    } catch (err) {
      this.state.error = err instanceof Error ? err.message : String(err);
    }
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
  return { id, prompt, phase: "decompose", running: false, model, design: null as DesignSpec | null, gaps: [], questions: [], build: null, transcript: [] };
}

export function newInternal(): Internal {
  return { suggestions: [], analyzedGapIds: [], askedThisRun: false, checkRounds: 0 };
}
