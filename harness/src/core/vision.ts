// The OpenAI-compatible vision model (default qwen3.8-flash on DashScope): it reads the user's images
// in the observe step, and reviews the 2D drawing as a secondary gate after every numeric check passes.
import sharp from "sharp";
import type { ModelConfig } from "./model.ts";
import {
  FEATURE_KINDS,
  OBSERVED_KINDS,
  OBSERVED_VIEWS,
  SCALE_KINDS,
  type DesignSpec,
  type ImageMime,
  type ImageObservation,
  type ImageRef,
  type PixelBox,
} from "../../../contract/api.ts";

export type VisionConfig = { model: string; registered?: ModelConfig } & ({
  url: string; // chat completions endpoint
  key: string;
} | { registered: ModelConfig; url?: never; key?: never });

export interface VisionReview {
  verdict: "pass" | "fail";
  issues: string[];
  summary: string;
}

const DEFAULT_URL = "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1";

export function visionFromEnv(env = process.env): VisionConfig | undefined {
  if (!env.DASHSCOPE_API_KEY || env.FORGESPEC_VISION === "off") return undefined;
  const base = (env.FORGESPEC_VISION_URL || DEFAULT_URL).replace(/\/$/, "");
  return { url: `${base}/chat/completions`, key: env.DASHSCOPE_API_KEY, model: env.FORGESPEC_VISION_MODEL || "qwen3.8-flash" };
}

/** What the drawing should show: the design name and its parts with quantities. */
export function reviewPrompt(design: DesignSpec): string {
  const qty = new Map<string, number>();
  const defs = new Map((design.assemblies ?? []).map((a) => [a.id, a]));
  const count = (instances: DesignSpec["assembly"]["instances"], mult: number, depth: number) => {
    for (const i of instances) {
      if (i.partId) qty.set(i.partId, (qty.get(i.partId) ?? 0) + i.qty * mult);
      else if (i.assemblyId && depth < 4) count(defs.get(i.assemblyId)?.instances ?? [], i.qty * mult, depth + 1);
    }
  };
  count(design.assembly.instances, 1, 0);
  const parts = design.parts.map((p) => `${p.name}${p.kind === "standard" ? ` (${p.standard?.standard} ${p.standard?.designation})` : ` (${p.family})`} x${qty.get(p.id) ?? 1}`);
  return `This is an engineering drawing (first-angle front, top and left views, an isometric view, a parts list) of "${design.name}". It should contain:\n${parts.map((p) => `- ${p}`).join("\n")}\n\n` +
    "Review the views, mostly the isometric view, as a mechanical design reviewer. Fail only for clear problems: a listed part that is missing or floating away from the assembly, " +
    "a part that is visibly misplaced (upside down, outside its housing, sticking through another part), or a shape that does not look like what it is named. " +
    "Hidden lines, small fasteners you cannot count, and drawing style are not problems.\n" +
    'Reply with JSON only: {"verdict":"pass"|"fail","issues":["one short sentence per problem, naming the part"],"summary":"one sentence"}';
}

export function parseReview(text: string): VisionReview {
  const body = text.replace(/^\s*```(?:json)?\s*/i, "").replace(/\s*```\s*$/, ""); // some models fence their JSON
  const start = body.indexOf("{");
  const end = body.lastIndexOf("}");
  const raw = JSON.parse(start >= 0 ? body.slice(start, end + 1) : body);
  const issues = Array.isArray(raw.issues) ? raw.issues.map(String).filter(Boolean) : [];
  const verdict = raw.verdict === "fail" && issues.length ? "fail" : "pass";
  return { verdict, issues, summary: String(raw.summary ?? "") };
}

/** A bounded model copy, never the source for geometry. Do not auto-orient: geometry reads the stored raster. */
export async function visionImage(data: Uint8Array, mime: ImageMime) {
  const original = imageSize(data, mime);
  const longEdge = Math.max(original.width, original.height);
  const pixelLimit = 50_000_000;
  if (!original.width || !original.height || original.width * original.height > pixelLimit) throw new Error("unsupported image dimensions");
  let bytes = Buffer.from(data.buffer, data.byteOffset, data.byteLength);
  let size = original;
  if (bytes.length > 8 * 1024 * 1024) {
    const result = await sharp(bytes, { limitInputPixels: pixelLimit }).resize(2000, 2000, { fit: "inside", withoutEnlargement: true })
      .flatten({ background: "white" }).jpeg({ quality: 85 }).toBuffer({ resolveWithObject: true });
    bytes = result.data;
    mime = "image/jpeg";
    size = { width: result.info.width, height: result.info.height };
  }
  return { url: `data:${mime};base64,${bytes.toString("base64")}`, original,
    visionInput: { ...size, scale: Math.max(size.width, size.height) / longEdge } };
}

/** One image and one instruction; returns the reply text. */
export async function ask(cfg: VisionConfig, url: string, text: string, opts: { json?: boolean; think?: boolean; signal?: AbortSignal; render?: string } = {}): Promise<string> {
  if (cfg.url === undefined) {
    const images = (opts.render ? [url, opts.render] : [url]).map(uri => ({ type: "image" as const, mimeType: uri.slice(5, uri.indexOf(";")), data: uri.slice(uri.indexOf(",") + 1) }));
    const { models, model } = cfg.registered;
    const reply = await models.completeSimple(model, { messages: [{ role: "user", timestamp: Date.now(), content: [...images, { type: "text", text }] }] }, { signal: opts.signal ?? AbortSignal.timeout(90_000) });
    if (reply.stopReason === "error" || reply.stopReason === "aborted") throw new Error(reply.errorMessage || reply.stopReason);
    return reply.content.filter(c => c.type === "text").map(c => c.text).join("");
  }
  const res = await fetch(cfg.url, {
    method: "POST",
    signal: opts.signal ?? AbortSignal.timeout(90_000),
    headers: { "content-type": "application/json", authorization: `Bearer ${cfg.key}` },
    body: JSON.stringify({
      model: cfg.model,
      temperature: 0,
      ...(opts.json ? { response_format: { type: "json_object" } } : {}),
      // DashScope's switch for Qwen's reasoning; reading an image does not need it and is about 6x faster without.
      ...(opts.think === false ? { enable_thinking: false } : {}),
      messages: [{
        role: "user",
        content: [
          { type: "image_url", image_url: { url } },
          ...(opts.render ? [{ type: "image_url", image_url: { url: opts.render } }] : []),
          { type: "text", text },
        ],
      }],
    }),
  });
  if (!res.ok) throw new Error(`vision ${cfg.model} -> ${res.status}: ${(await res.text()).slice(0, 200)}`);
  const data = (await res.json()) as any;
  return String(data.choices?.[0]?.message?.content ?? "");
}

export async function reviewDrawing(cfg: VisionConfig, png: Uint8Array, design: DesignSpec, signal?: AbortSignal): Promise<VisionReview> {
  return parseReview(await ask(cfg, (await visionImage(png, "image/png")).url, reviewPrompt(design), { signal }));
}

export async function imageCamera(image: ImageRef, data: Uint8Array, vision?: VisionConfig) {
  const obs = image.observation;
  if (image.role === "detail") return;
  if (obs?.kind === "photo" || image.role === "photo") {
    if (!vision) return;
    const raw = JSON.parse(await ask(vision, (await visionImage(data, image.mime)).url,
      'Estimate the camera looking at the whole object in CAD Z-up coordinates. Azimuth is from +X toward +Y (front=-90); elevation is above XY; roll is clockwise image rotation from Z up. Reply with JSON: {"azimuth":degrees,"elevation":degrees,"roll":degrees,"reliable":boolean}. Set reliable=false for an ambiguous orientation, cropped object, strong perspective or uncertain pose.', { json: true, think: false }));
    if (raw?.reliable === true && [raw.azimuth, raw.elevation, raw.roll].every(Number.isFinite) && Math.abs(raw.azimuth) <= 180 && Math.abs(raw.elevation) <= 90 && Math.abs(raw.roll) <= 180)
      return { azimuth: Number(raw.azimuth), elevation: Number(raw.elevation), roll: Number(raw.roll), estimated: true };
    return;
  }
  const view = ["front", "top", "side"].includes(image.role ?? "") ? image.role : obs && obs.view.confidence >= 0.8 ? obs.view.value : undefined;
  if (!view || !(view === "front" || view === "side" || view === "top" || view === "isometric")) return;
  return { azimuth: view === "side" ? 180 : view === "isometric" ? -45 : -90, elevation: view === "top" ? 90 : view === "isometric" ? 30 : 0, roll: 0, estimated: false };
}

export async function compareInput(vision: VisionConfig, image: ImageRef, data: Uint8Array, render: string) {
  const reference = await visionImage(data, image.mime);
  const model = await visionImage(Buffer.from(render, "base64"), "image/png");
  const r = JSON.parse(await ask(vision, reference.url,
    'Compare the first image (user reference) with the second (orthographic model render). Compare the silhouettes, visible features (holes, recesses, bosses, patterns) and relative placement. A visibly different outline or missing feature is shape; missing or misplaced separate parts are assembly. Even one clear mismatch fails. Use insufficient when projection, crop or occlusion prevents judging a mismatch or a match. Hidden internal fits cannot be judged. Ignore materials, dimensions, shading and annotations. Return JSON: {"category":"match"|"shape"|"assembly"|"insufficient","silhouette":"specific comparison","features":"specific comparison and what needs correction"}.',
    { render: model.url, json: true, think: false }));
  if (!["match", "shape", "assembly", "insufficient"].includes(r?.category) || ![r?.silhouette, r?.features].every(s => typeof s === "string" && s.trim())) throw new Error("invalid paired review");
  return { category: r.category as "match" | "shape" | "assembly" | "insufficient", message: `${r.silhouette}; ${r.features}` };
}

/** Width and height from the file header (PNG IHDR, JPEG SOFn, WebP VP8/VP8L/VP8X). */
export function imageSize(b: Uint8Array, mime: ImageMime): { width: number; height: number } {
  const v = new DataView(b.buffer, b.byteOffset, b.byteLength);
  if (mime === "image/png" && b.length >= 24) return { width: v.getUint32(16), height: v.getUint32(20) };
  if (mime === "image/jpeg") {
    for (let i = 2; i + 9 < b.length; ) {
      if (b[i] !== 0xff) break;
      const marker = b[i + 1];
      if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) return { width: v.getUint16(i + 7), height: v.getUint16(i + 5) };
      i += 2 + v.getUint16(i + 2);
    }
  }
  if (mime === "image/webp" && b.length >= 30) {
    const chunk = String.fromCharCode(b[12], b[13], b[14], b[15]);
    if (chunk === "VP8X") return { width: 1 + (b[24] | (b[25] << 8) | (b[26] << 16)), height: 1 + (b[27] | (b[28] << 8) | (b[29] << 16)) };
    if (chunk === "VP8 ") return { width: v.getUint16(26, true) & 0x3fff, height: v.getUint16(28, true) & 0x3fff };
    if (chunk === "VP8L") {
      const bits = v.getUint32(21, true);
      return { width: (bits & 0x3fff) + 1, height: ((bits >> 14) & 0x3fff) + 1 };
    }
  }
  throw new Error(`cannot read the size of this ${mime} file`);
}

export function observePrompt(image: Pick<ImageRef, "name" | "role">, brief: string): string {
  return `The user attached this image ("${image.name}"${image.role ? `, which they labelled ${image.role}` : ""}) to a mechanical design brief:\n${brief}\n\n` +
    "Describe only what the image shows; do not design anything and do not guess sizes that are not printed or measurable. " +
    "Boxes are [x1, y1, x2, y2] normalized to 0-1000 of the image width and height, origin top left.\n" +
    "Reply with JSON only:\n" +
    `{"kind": one of ${OBSERVED_KINDS.join("|")},\n` +
    ` "view": {"value": one of ${OBSERVED_VIEWS.join("|")}, "confidence": 0..1},\n` +
    ` "features": [{"kind": one of ${FEATURE_KINDS.join("|")}, "box": [x1,y1,x2,y2], "note": "which body, feature or pattern this is", optional: axis (x or y), partId, param}],\n` +
    "Locate the object requested in the brief first. Box its visible outline tightly, name the requested dimension in note and give its span axis. The target belongs in features, never in scaleRefs, even if it resembles a familiar standard part. Include shoulders and mounting ears. Use other for unidentified shapes. When the brief lists candidate IDs, tag matching features with partId and optionally param.\n" +
    ' "texts": [{"text": "exactly as printed, e.g. Ø90 or 4×M6", "box": [x1,y1,x2,y2], "dimension": true if it is a dimension callout, "measures": "for a dimension, what its arrows or leader span, e.g. overall length, overall width, thickness (side view), flange plate thickness, hub height, hole edge distance"}],\n' +
    "Use the direction requested in the brief for the target span (horizontal = x, vertical = y). A top view cannot establish thickness.\n" +
    ` "scaleRefs": [{"kind": one of ${SCALE_KINDS.join("|")}, "description": "what it is", optional: box, axis, planar, lengthMm, standard, designation, field, labelTexts, sameSurfaceFeatureIndices}],\n` +
    ' "summary": "one sentence"}\n' +
    "For each ruler in a top-down photo, sameSurfaceFeatureIndices lists the zero-based indices into features whose measured outline visibly rests on the same flat surface as that ruler. Being beside it is not enough. Omit elevated, tilted or ambiguous features; use [] when none qualifies.\n" +
    "For a scale reference, box encloses the physical span of known length (e.g. between two ruler ticks or extension lines), not its text. If you cannot locate that span, omit box. " +
    "For a two-row checker scale bar with a printed total length, use kind ruler, box both rows from first to last cell, give the span axis, and transcribe the terminal total including its unit as one text at the lettering. Omit labelTexts: the cells have no printed endpoint pair. " +
    "On a graduated ruler, select a continuous run on one edge, preferably between two numbered major ticks. Put the ends of box on the major tick lines themselves, not the numbers; across the row, cover only ink shared by short and long ticks. Give the row axis. In texts, transcribe the readable endpoint labels, unit and any printed graduation size in their own tight boxes. If both endpoint numbers are readable, labelTexts is their two zero-based indices into texts, in span order. Otherwise omit labelTexts; do not invent the second reading or substitute a resolution marking. Set planar true only for a front-on reference in the same plane as the measured feature. For an identified standard part, include only evidenced standard, designation and field (the measured dimension); lookup happens later. Omit unknown optional fields.\n" +
    "Use empty arrays when there is nothing of a kind. Give every visible feature instance its own entry with a tight box around that one instance: " +
    "a pattern of 4 holes is 4 entries, never one box around the pattern; say in note which pattern it belongs to. " +
    "List only instances you can see; do not add hidden ones to complete a pattern. If depth is not visible, leave it unknown rather than calling a hole through or blind. A scale reference is a candidate: omit lengthMm unless the actual length is legible or unambiguous.";
}

/** Strictly parses an observation; throws on anything it would otherwise have to guess. */
export function parseObservation(text: string, size: { width: number; height: number }, model: string, onFallback?: (message: string) => void): ImageObservation {
  const body = text.replace(/^\s*```(?:json)?\s*/i, "").replace(/\s*```\s*$/, "");
  let raw: any;
  try {
    raw = JSON.parse(body);
  } catch {
    throw new Error(`reply is not JSON: ${text.slice(0, 120)}`);
  }
  const oneOf = <T extends string>(value: unknown, allowed: readonly T[], what: string): T => {
    if (!allowed.includes(value as T)) throw new Error(`${what} must be one of ${allowed.join(", ")}, got ${JSON.stringify(value)}`);
    return value as T;
  };
  const list = (value: unknown, what: string): any[] => {
    if (!Array.isArray(value)) throw new Error(`${what} must be an array`);
    return value;
  };
  const label = (value: unknown, what: string): string => {
    if (typeof value !== "string" || !value.trim()) throw new Error(`${what} must be a nonempty string`);
    return value.trim();
  };
  const box = (value: unknown, what: string, span = false): PixelBox => {
    // Qwen's grounding format sometimes nests the box once: [[x1, y1, x2, y2]].
    const b = Array.isArray(value) && value.length === 1 && Array.isArray(value[0]) ? value[0] : value;
    if (!Array.isArray(b) || b.length !== 4 || !b.every((n) => typeof n === "number" && n >= 0 && n <= 1000) || b[2] < b[0] || b[3] < b[1])
      throw new Error(`${what} must be [x1, y1, x2, y2] within 0-1000, got ${JSON.stringify(value)}`);
    const px: PixelBox = [Math.round(b[0] * size.width / 1000), Math.round(b[1] * size.height / 1000), Math.round(b[2] * size.width / 1000), Math.round(b[3] * size.height / 1000)];
    if (span ? px[0] === px[2] && px[1] === px[3] : px[0] === px[2] || px[1] === px[3]) throw new Error(`${what} has no measurable extent`);
    return px;
  };
  const labelTexts = (value: unknown, what: string): [number, number] => {
    const n = Array.isArray(raw?.texts) ? raw.texts.length : 0;
    // Fallback: a numeric literal (optionally with a metric unit) must identify exactly one transcription.
    if (!Array.isArray(value) || value.length !== 2) throw new Error(`${what} must cite two endpoints`);
    const indices = value.map(v => {
      if (typeof v !== 'string' || !/^\d+(?:\.\d+)?(?:\s*(?:mm|cm))?$/i.test(v)) return v;
      const matches = (raw.texts ?? []).flatMap((t: { text?: string }, i: number) => t?.text === v ? [i] : []);
      return matches.length === 1 ? matches[0] : -1;
    });
    if (indices[0] === indices[1] || !indices.every(i => Number.isInteger(i) && i >= 0 && i < n))
      throw new Error(`${what} must be two indices into texts, got ${JSON.stringify(value)}`);
    if (value.some(v => typeof v === 'string')) onFallback?.(`Ruler label fallback: ${what} ${JSON.stringify(value)} resolved to ${JSON.stringify(indices)} by exact transcription.`);
    return [indices[0], indices[1]];
  };
  const confidence = raw?.view?.confidence;
  if (typeof confidence !== "number" || !(confidence >= 0 && confidence <= 1)) throw new Error(`view.confidence must be 0..1, got ${JSON.stringify(confidence)}`);
  const features = list(raw.features, "features").map((f, i) => ({
    kind: oneOf(f?.kind, FEATURE_KINDS, `features[${i}].kind`),
    box: box(f?.box, `features[${i}].box`),
    ...(f.note !== undefined ? { note: label(f.note, `features[${i}].note`) } : {}),
    ...(typeof f.partId === "string" ? { partId: f.partId } : {}),
    ...(typeof f.param === "string" ? { param: f.param } : {}),
    ...(f.axis !== undefined ? { axis: oneOf(f.axis, ["x", "y"] as const, "axis") } : {}),
  }));
  return {
    model,
    ...size,
    kind: oneOf(raw.kind, OBSERVED_KINDS, "kind"),
    view: { value: oneOf(raw.view?.value, OBSERVED_VIEWS, "view.value"), confidence },
    features,
    texts: list(raw.texts, "texts").map((t, i) => {
      if (typeof t?.text !== "string" || !t.text.trim()) throw new Error(`texts[${i}].text must be a string`);
      if (typeof t.dimension !== "boolean") throw new Error(`texts[${i}].dimension must be a boolean`);
      return { text: t.text.trim(), box: box(t.box, `texts[${i}].box`), dimension: t.dimension, ...(t.measures !== undefined && !(typeof t.measures === "string" && !t.measures.trim()) ? { measures: label(t.measures, `texts[${i}].measures`) } : {}) };
    }),
    scaleRefs: list(raw.scaleRefs, "scaleRefs").map((r, i) => {
      const path = `scaleRefs[${i}]`;
      if (r?.lengthMm !== undefined && !(Number.isFinite(r.lengthMm) && r.lengthMm > 0)) throw new Error(`${path}.lengthMm must be positive`);
      if (r?.planar !== undefined && typeof r.planar !== "boolean") throw new Error(`${path}.planar must be a boolean`);
      const indices = r?.sameSurfaceFeatureIndices === undefined ? [] : list(r.sameSurfaceFeatureIndices, `${path}.sameSurfaceFeatureIndices`);
      if (!indices.every(n => Number.isInteger(n) && n >= 0 && n < features.length)) throw new Error(`${path}.sameSurfaceFeatureIndices must index features`);
      const topDownRuler = r.kind === "ruler" && raw.kind === "photo" && raw.view.value === "top";
      return {
        kind: oneOf(r?.kind, SCALE_KINDS, `${path}.kind`),
        description: label(r?.description, `${path}.description`),
        ...(topDownRuler && indices.length ? { sameSurfaceFeatureBoxes: [...new Set(indices)].map(n => features[n].box) } : {}),
        ...(r.box !== undefined ? { box: box(r.box, `${path}.box`, true) } : {}),
        ...(r.axis !== undefined ? { axis: oneOf(r.axis, ["x", "y"] as const, `${path}.axis`) } : {}),
        ...(r.planar !== undefined ? { planar: r.planar } : {}),
        ...(r.lengthMm !== undefined ? { lengthMm: r.lengthMm } : {}),
        ...(r.standard !== undefined ? { standard: label(r.standard, `${path}.standard`) } : {}),
        ...(r.designation !== undefined ? { designation: label(r.designation, `${path}.designation`) } : {}),
        ...(r.field !== undefined ? { field: label(r.field, `${path}.field`) } : {}),
        ...(r.labelTexts !== undefined ? { labelTexts: labelTexts(r.labelTexts, `${path}.labelTexts`) } : {}),
      };
    }),
    summary: label(raw.summary, "summary"),
  };
}

export async function observeImage(cfg: VisionConfig, image: ImageRef, data: Uint8Array, brief: string, signal?: AbortSignal, onFallback?: (message: string) => void): Promise<ImageObservation> {
  signal?.throwIfAborted();
  const input = await visionImage(data, image.mime);
  // The model gives normalized coordinates; convert once using the full raster, not rounded preview pixels.
  const size = { ...input.original, visionInput: input.visionInput };
  let retriedTimeout = false;
  let reason = "";
  for (const think of [false, false, true]) {
    const prompt = observePrompt(image, brief) + (reason ? `\n\nYour previous reply was rejected (${reason}). Reply with one JSON object with exactly the keys above.` : "");
    let ms = think ? 150_000 : 60_000;
    let reply: string;
    for (;;) {
      signal?.throwIfAborted();
      const deadline = AbortSignal.timeout(ms);
      try {
        reply = await ask(cfg, input.url, prompt, { json: true, think, signal: signal ? AbortSignal.any([deadline, signal]) : deadline });
        break;
      } catch (err) {
        signal?.throwIfAborted();
        if (retriedTimeout || !(deadline.aborted || err instanceof Error && err.name === "TimeoutError")) throw err;
        retriedTimeout = true;
        ms *= 2;
        onFallback?.(`Vision timeout fallback: retrying ${image.name} once with a ${ms / 1000}s deadline.`);
      }
    }
    try {
      return parseObservation(reply, size, cfg.model, onFallback);
    } catch (err) {
      reason = (err instanceof Error ? err.message : String(err)).slice(0, 160);
    }
  }
  throw new Error(reason);
}

/** One line for the transcript and the main model's state digest. */
export function describeObservation(name: string, o: ImageObservation): string {
  const parts = [`${name}: ${o.kind}, ${o.view.value} view (${o.view.confidence.toFixed(2)}), ${o.width}x${o.height}px`];
  if (o.features.length) parts.push(`features ${o.features.map((f) => `${f.kind}${f.note ? ` (${f.note})` : ""}`).join(", ")}`);
  if (o.texts.length) parts.push(`text ${o.texts.map((t) => `${t.dimension ? "dim " : ""}"${t.text}"${t.measures ? ` = ${t.measures}` : ""}`).join(", ")}`);
  if (o.scaleRefs.length) parts.push(`scale ${o.scaleRefs.map((r) => `${r.kind} ${r.description}${r.lengthMm ? ` = ${r.lengthMm} mm` : ""}`).join(", ")}`);
  if (o.summary) parts.push(o.summary);
  return parts.join("; ");
}
