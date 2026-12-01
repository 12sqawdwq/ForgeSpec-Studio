// Deterministic stand-in for the harness agent. It walks the regression case
// "生成一个 100x60x20mm 安装块，四角 M6 沉孔" through decompose -> clarify -> build -> check.
import type { BuildResult, Check, DesignSpec, Gap, Param, PartDef, Question } from "../../contract/api";
import type { BlockModelParams } from "./glb.ts";

export type Lang = "zh" | "en";

export const BLOCK_PART = "mounting_block";
export const SCREW_PART = "screw_iso4762_m6";
export const BLOCK_INST = "blk";
export const SCREW_INST = "scr";

const ISO4762_LENGTHS = [8, 10, 12, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60];

export const text = {
  zh: {
    assembly: "安装块组件",
    block: "安装块",
    blockFn: "承载上方部件，并通过四角沉孔紧固到钢制基座",
    screw: "内六角圆柱头螺钉",
    length: "长度",
    width: "宽度",
    height: "高度",
    pattern: "孔布局",
    patternValue: "四角 ×4",
    edge: "孔心距边",
    through: "通孔直径",
    cboreD: "沉孔直径",
    cboreDepth: "沉孔深度",
    chamfer: "外边倒角",
    material: "材料",
    thread: "螺纹规格",
    pitch: "螺距 P",
    screwLen: "长度 L",
    dk: "头径 dk",
    k: "头高 k",
    s: "内六角 s",
    grade: "性能等级",
    threadModel: "螺纹建模",
    cosmetic: "装饰螺纹",
    finish: "镀锌",
    gEdge: "孔心距边未给出，无法确定孔位",
    gLen: "螺钉长度取决于拧入的零件，未给出",
    gMat: "未指定材料，默认 6061-T6 铝合金",
    qEdge: "四角沉孔的孔心离边多远？",
    qEdgeWhy: "决定孔位，必填。沉孔 Ø11，距边 10 mm 时留 4.5 mm 壁厚。",
    qInto: "螺钉拧进什么零件？",
    qIntoWhy: (clamp: number) => `决定螺钉长度，必填。被夹持厚度 ${fmt(clamp)} mm；钢件拧入 1d，铝件拧入 2d。`,
    steel: (l: number) => `钢件螺纹孔 → M6×${l}`,
    alu: (l: number) => `铝件螺纹孔 → M6×${l}`,
    none: "不要螺钉",
    say1: "正在拆解需求：一个非标安装块，加 4 颗 M6 内六角圆柱头螺钉（标准件）。",
    say2: "尺寸和孔布局来自你的描述，通孔与沉孔按 ISO 273 / ISO 4762 推导，材料取默认值。",
    say3: "还差两项必填参数，补齐之前不会建模：孔心距边，以及螺钉拧进的零件。",
    sayAnswered: "已收到回答，必填缺口已清零，开始构建并自检。",
    sayBuilt: (fails: number, warns: number) =>
      fails ? `构建完成，但有 ${fails} 项自检未通过，请检查参数。` : warns ? `构建完成，自检全部通过，另有 ${warns} 项提示。` : "构建完成，自检全部通过。",
    sayBadAnswer: (v: string) => `无法把“${v}”解析为长度，请给出一个以 mm 为单位的数值。`,
    sayParam: (label: string, v: string) => `已把“${label}”改为 ${v}，重新分析缺口。`,
    sayMessage: (t: string) => `已记录：“${t}”。模拟服务不解析自由文本，如需修改请直接编辑参数或回答问题。`,
    sayFail: "拆解失败：模拟服务按要求返回一个错误。",
    errFail: "decompose 工具返回错误：模拟失败（提示词包含 #fail）",
    tDecompose: "2 种零件，5 个实例，2 个配合",
    imagesAdded: (n: number) => `添加了 ${n} 张图片`,
    tObserve: (n: number, names: string) => `记录 ${n} 张图片：${names}（视觉识别尚未接入，未调用模型）`,
    tLookup: "ISO 4762 M6：dk 10，k 6，s 5，P 1.0",
    tParams: (n: number) => `写入 ${n} 个参数`,
    tGaps: (req: number, opt: number) => `${req} 个必填缺口，${opt} 个假设`,
    tAsk: (n: number) => `提出 ${n} 个问题`,
    tBuild: "build123d 生成 2 个零件，导出 STEP / GLB / STL",
    tCheck: (n: number) => `${n} 项自检`,
    cBrep: "BRep 有效：1 个封闭实体",
    cDims: (l: number, w: number, h: number) => `外形尺寸与参数一致：${fmt(l)} × ${fmt(w)} × ${fmt(h)} mm`,
    cWall: (t: number) => `沉孔到外边壁厚 ${fmt(t)} mm`,
    cWallLow: (t: number) => `沉孔到外边壁厚只有 ${fmt(t)} mm，建议 ≥ 3 mm`,
    cWallFail: (t: number) => `沉孔破边：壁厚 ${fmt(t)} mm`,
    cSpacing: "相邻沉孔互不重叠",
    cSpacingFail: "相邻沉孔重叠",
    cStdTable: (l: number) => `ISO 4762 M6×${l} 尺寸全部取自标准表`,
    cCosmetic: "螺纹为装饰螺纹，几何体中没有真实牙型",
    cInterf: (n: number) => `无干涉：${n} 个实例两两检查`,
    cFit: "M6 螺钉与通孔 Ø6.6、沉孔 Ø11×6.5 匹配",
    cHeadProud: (d: number) => `螺钉头凸出上表面 ${fmt(d)} mm`,
    cEngage: (e: number, need: number) => `拧入深度 ${fmt(e)} mm ≥ ${fmt(need)} mm`,
    cEngageLow: (e: number, need: number) => `拧入深度 ${fmt(e)} mm < ${fmt(need)} mm，连接强度不足`,
    cNoScrew: "装配中没有紧固件，安装块需要另行固定",
    cBom: "BOM 与装配树一致",
    rStdLen: (clamp: number, eng: number, l: number) =>
      `夹持 ${fmt(clamp)} + 拧入 ${fmt(eng)} = ${fmt(clamp + eng)} → ISO 4762 标准长度 ${l}`,
  },
  en: {
    assembly: "Mounting block assembly",
    block: "Mounting block",
    blockFn: "Carries the upper part and fastens to a steel base through four corner counterbores",
    screw: "Socket head cap screw",
    length: "Length",
    width: "Width",
    height: "Height",
    pattern: "Hole pattern",
    patternValue: "4 corners",
    edge: "Hole edge distance",
    through: "Through hole",
    cboreD: "Counterbore Ø",
    cboreDepth: "Counterbore depth",
    chamfer: "Edge chamfer",
    material: "Material",
    thread: "Thread",
    pitch: "Pitch P",
    screwLen: "Length L",
    dk: "Head Ø dk",
    k: "Head height k",
    s: "Socket s",
    grade: "Property class",
    threadModel: "Thread model",
    cosmetic: "Cosmetic",
    finish: "zinc plated",
    gEdge: "Hole edge distance is not given, so hole positions are unknown",
    gLen: "Screw length depends on the part it threads into, which is not given",
    gMat: "No material given; defaulting to 6061-T6 aluminum",
    qEdge: "How far are the corner hole centers from the edges?",
    qEdgeWhy: "Sets the hole positions; required. With a Ø11 counterbore, 10 mm leaves a 4.5 mm wall.",
    qInto: "What does the screw thread into?",
    qIntoWhy: (clamp: number) => `Sets the screw length; required. Clamped thickness is ${fmt(clamp)} mm; engage 1d in steel, 2d in aluminum.`,
    steel: (l: number) => `Steel tapped hole → M6×${l}`,
    alu: (l: number) => `Aluminum tapped hole → M6×${l}`,
    none: "No screws",
    say1: "Decomposing the brief: one custom mounting block plus 4 × M6 socket head cap screws (standard).",
    say2: "Size and hole pattern come from your brief; through hole and counterbore follow ISO 273 / ISO 4762; material is a default.",
    say3: "Two required parameters are missing, so building stays blocked: hole edge distance and what the screws thread into.",
    sayAnswered: "Answers received, no required gaps left. Building and self-checking now.",
    sayBuilt: (fails: number, warns: number) =>
      fails ? `Built, but ${fails} check(s) failed. Review the parameters.` : warns ? `Built. All checks passed with ${warns} warning(s).` : "Built. All checks passed.",
    sayBadAnswer: (v: string) => `Could not read "${v}" as a length. Give a number in mm.`,
    sayParam: (label: string, v: string) => `Set "${label}" to ${v}; re-running gap analysis.`,
    sayMessage: (t: string) => `Noted: "${t}". The mock does not parse free text; edit a parameter or answer a question instead.`,
    sayFail: "Decomposition failed: the mock returns an error on request.",
    errFail: "decompose tool error: simulated failure (prompt contains #fail)",
    tDecompose: "2 parts, 5 instances, 2 mates",
    imagesAdded: (n: number) => `Added ${n} image(s)`,
    tObserve: (n: number, names: string) => `recorded ${n} image(s): ${names} (no vision model yet; no model call)`,
    tLookup: "ISO 4762 M6: dk 10, k 6, s 5, P 1.0",
    tParams: (n: number) => `wrote ${n} parameters`,
    tGaps: (req: number, opt: number) => `${req} required gaps, ${opt} assumptions`,
    tAsk: (n: number) => `asked ${n} questions`,
    tBuild: "build123d built 2 parts, exported STEP / GLB / STL",
    tCheck: (n: number) => `${n} checks`,
    cBrep: "BRep valid: 1 closed solid",
    cDims: (l: number, w: number, h: number) => `Envelope matches parameters: ${fmt(l)} × ${fmt(w)} × ${fmt(h)} mm`,
    cWall: (t: number) => `Counterbore wall to edge is ${fmt(t)} mm`,
    cWallLow: (t: number) => `Counterbore wall to edge is only ${fmt(t)} mm; 3 mm or more recommended`,
    cWallFail: (t: number) => `Counterbore breaks the edge: wall ${fmt(t)} mm`,
    cSpacing: "Adjacent counterbores do not overlap",
    cSpacingFail: "Adjacent counterbores overlap",
    cStdTable: (l: number) => `All ISO 4762 M6×${l} dimensions come from the standard table`,
    cCosmetic: "Thread is cosmetic; the solid has no real thread form",
    cInterf: (n: number) => `No interference across ${n} instances`,
    cFit: "M6 screw matches Ø6.6 through hole and Ø11×6.5 counterbore",
    cHeadProud: (d: number) => `Screw head stands ${fmt(d)} mm proud of the top face`,
    cEngage: (e: number, need: number) => `Thread engagement ${fmt(e)} mm ≥ ${fmt(need)} mm`,
    cEngageLow: (e: number, need: number) => `Thread engagement ${fmt(e)} mm < ${fmt(need)} mm; joint is too weak`,
    cNoScrew: "The assembly has no fasteners; the block must be fixed some other way",
    cBom: "BOM matches the assembly tree",
    rStdLen: (clamp: number, eng: number, l: number) =>
      `clamp ${fmt(clamp)} + engagement ${fmt(eng)} = ${fmt(clamp + eng)} → ISO 4762 stock length ${l}`,
  },
};

type T = (typeof text)["zh"];

export function fmt(n: number) {
  return Number.isInteger(n) ? String(n) : n.toFixed(1).replace(/\.0$/, "");
}

export function detectLang(prompt: string): Lang {
  return /[\u4e00-\u9fff]/.test(prompt) ? "zh" : "en";
}

export function parseSize(prompt: string): [number, number, number] {
  const m = prompt.match(/(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)/i);
  return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : [100, 60, 20];
}

function param(p: Omit<Param, "required"> & { required?: boolean }): Param {
  return { required: false, ...p };
}

export function initialDesign(lang: Lang, prompt: string): DesignSpec {
  const t = text[lang];
  const [L, W, H] = parseSize(prompt);
  const block: PartDef = {
    id: BLOCK_PART,
    name: t.block,
    kind: "custom",
    family: "block",
    function: t.blockFn,
    process: "machined",
    material: "6061-T6",
    interfaces: [
      { name: "bottom", type: "face" },
      { name: "top", type: "face" },
      { name: "clearance_hole", type: "hole", value: 6.6, rule: "ISO 273 medium" },
      { name: "counterbore", type: "hole", value: [11, 6.5], rule: "ISO 4762 dk + clearance" },
    ],
    params: [
      param({ name: "length_mm", label: t.length, value: L, unit: "mm", source: "user", required: true }),
      param({ name: "width_mm", label: t.width, value: W, unit: "mm", source: "user", required: true }),
      param({ name: "height_mm", label: t.height, value: H, unit: "mm", source: "user", required: true }),
      param({ name: "hole_pattern", label: t.pattern, value: t.patternValue, source: "user", required: true }),
      param({ name: "edge_distance_mm", label: t.edge, value: null, unit: "mm", source: "missing", required: true }),
      param({ name: "through_hole_mm", label: t.through, value: 6.6, unit: "mm", source: "derived", rule: "ISO 273 medium: M6 → Ø6.6", required: true }),
      param({ name: "cbore_diameter_mm", label: t.cboreD, value: 11, unit: "mm", source: "derived", rule: "ISO 4762 dk 10 + 1.0 clearance → Ø11", required: true }),
      param({ name: "cbore_depth_mm", label: t.cboreDepth, value: 6.5, unit: "mm", source: "derived", rule: "ISO 4762 k 6 + 0.5 recess → 6.5", required: true }),
      param({ name: "edge_chamfer_mm", label: t.chamfer, value: 0.5, unit: "mm", source: "default" }),
      param({ name: "material", label: t.material, value: "6061-T6", source: "default" }),
    ],
  };
  const screw: PartDef = {
    id: SCREW_PART,
    name: t.screw,
    kind: "standard",
    family: "socket_head_cap_screw",
    standard: { standard: "ISO 4762", designation: "M6", attributes: { grade: "8.8", finish: t.finish } },
    material: "8.8 steel",
    interfaces: [
      { name: "axis", type: "axis" },
      { name: "seat", type: "plane" },
      { name: "thread", type: "thread", value: 6 },
    ],
    params: [
      param({ name: "thread", label: t.thread, value: "M6", source: "user", required: true }),
      param({ name: "pitch_mm", label: t.pitch, value: 1, unit: "mm", source: "standard", rule: "ISO 261 coarse: M6 → P 1.0", required: true }),
      param({ name: "length_mm", label: t.screwLen, value: null, unit: "mm", source: "missing", required: true }),
      param({ name: "head_diameter_mm", label: t.dk, value: 10, unit: "mm", source: "standard", rule: "ISO 4762 table 1: M6 → dk 10" }),
      param({ name: "head_height_mm", label: t.k, value: 6, unit: "mm", source: "standard", rule: "ISO 4762 table 1: M6 → k 6" }),
      param({ name: "socket_mm", label: t.s, value: 5, unit: "mm", source: "standard", rule: "ISO 4762 table 1: M6 → s 5" }),
      param({ name: "property_class", label: t.grade, value: "8.8", source: "default" }),
      param({ name: "thread_model", label: t.threadModel, value: t.cosmetic, source: "default" }),
    ],
  };
  return {
    name: "mounting_block_assembly",
    assembly: {
      id: "asm",
      name: t.assembly,
      instances: [
        { id: BLOCK_INST, partId: BLOCK_PART, qty: 1 },
        { id: SCREW_INST, partId: SCREW_PART, qty: 4 },
      ],
      mates: [
        { id: "m1", type: "coaxial", a: { instanceId: SCREW_INST, interface: "axis" }, b: { instanceId: BLOCK_INST, interface: "counterbore" } },
        { id: "m2", type: "coincident", a: { instanceId: SCREW_INST, interface: "seat" }, b: { instanceId: BLOCK_INST, interface: "counterbore" } },
      ],
    },
    parts: [block, screw],
  };
}

export function getParam(design: DesignSpec, partId: string, name: string) {
  return design.parts.find((p) => p.id === partId)?.params.find((p) => p.name === name);
}

export function num(design: DesignSpec, partId: string, name: string, fallback = NaN) {
  const v = getParam(design, partId, name)?.value;
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? n : fallback;
}

export function hasScrews(design: DesignSpec) {
  return design.assembly.instances.some((i) => i.id === SCREW_INST);
}

export function clampThickness(design: DesignSpec) {
  return num(design, BLOCK_PART, "height_mm") - num(design, BLOCK_PART, "cbore_depth_mm");
}

export function stockLength(design: DesignSpec, engagementD: number) {
  const need = clampThickness(design) + engagementD * 6;
  return ISO4762_LENGTHS.find((l) => l >= need) ?? ISO4762_LENGTHS[ISO4762_LENGTHS.length - 1];
}

export function analyzeGaps(lang: Lang, design: DesignSpec): Gap[] {
  const t = text[lang];
  const gaps: Gap[] = [];
  for (const part of design.parts) {
    if (part.id === SCREW_PART && !hasScrews(design)) continue;
    for (const p of part.params) {
      if (p.required && (p.value === null || p.source === "missing")) {
        gaps.push({
          id: part.id === BLOCK_PART ? "g-edge" : "g-len",
          partId: part.id,
          param: p.name,
          kind: "missing",
          message: part.id === BLOCK_PART ? t.gEdge : t.gLen,
          required: true,
        });
      }
    }
  }
  if (getParam(design, BLOCK_PART, "material")?.source === "default") {
    gaps.push({ id: "g-mat", partId: BLOCK_PART, param: "material", kind: "assumption", message: t.gMat, required: false });
  }
  return gaps;
}

export function questionsFor(lang: Lang, design: DesignSpec, gaps: Gap[]): Question[] {
  const t = text[lang];
  const qs: Question[] = [];
  if (gaps.some((g) => g.id === "g-edge")) {
    qs.push({
      id: "q-edge",
      gapIds: ["g-edge"],
      partId: BLOCK_PART,
      text: t.qEdge,
      why: t.qEdgeWhy,
      allowOther: true,
      options: [
        { label: "8 mm", value: "8" },
        { label: "10 mm", value: "10", recommended: true },
        { label: "12 mm", value: "12" },
      ],
    });
  }
  if (gaps.some((g) => g.id === "g-len")) {
    qs.push({
      id: "q-into",
      gapIds: ["g-len"],
      partId: SCREW_PART,
      text: t.qInto,
      why: t.qIntoWhy(clampThickness(design)),
      allowOther: true,
      options: [
        { label: t.steel(stockLength(design, 1)), value: "steel", recommended: true },
        { label: t.alu(stockLength(design, 2)), value: "aluminum" },
        { label: t.none, value: "none" },
      ],
    });
  }
  return qs;
}

function setParam(design: DesignSpec, partId: string, name: string, patch: Partial<Param>) {
  const p = getParam(design, partId, name);
  if (p) Object.assign(p, patch);
}

function syncScrewDesignation(design: DesignSpec) {
  const screw = design.parts.find((p) => p.id === SCREW_PART);
  const l = num(design, SCREW_PART, "length_mm");
  if (screw?.standard) screw.standard.designation = Number.isFinite(l) ? `M6x${fmt(l)}` : "M6";
}

// Applies one answer. Returns false when the answer could not be understood.
export function applyAnswer(lang: Lang, design: DesignSpec, questionId: string, value: string): boolean {
  const t = text[lang];
  if (questionId === "q-edge") {
    const n = parseFloat(value);
    if (!Number.isFinite(n) || n <= 0) return false;
    setParam(design, BLOCK_PART, "edge_distance_mm", { value: n, source: "user", rule: undefined });
    return true;
  }
  if (questionId === "q-into") {
    const clamp = clampThickness(design);
    if (value === "none") {
      design.assembly.instances = design.assembly.instances.filter((i) => i.id !== SCREW_INST);
      design.assembly.mates = [];
      design.parts = design.parts.filter((p) => p.id !== SCREW_PART);
      return true;
    }
    if (value === "steel" || value === "aluminum") {
      const d = value === "steel" ? 1 : 2;
      const l = stockLength(design, d);
      setParam(design, SCREW_PART, "length_mm", { value: l, source: "derived", rule: t.rStdLen(clamp, d * 6, l) });
    } else {
      const n = parseFloat(value);
      if (!Number.isFinite(n) || n <= 0) return false;
      setParam(design, SCREW_PART, "length_mm", { value: n, source: "user", rule: undefined });
    }
    syncScrewDesignation(design);
    return true;
  }
  return false;
}

export function editParam(design: DesignSpec, partId: string, name: string, value: number | string): Param | undefined {
  const p = getParam(design, partId, name);
  if (!p) return undefined;
  const n = typeof value === "number" ? value : Number(value);
  p.value = p.unit && Number.isFinite(n) ? n : value;
  p.source = "user";
  p.rule = undefined;
  if (partId === SCREW_PART) syncScrewDesignation(design);
  return p;
}

export function modelParams(design: DesignSpec): BlockModelParams {
  return {
    blockInstanceId: BLOCK_INST,
    screwInstanceId: hasScrews(design) ? SCREW_INST : null,
    length: num(design, BLOCK_PART, "length_mm"),
    width: num(design, BLOCK_PART, "width_mm"),
    height: num(design, BLOCK_PART, "height_mm"),
    edge: num(design, BLOCK_PART, "edge_distance_mm"),
    throughHole: num(design, BLOCK_PART, "through_hole_mm"),
    cboreDiameter: num(design, BLOCK_PART, "cbore_diameter_mm"),
    cboreDepth: num(design, BLOCK_PART, "cbore_depth_mm"),
    screwLength: num(design, SCREW_PART, "length_mm", 20),
    headDiameter: num(design, SCREW_PART, "head_diameter_mm", 10),
    headHeight: num(design, SCREW_PART, "head_height_mm", 6),
    socket: num(design, SCREW_PART, "socket_mm", 5),
  };
}

// engagementD: required thread engagement in screw diameters (1 for steel, 2 for aluminum).
export function runChecks(lang: Lang, design: DesignSpec, engagementD: number): Check[] {
  const t: T = text[lang];
  const m = modelParams(design);
  const checks: Check[] = [];
  const add = (scope: Check["scope"], status: Check["status"], message: string, partId?: string) =>
    checks.push({ id: `c${checks.length + 1}`, scope, partId, status, message });

  add("part", "pass", t.cBrep, BLOCK_PART);
  add("part", "pass", t.cDims(m.length, m.width, m.height), BLOCK_PART);
  const wall = m.edge - m.cboreDiameter / 2;
  add("part", wall >= 3 ? "pass" : wall >= 1.5 ? "warn" : "fail", wall >= 3 ? t.cWall(wall) : wall >= 1.5 ? t.cWallLow(wall) : t.cWallFail(wall), BLOCK_PART);
  const gap = Math.min(m.length, m.width) - 2 * m.edge - m.cboreDiameter;
  add("part", gap > 0 ? "pass" : "fail", gap > 0 ? t.cSpacing : t.cSpacingFail, BLOCK_PART);

  if (m.screwInstanceId) {
    add("part", "pass", t.cStdTable(m.screwLength), SCREW_PART);
    add("part", "warn", t.cCosmetic, SCREW_PART);
    add("assembly", "pass", t.cInterf(5));
    const proud = m.headHeight - m.cboreDepth;
    add("assembly", proud > 0 ? "fail" : "pass", proud > 0 ? t.cHeadProud(proud) : t.cFit);
    const engagement = m.screwLength - clampThickness(design);
    const need = engagementD * 6;
    add("assembly", engagement >= need ? "pass" : "fail", engagement >= need ? t.cEngage(engagement, need) : t.cEngageLow(engagement, need));
  } else {
    add("assembly", "warn", t.cNoScrew);
  }
  add("assembly", "pass", t.cBom);
  return checks;
}

export function buildResult(sessionId: string, jobId: string, design: DesignSpec, checks: Check[]): BuildResult {
  const m = modelParams(design);
  const below = m.screwInstanceId ? Math.max(0, m.screwLength - clampThickness(design)) : 0;
  const base = `/api/sessions/${sessionId}/artifacts`;
  return {
    jobId,
    artifacts: {
      glb: `${base}/${jobId}.glb`,
      step: `${base}/${jobId}.step`,
      stl: `${base}/${jobId}.stl`,
      report: `${base}/${jobId}.report.json`,
    },
    checks,
    bboxMm: [m.length, m.width, m.height + below],
  };
}
