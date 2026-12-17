import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

/**
 * Puts the theme script and the content security policy into index.html. The policy permits this
 * one inline script by its hash, so both come from the same text.
 */
function cspAndTheme(): Plugin {
  return {
    name: "csp-and-theme",
    apply: "build",
    transformIndexHtml: {
      order: "post",
      handler(html) {
        const file = new URL("src/ui/theme-boot.js", import.meta.url);
        // A browser reads CRLF as LF before it makes the hash.
        const script = readFileSync(file, "utf8").replaceAll("\r\n", "\n");
        const hash = createHash("sha256").update(script).digest("base64");
        const policy = [
          "default-src 'none'",
          `script-src 'self' 'sha256-${hash}'`,
          "style-src 'self'",
          "font-src 'self'",
          "img-src 'self'",
          "connect-src 'self'",
          "base-uri 'none'",
          "form-action 'none'",
        ].join("; ");
        const put = (page: string, place: string, tag: string) => {
          if (!page.includes(place)) throw new Error(`index.html has no ${place}`);
          return page.replace(place, () => tag);
        };
        const meta = `<meta http-equiv="Content-Security-Policy" content="${policy}" />`;
        const withPolicy = put(html, "<!--csp-->", meta);
        return put(withPolicy, "<!--theme-boot-->", `<script>${script}</script>`);
      },
    },
  };
}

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
  plugins: [react(), tailwindcss(), cspAndTheme()],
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
