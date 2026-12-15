/// <reference types="vitest/config" />
import { fileURLToPath, URL } from "node:url";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

// The API runs on 127.0.0.1:8000. In dev, Vite forwards /api there so cookies stay same-origin.
const api = process.env.AGENTDESK_API ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": { target: api, changeOrigin: false } },
  },
  preview: { host: "127.0.0.1" },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    // Browser end-to-end tests run with Playwright (npm run e2e), not Vitest.
    // lint/ holds the ESLint toolchain and its own node_modules (AD-141).
    exclude: ["e2e/**", "node_modules/**", "dist/**", "lint/**"],
  },
});
