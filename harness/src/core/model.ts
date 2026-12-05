import type { ThinkingLevel } from "@earendil-works/pi-agent-core";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { createProvider, envApiKeyAuth, type Model, type Models } from "@earendil-works/pi-ai";
import { builtinModels } from "@earendil-works/pi-ai/providers/all";
import { openAICompletionsApi } from "@earendil-works/pi-ai/api/openai-completions.lazy";
import { qwenTokenPlanCnProvider } from "@earendil-works/pi-ai/providers/qwen-token-plan-cn";
import { visionFromEnv, type VisionConfig } from "./vision.ts";

export interface ModelConfig {
  models: Models;
  model: Model<any>;
  name: string; // "deepseek/deepseek-flash"
  thinkingLevel: ThinkingLevel;
  toolCalling: boolean;
}

interface Config {
  roles?: { design?: string; vision?: string; reviewer?: string };
  openaiCompatible?: { baseUrl?: string; models?: Record<string, { toolCalling: boolean; vision: boolean; contextWindow: number }> };
}

export function loadModelRoles(dataDir: string, env = process.env, models = builtinModels()) {
  const path = join(dataDir, "forgespec.config.json");
  const config: Config = existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : {};
  const designName = env.FORGESPEC_MODEL || config.roles?.design || "deepseek/deepseek-flash";
  const reviewerName = env.FORGESPEC_REVIEWER_MODEL || config.roles?.reviewer || designName;
  const visionName = env.FORGESPEC_VISION_MODEL || config.roles?.vision;
  const legacy = !visionName?.includes("/") && visionName !== "off" ? visionFromEnv(env) : undefined;
  const visionId = env.FORGESPEC_VISION === "off" || visionName === "off" ? undefined
    : legacy ? `bailian/${visionName || legacy.model}` : visionName?.includes("/") ? visionName : undefined;
  const selected = [designName, reviewerName, ...(visionId ? [visionId] : [])];

  if (selected.some(name => name.startsWith("bailian/"))) {
    const provider = "bailian";
    const baseUrl = "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1";
    models.setProvider(createProvider({
      id: provider, baseUrl, api: openAICompletionsApi(),
      auth: { apiKey: envApiKeyAuth("DashScope API key", ["DASHSCOPE_API_KEY"]) },
      models: qwenTokenPlanCnProvider().getModels().map(m => ({ ...m, provider, baseUrl })),
    }));
  }
  const declarations: NonNullable<Config["openaiCompatible"]>["models"] = env.FORGESPEC_MODEL_CAPABILITIES
    ? JSON.parse(env.FORGESPEC_MODEL_CAPABILITIES) : config.openaiCompatible?.models;
  const ids = [...new Set(selected.filter(name => name.startsWith("openai-compatible/")).map(name => name.slice("openai-compatible/".length)))];
  if (ids.length) {
    const baseUrl = env.FORGESPEC_MODEL_BASE_URL || config.openaiCompatible?.baseUrl;
    if (!baseUrl || !/^https?:$/.test(new URL(baseUrl).protocol)) throw new Error("openai-compatible requires an HTTP(S) base URL");
    const provider = "openai-compatible";
    models.setProvider(createProvider({
      id: provider, baseUrl, api: openAICompletionsApi(),
      // Workaround: the OpenAI SDK requires a nonempty key even for keyless local servers.
      auth: { apiKey: { name: "Compatible endpoint", resolve: async () => ({ auth: { apiKey: env.FORGESPEC_MODEL_API_KEY || "keyless" }, source: "endpoint config" }) } },
      models: ids.map(id => {
        const caps = declarations?.[id];
        if (!id || !caps || typeof caps.toolCalling !== "boolean" || typeof caps.vision !== "boolean" || !Number.isSafeInteger(caps.contextWindow) || caps.contextWindow < 1)
          throw new Error(`declare toolCalling, vision and contextWindow for openai-compatible/${id}`);
        return { id, name: id, provider, baseUrl, api: "openai-completions" as const, input: caps.vision ? ["text", "image"] : ["text"], reasoning: false,
          contextWindow: caps.contextWindow, maxTokens: Math.min(4096, caps.contextWindow), cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 } };
      }),
    }));
  }
  function resolve(name: string): ModelConfig {
    const [provider, ...rest] = name.split("/");
    const id = rest.join("/");
    const model = models.getModel(provider, id);
    if (!model) throw new Error(`unknown model ${name}`);
    // pi-ai's built-in chat catalog includes only tool-calling models.
    return { models, model, name, toolCalling: provider !== "openai-compatible" || declarations![id].toolCalling, thinkingLevel: (env.FORGESPEC_THINKING as ThinkingLevel) || "off" };
  }
  const visionModel = visionId ? resolve(visionId) : undefined;
  if (visionModel && !visionModel.model.input.includes("image")) throw new Error(`vision role requires image input: ${visionId}`);
  const vision: VisionConfig | undefined = visionModel && (legacy ? { ...legacy, model: visionModel.model.id, registered: visionModel } : { model: visionModel.name, registered: visionModel });
  return { model: resolve(designName), reviewer: resolve(reviewerName), vision };
}
