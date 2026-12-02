import type { DesignSpec, ImageEvidence, ImageRef, PixelBox } from "../../contract/api.ts";

const sameBox = (a: PixelBox, b: PixelBox) => a.every((v, i) => v === b[i]);

/** Evidence must cite an observed region in original-image pixels. Text locates a callout, not its span. */
export function grounded(e: ImageEvidence, images: ImageRef[]): boolean {
  const o = images.find(i => i.id === e.imageId)?.observation;
  if (!o || !Array.isArray(e.box) || e.box.length !== 4) return false;
  const [x, y, r, b] = e.box;
  if (!e.box.every(Number.isInteger) || x < 0 || y < 0 || r <= x || b <= y || r > o.width || b > o.height) return false;
  const text = o.texts.some(t => sameBox(e.box, t.box));
  return e.axis && text ? false : text || o.features.some(f => sameBox(e.box, f.box));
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

export function imagePlanError(design: DesignSpec, images: ImageRef[], brief: string): string | undefined {
  const observed = images.some(i => i.observation);
  for (const part of design.parts) {
    if (observed && !part.evidence?.length) return `Cite the observed boxes for ${part.id}, or move it to imageGaps if it cannot be identified.`;
    if (observed && part.standard) {
      const designation = part.standard.designation.toLowerCase();
      const labels = [brief, ...images.flatMap(i => i.observation?.texts.map(t => t.text) ?? [])];
      if (!labels.some(t => t.toLowerCase().includes(designation))) return `No stated or printed designation for ${part.id}. Record the unknown specification in imageGaps; do not substitute a catalog part.`;
    }
    for (const p of part.params) {
      if (p.value === null || !p.evidence?.some(e => e.axis)) continue;
      const printed = p.evidence.some(e => images.find(i => i.id === e.imageId)?.observation?.texts.some(t => t.dimension && sameBox(t.box, e.box)));
      if (!printed) return `${part.id}.${p.name}: a pixel span alone has no stated dimension; submit null, source missing.`;
    }
  }
  const mates = [design.assembly, ...(design.assemblies ?? [])].flatMap(a => a.mates);
  if (observed && mates.some(m => !m.evidence?.length)) return "Cite the interface evidence for each image-based mate; use a part-specific imageGap instead if its location is not visible.";
  const regions = [...design.parts, ...design.parts.flatMap(x => x.params), ...mates, ...(design.imageGaps ?? [])];
  for (const r of regions) for (const e of r.evidence ?? []) {
    if (!grounded(e, images)) return `Invalid evidence ${e.imageId}:${e.box}. Copy an observed box verbatim; axis requires a physical feature box.`;
  }
}
