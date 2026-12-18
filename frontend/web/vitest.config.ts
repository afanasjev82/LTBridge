import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    environment: "node",
    // The default pattern also takes the browser tests `e2e/*.spec.ts`.
    include: ["src/**/*.test.{ts,tsx}", "fake/**/*.test.ts", "scripts/**/*.test.ts"],
  },
});
