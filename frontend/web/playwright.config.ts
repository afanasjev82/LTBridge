import { defineConfig } from "@playwright/test";

const desktop = { width: 1380, height: 900 };
const phone = { width: 400, height: 800 };

export default defineConfig({
  testDir: "e2e",
  testMatch: "*.spec.ts",
  forbidOnly: !!process.env.CI,
  use: { browserName: "chromium", baseURL: "http://127.0.0.1:4173" },
  projects: [
    { name: "desktop-light", use: { viewport: desktop, colorScheme: "light" } },
    { name: "desktop-dark", use: { viewport: desktop, colorScheme: "dark" } },
    { name: "phone-light", use: { viewport: phone, colorScheme: "light" } },
    { name: "phone-dark", use: { viewport: phone, colorScheme: "dark" } },
  ],
  webServer: {
    command: "pnpm exec vite preview --outDir .e2e-dist --host 127.0.0.1 --port 4173 --strictPort",
    url: "http://127.0.0.1:4173",
    reuseExistingServer: false,
  },
});
