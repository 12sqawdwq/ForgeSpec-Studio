import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

export type Lang = "zh" | "en";

// Colour + typography looks. Each sets data-theme on <html>; styles.css holds the palette,
// this table holds what CSS cannot reach (the 3D viewer) and what the switcher shows.
export interface ThemeDef {
  id: string;
  dark: boolean;
  font: string;
  swatch: [ground: string, accent: string];
  viewer: {
    sky: string;
    ground: string;
    light: number;
    edge: string;
    cell: string;
    section: string;
    select: string;
    hover: string;
  };
}

export const THEMES = [
  {
    id: "industrial",
    dark: false,
    font: "Inter",
    swatch: ["#ffffff", "#155a96"],
    viewer: { sky: "#ffffff", ground: "#b4bfca", light: 1.3, edge: "#253443", cell: "#e1e7ed", section: "#b3c2d1", select: "#226ba7", hover: "#759dc1" },
  },
  {
    id: "industrial-dark",
    dark: true,
    font: "Geist",
    swatch: ["#151515", "#ededed"],
    viewer: { sky: "#e5e5e5", ground: "#111111", light: 1.2, edge: "#050505", cell: "#262626", section: "#3d3d3d", select: "#5b9cff", hover: "#3a5f99" },
  },
  {
    id: "paper",
    dark: false,
    font: "Instrument Serif",
    swatch: ["#efece6", "#b0532c"],
    viewer: { sky: "#fffdf8", ground: "#d9d2c4", light: 1.5, edge: "#3b342c", cell: "#ddd6c8", section: "#b9af9d", select: "#c2612f", hover: "#e3a27a" },
  },
  {
    id: "greige",
    dark: false,
    font: "Instrument Sans",
    swatch: ["#d6d0c6", "#3d3830"],
    viewer: { sky: "#fffaf2", ground: "#cfc6b8", light: 1.45, edge: "#2f2a24", cell: "#d8d0c3", section: "#a89e8e", select: "#8a5a2b", hover: "#c49a6c" },
  },
  {
    id: "graphite",
    dark: true,
    font: "Geist",
    swatch: ["#161616", "#ededed"],
    viewer: { sky: "#e5e5e5", ground: "#111111", light: 1.2, edge: "#050505", cell: "#262626", section: "#3d3d3d", select: "#5b9cff", hover: "#3a5f99" },
  },
  {
    id: "cobalt",
    dark: false,
    font: "Plus Jakarta Sans",
    swatch: ["#3a4bd6", "#ffffff"],
    viewer: { sky: "#ffffff", ground: "#c9cff5", light: 1.5, edge: "#1b2268", cell: "#d3d8f7", section: "#9aa4ea", select: "#3a4bd6", hover: "#8792ee" },
  },
  {
    id: "coral",
    dark: false,
    font: "Cal Sans",
    swatch: ["#e0654a", "#fff4ef"],
    viewer: { sky: "#fffaf7", ground: "#f2cdbf", light: 1.5, edge: "#4a1a10", cell: "#f1d8ce", section: "#dfa48f", select: "#d9512f", hover: "#ef9b80" },
  },
  {
    id: "night",
    dark: true,
    font: "Inter",
    swatch: ["#0b0d12", "#a78bfa"],
    viewer: { sky: "#cbd5e1", ground: "#0b1220", light: 1.2, edge: "#0b1220", cell: "#1e293b", section: "#334155", select: "#8b6cff", hover: "#c4b5fd" },
  },
] as const satisfies readonly ThemeDef[];

export type Theme = (typeof THEMES)[number]["id"];
const isTheme = (v: string | null): v is Theme => THEMES.some((th) => th.id === v);

const zh = {
  appName: "ForgeSpec Studio",
  appNameLocal: "铸规工坊",
  themeNames: { industrial: "工业白", "industrial-dark": "工业黑", paper: "纸本", greige: "麻灰", graphite: "石墨", cobalt: "钴蓝", coral: "珊瑚", night: "黑夜" } as Record<Theme, string>,
  theme: "主题",
  language: "语言",
  online: "服务在线",
  offline: "服务离线",
  checking: "检查中",
  live: "实时",
  reconnecting: "重连中",
  heroTitle: "铸规工坊",
  heroSub: "参数化零件与装配建模",
  briefLabel: "设计需求",
  briefPlaceholder: "例如：生成一个 100x60x20mm 安装块，四角 M6 沉孔",
  start: "开始拆解",
  starting: "正在创建会话…",
  examples: "示例需求",
  history: "历史会话",
  historyEmpty: "还没有会话。输入需求后会出现在这里。",
  historyError: "无法读取历史会话",
  retry: "重试",
  close: "关闭",
  appearance: "外观",
  browseLibrary: "浏览示例库",
  libraryEyebrow: (n: number) => `${n} 个已构建并自检的示例`,
  libraryTitle: "示例库",
  libraryDesc: "每张图都是工作台对几何服务真实构建、自检过的模型的渲染。点一张卡片，它的需求会填进上面的输入框。",
  libraryAll: "全部",
  libraryCategories: { fasteners: "标准件", bearings: "轴承", gears: "齿轮", structural: "结构件", "engine-parts": "发动机与涡轮" } as Record<string, string>,
  kindNames: { standard: "标准件", custom: "非标件", assembly: "装配" } as Record<string, string>,
  newSession: "新会话",
  shortcut: "Ctrl + Enter 提交",
  build: "构建",
  rebuild: "重新构建",
  building: "运行中",
  buildBlocked: (n: number) => `还有 ${n} 个必填参数未补齐`,
  buildRunning: "智能体正在运行",
  buildNoDesign: "尚未拆解出装配",
  buildRejected: "仍有必填缺口，后端拒绝构建",
  phases: { observe: "识图", decompose: "拆解", parametrize: "参数化", clarify: "补充信息", build: "构建", check: "自检" } as Record<string, string>,
  pendingAnswers: (n: number) => `待答 ${n}`,
  doneWithFailures: (n: number) => `完成 · ${n} 项检查失败`,
  phaseError: "出错",
  assembly: "装配树",
  breakdown: "零件需求",
  sourceCode: "图号 / 标准",
  noSheet: "仅有明细表，需核对零件图",
  simplified: "简化模型，几何形状待确认",
  dimensions: (n: number) => `${n} 项图纸要求`,
  reviewPart: "逐件核对",
  allChecks: "全部结果",
  unchecked: "未检查",
  referenceOnly: "参考",
  markSeen: "标记已看",
  seen: "已看",
  nextPart: "下一件",
  reviewHint: "仅记录本次浏览进度，不代表签核。",
  assemblyEmpty: "拆解完成后在这里显示零件",
  standard: "标准",
  custom: "非标",
  asm: "装配",
  instances: "实例",
  mates: "配合",
  viewer: "三维视图",
  fit: "适应视图",
  viewMode: "视图模式",
  model3d: "3D 模型",
  drawing2d: "2D 工程图",
  openFull: "新窗口打开",
  drawingFile: "图纸",
  clearSelection: "取消选择",
  loadingModel: "加载模型…",
  modelError: "模型加载失败",
  sketchPending: "孔位待定",
  sketchWaiting: "等待拆解",
  sketchHint: "首次构建前显示草图",
  buildingOverlay: "正在构建与自检…",
  params: "参数与来源",
  paramsEmpty: "选择一个零件查看参数",
  paramsWaiting: "参数化完成后显示",
  source: { user: "用户", standard: "标准", derived: "推导", default: "默认", missing: "缺失" } as Record<string, string>,
  rule: "规则",
  noRule: "无推导规则",
  editHint: "点击修改；回车保存，Esc 取消",
  readOnlyStd: "标准件参数由标准表决定，不能手改",
  saving: "保存中",
  answerIt: "去回答",
  partFunction: "功能",
  material: "材料",
  process: "工艺",
  family: "零件族",
  interfaces: "接口",
  assemblySummary: "装配概览",
  partsCount: (kinds: number, total: number) => `${kinds} 种零件，共 ${total} 件`,
  questions: "待补充信息",
  questionsCount: (n: number) => `${n} 个问题`,
  questionsDone: "必填参数已补齐。构建后会自动自检：干涉、配合、螺钉与孔规格匹配。",
  recommended: "推荐",
  other: "其他…",
  otherPlaceholder: "输入你的答案",
  editCallout: "填写尺寸",
  callout: "尺寸及公差",
  reviewNote: "补充说明（选填）",
  ok: "确定",
  submitAnswers: (n: number) => `提交 ${n} 个回答`,
  acceptAll: "全部采用推荐值",
  selectToAnswer: "为每个问题选择一个选项",
  why: "原因",
  checks: "自检",
  previewLabel: "预览",
  results: "工程成果",
  focusResult: "放大预览",
  workflow: "任务进度",
  unknownRevision: "构建版本未知",
  historicalBuild: (rev: string) => `历史构建 ${rev}`,
  noRevision: "无当前版本",
  proposal: "替代提案",
  originalValue: "原要求",
  proposedValue: "替代值",
  proposalNote: "提案尚未改变当前设计。接受后将构建，不会签核。",
  acceptBuild: "接受并构建",
  rejectProposal: "拒绝提案",
  notSignedOff: "此构建尚未签核",
  signedOff: "此构建已签核",
  rejected: (id: string) => `已拒绝 ${id}，设计未改变。`,
  checksEmpty: "构建后显示零件与装配的自检结果",
  checksRunning: "正在自检…",
  pass: "通过",
  warn: "提示",
  fail: "未通过",
  scopeAssembly: "装配",
  downloads: "导出",
  openSolidworks: "一键打开 SOLIDWORKS",
  solidworksHint: "下载此版本的 STEP 文件，在 SOLIDWORKS 中打开",
  downloadsEmpty: "构建后可下载",
  report: "报告",
  source_: "源码",
  activity: "智能体活动",
  conversation: "任务对话",
  checkRuns: (n: number) => `${n} 次自检记录`,
  executionSteps: (n: number) => `${n} 条执行记录`,
  failedChecks: (n: number) => `${n} 项自检未通过`,
  noFailedChecks: "本次自检没有失败项",
  reviewChecks: "查看全部自检结果",
  followUp: "补充要求，或说明要修改的地方…",
  sendHint: "Enter 发送，Shift + Enter 换行",
  activityEmpty: "还没有活动",
  you: "你",
  agent: "智能体",
  messagePlaceholder: "补充说明，发给智能体…",
  attachImages: "添加图片",
  imageHint: (max: number, mb: number) => `PNG、JPEG、WebP，单张不超过 ${mb} MB，每个会话最多 ${max} 张；可拖放或粘贴`,
  dropImages: "松开以添加图片",
  images: "参考图片",
  imageRole: "视角",
  imageRoleNone: "未指定",
  imageRoles: { front: "正视图", side: "侧视图", top: "俯视图", detail: "细节", photo: "实物照片", sketch: "草图", drawing: "工程图" } as Record<string, string>,
  removeImage: (name: string) => `移除 ${name}`,
  openImage: (name: string) => `查看 ${name}`,
  imageWrongType: (name: string) => `${name}：不是 PNG、JPEG 或 WebP 图片`,
  imageTooLarge: (name: string, mb: number) => `${name}：超过 ${mb} MB`,
  imageTooMany: (max: number, n: number) => `每个会话最多 ${max} 张图片，${n} 张未添加`,
  prevImage: "上一张",
  nextImage: "下一张",
  send: "发送",
  toolRunning: "运行中",
  sessionMissing: "找不到这个会话",
  sessionError: "读取会话失败",
  backHome: "返回首页",
  requestFailed: "请求失败",
  bbox: "包围盒",
  required: "必填",
  gapsAssumption: "假设",
  ago: (m: number) => (m < 1 ? "刚刚" : m < 60 ? `${m} 分钟前` : m < 1440 ? `${Math.floor(m / 60)} 小时前` : `${Math.floor(m / 1440)} 天前`),
  phaseName: { observe: "识图中", decompose: "拆解中", parametrize: "参数化", clarify: "待补充", build: "构建中", check: "自检中", done: "已完成", error: "出错" } as Record<string, string>,
  part: "零件",
  qty: "数量",
};

type Dict = typeof zh;

const en: Dict = {
  appName: "ForgeSpec Studio",
  appNameLocal: "Workbench",
  themeNames: { industrial: "Industrial", "industrial-dark": "Dark Industrial", paper: "Paper", greige: "Greige", graphite: "Graphite", cobalt: "Cobalt", coral: "Coral", night: "Night" },
  theme: "Theme",
  language: "Language",
  online: "Service online",
  offline: "Service offline",
  checking: "Checking",
  live: "Live",
  reconnecting: "Reconnecting",
  heroTitle: "ForgeSpec Studio",
  heroSub: "Parametric part and assembly modelling",
  briefLabel: "Design brief",
  briefPlaceholder: "e.g. Mounting block 100x60x20 mm with four M6 counterbored corner holes",
  start: "Decompose",
  starting: "Creating session…",
  examples: "Examples",
  history: "Recent sessions",
  historyEmpty: "No sessions yet. They show up here once you submit a brief.",
  historyError: "Could not load sessions",
  retry: "Retry",
  close: "Close",
  appearance: "Appearance",
  browseLibrary: "Browse the library",
  libraryEyebrow: (n: number) => `${n} examples, built and checked`,
  libraryTitle: "Example library",
  libraryDesc: "Every image is the workbench's render of a model the geometry service really built and checked. Click a card to put its brief in the box above.",
  libraryAll: "All",
  libraryCategories: { fasteners: "Fasteners", bearings: "Bearings", gears: "Gears", structural: "Structural", "engine-parts": "Engine & turbo" },
  kindNames: { standard: "Standard", custom: "Custom", assembly: "Assembly" },
  newSession: "New session",
  shortcut: "Ctrl + Enter to submit",
  build: "Build",
  rebuild: "Rebuild",
  building: "Running",
  buildBlocked: (n: number) => `${n} required parameter${n === 1 ? "" : "s"} still missing`,
  buildRunning: "The agent is running",
  buildNoDesign: "No assembly yet",
  buildRejected: "Required gaps remain; the backend refused to build",
  phases: { observe: "Observe", decompose: "Decompose", parametrize: "Parametrize", clarify: "Clarify", build: "Build", check: "Check" },
  pendingAnswers: (n: number) => `${n} open`,
  doneWithFailures: (n: number) => `Done · ${n} failing ${n === 1 ? "check" : "checks"}`,
  phaseError: "Error",
  assembly: "Assembly",
  breakdown: "Part requirements",
  sourceCode: "Drawing / standard",
  noSheet: "BOM only. Check the part drawing.",
  simplified: "Simplified model. Geometry unverified.",
  dimensions: (n: number) => `${n} drawing requirements`,
  reviewPart: "Review parts",
  allChecks: "All checks",
  unchecked: "Unchecked",
  referenceOnly: "Reference",
  markSeen: "Mark viewed",
  seen: "Viewed",
  nextPart: "Next part",
  reviewHint: "Viewing progress only. This does not sign off the build.",
  assemblyEmpty: "Parts appear here after decomposition",
  standard: "Std",
  custom: "Custom",
  asm: "Asm",
  instances: "Instances",
  mates: "Mates",
  viewer: "3D view",
  fit: "Fit to view",
  viewMode: "View mode",
  model3d: "3D model",
  drawing2d: "2D drawing",
  openFull: "Open in new tab",
  drawingFile: "Drawing",
  clearSelection: "Clear selection",
  loadingModel: "Loading model…",
  modelError: "Could not load the model",
  sketchPending: "holes TBD",
  sketchWaiting: "Waiting for decomposition",
  sketchHint: "Sketch shown until the first build",
  buildingOverlay: "Building and self-checking…",
  params: "Parameters & sources",
  paramsEmpty: "Select a part to see its parameters",
  paramsWaiting: "Shown after parametrization",
  source: { user: "User", standard: "Standard", derived: "Derived", default: "Default", missing: "Missing" },
  rule: "Rule",
  noRule: "No derivation rule",
  editHint: "Click to edit; Enter saves, Esc cancels",
  readOnlyStd: "Standard part values come from the standard table and are read-only",
  saving: "Saving",
  answerIt: "Answer",
  partFunction: "Function",
  material: "Material",
  process: "Process",
  family: "Family",
  interfaces: "Interfaces",
  assemblySummary: "Assembly overview",
  partsCount: (kinds: number, total: number) => `${kinds} part types, ${total} pieces`,
  questions: "Open questions",
  questionsCount: (n: number) => `${n} question${n === 1 ? "" : "s"}`,
  questionsDone: "All required parameters are filled in. After building, the agent checks interference, mates, and screw-to-hole fit.",
  recommended: "Recommended",
  other: "Other…",
  otherPlaceholder: "Type your answer",
  editCallout: "Enter dimension",
  callout: "Dimension and tolerance",
  reviewNote: "Review note (optional)",
  ok: "OK",
  submitAnswers: (n: number) => `Submit ${n} answer${n === 1 ? "" : "s"}`,
  acceptAll: "Accept all recommended",
  selectToAnswer: "Pick an option for each question",
  why: "Why",
  checks: "Checks",
  previewLabel: "Preview",
  results: "Engineering results",
  focusResult: "Expand preview",
  workflow: "Task progress",
  unknownRevision: "Unknown build revision",
  historicalBuild: (rev: string) => `Historical build ${rev}`,
  noRevision: "No current revision",
  proposal: "Substitution proposal",
  originalValue: "Original requirement",
  proposedValue: "Proposed value",
  proposalNote: "The design has not changed. Accepting builds the substitute without signing it off.",
  acceptBuild: "Accept and build",
  rejectProposal: "Reject proposal",
  notSignedOff: "Build not signed off",
  signedOff: "Build signed off",
  rejected: (id: string) => `${id} rejected. Design unchanged.`,
  checksEmpty: "Part and assembly checks appear after a build",
  checksRunning: "Running checks…",
  pass: "Pass",
  warn: "Warn",
  fail: "Fail",
  scopeAssembly: "Assembly",
  downloads: "Export",
  openSolidworks: "Open in SOLIDWORKS",
  solidworksHint: "Download this revision’s STEP file to open in SOLIDWORKS",
  downloadsEmpty: "Available after a build",
  report: "Report",
  source_: "Source",
  activity: "Agent activity",
  conversation: "Conversation",
  checkRuns: (n) => `${n} check ${n === 1 ? "run" : "runs"}`,
  executionSteps: (n) => `${n} execution ${n === 1 ? "step" : "steps"}`,
  failedChecks: (n) => `${n} ${n === 1 ? "check" : "checks"} failed`,
  noFailedChecks: "No failed checks in this run",
  reviewChecks: "Review all checks",
  followUp: "Add requirements or describe a change…",
  sendHint: "Enter to send, Shift + Enter for a new line",
  activityEmpty: "No activity yet",
  you: "You",
  agent: "Agent",
  messagePlaceholder: "Add a note for the agent…",
  attachImages: "Add images",
  imageHint: (max: number, mb: number) => `PNG, JPEG or WebP, up to ${mb} MB each and ${max} per session; drop or paste`,
  dropImages: "Drop to add images",
  images: "Reference images",
  imageRole: "View",
  imageRoleNone: "No view",
  imageRoles: { front: "Front", side: "Side", top: "Top", detail: "Detail", photo: "Photo", sketch: "Sketch", drawing: "Drawing" },
  removeImage: (name: string) => `Remove ${name}`,
  openImage: (name: string) => `Open ${name}`,
  imageWrongType: (name: string) => `${name}: not a PNG, JPEG or WebP image`,
  imageTooLarge: (name: string, mb: number) => `${name}: larger than ${mb} MB`,
  imageTooMany: (max: number, n: number) => `At most ${max} images per session; ${n} not added`,
  prevImage: "Previous image",
  nextImage: "Next image",
  send: "Send",
  toolRunning: "running",
  sessionMissing: "Session not found",
  sessionError: "Could not load the session",
  backHome: "Back to start",
  requestFailed: "Request failed",
  bbox: "Bounding box",
  required: "required",
  gapsAssumption: "Assumption",
  ago: (m: number) => (m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.floor(m / 60)} h ago` : `${Math.floor(m / 1440)} d ago`),
  phaseName: { observe: "Observing", decompose: "Decomposing", parametrize: "Parametrizing", clarify: "Needs input", build: "Building", check: "Checking", done: "Done", error: "Error" },
  part: "Part",
  qty: "Qty",
};

const dicts = { zh, en };

interface Prefs {
  lang: Lang;
  theme: Theme;
  themeDef: ThemeDef;
  t: Dict;
  setLang: (l: Lang) => void;
  setTheme: (t: Theme) => void;
}

const PrefsContext = createContext<Prefs | null>(null);

// Language and day/night are shared with static/index.html, which only knows "day" and
// "night"; the look itself is stored under a key of our own.
const LANG_KEY = "gencad_lang";
const SHARED_THEME_KEY = "gencad_theme";
const THEME_KEY = "forgespec_theme";

export function PrefsProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => (localStorage.getItem(LANG_KEY) === "en" ? "en" : "zh"));
  const [theme, setThemeState] = useState<Theme>(() => {
    const saved = localStorage.getItem(THEME_KEY);
    if (isTheme(saved)) return saved;
    const shared = localStorage.getItem(SHARED_THEME_KEY);
    return shared === "day" ? "paper" : "night";
  });
  const themeDef: ThemeDef = THEMES.find((th) => th.id === theme)!;

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = themeDef.dark ? "dark" : "light";
  }, [theme, themeDef]);
  useEffect(() => {
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  }, [lang]);

  const setLang = useCallback((l: Lang) => {
    localStorage.setItem(LANG_KEY, l);
    setLangState(l);
  }, []);
  const setTheme = useCallback((t: Theme) => {
    localStorage.setItem(THEME_KEY, t);
    localStorage.setItem(SHARED_THEME_KEY, THEMES.find((th) => th.id === t)!.dark ? "night" : "day");
    setThemeState(t);
  }, []);

  const value = useMemo(
    () => ({ lang, theme, themeDef, t: dicts[lang], setLang, setTheme }),
    [lang, theme, themeDef, setLang, setTheme],
  );
  return <PrefsContext.Provider value={value}>{children}</PrefsContext.Provider>;
}

export function usePrefs() {
  const ctx = useContext(PrefsContext);
  if (!ctx) throw new Error("usePrefs outside PrefsProvider");
  return ctx;
}
