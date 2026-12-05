import type { Assembly, Comment, CommentAnchor, DesignSpec, PartInstance, RevisionAuthor } from "../../../contract/api.ts";
import type { DesignSession } from "./loop.ts";

export function validAnchor(design: DesignSpec, a: CommentAnchor): boolean {
  if (!a || typeof a !== "object" || Array.isArray(a) || !Object.keys(a).length) return false;
  for (const [key, value] of Object.entries(a)) {
    if (key === "point") {
      if (!Array.isArray(value) || value.length !== 3 || !value.every(Number.isFinite)) return false;
    } else if (!["partId", "instanceId", "param", "interface"].includes(key) || typeof value !== "string" || !value.trim()) return false;
  }
  let partId = a.partId;
  let assembly: Assembly | undefined = design.assembly;
  if (a.instanceId) {
    for (const id of a.instanceId.split("/")) {
      const instance: PartInstance | undefined = assembly?.instances.find(i => i.id === id);
      if (!instance) return false;
      assembly = design.assemblies?.find(sub => sub.id === instance.assemblyId);
      partId = instance.partId;
    }
    if (a.partId && a.partId !== partId) return false;
  }
  const part = design.parts.find(p => p.id === partId);
  return (!partId || !!part) && (!a.param || !!part?.params.some(p => p.name === a.param)) &&
    (!a.interface || !!part?.interfaces.some(i => i.name === a.interface) || (!!a.instanceId && !!assembly?.ports?.some(p => p.name === a.interface)));
}

export function saveComment(s: DesignSession, comment: Comment) {
  const comments = s.state.comments;
  const next = comments.some(c => c.id === comment.id) ? comments.map(c => c.id === comment.id ? comment : c) : [...comments, comment];
  s.save({ ...s.state, comments: next });
  s.emitState();
  return structuredClone(comment);
}

export function reply(s: DesignSession, comment: Comment, author: RevisionAuthor, text: string) {
  const entry = { author, text, revision: s.state.head!, at: new Date().toISOString() };
  return saveComment(s, { ...comment, replies: [...comment.replies, entry] });
}
