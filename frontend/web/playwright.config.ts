import { defineConfig } from "@playwright/test";

const desktop = { width: 1380, height: 900 };
const phone = { width: 400, height: 800 };
const PERF = "perf.spec.ts";
// Another checkout can run its tests at the same time on another port.
const PORT = Number(process.env.E2E_PORT ?? 4173);
const BASE = `http://127.0.0.1:${PORT}`;

const looks = [
  { name: "desktop-light", use: { viewport: desktop, colorScheme: "light" as const } },
  { name: "desktop-dark", use: { viewport: desktop, colorScheme: "dark" as const } },
  { name: "phone-light", use: { viewport: phone, colorScheme: "light" as const } },
  { name: "phone-dark", use: { viewport: phone, colorScheme: "dark" as const } },
];

export default defineConfig({
  testDir: "e2e",
  testMatch: "*.spec.ts",
  forbidOnly: !!process.env.CI,
  use: { browserName: "chromium", baseURL: BASE },
  projects: [
    // e2e/real needs a real server: playwright.real.config.ts runs it.
    ...looks.map(({ name, use }) => ({ name, use, testIgnore: [PERF, "real/**"] })),
    // A measure of time is true only on a machine that does nothing else, so it runs at the end.
    // To run it alone: playwright test --project desktop-light-perf --no-deps
    {
      name: "desktop-light-perf",
      use: { viewport: desktop, colorScheme: "light" },
      testMatch: PERF,
      dependencies: looks.map(({ name }) => name),
    },
  ],
  webServer: {
    // The tests run on a build of the present source, never on an older or a missing one.
    command:
      "pnpm exec vite build --outDir .e2e-dist && " +
      `pnpm exec vite preview --outDir .e2e-dist --host 127.0.0.1 --port ${PORT} --strictPort`,
    timeout: 120_000,
    url: BASE,
    reuseExistingServer: false,
  },
});
