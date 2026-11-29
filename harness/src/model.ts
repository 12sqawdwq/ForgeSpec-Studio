// Model configuration. Only the DeepSeek provider is loaded; tests pass their own Models.
import type { ThinkingLevel } from "@earendil-works/pi-agent-core";
import { createModels, type Model, type Models } from "@earendil-works/pi-ai";
import { deepseekProvider } from "@earendil-works/pi-ai/providers/deepseek";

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
  if (provider !== "deepseek") throw new Error(`FORGESPEC_MODEL=${name}: only the deepseek provider is bundled`);
  const models = createModels();
  models.setProvider(deepseekProvider());
  const model = models.getModel(provider, id);
  if (!model) throw new Error(`unknown model ${name}`);
  return { models, model, name, thinkingLevel: (env.FORGESPEC_THINKING as ThinkingLevel) || "off" };
}
