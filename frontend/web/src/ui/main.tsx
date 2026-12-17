import { CSPProvider } from "@base-ui/react/csp-provider";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/golos-text/wght.css";
import "@fontsource-variable/literata/wght.css";
import "./tokens.css";
import { createController } from "../app/controller";
import { createDraft } from "../app/draft";
import { openIdbBackend } from "../app/idb";
import { browserTimers } from "../app/timers";
import type { HistoryBackend } from "../core/history";
import { App } from "./App";
import { PageContext } from "./page";

// The build puts this script into index.html. `pnpm dev` has no such step.
// @ts-expect-error: it is a classic script with no types.
if (import.meta.env.DEV) await import("./theme-boot.js");

/** The browser can forbid the store: then the first access throws. */
function openKv(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

/** `crypto.randomUUID` needs https, and a local server often has none. */
function newId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

const STORE_WAIT_MS = 2000;

/** The store can wait for another page without an end. Then this page starts with no history. */
function openHistory(): Promise<HistoryBackend | null> {
  const late = browserTimers.sleep(STORE_WAIT_MS, new AbortController().signal).then(() => null);
  return Promise.race([openIdbBackend(), late]);
}

const [navigation] = performance.getEntriesByType("navigation") as PerformanceNavigationTiming[];

const controller = createController({
  fetchFn: (input, init) => fetch(input, init),
  timers: browserTimers,
  kv: openKv(),
  backend: await openHistory(),
  protocol: navigation?.nextHopProtocol,
  newId,
});
const page = { controller, draft: createDraft(controller) };
void controller.boot();

const root = document.getElementById("root");
if (root === null) throw new Error("index.html has no #root");
createRoot(root).render(
  <StrictMode>
    <CSPProvider disableStyleElements>
      <PageContext value={page}>
        <App />
      </PageContext>
    </CSPProvider>
  </StrictMode>,
);
