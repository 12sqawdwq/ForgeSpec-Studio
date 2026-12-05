import type { DesignSpec, ImageEvidence, ImageObservation, ImageRef, PixelBox } from "../../../contract/api.ts";

const sameBox = (a: PixelBox, b: PixelBox) => a.every((v, i) => v === b[i]);

function rulerFeatureAxes(o: ImageObservation | undefined, box: PixelBox) {
  if (o?.kind !== "photo" || !o.scaleRefs.some(s => s.kind === "ruler") || !Array.isArray(box) || box.length !== 4) return;
  if (o.texts.some(t => sameBox(box, t.box))) return;
  const matches = o.features.filter(f => sameBox(box, f.box));
  if (matches.length) return new Set(matches.flatMap(f => f.axis ? [f.axis] : []));
}

/** Copy an observed span axis onto the planner's param citation, never onto the shared part citation. */
export function hydrateParamEvidence(e: ImageEvidence, images: ImageRef[]): ImageEvidence {
  const o = images.find(i => i.id === e.imageId)?.observation;
  const axes = rulerFeatureAxes(o, e.box);
  if (e.axis) {
    // An unverified reference cannot measure anything. Keep the location, not an unobserved axis.
    if (axes?.size === 0 && !o!.scaleRefs.some(s => s.kind === "ruler" && s.check?.ok)) return { imageId: e.imageId, box: e.box };
    return e;
  }
  return axes?.size === 1 ? { ...e, axis: [...axes][0] } : e;
}

/** Evidence must cite an observed region in original-image pixels. Text locates a callout, not its span. `scale`
 * admits a scale reference's box, which only an imageGap may cite (e.g. an unreadable ruler); it never locates a
 * part or a param span. */
export function grounded(e: ImageEvidence, images: ImageRef[], scale = false): boolean {
  const o = images.find(i => i.id === e.imageId)?.observation;
  if (!o || !Array.isArray(e.box) || e.box.length !== 4) return false;
  const [x, y, r, b] = e.box;
  if (!e.box.every(Number.isInteger) || x < 0 || y < 0 || r <= x || b <= y || r > o.width || b > o.height) return false;
  if (scale && o.scaleRefs.some(s => s.box && sameBox(e.box, s.box))) return true;
  const text = o.texts.some(t => sameBox(e.box, t.box));
  if (e.axis) {
    if (text) return false;
    const axes = rulerFeatureAxes(o, e.box);
    if (axes && (!scale || o.scaleRefs.some(s => s.kind === "ruler" && s.check?.ok))) return axes.size === 1 && axes.has(e.axis);
  }
  return text || o.features.some(f => sameBox(e.box, f.box));
}

/** The regions a plan may cite, so a rejection names valid boxes instead of leaving the model to invent one. */
function observedRegions(images: ImageRef[]): string {
  return images.filter(i => i.observation).map(i => {
    const o = i.observation!;
    const scales = o.scaleRefs.filter(s => s.box).map(s => `${s.kind} [${s.box}]`);
    return `${i.id}: features ${o.features.map(f => `${f.kind} [${f.box}]${f.axis ? ` axis ${f.axis}` : ""}`).join(", ") || "none"}; texts ${o.texts.map(t => `"${t.text}" [${t.box}]`).join(", ") || "none"}${scales.length ? `; scale references (imageGaps only) ${scales.join(", ")}` : ""}`;
  }).join(" | ");
}

/** Feature boxes a part's own params already cite: candidates for the part's evidence, never copied automatically. */
function paramFeatureBoxes(part: DesignSpec["parts"][number], images: ImageRef[]): string[] {
  const boxes = part.params.flatMap(p => p.evidence ?? []).filter(e => images.find(i => i.id === e.imageId)?.observation?.features.some(f => sameBox(f.box, e.box)));
  return [...new Set(boxes.map(e => `{"imageId":"${e.imageId}","box":[${e.box}]}`))];
}

export function applyImageEvidence(design: DesignSpec, newImages: ImageRef[]): string[] {
  const changed = new Set<string>();
  for (const image of newImages) for (const f of image.observation?.features ?? []) {
    const part = design.parts.find(p => p.id === f.partId);
    if (!part) continue;
    const add = (target: { evidence?: ImageEvidence[] }, axis?: 'x' | 'y') => {
      const e = { imageId: image.id, box: f.box, ...(axis ? { axis } : {}) };
      if (!grounded(e, [image]) || target.evidence?.some(v => v.imageId === e.imageId && sameBox(v.box, e.box) && v.axis === axis)) return;
      (target.evidence ??= []).push(e);
      changed.add(part.id);
    };
    add(part);
    const param = part.params.find(p => p.name === f.param);
    if (param) add(param, f.axis);
  }
  return [...changed];
}

/** An explicit request for the main body alone. */
export const BODY_ONLY = /(?:只|仅)(?:建模?|做|还原|保留)[^。；，\n]{0,18}(?:主体|块体)|\b(?:main )?body only\b|\bonly (?:the )?(?:main )?body\b/i;

/** Bind a single requested envelope dimension, never the ruler direction or the longest box edge. */
function requestedEnvelope(brief: string) {
  const clause = brief.split(/[!?;。！？；\n]|\.(?!\w)/).find(s => /\b(?:measure|estimate)\b|测量|量取|估算/i.test(s) && !/\b(?:not|never|don't)\s+(?:measure|estimate)|(?:不要|勿|无需)(?:测量|量取|估算)/i.test(s));
  if (!clause) return;
  const request = clause.replace(/^.*?(?:\b(?:measure|estimate)\b|测量|量取|估算)/i, '');
  const target = request.split(/\b(?:from|using|against|along)\b/i)[0];
  const names = [
    [/\bwidth(?:_mm)?\b|外宽|宽度/i, 'width_mm'], [/\blength(?:_mm)?\b|外长|长度/i, 'length_mm'],
    [/\b(?:(?:outside|outer|external) diameter|outer_diameter_mm)\b|外径/i, 'outer_diameter_mm'],
  ] as const;
  const matches = names.filter(([pattern]) => pattern.test(target));
  if (matches.length !== 1 || /\b(?:slot|hole|bore|notch|inner|gap)\b|内孔|凹槽/i.test(target)) return;
  const axis = /horizontal|水平|横向/i.test(target) ? 'x' : /vertical|垂直|竖向|纵向/i.test(target) ? 'y' : undefined;
  return { name: matches[0][1], axis };
}

/** fasteners: each fastener standard with its aliases, e.g. ["ISO 4762", "GB/T 70.1", "DIN 912"]. */
export function imagePlanError(design: DesignSpec, images: ImageRef[], brief: string, fasteners: string[][] = [],
  refuse?: (p: DesignSpec['parts'][number]['params'][number], reason: string) => boolean): string | undefined {
  const observed = images.some(i => i.observation);
  const envelope = requestedEnvelope(brief);
  // A hole callout that names a fastener standard says which fastener the holes fit, not that it is delivered.
  // The plan includes it or asks through an imageGap on that callout; a body-only brief or a callout without
  // a fastener standard adds nothing.
  for (const o of BODY_ONLY.test(brief) ? [] : images.map(i => i.observation)) {
    if (!o?.features.some(f => f.kind === "hole")) continue;
    for (const t of o.texts) {
      const named = fasteners.find(names => names.some(n => t.text.toLowerCase().includes(n.toLowerCase())));
      if (!named) continue;
      const mentions = (s?: string) => named.some(n => (s ?? "").toLowerCase().includes(n.toLowerCase()));
      const included = design.parts.some(p => mentions(p.standard?.standard));
      const excluded = (design.imageGaps ?? []).some(g => mentions(g.message) && g.evidence?.some(e => sameBox(e.box, t.box)));
      if (!included && !excluded) return `The callout "${t.text}" sizes the holes for ${named[0]} fasteners; that alone does not put them in the delivery. Include them (quantity per the callout, fastened to those holes) only when the brief or drawing asks for the assembly; otherwise add an imageGap citing this callout box that asks whether the ${named[0]} fasteners are delivered.`;
    }
  }
  for (const [index, part] of design.parts.entries()) {
    if (observed && !part.evidence?.length) {
      const fromParams = paramFeatureBoxes(part, images);
      const hint = fromParams.length ? ` Its params cite ${fromParams.join(", ")}; copy one without axis only if that box shows the whole part.` : "";
      return `parts[${index}] (${part.id}) has no "evidence" of its own; param evidence does not locate the part. Set parts[${index}].evidence to [{"imageId","box"}] with a feature box copied verbatim that shows this part, or move it to imageGaps if it cannot be identified.${hint} Observed regions: ${observedRegions(images)}`;
    }
    if (observed && part.standard) {
      const designation = part.standard.designation.toLowerCase();
      const labels = [brief, ...images.flatMap(i => i.observation?.texts.map(t => t.text) ?? [])];
      if (!labels.some(t => t.toLowerCase().includes(designation))) return `No stated or printed designation for ${part.id}. Record the unknown specification in imageGaps; do not substitute a catalog part.`;
    }
    const paramError = (p: typeof part.params[number]) => {
      if (p.source === 'measured' && (p.value != null || !p.name.endsWith('_mm') || !p.evidence?.length))
        return `${part.id}.${p.name}: source measured takes a null value and parameter-level feature evidence, never a number. Geometry computes the value.`;
      for (const e of p.evidence ?? []) {
        const o = images.find(i => i.id === e.imageId)?.observation;
        const axes = rulerFeatureAxes(o, e.box);
        if (axes && axes.size > 1) return `${part.id}.${p.name}: ambiguous observed axes at ${e.imageId}:${e.box}; cite a feature with a single observed span axis or omit the citation.`;
        const features = o?.features.filter(f => sameBox(f.box, e.box));
        if (p.source === 'measured' && !(o?.scaleRefs.some(r => r.kind === 'ruler' && r.check?.ok) && e.axis && axes?.has(e.axis) && !o.scaleRefs.some(r => r.box && sameBox(r.box, e.box))))
          return `${part.id}.${p.name}: source measured requires an exact observed photo feature and its observed axis with a pixel-verified ruler. Otherwise leave the parameter missing.`;
        if (axes && e.axis && features?.some(f => (f.param && f.param !== p.name) || (f.partId && f.partId !== part.id && design.parts.some(other => other.id === f.partId))))
          return `${part.id}.${p.name}: this span belongs to a different observed part or parameter.`;
      }
      if (p.value !== null && p.evidence?.some(e => e.axis)) {
        const printed = p.evidence.some(e => images.find(i => i.id === e.imageId)?.observation?.texts.some(t => t.dimension && sameBox(t.box, e.box)));
        if (!printed) return `${part.id}.${p.name}: a pixel span alone has no stated dimension; submit null, source missing.`;
      }
    };
    for (const p of part.params) {
      const reason = paramError(p);
      if (!reason) continue;
      if (!refuse?.(p, reason)) return reason;
    }
    if (!envelope) continue;
    for (const image of images) {
      const o = image.observation;
      if (o?.kind !== 'photo' || !o.scaleRefs.some(r => r.kind === 'ruler' && r.check?.ok)) continue;
      const targets = o.features.filter(f => {
        if (!f.axis || (f.param && f.param !== envelope.name)) return false;
        const wholeBody = f.kind === 'body' && part.evidence?.some(c => c.imageId === image.id && sameBox(c.box, f.box));
        return (design.parts.length === 1 && wholeBody) || (f.partId === part.id && f.param === envelope.name);
      });
      if (targets.length !== 1) continue; // Do not choose among competing object spans.
      const [f] = targets;
      const e = { imageId: image.id, box: f.box, axis: f.axis };
      if (!grounded(e, [image]) || o.scaleRefs.some(r => r.box && sameBox(r.box, e.box))) continue;
      const name = envelope.name;
      const cites = (c: ImageEvidence) => c.imageId === image.id && sameBox(c.box, f.box) && c.axis === f.axis;
      const wrongAxis = envelope.axis && envelope.axis !== f.axis;
      for (const wrong of part.params.filter(p => p.evidence?.some(cites) && (wrongAxis ? p.name === name : p.name !== name))) {
        const reason = `${part.id}.${wrong.name}: the observed span does not measure that dimension. Remove this parameter citation.`;
        if (!refuse?.(wrong, reason)) return reason;
      }
      const param = part.params.find(p => p.name === name);
      if (wrongAxis || param?.measurement?.rejected?.length) continue;
      if (param?.source === 'user' && param.value != null) continue;
      const spans = param?.evidence?.filter(c => c.imageId === image.id && c.axis);
      if (!spans?.length || !spans.every(cites) || param?.value != null)
        return `Cite the requested span on ${part.id}.${name}: submit {"name":"${name}","source":"measured","value":null,"evidence":[${JSON.stringify(e)}]}. Geometry computes the value; an imageGap alone supplies no parameter evidence.`;
    }
  }
  const mates = [design.assembly, ...(design.assemblies ?? [])].flatMap(a => a.mates);
  if (observed && mates.some(m => !m.evidence?.length)) return "Cite the interface evidence for each image-based mate; use a part-specific imageGap instead if its location is not visible.";
  const regions = [...design.parts, ...design.parts.flatMap(x => x.params), ...mates].map(r => [r, false] as const);
  for (const [r, scale] of [...regions, ...(design.imageGaps ?? []).map(g => [g, true] as const)]) for (const e of r.evidence ?? []) {
    if (!grounded(e, images, scale)) return `Invalid evidence ${e.imageId}:${e.box}${e.axis ? ` axis ${e.axis}` : ""}. Copy one of the observed boxes verbatim; a printed dimension cites its text box without axis, and an axis span may only cite a feature box; only an imageGap may cite a scale reference box. Drop the entry if no observed box fits; do not draw one. Observed regions: ${observedRegions(images)}`;
  }
}
