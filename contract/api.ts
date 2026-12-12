// Shared HTTP + SSE contract between the web workbench (web/) and the harness service (harness/).
// Both sides import or copy this file verbatim. Change it only through the integration owner.

export type ParamSource = "user" | "standard" | "derived" | "measured" | "default" | "missing";

export interface SurveySample {
  imageId: string;
  box: PixelBox;
  axis: "x" | "y";
  scaleRef: string;
  scaleBox: PixelBox;
  scaleAxis: "x" | "y";
  lengthMm: number;
  valueMm: number;
  uncertaintyMm: number;
  lowConfidence: boolean;
  rawSpanPx?: number;
  refinedSpanPx?: number;
  planeSource?: "vision" | "user"; // declared shared-plane assumption for this feature/ruler pair
}

export interface Param {
  evidence?: ImageEvidence[];
  name: string; // stable key, e.g. "edge_distance_mm"
  label: string; // display label, e.g. "孔心距边"
  value: number | string | null;
  unit?: string; // "mm", "deg", ...
  source: ParamSource;
  measurement?: { samples: SurveySample[]; uncertaintyMm?: number; rejected?: string[] };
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
  evidence?: ImageEvidence[];
  drawing?: {
    code: string;
    imageId?: string;
    standard: boolean;
    simplified?: boolean;
    requirements: { id: string; label: string; text: string }[];
  };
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
  evidence?: ImageEvidence[];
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
  imageGaps?: { id: string; partId?: string; message: string; evidence: ImageEvidence[] }[];
  name: string;
  assembly: Assembly;
  assemblies?: Assembly[]; // subassembly definitions, at most 3 levels deep
  parts: PartDef[];
  estimated?: boolean; // an unscaled photo reverse survey: the geometry service fills every missing dimension with the family's typical sizes, so repeated runs give the same part
}

export interface Gap {
  evidence?: ImageEvidence[];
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
  /** Image-gap questions only: choosing this option accepts the modeled shape, so the gap stops blocking the build. */
  accepts?: boolean;
}

export interface Question {
  id: string;
  callout?: string;
  gapIds: string[];
  partId?: string;
  regions?: { imageId: string; box: PixelBox }[];
  text: string;
  why: string;
  options: QuestionOption[];
  allowOther: boolean;
}

export interface Check {
  id: string;
  readback?: { target: string; measured: string; status: "pass" | "fail" | "info" | "not_checked" };
  scope: "part" | "assembly" | "cad";
  program?: string; // CAD program responsible for a CAD-side check
  partId?: string;
  status: "pass" | "warn" | "fail";
  message: string;
}

export interface BuildResult {
  jobId: string;
  signOff?: { revisionId: string; jobId: string; author: RevisionAuthor; at: string };
  revisionId?: string; // historical jobs without a known design have no revision
  artifacts: { glb: string; step: string; stl?: string; report: string; drawing?: string; source?: string }; // URLs under /api/sessions/:id/artifacts/
  checks: Check[];
  acceptanceEvidence?: {
    caseId: string;
    evidence: ({ requirementId: string; observed: number | string | boolean; unit: string; source: string } | { requirementId: string; missing: string })[];
  };
  bboxMm?: [number, number, number];
}

/** What to measure for one requirement of a reviewer-owned acceptance manifest; never the expected value.
 * A part selector matches a part's family, standard or kind (e.g. { standard: "ISO 4762" }). */
export interface AcceptanceProbe {
  requirementId: string;
  measure:
    | { kind: "count"; part: PartSelector }
    | { kind: "extent"; part: PartSelector; axis: "x" | "y" | "z" }
    | { kind: "edgeDistance"; part: PartSelector; from: PartSelector; axis: "x" | "y" | "z"; index: number }
    | { kind: "check"; id: string }
    | { kind: "check"; suffix: string; part: PartSelector };
}
export type PartSelector = { family?: string; standard?: string; kind?: "custom" | "standard" };
export interface AcceptanceRequest { caseId: string; probes: AcceptanceProbe[] }

// "observe" runs before decompose, and again after images are added, only in sessions with images.
export type Phase = "observe" | "decompose" | "revise" | "parametrize" | "clarify" | "build" | "check" | "review" | "done" | "error";

export interface TranscriptEntry {
  role: "user" | "assistant" | "tool";
  text: string;
  tool?: string;
  images?: string[]; // ImageRef ids attached with this entry (user entries that brought images)
  at: string; // ISO time
}

export type ImageMime = "image/png" | "image/jpeg" | "image/webp";
export type ImageRole = "front" | "side" | "top" | "detail" | "photo" | "sketch" | "drawing";

export const IMAGE_MIMES: readonly ImageMime[] = ["image/png", "image/jpeg", "image/webp"];
export const IMAGE_ROLES: readonly ImageRole[] = ["front", "side", "top", "detail", "photo", "sketch", "drawing"];
export const MAX_IMAGE_BYTES = 16 * 1024 * 1024; // per original, after base64 decoding
export const MAX_IMAGES_PER_SESSION = 8; // over the session's lifetime, not per request

/** An image stored with a session; the file is served at /api/sessions/:id/images/:imageId. */
export interface ImageRef {
  id: string;
  sheet?: { width: number; height: number; number: string };
  name: string; // file name as uploaded
  mime: ImageMime; // from the file's magic bytes
  bytes: number;
  role?: ImageRole; // what the image shows, when the user said so
  observation?: ImageObservation; // set by the observe step when a vision model is configured
}

/** [x1, y1, x2, y2] in pixels of the original image, origin top left. */
export type PixelBox = [number, number, number, number];

export interface ImageEvidence {
  imageId: string;
  box: PixelBox;
  axis?: "x" | "y"; // target feature spans this dimension; never set on callout text
}

export type ObservedKind = "photo" | "sketch" | "drawing" | "cad_screenshot";
export type ObservedView = "front" | "side" | "top" | "isometric" | "unknown";
export type FeatureKind = typeof FEATURE_KINDS[number];
export type ScaleKind = "ruler" | "coin" | "standard_part" | "stated_dimension";

export const OBSERVED_KINDS: readonly ObservedKind[] = ["photo", "sketch", "drawing", "cad_screenshot"];
export const OBSERVED_VIEWS: readonly ObservedView[] = ["front", "side", "top", "isometric", "unknown"];
export const FEATURE_KINDS = ["hole", "boss", "slot", "fillet", "thread", "teeth", "fastener", "body", "step", "lug", "other"] as const;
export const SCALE_KINDS: readonly ScaleKind[] = ["ruler", "coin", "standard_part", "stated_dimension"];

/** What a vision model read from one image, before any geometry. */
export interface ImageObservation {
  model: string; // the vision model, e.g. "qwen3.8-flash"
  width: number; // image size in pixels, read from the file
  height: number;
  visionInput?: { width: number; height: number; scale: number }; // scale = vision long edge / original long edge
  kind: ObservedKind;
  view: { value: ObservedView; confidence: number }; // confidence 0..1
  features: { kind: FeatureKind; box: PixelBox; note?: string; partId?: string; param?: string; axis?: "x" | "y"; edgeCheck?: FeatureEdgeCheck }[];
  texts: { text: string; box: PixelBox; dimension: boolean; measures?: string }[]; // text and dimension callouts as printed; measures says what a dimension spans
  scaleRefs: {
    kind: ScaleKind;
    description: string;
    box?: PixelBox; // physical span, not the printed label; original-image pixels
    axis?: "x" | "y";
    planar?: boolean; // true only for a front-on reference in the measured object's plane
    lengthMm?: number;
    standard?: string;
    designation?: string;
    field?: string;
    labelTexts?: [number, number]; // ruler: indices into texts of the values printed at the span's two ends
    confirmedUnit?: "mm" | "cm"; // explicit answer about this ruler, never inferred by vision
    sameSurfaceFeatureBoxes?: PixelBox[]; // observed resting on the ruler's flat support, in a top-down view
    userPlaneFeatureBoxes?: PixelBox[]; // pair-specific user confirmation from clarification
    check?: ScaleCheck; // photographed ruler: set by the harness from the original pixels, never by the model
  }[];
  summary: string; // one sentence
}

export type FeatureEdgeCheck = { ok: true; ends: [number, number] } | { ok: false; reason: string };

/** Pixel check of a photographed ruler span. Only an ok check lets the ruler scale a measurement. */
export type ScaleCheck =
  | { ok: true; lengthMm: number; ticks: [number, number]; intervals: number; graduationMm: number; basis: string; unitSource?: "user" }
  | { ok: false; reason: string; needsUnit?: boolean };

/** An image in a request body. */
export interface ImageUpload {
  name: string;
  mime: ImageMime; // declared type; must match the magic bytes
  data: string; // base64, no data: URL prefix
  role?: ImageRole;
}

/** The image type from its magic bytes, or undefined for anything that is not PNG, JPEG or WebP. */
export function sniffImageMime(b: Uint8Array): ImageMime | undefined {
  const at = (i: number, ...xs: number[]) => xs.every((x, j) => b[i + j] === x);
  if (at(0, 0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a)) return "image/png";
  if (at(0, 0xff, 0xd8, 0xff)) return "image/jpeg";
  if (at(0, 0x52, 0x49, 0x46, 0x46) && at(8, 0x57, 0x45, 0x42, 0x50)) return "image/webp"; // "RIFF" .... "WEBP"
  return undefined;
}

export interface CheckedImage {
  name: string;
  mime: ImageMime;
  role?: ImageRole;
  data: Uint8Array; // decoded
}

export type ImageCheck =
  | { ok: true; images: CheckedImage[] }
  | { ok: false; status: 400 | 413 | 415; error: string; image?: string };

/** Validates a request's images against the limits above; `existing` is the session's image count. */
export function checkImageUploads(raw: unknown, existing = 0): ImageCheck {
  if (raw === undefined) return { ok: true, images: [] };
  if (!Array.isArray(raw)) return { ok: false, status: 400, error: "images must be an array" };
  if (existing + raw.length > MAX_IMAGES_PER_SESSION)
    return { ok: false, status: 400, error: `at most ${MAX_IMAGES_PER_SESSION} images per session (${existing} already, ${raw.length} sent)` };
  const images: CheckedImage[] = [];
  for (const item of raw) {
    const name = typeof item?.name === "string" && item.name.trim() ? item.name.trim().slice(0, 200) : "";
    if (!name || typeof item?.data !== "string") return { ok: false, status: 400, error: "each image needs a name and base64 data", image: name || undefined };
    if (item.role !== undefined && !IMAGE_ROLES.includes(item.role))
      return { ok: false, status: 400, error: `${name}: role must be one of ${IMAGE_ROLES.join(", ")}`, image: name };
    if (!IMAGE_MIMES.includes(item.mime)) return { ok: false, status: 415, error: `${name}: type ${item.mime} is not PNG, JPEG or WebP`, image: name };
    if (item.data.length > Math.ceil(MAX_IMAGE_BYTES / 3) * 4 + 4) return { ok: false, status: 413, error: `${name}: larger than ${MAX_IMAGE_BYTES} bytes`, image: name };
    let bin: string;
    try {
      bin = atob(item.data);
    } catch {
      return { ok: false, status: 400, error: `${name}: data is not valid base64`, image: name };
    }
    if (bin.length > MAX_IMAGE_BYTES) return { ok: false, status: 413, error: `${name}: larger than ${MAX_IMAGE_BYTES} bytes`, image: name };
    const data = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) data[i] = bin.charCodeAt(i);
    const mime = sniffImageMime(data);
    if (!mime) return { ok: false, status: 415, error: `${name}: content is not a PNG, JPEG or WebP image`, image: name };
    if (mime !== item.mime) return { ok: false, status: 415, error: `${name}: declared ${item.mime} but the content is ${mime}`, image: name };
    images.push({ name, mime, data, ...(item.role ? { role: item.role } : {}) });
  }
  return { ok: true, images };
}

// Revision evidence for a catalog choice, not a build result. On a proposed
// revision, chosen identifies the offered row; read status before treating it as applied.
export interface SelectionEvidence {
  requirements: Record<string, unknown>[];
  chosen: { family: string; row: string };
  catalogVersion: string;
  candidates: Record<string, unknown>[];
  confirmedSubstitution?: { original: unknown; accepted: unknown; author: RevisionAuthor; baseRevision: string | null };
}

export interface RevisionAuthor { kind: "model" | "user" | "cad" | "system"; id: string }
export interface BuildReviewRequest {
  revisionId: string; jobId: string; author: RevisionAuthor;
  decision: "approve" | "comment"; comment?: string;
}
// A null checkId means there is no checker for this obligation. It blocks
// sign-off even if the job built and all the checks it ran passed.
export interface RequiredCheck { requirementId: string; checkId: string | null }
export interface RevisionEdit { baseRevision: string | null; author: RevisionAuthor; reason: string; selection?: SelectionEvidence; requiredChecks?: RequiredCheck[] }
export interface RevisionSummary {
  id: string; parent: string | null; author: RevisionAuthor; reason: string; at: string;
  status: "applied" | "proposed" | "rejected"; buildJobId?: string;
}
export interface RevisionChange { path: string[]; before?: unknown; after?: unknown }
export interface Revision extends RevisionSummary {
  changes: RevisionChange[]; selection?: SelectionEvidence;
  requiredChecks?: RequiredCheck[];
  substitution?: { original: unknown; accepted: unknown };
  decision?: { author: RevisionAuthor; baseRevision: string | null; accepted: boolean };
}
export interface DesignLock { partId: string; name?: string; author: string; reason: string }

export interface CommentAnchor {
  partId?: string; instanceId?: string; param?: string; interface?: string; point?: [number, number, number];
}
export interface CommentReply { author: RevisionAuthor; text: string; revision: string; at: string }
export interface Comment extends CommentReply {
  id: string; anchor: CommentAnchor; status: "open" | "resolved"; replies: CommentReply[]; resolvedBy?: RevisionAuthor;
}

export interface SessionState {
  hubProgress?: {
    stage: "queued" | "layout" | "flange" | "rolling" | "rings" | "step" | "readback" | "done";
    startedAt: number;
    preview?: string;
    elapsedMs?: number;
  };
  comments: Comment[];
  version?: number; // includes writes that leave head unchanged (locks and proposals)
  locks?: DesignLock[];
  approval?: { author: string; baseRevision: string };
  requiresApproval?: boolean;
  head: string | null;
  revisions: RevisionSummary[];
  id: string;
  prompt: string;
  phase: Phase;
  running: boolean; // the agent is working; UI disables inputs that would race it
  model: string; // e.g. "deepseek/deepseek-flash"
  images: ImageRef[]; // in upload order; empty for sessions without images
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
// POST /api/sessions                       body { prompt: string; images?: ImageUpload[]; acceptance?: AcceptanceRequest; requiresApproval?: boolean } -> SessionState  (prompt may be empty when images are sent)
//   acceptance is for evaluation drivers: after each check, build.acceptanceEvidence measures the current job for those probes.
//   It is not shown to the model. POST /api/sessions/:id/build accepts the same field for replaying a saved session.
// POST /api/sessions/:id/images            body { images: ImageUpload[]; text?: string }    -> 202  (add images in a later turn; reruns observe, then parametrize)
// GET  /api/sessions/:id/images/:imageId                                                      -> image file with its mime type
//   Image errors: 400 malformed or more than MAX_IMAGES_PER_SESSION in the session, 413 larger than MAX_IMAGE_BYTES,
//   415 not PNG/JPEG/WebP or the magic bytes do not match the declared mime, 409 while the session is running.
//   The error body is { error: string; image?: string } with the offending image's name. Nothing is stored on error.
//   After upload, a pending or failed observation blocks messages, answers, params and builds (409).
// GET  /api/sessions                                                                          -> { sessions: { id, prompt, phase, updatedAt }[] }
// GET  /api/sessions/:id                                                                      -> SessionState
// GET  /api/sessions/:id/comments                                                             -> { comments: Comment[] }
// POST /api/sessions/:id/comments          body { anchor: CommentAnchor; author: RevisionAuthor; text: string; baseRevision?: string } -> Comment
// POST /api/sessions/:id/comments/:cid/reply   body { author: RevisionAuthor; text: string }  -> Comment
// POST /api/sessions/:id/comments/:cid/resolve body { author: RevisionAuthor }                -> Comment (human authors only on HTTP writes)
// GET  /api/sessions/:id/revisions                                                            -> { revisions: RevisionSummary[], head }
// GET  /api/sessions/:id/revisions/:rev                                                       -> Revision & { design: DesignSpec | null }
// GET  /api/sessions/:id/diff?from=r1&to=r2                                                   -> { from, to, changes: RevisionChange[] }
// POST /api/sessions/:id/undo              body { baseRevision?: string }                     -> SessionState, 409 at root or stale base
// POST /api/sessions/:id/answers           body { answers: { questionId: string; value: string }[]; acceptRecommended?: boolean } -> 202
// POST /api/sessions/:id/messages          body { text: string; comments?: string[]; redecompose?: boolean } -> 202
// POST /api/sessions/:id/params            body { partId: string; name: string; value: number | string; baseRevision?: string; author?: string } -> 202
// POST /api/sessions/:id/lock_set          body DesignLock -> SessionState
// POST /api/sessions/:id/approve           body { author: string; baseRevision: string } -> SessionState (protects design, not build sign-off)
// POST /api/sessions/:id/proposals/:rev/{accept,reject} body { author: string } -> SessionState, 409 if already decided or acceptance base is stale
// POST /api/sessions/:id/build                                                                -> 202, or 409 { gaps } when required gaps remain
// POST /api/sessions/:id/review            body BuildReviewRequest                            -> SessionState; 409 unless reviewing this head/job
// GET  /api/sessions/:id/artifacts/:file                                                      -> file (glb, step, stl, json)
// GET  /api/health -> { ok: true, model: string, roles: { design, vision, reviewer } }; registered roles list name, toolCalling, vision and contextWindow. Disabled vision is null.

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
