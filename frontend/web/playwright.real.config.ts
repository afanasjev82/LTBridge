// The browser tests against a real LTBridge with the stub engine behind it (no fake, no
// page.route). Start both before the run, for example from the repository root:
//   uv run --no-sync python frontend/web/e2e/real/stub_engine.py --port 8999
//   uv run --no-sync ltbridge --llm-url http://127.0.0.1:8999 --llm-model stub-model \
//     --port 5059 --split-parallel 8
// Then, in frontend/web: LTB_REAL_URL=http://127.0.0.1:5059 pnpm e2e:real
// LTB_STUB_URL gives the address of the stub engine (default http://127.0.0.1:8999).
import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e/real",
  testMatch: "*.spec.ts",
  forbidOnly: !!process.env.CI,
  // The tests share the mode of the one stub engine.
  workers: 1,
  fullyParallel: false,
  use: { browserName: "chromium", baseURL: process.env.LTB_REAL_URL },
  projects: [
    {
      name: "desktop-light",
      use: { viewport: { width: 1380, height: 900 }, colorScheme: "light" },
    },
  ],
});
