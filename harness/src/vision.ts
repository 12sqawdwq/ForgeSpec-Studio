// Vision review of the 2D drawing: a secondary gate that runs only after every numeric check
// passes. One call to an OpenAI-compatible vision model (default qwen3.8-flash on DashScope).
import type { DesignSpec } from "../../contract/api.ts";

export interface VisionConfig {
  url: string; // chat completions endpoint
  key: string;
  model: string;
}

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

export async function reviewDrawing(cfg: VisionConfig, png: Uint8Array, design: DesignSpec, signal?: AbortSignal): Promise<VisionReview> {
  const res = await fetch(cfg.url, {
    method: "POST",
    signal: signal ?? AbortSignal.timeout(90_000),
    headers: { "content-type": "application/json", authorization: `Bearer ${cfg.key}` },
    body: JSON.stringify({
      model: cfg.model,
      temperature: 0,
      messages: [{
        role: "user",
        content: [
          { type: "image_url", image_url: { url: `data:image/png;base64,${Buffer.from(png).toString("base64")}` } },
          { type: "text", text: reviewPrompt(design) },
        ],
      }],
    }),
  });
  if (!res.ok) throw new Error(`vision ${cfg.model} -> ${res.status}: ${(await res.text()).slice(0, 200)}`);
  const data = (await res.json()) as any;
  return parseReview(String(data.choices?.[0]?.message?.content ?? ""));
}
