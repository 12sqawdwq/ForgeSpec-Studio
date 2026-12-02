// Shared HTTP + SSE contract between the web workbench (web/) and the harness service (harness/).
// Both sides import or copy this file verbatim. Change it only through the integration owner.

export type ParamSource = "user" | "standard" | "derived" | "default" | "missing";

export interface Param {
  name: string; // stable key, e.g. "edge_distance_mm"
  label: string; // display label, e.g. "孔心距边"
  value: number | string | null;
  unit?: string; // "mm", "deg", ...
  source: ParamSource;
  rule?: string; // required when source is "derived" or "standard", e.g. "ISO 273 medium: M6 -> 6.6"
  required: boolean;
}

export interface StandardRef {
  standard: string; // "ISO 4762"
  designation: string; // "M6x20"
  attributes?: Record<string, string>; // grade, finish, ...
}

export interface PartInterface {
  name: string; // "axis", "seat", "clearance_hole", ...
  type: "axis" | "plane" | "hole" | "thread" | "face";
  value?: number | number[];
  rule?: string;
}

export interface PartDef {
  id: string;
  name: string;
  kind: "standard" | "custom";
  family: string; // "socket_head_cap_screw", "block", "plate", "flange", ...
  standard?: StandardRef; // kind === "standard"
  function?: string; // kind === "custom": what it does
  process?: string; // "machined", "sheet_metal", "3d_print"
  material?: string;
  interfaces: PartInterface[];
  params: Param[];
}

export interface Mate {
  id: string;
  a: { instanceId: string; interface: string };
  b: { instanceId: string; interface: string };
  type: "coaxial" | "coincident" | "fastened" | "revolute" | "prismatic" | "mesh" | "belt" | "chain";
  offset?: number; // mm along the shared axis (coaxial, revolute, prismatic, fastened) or along a's face normal (coincident); for belt and chain, the centre distance between the two wheels; default 0
  angle?: number; // deg, rotation of b about the shared axis / face normal; for revolute it is the joint's current position; for mesh, belt and chain, the direction of b around a's axis; default 0
  limits?: [number, number]; // joint range: deg for revolute, mm for prismatic
}

export interface PartInstance {
  id: string;
  partId?: string; // a part, or
  assemblyId?: string; // a copy of a subassembly from DesignSpec.assemblies
  qty: number;
  group?: string; // subassembly path of a flattened instance (set by the geometry service)
}

/** A subassembly interface: mates on a subassembly instance use the inner instance's interface. */
export interface Port {
  name: string;
  instanceId: string;
  interface: string;
}

/** Instances in order along a base axis; code places each on the previous one's top face. */
export interface Stack {
  id: string;
  base: { instanceId: string; interface: string };
  items: string[];
  offset?: number;
  gap?: number;
}

export interface Assembly {
  id: string;
  name: string;
  instances: PartInstance[];
  mates: Mate[];
  stacks?: Stack[];
  ports?: Port[];
}

export interface DesignSpec {
  name: string;
  assembly: Assembly;
  assemblies?: Assembly[]; // subassembly definitions, at most 3 levels deep
  parts: PartDef[];
}

export interface Gap {
  id: string;
  partId?: string;
  param?: string;
  kind: "missing" | "conflict" | "assumption";
  message: string;
  required: boolean; // a required gap blocks build
  ruleId?: string; // the rule (geometry/forgespec_geo/data/rules/*.json) that raised the gap
}

export interface QuestionOption {
  label: string;
  value: string;
  recommended?: boolean;
}

export interface Question {
  id: string;
  gapIds: string[];
  partId?: string;
  text: string;
  why: string;
  options: QuestionOption[];
  allowOther: boolean;
}

export interface Check {
  id: string;
  scope: "part" | "assembly";
  partId?: string;
  status: "pass" | "warn" | "fail";
  message: string;
}

export interface BuildResult {
  jobId: string;
  artifacts: { glb: string; step: string; stl?: string; report: string; drawing?: string; source?: string }; // URLs under /api/sessions/:id/artifacts/
  checks: Check[];
  acceptanceEvidence?: {
    caseId: string;
    evidence: ({ requirementId: string; observed: number | string | boolean; unit: string; source: string } | { requirementId: string; missing: string })[];
  };
  bboxMm?: [number, number, number];
}

export type Phase = "decompose" | "parametrize" | "clarify" | "build" | "check" | "done" | "error";

export interface TranscriptEntry {
  role: "user" | "assistant" | "tool";
  text: string;
  tool?: string;
  at: string; // ISO time
}

export interface SessionState {
  id: string;
  prompt: string;
  phase: Phase;
  running: boolean; // the agent is working; UI disables inputs that would race it
  model: string; // e.g. "deepseek/deepseek-flash"
  design: DesignSpec | null;
  gaps: Gap[];
  questions: Question[]; // open questions only
  build: BuildResult | null;
  transcript: TranscriptEntry[];
  error?: string;
  usage?: TokenUsage; // summed over every model call in the session
}

export interface TokenUsage {
  requests: number; // model calls
  input: number; // input tokens that missed the cache
  cacheRead: number; // input tokens served from the provider's cache
  output: number; // output tokens, reasoning included
  costUsd: number; // at the model catalog's list price; peak/off-peak discounts are not applied
}

// REST
// POST /api/sessions                       body { prompt: string }                         -> SessionState
// GET  /api/sessions                                                                          -> { sessions: { id, prompt, phase, updatedAt }[] }
// GET  /api/sessions/:id                                                                      -> SessionState
// POST /api/sessions/:id/answers           body { answers: { questionId: string; value: string }[]; acceptRecommended?: boolean } -> 202
// POST /api/sessions/:id/messages          body { text: string }                            -> 202  (free-form follow-up)
// POST /api/sessions/:id/params            body { partId: string; name: string; value: number | string } -> 202  (manual edit, source becomes "user")
// POST /api/sessions/:id/build                                                                -> 202, or 409 { gaps } when required gaps remain
// GET  /api/sessions/:id/artifacts/:file                                                      -> file (glb, step, stl, json)
// GET  /api/health                                                                            -> { ok: true, model: string }

// SSE: GET /api/sessions/:id/events
export type SessionEvent =
  | { type: "state"; state: SessionState } // full snapshot after every change; sent first on connect
  | { type: "text_delta"; delta: string } // assistant text while streaming
  | { type: "tool"; name: string; status: "start" | "end"; summary?: string };

// GLB convention: each mesh node is named "<instanceId>" or "<instanceId>#<n>" for qty > 1,
// so the viewer can map clicks to the assembly tree.
// For qty > 1, n counts from 1, and "<instanceId>#<n>" is placed on the n-th frame of the target
// interface of its locating mate (e.g. the n-th cylinder bore, the n-th wheel axle), wrapping
// around when the interface has fewer frames than the instance has copies.
