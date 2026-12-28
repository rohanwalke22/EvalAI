import { defineConfig } from "vite";

// Configured for free GitHub Pages deployment at:
// https://<your-github-username>.github.io/EvalAI/
export default defineConfig({
  root: "frontend",
  base: "/EvalAI/",
  publicDir: "public",
  build: {
    outDir: "../dist",
    emptyOutDir: true,
    sourcemap: false,
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
});
