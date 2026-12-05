import type { ThinkingLevel } from "@earendil-works/pi-agent-core";
import { createModels, createProvider, envApiKeyAuth, type Model, type Models } from "@earendil-works/pi-ai";
import { openAICompletionsApi } from "@earendil-works/pi-ai/api/openai-completions.lazy";
import { deepseekProvider } from "@earendil-works/pi-ai/providers/deepseek";
import { qwenTokenPlanCnProvider } from "@earendil-works/pi-ai/providers/qwen-token-plan-cn";

export interface ModelConfig {
  models: Models;
  model: Model<any>;
  name: string; // "deepseek/deepseek-flash"
  thinkingLevel: ThinkingLevel;
}

export function modelFromEnv(env = process.env): ModelConfig {
  const name = env.FORGESPEC_MODEL || "deepseek/deepseek-flash";
  const [provider, ...rest] = name.split("/");
  const id = rest.join("/");
  const models = createModels();
  if (provider === "deepseek") models.setProvider(deepseekProvider());
  else if (provider === "bailian") {
    const baseUrl = "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1";
    models.setProvider(createProvider({
      id: provider, baseUrl, api: openAICompletionsApi(),
      auth: { apiKey: envApiKeyAuth("DashScope API key", ["DASHSCOPE_API_KEY"]) },
      models: qwenTokenPlanCnProvider().getModels().map(m => ({ ...m, provider, baseUrl })),
    }));
  }
  const model = models.getModel(provider, id);
  if (!model) throw new Error(`unknown model ${name}`);
  return { models, model, name, thinkingLevel: (env.FORGESPEC_THINKING as ThinkingLevel) || "off" };
}
