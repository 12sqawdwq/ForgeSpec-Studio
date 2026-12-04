import react from "@vitejs/plugin-react";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig, loadEnv } from "vite";
import { forgespecMock } from "./mock/server.ts";

// FORGESPEC_MOCK=0 turns the in-process mock off and proxies /api to FORGESPEC_HARNESS_URL.
export default defineConfig(({ mode }) => {
  const env = { ...loadEnv(mode, process.cwd(), "FORGESPEC_"), ...process.env };
  const useMock = env.FORGESPEC_MOCK !== "0" && env.FORGESPEC_MOCK !== "false";
  const harness = env.FORGESPEC_HARNESS_URL || "http://127.0.0.1:8787";
  const speed = Number(env.FORGESPEC_MOCK_SPEED ?? 1);
  const proxy = useMock ? undefined : { "/api": { target: harness, changeOrigin: true } };
  const studio = existsSync(new URL("./public/controls/controls_bg.wasm", import.meta.url));

  return {
    plugins: [react(), ...(useMock ? [forgespecMock({ speed: Number.isFinite(speed) ? speed : 1 })] : [])],
    define: { "import.meta.env.FORGESPEC_STUDIO": JSON.stringify(studio) },
    build: { rolldownOptions: { input: studio ? ["index.html", "studio/index.html"] : "index.html" } },
    resolve: { alias: { "@contract": fileURLToPath(new URL("../contract", import.meta.url)) } },
    server: { host: true, port: Number(env.PORT) || 5173, proxy, allowedHosts: true },
    preview: { host: true, port: Number(env.PORT) || 4173, proxy, allowedHosts: true },
  };
});
