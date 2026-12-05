import assert from "node:assert/strict";
import test from "node:test";
import { modelFromEnv } from "../src/core/model.ts";

test("selects a Bailian Token Plan model without changing the DeepSeek default", () => {
  assert.equal(modelFromEnv({}).name, "deepseek/deepseek-flash");
  for (const id of ["deepseek-v4.1-flash-1017", "qwen3.8-flash"]) {
    const { model, name } = modelFromEnv({ FORGESPEC_MODEL: `bailian/${id}` });
    assert.equal(name, `bailian/${id}`);
    assert.equal(model.id, id);
    assert.equal(model.provider, "bailian");
    assert.equal(model.api, "openai-completions");
    assert.equal(model.baseUrl, "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1");
  }
  assert.throws(() => modelFromEnv({ FORGESPEC_MODEL: "bailian/unknown" }), /unknown model/);
});
