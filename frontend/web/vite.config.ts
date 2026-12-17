import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The LTBridge server that answers the API calls of `pnpm dev`.
const devServer = process.env.LTB_DEV_SERVER ?? "http://127.0.0.1:5050";
const apiPaths = [
  "/bridge/info",
  "/translate_plan",
  "/translate",
  "/languages",
  "/frontend/settings",
];

export default defineConfig({
  root: import.meta.dirname,
  base: "/",
  // No client-side routes: an unknown path is a 404, as on the real server.
  appType: "mpa",
  plugins: [react(), tailwindcss()],
  build: {
    // The folder that the Python package ships. `--outDir` on the command line wins.
    outDir: "../src/ltbridge_frontend/static",
    emptyOutDir: true,
    // Not `assets`: the nginx of a worker sends `/assets/` to another service.
    assetsDir: "ui",
    assetsInlineLimit: 0,
    sourcemap: false,
    cssCodeSplit: false,
    modulePreload: { polyfill: false },
  },
  server: {
    proxy: Object.fromEntries(apiPaths.map((path) => [path, devServer])),
  },
  preview: { port: 4173, strictPort: true },
});
