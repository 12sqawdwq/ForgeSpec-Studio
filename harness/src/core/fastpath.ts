// Standard-part-only briefs ("M10x50 六角头螺栓 8.8 级") skip the agent: parse the brief into a
// one-part DesignSpec in code. Anything that mentions a custom part or an assembly returns null.
import type { DesignSpec } from "../../../contract/api.ts";

const CUSTOM_WORDS =
  /块|板|法兰|支架|轴(?!承)|套|座|壳|盖|架|装配|组件|机构|安装|固定|连接|配合|和|与|及|并|加上|带|assembly|bracket|plate|block|flange|shaft|housing|mount|with|and/i;

const KINDS: { re: RegExp; standard: string; name: string; needsLength: boolean }[] = [
  { re: /内六角|圆柱头|socket\s*head|cap\s*screw/i, standard: "ISO 4762", name: "内六角圆柱头螺钉", needsLength: true },
  { re: /六角头|外六角|hex\s*(head)?\s*(bolt|screw)|螺栓|bolt/i, standard: "ISO 4017", name: "六角头螺栓", needsLength: true },
  { re: /螺钉|screw/i, standard: "ISO 4762", name: "内六角圆柱头螺钉", needsLength: true },
  { re: /螺母|nut/i, standard: "ISO 4032", name: "六角螺母", needsLength: false },
  { re: /垫圈|平垫|垫片|washer/i, standard: "ISO 7089", name: "平垫圈", needsLength: false },
];

export function parseStandardBrief(brief: string): DesignSpec | null {
  const text = brief.replace(/[×*X]/g, "x");
  const desig = text.match(/\bM(\d+(?:\.\d+)?)(?:\s*x\s*(\d+(?:\.\d+)?))?/i);
  if (!desig || CUSTOM_WORDS.test(text.replace(desig[0], ""))) return null;
  const kind = KINDS.find((k) => k.re.test(text));
  if (!kind || (kind.needsLength && !desig[2])) return null;
  const designation = `M${desig[1]}${kind.needsLength ? `x${desig[2]}` : ""}`;
  const grade = text.match(/(\d{1,2}\.\d)\s*级|(?:grade|class)\s*(\d{1,2}\.\d)|\b(A[24]-[78]0)\b/i);
  const qty = Number(text.match(/(\d+)\s*(?:个|颗|只|件|pcs)/i)?.[1] ?? 1);
  const attributes = grade ? { grade: grade[1] ?? grade[2] ?? grade[3] } : undefined;
  const id = kind.standard.replace(/\W+/g, "_").toLowerCase();
  return {
    name: `${kind.standard} ${designation}`,
    assembly: { id: "asm", name: `${kind.standard} ${designation}`, instances: [{ id: "part", partId: id, qty }], mates: [] },
    parts: [{ id, name: kind.name, kind: "standard", family: "", standard: { standard: kind.standard, designation, attributes }, interfaces: [], params: [] }],
  };
}
