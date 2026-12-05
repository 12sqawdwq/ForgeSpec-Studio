// CAD tools exposed to the model. Each execute() is one call to the geometry service plus
// bookkeeping in the session; phase transitions live in loop.ts.
import type { AgentTool, AgentToolResult } from "@earendil-works/pi-agent-core";
import type { DesignSpec, ImageEvidence, ImageRef, Phase, Question } from "../../../contract/api.ts";
import { MAX_SAME_PLAN_REJECTIONS, partQty, type DesignSession } from "./loop.ts";
import { BODY_ONLY, hydrateParamEvidence, imagePlanError } from "./evidence.ts";
import { patchDesign, StaleRevision } from './revisions.ts';
import { reply } from './comments.ts';

// Scale controls size estimates, not assembly scope.
/** Detailed mechanical features suffice on their own; a plain body also suffices for an explicit envelope request. */
function photoOfMechanicalPart(i: ImageRef, brief: string): boolean {
  const o = i.observation;
  if (o?.kind !== "photo") return false;
  const inside = (b: number[], r: number[]) => b[0] >= r[0] && b[1] >= r[1] && b[2] <= r[2] && b[3] <= r[3];
  const envelope = /\b(?:plate|block|box|shell|envelope|prism(?:atic)?)\b|板件|薄板|板坯|壳体|包络|长方体|方块/i.test(brief);
  const requested = brief.match(/\b[a-z][a-z_]*_mm\b/gi) ?? [];
  return o.features.some(f => {
    if (f.axis && requested.some(p => p === f.param || f.note?.split(/\W+/).includes(p)) && !o.scaleRefs.some(r => r.box && inside(f.box, r.box))) return true;
    if (f.kind === "body") return envelope && !o.scaleRefs.some(({ box: r }) => r && f.box[0] < r[2] && f.box[2] > r[0] && f.box[1] < r[3] && f.box[3] > r[1]);
    return f.kind !== "other" && !o.scaleRefs.some(r => r.box && inside(f.box, r.box));
  });
}

function unscaledReverseSurvey(images: ImageRef[]): boolean {
  return (
    images.length > 0 &&
    images.every(
      (i) =>
        i.observation?.kind === "photo" &&
        !i.observation.texts.some((t) => t.dimension) &&
        !i.observation.scaleRefs.some((r) => r.lengthMm != null || r.check?.ok === true || (r.kind === "standard_part" && r.box != null)),
    )
  );
}

const obj = (properties: Record<string, unknown>, required: string[] = []) => ({
  type: "object",
  properties,
  required,
  additionalProperties: false,
});
const str = (description?: string) => ({ type: "string", ...(description ? { description } : {}) });
const scalar = { anyOf: [{ type: "number" }, { type: "string" }] };
const evidence = { type: "array", minItems: 1, items: obj({ imageId: str(), box: { type: "array", items: { type: "integer" }, minItems: 4, maxItems: 4 }, axis: { enum: ["x", "y"], description: "Only for a param's physical span, never a text box" } }, ["imageId", "box"]) };

export function result(summary: string, data: unknown, extra: Partial<AgentToolResult<unknown>> = {}): AgentToolResult<unknown> {
  const text = data === undefined ? summary : `${summary}\n${JSON.stringify(data)}`;
  return { content: [{ type: "text", text }], details: { summary }, ...extra };
}

const paramSchema = obj(
  {
    name: str("e.g. length_mm, width_mm, height_mm, thickness_mm, hole_pattern (corners|bolt_circle|none), hole_size (M6), hole_type (clearance|counterbore|tapped), hole_count, bolt_circle_diameter_mm, edge_distance_mm, clearance_diameter_mm (a drawn hole Ø such as 6×Ø11; the analysis then recommends hole_size)"),
    value: { anyOf: [...scalar.anyOf, { type: "null" }] },
    evidence,
    unit: str(),
    source: { enum: ["user", "default", "missing", "measured"], description: "For a requested span on a photo with a verified ruler, use measured with value null. Cite the observed target feature box and its axis on the corresponding parameter, not just in imageGaps. Geometry computes the value. Without that evidence leave it missing; for a printed dimension use its stated value." },
  },
  ["name"],
);

const MATES_SCHEMA = {
  type: "array",
  items: obj(
    {
      id: str(),
      evidence: { ...evidence, description: "For image plans, cite the visible interface supporting this mate. Coaxial outlines do not establish contact or axial location; omit an unconfirmed mate and add a part-specific imageGap." },
      a: obj({ instanceId: str(), interface: str() }, ["instanceId", "interface"]),
      b: obj({ instanceId: str(), interface: str() }, ["instanceId", "interface"]),
      type: { type: "string", enum: ["coaxial", "coincident", "fastened", "revolute", "prismatic", "mesh", "belt", "chain"] },
      offset: { type: "number", description: "mm along a's axis or face normal; for belt and chain, the centre distance" },
      angle: { type: "number", description: "deg about the shared axis; a revolute joint's position; for mesh, belt and chain, where b sits around a's axis" },
      limits: { type: "array", items: { type: "number" }, minItems: 2, maxItems: 2, description: "joint range: deg (revolute) or mm (prismatic)" },
    },
    ["id", "a", "b", "type"],
  ),
};
const INSTANCES_SCHEMA = {
  type: "array",
  items: obj(
    { id: str(), partId: str("a part id, or"), assemblyId: str("a subassembly id (then mates use its port names as interfaces)"), qty: { type: "integer", minimum: 1 } },
    ["id", "qty"],
  ),
};
const STACKS_SCHEMA = {
  type: "array",
  description: "parts in order along an axis (bearings, spacers, gears on a shaft): code puts each on the previous one's top face",
  items: obj(
    { id: str(), base: obj({ instanceId: str(), interface: str() }, ["instanceId", "interface"]), items: { type: "array", items: str() }, offset: { type: "number", description: "mm along the base axis to the first item" }, gap: { type: "number", description: "mm between neighbouring items" } },
    ["id", "base", "items"],
  ),
};

const DECOMPOSE_SCHEMA = obj(
  {
    out_of_scope: str("Ends the whole request. Use only when no requested target is a mechanical design. Omit excluded background objects from parts; never list them here."),
    name: str("design name"),
    bodyOnlyId: str("Only if the user explicitly requests the main body alone: ID of the body identified across the views"),
    imageGaps: { type: "array", description: "Unresolved shapes or interfaces inside the requested scope. Do not block on excluded components or absence of absolute scale alone.", items: obj({ id: str("stable feature key"), partId: str(), message: str(), evidence }, ["id", "message", "evidence"]) },
    parts: {
      type: "array",
      items: obj(
        {
          id: str(),
          evidence,
          name: str("display name in the user's language"),
          kind: { type: "string", enum: ["standard", "custom"] },
          family: str(
            "custom: block|plate|flange|shaft|spacer|bracket|casing|blade_disk|engine_block|crankshaft|cylinder_head|valve_cover|main_bearing_cap|oil_pan|flywheel|piston|piston_pin|connecting_rod|camshaft|wheel|motor|gimbal|five_bar_leg; standard: leave empty",
          ),
          standard: obj(
            {
              standard: str("e.g. ISO 4762"),
              designation: str("e.g. M6 or M6x20"),
              attributes: { type: "object", additionalProperties: { type: "string" } },
              chosen_by_model: { type: "boolean", description: "true when the user did not state this size and you picked it" },
            },
            ["standard", "designation"],
          ),
          function: str(),
          process: str(),
          material: str("only if the user stated it"),
          params: { type: "array", items: paramSchema, description: "Stated or observed parameters; collect corresponding features across views under one parameter" },
        },
        ["id", "name", "kind"],
      ),
    },
    instances: INSTANCES_SCHEMA,
    mates: MATES_SCHEMA,
    stacks: STACKS_SCHEMA,
    assemblies: {
      type: "array",
      description: "subassembly definitions; place one with an instance that has assemblyId instead of partId",
      items: obj(
        {
          id: str(),
          name: str("display name in the user's language"),
          instances: INSTANCES_SCHEMA,
          mates: MATES_SCHEMA,
          stacks: STACKS_SCHEMA,
          ports: {
            type: "array",
            description: "interfaces other instances mate to: a mate on the subassembly instance with interface = port name uses the inner instance's interface",
            items: obj({ name: str(), instanceId: str(), interface: str() }, ["name", "instanceId", "interface"]),
          },
        },
        ["id", "name", "instances", "mates", "ports"],
      ),
    },
  },
  [],
);



/** Fastener standards and their aliases from the standards table. */
async function fastenerStandards(s: DesignSession): Promise<string[][]> {
  try {
    const { results } = await s.geo.standards("", undefined, 500);
    return (results as { standard: string; family: string; aliases?: string[] }[])
      .filter(r => /screw|bolt|nut|washer|pin|stud|rivet/.test(r.family)).map(r => [r.standard, ...(r.aliases ?? [])]);
  } catch {
    // Fallback: without the table the callout rule is skipped; the other evidence rules still apply.
    return [];
  }
}

export function createTools(s: DesignSession): Record<string, AgentTool<any>> {
  // A photographed instrument reading is not a user statement. A confirmed parameter or an
  // explicit part.param assignment is independent of the observer and of the model's tool calls.
  const photoReadingError = (partId: string, name: string, value: unknown) => {
    if (!name.endsWith("_mm") || value == null || !Number.isFinite(Number(value))) return;
    const reading = Number(value);
    const confirmed = s.state.design?.parts.find(p => p.id === partId)?.params.find(p => p.name === name);
    const fromPhoto = s.state.images.some(({ id, observation: o }) => o?.kind === "photo" &&
      (confirmed?.evidence?.some(e => e.imageId === id && e.axis) ||
       o.texts.some(t => t.dimension && Number(t.text.trim().replace(/\s*mm$/i, "")) === reading) ||
       o.scaleRefs.some(r => r.lengthMm === reading)));
    if (!fromPhoto && !(s.state.images.length && s.state.images.every(i => i.observation?.kind === "photo"))) return;
    if (confirmed?.source === "user" && confirmed.value != null && Number(confirmed.value) === reading) return;
    const key = `${partId}.${name}`.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const assignment = new RegExp(`^\\s*${key}\\s*[:=]\\s*([+-]?\\d+(?:\\.\\d+)?)\\s*(?:mm)?\\s*$`, "gm");
    const messages = [s.state.prompt, ...s.state.transcript.filter(t => t.role === "user").map(t => t.text)];
    if (messages.some(text => [...text.matchAll(assignment)].some(m => Number(m[1]) === reading))) return;
    return `${partId}.${name}: ${value} has no user assignment to this parameter. Submit null. With a verified ruler cite the observed span on this parameter, source measured; otherwise leave the value missing. An imageGap alone does not measure a parameter.`;
  };
  const decompose: AgentTool<any> = {
    name: "decompose",
    label: "Decompose",
    description: "Submit the assembly decomposition (parts, instances, mates). The geometry service fills standard and derived params and returns errors to fix or the analysis.",
    parameters: DECOMPOSE_SCHEMA,
    execute: async (_id, p: any) => {
      if (p.out_of_scope) {
        if (s.state.images.some(i => photoOfMechanicalPart(i, s.state.prompt))) {
          // A photo showing a mechanical part is in scope, with or without a scale reference: unresolved sizes become gaps.
          return result(
            "Describe identifiable parts and mates within the requested scope; omit background objects. Use block or plate for a prismatic envelope. Cite the observed body box; leave unsupported dimensions null. Put unmapped shapes or interfaces in imageGaps.",
            undefined,
            { isError: true },
          );
        }
        // Not a mechanical design: end the session with the reason instead of inventing parts.
        s.state.error = `不在设计范围内：${p.out_of_scope}`;
        return result(s.state.error, undefined, { isError: true, terminate: true });
      }
      if (!p.name || !Array.isArray(p.parts) || !Array.isArray(p.instances) || !Array.isArray(p.mates)) {
        return result("decompose needs name, parts, instances and mates (or out_of_scope)", undefined, { isError: true });
      }
      const estimate = unscaledReverseSurvey(s.state.images);
      const brief = s.state.transcript.filter(t => t.role === "user").map(t => t.text).join("\n") || s.state.prompt;
      if (s.state.images.length && p.parts.length > 1 && !p.bodyOnlyId && BODY_ONLY.test(brief)) {
        return result("The user requested only the body. Select the evidenced body using bodyOnlyId; do not include separate components.", undefined, { isError: true });
      }
      if (p.bodyOnlyId) {
        const main = p.parts.find((x: any) => x.id === p.bodyOnlyId && x.evidence?.length);
        if (!main) return result("bodyOnlyId must identify a part with image evidence", undefined, { isError: true });
        p = { ...p, parts: [main], instances: [{ id: `${main.id}_1`, partId: main.id, qty: 1 }], mates: [], assemblies: [], stacks: [], imageGaps: p.imageGaps?.filter((g: any) => !g.partId || g.partId === main.id) };
      }
      const design: DesignSpec = {
        name: p.name,
        assembly: { id: "asm", name: p.name, instances: p.instances, mates: p.mates, ...(p.stacks?.length ? { stacks: p.stacks } : {}) },
        ...(p.assemblies?.length ? { assemblies: p.assemblies } : {}),
        ...(estimate ? { estimated: true } : {}),
        ...(p.imageGaps?.length ? { imageGaps: p.imageGaps } : {}),
        parts: p.parts.map((part: any) => {
          const { chosen_by_model, ...standard } = part.standard ?? {};
          const params = (part.params ?? []).map((x: any) => ({ name: x.name, label: x.name, value: x.value ?? null, unit: x.unit, source: x.source === "measured" ? "measured" : x.value == null ? "missing" : x.source ?? "user", required: false,
            ...(x.evidence ? { evidence: x.name.endsWith("_mm") ? x.evidence.map((e: ImageEvidence) => x.value != null && e.axis ? e : hydrateParamEvidence(e, s.state.images)) : x.evidence } : {}) }));
          // A size the model picked stays a default: the analysis flags it as an assumption to confirm.
          if (chosen_by_model) params.push({ name: "size", label: "size", value: standard.designation, source: "default", required: false });
          return { ...part, ...(part.standard ? { standard } : {}), family: part.family ?? "", interfaces: [], params };
        }),
      };
      const warnings: string[] = [];
      const refuse = (param: DesignSpec['parts'][number]['params'][number], reason: string) => {
        if (!param.name.endsWith('_mm') || !s.state.images.length || !s.state.images.every(i => i.observation?.kind === 'photo')) return false;
        param.value = null;
        param.source = 'missing';
        delete param.evidence;
        param.measurement = { samples: [], rejected: [reason] };
        warnings.push(reason);
        return true;
      };
      let error: string | undefined;
      for (const part of design.parts) for (const param of part.params) {
        if (param.source !== 'user') continue;
        const reason = photoReadingError(part.id, param.name, param.value);
        if (reason && !refuse(param, reason)) error ??= reason;
      }
      error ??= imagePlanError(design, s.state.images, brief, s.state.images.length ? await fastenerStandards(s) : [], refuse);
      if (error) {
        const count = s.internal.planRejection?.text === error ? s.internal.planRejection.count + 1 : 1;
        s.internal.planRejection = { text: error, count };
        if (count < MAX_SAME_PLAN_REJECTIONS) return result(error, undefined, { isError: true });
        // Stop instead of guessing a region or inventing a measurement; the user can add a view or state the value.
        s.state.error = `图像证据无法核对（同一问题连续 ${count} 次）：${error}`;
        return result(s.state.error, undefined, { isError: true, terminate: true });
      }
      delete s.internal.planRejection;
      if (s.state.images.length) for (const part of design.parts) {
        // The planner cited a measurement target, not a measured result. Geometry owns that provenance.
        for (const param of part.params) if (param.source === "measured") param.source = "missing";
        const previous = s.state.design?.parts.find(old => old.id === part.id && old.kind === "custom" && old.family === part.family);
        for (const confirmed of previous?.params ?? []) {
          if (confirmed.source !== "user" || confirmed.value === null) continue;
          const replacement = part.params.find(param => param.name === confirmed.name);
          if (!replacement) part.params.push(confirmed);
          else if (replacement.value === null || replacement.source !== "user") Object.assign(replacement, confirmed);
        }
      }
      const baseRevision = s.state.head;
      const a = await s.compare(design, { baseRevision, author: { kind: "model", id: s.state.model }, reason: "Decompose assembly" }, s.state.images);
      if (a.errors.length) return result(`decomposition rejected: ${a.errors.join("; ")}`, undefined, { isError: true });
      if (a.selection && !a.selection.chosen) {
        s.internal.askedThisRun = true;
        return result(a.questions[0].text, { candidates: a.selection.candidates }, { terminate: true });
      }
      s.setPhase("parametrize");
      const d = a.design;
      const qty = partQty(d);
      const parts = d.parts.map((x) => `${x.kind === "standard" ? `${x.standard?.standard} ${x.standard?.designation}` : x.name} x${qty.get(x.id) ?? 0}`).join(", ");
      const subs = d.assemblies?.length ? ` in ${d.assemblies.length} subassemblies` : "";
      return result(`${d.parts.length} parts${subs}, ${[...qty.values()].reduce((n, q) => n + q, 0)} pcs: ${parts}`, { design: s.designSummary(), warnings: [...a.warnings, ...warnings], next: "set_params for stated values that are missing, then analyze_gaps" });
    },
  };

  const lookupStandard: AgentTool<any> = {
    name: "lookup_standard",
    label: "Lookup standard",
    description: "Retrieve catalog evidence, not a design selection. Pass a named standard and designation separately for exact row lookup, or search part families by keywords and interfaces.",
    parameters: obj({ query: str("part keywords, e.g. guide rail"), standard: str("exact standard or registered alias"),
      designation: str("exact catalog size or row key, e.g. 6307"), interfaces: { type: "array", items: str("family interface, e.g. slide") },
      limit: { type: "integer", minimum: 1, maximum: 100 } }),
    execute: async (_id, p: any) => {
      const candidates = await s.geo.candidates(p);
      return result(`${candidates.total} catalog candidates${candidates.truncated ? " (truncated)" : ""}`, candidates);
    },
  };

  const setParams: AgentTool<any> = {
    name: "set_params",
    label: "Set params",
    description: "Set user-stated params on parts (source becomes user). Standard-part dimensions cannot be set; screw and bolt lengths are derived from the joint, change the size instead.",
    parameters: obj({ changes: { type: "array", items: obj({ partId: str(), name: str(), value: scalar }, ["partId", "name", "value"]) } }, ["changes"]),
    execute: async (_id, p: any) => {
      const parts = new Map((s.state.design?.parts ?? []).map((x) => [x.id, x]));
      const derived = (p.changes ?? []).filter((c: any) => {
        const part = parts.get(c.partId);
        return c.name === "length_mm" && part?.kind === "standard" && /screw|bolt/.test(part.family ?? "");
      });
      if (derived.length)
        return result(
          `length_mm of ${derived.map((c: any) => c.partId).join(", ")} is derived from the clamped parts and thread engagement (see min_length_mm); do not set it. When no standard length fits, analyze_gaps raises a size question: answer it with a bigger size.`,
          undefined,
          { isError: true },
        );
      for (const c of p.changes ?? []) {
        if (c.source === "measured") return result("set_params accepts user-stated values only. Cite a measurement on the parameter in decompose with value null.", undefined, { isError: true });
        const error = photoReadingError(c.partId, c.name, c.value);
        if (error) return result(error, undefined, { isError: true });
      }
      const candidate = structuredClone(s.editDesign);
      const errors = s.writeParams(p.changes ?? [], candidate);
      if (errors.length) return result(errors.join("; "), undefined, { isError: true });
      const a = await s.reanalyze(undefined, undefined, candidate);
      const required = a.gaps.filter((g) => g.required).length;
      const tail = a.errors.length ? `structural errors: ${a.errors.join("; ")}` : `${required} required gaps`;
      return result(`set ${(p.changes ?? []).map((c: any) => `${c.name}=${c.value}`).join(", ")}; ${tail}`, { gaps: s.gapSummary(), warnings: a.warnings });
    },
  };

  const analyzeGaps: AgentTool<any> = {
    name: "analyze_gaps",
    label: "Analyze gaps",
    description: "Run the deterministic gap analysis: missing required params, conflicts and assumptions, with suggested questions for the required gaps.",
    parameters: obj({}),
    execute: async () => {
      const a = await s.reanalyze();
      if (a.errors.length) {
        s.setPhase("parametrize");
        return result(`structural errors, fix them with decompose before asking anything: ${a.errors.join("; ")}`, { errors: a.errors }, { isError: true });
      }
      s.internal.analyzedGapIds = a.gaps.map((g) => g.id);
      const required = a.gaps.filter((g) => g.required);
      s.setPhase(required.length ? "clarify" : "build");
      const names = required.map((g) => g.param ?? g.id).join(", ");
      return result(required.length ? `${required.length} required gaps (${names})` : `no required gaps, ${a.gaps.length} assumptions; ready to build`, {
        gaps: a.gaps,
        suggestedQuestions: s.internal.suggestions,
      });
    },
  };

  const askUser: AgentTool<any> = {
    name: "ask_user",
    label: "Ask user",
    description:
      "Ask the user up to 3 questions about required gaps. Ends this run; answers return as a new message. Prefer one gap per question. A question covering several gaps must give each option value as a JSON object mapping every covered param to its value, e.g. {\"length_mm\":300,\"width_mm\":300}.",
    parameters: obj(
      {
        questions: {
          type: "array",
          maxItems: 3,
          items: obj(
            {
              gapIds: { type: "array", items: str(), minItems: 1 },
              text: str(),
              why: str(),
              options: { type: "array", items: obj({ label: str(), value: str(), recommended: { type: "boolean" }, accepts: { type: "boolean", description: "Image gaps only: true when this option accepts the shape as modeled (illustrative proportions, exclusion or simplification), so the gap no longer blocks the build. Leave unset for options that ask for more views or measurements." } }, ["label", "value"]) },
            },
            ["gapIds", "text"],
          ),
        },
      },
      ["questions"],
    ),
    execute: async (_id, p: any) => {
      const questions = s.recordQuestions(p.questions ?? []);
      return result(`asked ${questions.length} question(s): ${questions.map((q) => q.text).join(" / ")}`, undefined, { terminate: true });
    },
  };

  const build: AgentTool<any> = {
    name: "build",
    label: "Build",
    description: "Build the geometry and exports (GLB, STEP, STL, report). Refused while required gaps remain.",
    parameters: obj({}),
    execute: async () => {
      const out = await s.runBuild();
      if (!out.ok) return result(`build refused: ${(out.errors ?? []).concat((out.gaps ?? []).map((g) => g.message)).join("; ")}`, undefined, { isError: true });
      return result(`built ${out.jobId}, bbox ${out.bboxMm?.join(" x ")} mm`, { next: "check" });
    },
  };

  const check: AgentTool<any> = {
    name: "check",
    label: "Check",
    description: "Run part checks (valid BRep, bbox vs params) and assembly checks (interference, screw/hole fit, screw length, BOM).",
    parameters: obj({}),
    execute: async () => {
      const checks = await s.runCheck();
      const bad = checks.filter((c) => c.status !== "pass");
      const fails = bad.filter((c) => c.status === "fail").length;
      return result(`${checks.length - bad.length}/${checks.length} checks pass` + (bad.length ? `; ${fails} fail, ${bad.length - fails} warn` : ""), bad.length ? { notPassing: bad } : undefined);
    },
  };

  const patch: AgentTool<any> = {
    name: 'decompose', label: 'Patch design', description: 'Edit existing parts, instances or mates by id. Batch all operations. Omit assemblyId for the root assembly.',
    parameters: obj({ operations: { type: 'array', minItems: 1, items: obj({ collection: { enum: ['parts','instances','mates'] }, assemblyId: str(), op: { enum: ['add','remove','replace'] }, id: str(), value: { type: 'object', additionalProperties: true } }, ['collection','op','id']) } }, ['operations']),
    execute: async (_id, p) => {
      const candidate = patchDesign(s.editDesign!, p.operations);
      const a = await s.reanalyze(undefined, undefined, candidate);
      return result(a.errors.length ? a.errors.join('; ') : 'Patched design', { gaps: a.gaps }, { isError: !!a.errors.length });
    },
  };
  const replyComment: AgentTool<any> = {
    name: "reply_comment", label: "Reply to comment", description: "Reply to an open comment by ID. Only a human can resolve it.",
    parameters: obj({ commentId: str(), text: str() }, ["commentId", "text"]),
    execute: async (_id, p) => {
      const comment = s.state.comments.find(c => c.id === p.commentId && c.status === "open");
      if (!comment || !p.text.trim()) return result("Open comment and reply text required", undefined, { isError: true });
      reply(s, comment, { kind: "model", id: s.state.model }, p.text.trim());
      return result(`Replied to ${comment.id}`, undefined);
    },
  };
  const tools = { patch, decompose, reply_comment: replyComment, lookup_standard: lookupStandard, set_params: setParams, analyze_gaps: analyzeGaps, ask_user: askUser, build, check };
  // A failing geometry service ends the run with an error instead of letting the model retry.
  for (const tool of Object.values(tools)) {
    const run = tool.execute;
    tool.execute = async (...args) => {
      try {
        return await run(...args);
      } catch (err) {
        if (err instanceof StaleRevision) return result(err.message, undefined, { isError: true });
        s.state.error = `geometry service error: ${err instanceof Error ? err.message : String(err)}`;
        return result(s.state.error, undefined, { isError: true, terminate: true });
      }
    };
  }
  return tools;
}

export const PHASE_TOOLS: Record<Phase, string[]> = {
  observe: [],
  revise: ['lookup_standard', 'decompose', 'set_params', 'reply_comment'],
  decompose: ["lookup_standard", "decompose"],
  parametrize: ["lookup_standard", "decompose", "set_params", "analyze_gaps"],
  clarify: ["ask_user"],
  build: ["build"],
  check: ["check"],
  review: [],
  done: ["set_params", "analyze_gaps"],
  error: [],
};

export type { Question };
