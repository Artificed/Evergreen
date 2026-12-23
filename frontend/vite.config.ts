import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";
import headers from "./security-headers.json" with { type: "json" };

export default defineConfig(({ mode }) => {
  const { API_URL = "http://127.0.0.1:8000" } = loadEnv(mode, import.meta.dirname, "API_");
  return {
    plugins: [vue(), tailwindcss()],
    resolve: { tsconfigPaths: true },
    server: { proxy: { "/v1": { target: API_URL, changeOrigin: true } } },
    preview: { headers },
    build: { assetsInlineLimit: 0 },
    test: {
      environment: "jsdom",
      include: ["{edge,src}/**/*.test.ts"],
      setupFiles: ["src/testing/setup.ts"],
      coverage: {
        include: ["src/**/*.{ts,vue}"],
        exclude: ["src/api/schema.ts", "src/main.ts", "src/testing/**"],
        thresholds: { lines: 90, branches: 90, functions: 90, statements: 90 },
      },
    },
  };
});
