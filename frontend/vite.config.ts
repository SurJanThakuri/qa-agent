/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

const target = process.env.VITE_API_TARGET ?? "http://127.0.0.1:8000";
const port = Number(process.env.VITE_PORT ?? 5173);

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  server: {
    port,
    host: "127.0.0.1",
    strictPort: true,
    proxy: { "/api": { target, changeOrigin: true, ws: true } },
  },
  preview: {
    port,
    host: "127.0.0.1",
    strictPort: true,
    proxy: { "/api": { target, changeOrigin: true, ws: true } },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    css: false,
  },
});
