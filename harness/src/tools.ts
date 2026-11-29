// CAD tools exposed to the model. Each execute() is one call to the geometry service plus
// bookkeeping in the session; phase transitions live in loop.ts.
import type { AgentTool, AgentToolResult } from "@earendil-works/pi-agent-core";
import type { DesignSpec, Phase, Question } from "../../contract/api.ts";
import type { DesignSession } from "./loop.ts";

const obj = (properties: Record<string, unknown>, required: string[] = []) => ({
  type: "object",
  properties,
  required,
  additionalProperties: false,
});
const str = (description?: string) => ({ type: "string", ...(description ? { description } : {}) });
const scalar = { anyOf: [{ type: "number" }, { type: "string" }] };

export function result(summary: string, data: unknown, extra: Partial<AgentToolResult<unknown>> = {}): AgentToolResult<unknown> {
  const text = data === undefined ? summary : `${summary}\n${JSON.stringify(data)}`;
  return { content: [{ type: "text", text }], details: { summary }, ...extra };
}

const paramSchema = obj(
  {
    name: str("e.g. length_mm, width_mm, height_mm, thickness_mm, hole_pattern (corners|bolt_circle|none), hole_size (M6), hole_type (clearance|counterbore|tapped), hole_count, bolt_circle_diameter_mm, edge_distance_mm"),
    value: scalar,
    unit: str(),
    source: { type: "string", enum: ["user", "default"], description: "user = stated in the brief; default = a typical value you propose for an unstated size" },
  },
  ["name", "value"],
);

const DECOMPOSE_SCHEMA = obj(
  {
    out_of_scope: str("only when the brief is not a mechanical part or assembly (a character, a story, software...): say why, and send nothing else"),
    name: str("design name"),
    parts: {
      type: "array",
      items: obj(
        {
          id: str(),
          name: str("display name in the user's language"),
          kind: { type: "string", enum: ["standard", "custom"] },
          family: str(
            "custom: block|plate|flange|shaft|spacer|bracket|casing|blade_disk|engine_block|crankshaft|piston|connecting_rod|camshaft|wheel|motor|gimbal|five_bar_leg; standard: leave empty",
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
          params: { type: "array", items: paramSchema, description: "only values stated in the brief" },
        },
        ["id", "name", "kind"],
      ),
    },
    instances: { type: "array", items: obj({ id: str(), partId: str(), qty: { type: "integer", minimum: 1 } }, ["id", "partId", "qty"]) },
    mates: {
      type: "array",
      items: obj(
        {
          id: str(),
          a: obj({ instanceId: str(), interface: str() }, ["instanceId", "interface"]),
          b: obj({ instanceId: str(), interface: str() }, ["instanceId", "interface"]),
          type: { type: "string", enum: ["coaxial", "coincident", "fastened", "revolute", "prismatic"] },
          offset: { type: "number", description: "mm along a's axis or face normal" },
          angle: { type: "number", description: "deg about the shared axis; a revolute joint's position" },
          limits: { type: "array", items: { type: "number" }, minItems: 2, maxItems: 2, description: "joint range: deg (revolute) or mm (prismatic)" },
        },
        ["id", "a", "b", "type"],
      ),
    },
  },
  [],
);

export function createTools(s: DesignSession): Record<string, AgentTool<any>> {
  const decompose: AgentTool<any> = {
    name: "decompose",
    label: "Decompose",
    description: "Submit the assembly decomposition (parts, instances, mates). The geometry service fills standard and derived params and returns errors to fix or the analysis.",
    parameters: DECOMPOSE_SCHEMA,
    execute: async (_id, p: any) => {
      if (p.out_of_scope) {
        // Not a mechanical design: end the session with the reason instead of inventing parts.
        s.state.error = `不在设计范围内：${p.out_of_scope}`;
        return result(s.state.error, undefined, { isError: true, terminate: true });
      }
      if (!p.name || !Array.isArray(p.parts) || !Array.isArray(p.instances) || !Array.isArray(p.mates)) {
        return result("decompose needs name, parts, instances and mates (or out_of_scope)", undefined, { isError: true });
      }
      const design: DesignSpec = {
        name: p.name,
        assembly: { id: "asm", name: p.name, instances: p.instances, mates: p.mates },
        parts: p.parts.map((part: any) => {
          const { chosen_by_model, ...standard } = part.standard ?? {};
          const params = (part.params ?? []).map((x: any) => ({ name: x.name, label: x.name, value: x.value, unit: x.unit, source: x.source === "default" ? "default" : "user", required: false }));
          // A size the model picked stays a default: the analysis flags it as an assumption to confirm.
          if (chosen_by_model) params.push({ name: "size", label: "size", value: standard.designation, source: "default", required: false });
          return { ...part, ...(part.standard ? { standard } : {}), family: part.family ?? "", interfaces: [], params };
        }),
      };
      const a = await s.geo.analyze(design);
      if (a.errors.length) return result(`decomposition rejected: ${a.errors.join("; ")}`, undefined, { isError: true });
      s.applyAnalysis(a);
      s.setPhase("parametrize");
      const d = a.design;
      const qty = (pid: string) => d.assembly.instances.filter((i) => i.partId === pid).reduce((n, i) => n + i.qty, 0);
      const parts = d.parts.map((x) => `${x.kind === "standard" ? `${x.standard?.standard} ${x.standard?.designation}` : x.name} x${qty(x.id)}`).join(", ");
      return result(`${d.parts.length} parts: ${parts}`, { design: s.designSummary(), warnings: a.warnings, next: "set_params for stated values that are missing, then analyze_gaps" });
    },
  };

  const lookupStandard: AgentTool<any> = {
    name: "lookup_standard",
    label: "Lookup standard",
    description: "Search the standards table (ISO 4762, ISO 4017, ISO 4032, ISO 7089, ISO 8734, ISO 15, DIN 6885, DIN 471) and custom part families.",
    parameters: obj({ query: str("keywords or size, e.g. '内六角 M6'"), standard: str("optional exact standard") }, ["query"]),
    execute: async (_id, p: any) => {
      const [std, fam] = await Promise.all([s.geo.standards(p.query, p.standard), s.geo.families()]);
      return result(`${std.results.length} standards matched`, { standards: std.results, families: fam.families });
    },
  };

  const setParams: AgentTool<any> = {
    name: "set_params",
    label: "Set params",
    description: "Set user-stated params on parts (source becomes user). Standard-part dimensions cannot be set; use the designation or length_mm.",
    parameters: obj({ changes: { type: "array", items: obj({ partId: str(), name: str(), value: scalar }, ["partId", "name", "value"]) } }, ["changes"]),
    execute: async (_id, p: any) => {
      const errors = s.writeParams(p.changes ?? []);
      if (errors.length) return result(errors.join("; "), undefined, { isError: true });
      const a = await s.reanalyze();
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
        suggestedQuestions: a.questions,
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
              options: { type: "array", items: obj({ label: str(), value: str(), recommended: { type: "boolean" } }, ["label", "value"]) },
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

  const tools = { decompose, lookup_standard: lookupStandard, set_params: setParams, analyze_gaps: analyzeGaps, ask_user: askUser, build, check };
  // A failing geometry service ends the run with an error instead of letting the model retry.
  for (const tool of Object.values(tools)) {
    const run = tool.execute;
    tool.execute = async (...args) => {
      try {
        return await run(...args);
      } catch (err) {
        s.state.error = `geometry service error: ${err instanceof Error ? err.message : String(err)}`;
        return result(s.state.error, undefined, { isError: true, terminate: true });
      }
    };
  }
  return tools;
}

export const PHASE_TOOLS: Record<Phase, string[]> = {
  decompose: ["lookup_standard", "decompose"],
  parametrize: ["lookup_standard", "decompose", "set_params", "analyze_gaps"],
  clarify: ["ask_user"],
  build: ["build"],
  check: ["check"],
  done: ["set_params", "analyze_gaps"],
  error: [],
};

export type { Question };
