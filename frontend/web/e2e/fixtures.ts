// The built page with a fake LTBridge server behind it. Each test also proves that the page obeys
// its content security policy, has no error in the console and talks to no other server.
import { test as base, expect, type Page, type Request } from "@playwright/test";
import { createFake, type FakeOptions, type Scenario } from "../fake/fake";
import { maxPlatesFor } from "../src/core/figures";

export { expect };

export type Fake = ReturnType<typeof createFake>;

const API_PATHS = [
  "/bridge/info",
  "/translate_plan",
  "/translate",
  "/languages",
  "/frontend/settings",
];

/** The browser writes this for each 4xx, 5xx or cut answer. The scenarios plan such answers. */
const PLANNED = "Failed to load resource:";
/** A test that breaks a part of the page throws this. React writes it to the console. */
export const TEST_ERROR = "A planned test error";

// MUTATION: an <img> from another server in App.tsx -> observed red in each test that opens the page
async function watch(page: Page, origin: string): Promise<string[]> {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(`page error: ${error.message}`));
  page.on("console", (message) => {
    const text = message.text();
    if (message.type() !== "error" || text.startsWith(PLANNED)) return;
    if (text.startsWith(`Error: ${TEST_ERROR}`)) return;
    problems.push(`console error: ${message.text()}`);
  });
  page.on("request", (request) => {
    const url = new URL(request.url());
    // The origin of a blob: URL is the origin of the page that made it.
    if (url.origin !== origin) problems.push(`request to another origin: ${request.url()}`);
  });
  await page.exposeFunction("reportViolation", (what: string) => {
    problems.push(`policy violation: ${what}`);
  });
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (event) => {
      const report = Reflect.get(window, "reportViolation") as (what: string) => void;
      report(`${event.violatedDirective} ${event.blockedURI}`);
    });
  });
  return problems;
}

async function install(page: Page, fake: Fake, options: FakeOptions): Promise<void> {
  const { http } = options;
  if (http) {
    await page.addInitScript((protocol) => {
      Object.defineProperty(PerformanceResourceTiming.prototype, "nextHopProtocol", {
        get: () => protocol,
      });
    }, http);
  }

  // The fake must know when the page closes a connection.
  const open = new Map<Request, AbortController>();
  page.on("requestfailed", (request) => open.get(request)?.abort());

  await page.route(
    (url) => API_PATHS.includes(url.pathname),
    async (route, request) => {
      const closed = new AbortController();
      open.set(request, closed);
      const url = new URL(request.url());
      const answer = await fake.handle(
        {
          method: request.method(),
          path: url.pathname,
          search: url.search,
          headers: request.headers(),
          body: request.postData() ?? "",
        },
        closed.signal,
      );
      open.delete(request);
      try {
        if ("cut" in answer) await route.abort();
        else await route.fulfill(answer);
      } catch {
        // The page closed this connection, or the test is at its end.
      }
    },
  );
}

type Fixtures = {
  /** Puts a fake server behind the page. Call it before `openPage`. */
  fake(scenario: Scenario | Scenario[], options?: FakeOptions): Promise<Fake>;
};

export const test = base.extend<Fixtures>({
  page: async ({ page, baseURL }, use) => {
    const problems = await watch(page, new URL(baseURL ?? "").origin);
    await use(page);
    await page.unrouteAll({ behavior: "ignoreErrors" });
    expect(problems).toEqual([]);
  },

  fake: async ({ page }, use) => {
    await use(async (scenario, options = {}) => {
      const fake = createFake(scenario, options);
      await install(page, fake, options);
      return fake;
    });
  },
});

/** Opens the page and waits until it knows its server, or says why not. */
export async function openPage(page: Page): Promise<void> {
  await page.goto("/");
  const ready = page.getByRole("button", { name: /^Active model: (?!not known yet)/ });
  await expect(ready.or(page.getByTestId("topline")).first()).toBeVisible();
}

export const boxOf = (page: Page) => page.getByRole("textbox", { name: "Text to translate" });
export const resultOf = (page: Page) => page.getByTestId("result");
export const buttonOf = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });
export const panelButtonOf = (page: Page) => buttonOf(page, "Details and recent translations");
export const isPhone = (page: Page) => (page.viewportSize()?.width ?? 0) < 760;
export const panelOf = (page: Page) => page.getByTestId("panel");

/**
 * No event says that nothing happened. The page acts on an input within one step: the text box
 * gives its text 150 ms after the last input (STEP_MS in draft.ts). A check that nothing changed
 * later waits four times that, so a slow machine does not make it pass by chance.
 */
export const QUIET_MS = 600;

/** On a phone the panel starts closed. An open panel stays open. */
export async function openPanel(page: Page) {
  if (isPhone(page) && (await panelOf(page).count()) === 0) await panelButtonOf(page).click();
  await expect(panelOf(page)).toBeVisible();
}

/**
 * On a phone the open panel lies over the text, and the text cannot be reached (it is inert). The
 * user closes the panel, works on the text, and opens the panel again.
 */
export async function inText<T>(page: Page, work: () => Promise<T>): Promise<T> {
  const covered = isPhone(page) && (await panelOf(page).count()) > 0;
  if (covered) {
    await panelButtonOf(page).click();
    await expect(panelOf(page)).toHaveCount(0);
  }
  const result = await work();
  if (covered) await openPanel(page);
  return result;
}

/** Puts the text into the box as one input of the keyboard. */
export async function type(page: Page, text: string) {
  await inText(page, async () => {
    await boxOf(page).focus();
    await page.keyboard.insertText(text);
  });
}

/** Puts the text into the box as a paste does. A real one needs the clipboard of the system. */
export async function paste(page: Page, text: string) {
  await boxOf(page).evaluate((box: HTMLTextAreaElement, pasted) => {
    box.value = pasted;
    box.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertFromPaste" }));
  }, text);
}

export async function translate(page: Page, text: string) {
  await inText(page, async () => {
    await type(page, text);
    await page.keyboard.press("Control+Enter");
  });
}

/** The number of the recent translations that this browser keeps. */
export const keptBy = (page: Page) =>
  page.evaluate(
    () =>
      new Promise<number>((done, fail) => {
        const open = indexedDB.open("ltbridge");
        open.onerror = () => fail(open.error);
        open.onsuccess = () => {
          const count = open.result.transaction("recent").objectStore("recent").count();
          count.onerror = () => fail(count.error);
          count.onsuccess = () => {
            open.result.close();
            done(count.result);
          };
        };
      }),
  );

/**
 * Lets the test hold the writes of the history. Call it before `open`. After `hold` the browser
 * ends no write until `typeAndRelease`. That one also stops the timers of the page, so the text box
 * does not give its text by itself (after 150 ms) before the page has used the end of the write.
 * `resume` starts them again.
 */
export async function savesOf(page: Page) {
  await page.clock.install();
  await page.addInitScript(() => {
    const native = Object.getOwnPropertyDescriptor(IDBTransaction.prototype, "oncomplete");
    const state = { on: false, held: 0, release: () => {}, gate: Promise.resolve() };
    Reflect.set(window, "saves", state);
    Object.defineProperty(IDBTransaction.prototype, "oncomplete", {
      configurable: true,
      get() {
        return native?.get?.call(this);
      },
      set(handler: ((event: Event) => void) | null) {
        const held = function (this: IDBTransaction, event: Event) {
          if (!state.on) return handler?.call(this, event);
          state.held++;
          void state.gate.then(() => handler?.call(this, event));
        };
        native?.set?.call(this, handler && held);
      },
    });
  });
  type Saves = { on: boolean; held: number; release(): void; gate: Promise<void> };
  return {
    hold: () =>
      page.evaluate(() => {
        const state = Reflect.get(window, "saves") as Saves;
        state.on = true;
        state.gate = new Promise((go) => {
          state.release = go;
        });
      }),
    held: () => page.evaluate(() => (Reflect.get(window, "saves") as Saves).held),
    /** In one step: the user types this text, and the browser ends the writes that wait. */
    async typeAndRelease(text: string) {
      // The time must not be in the past when the pause arrives. The jump fires only timers that
      // waited before the user types.
      const now = await page.evaluate(() => Date.now());
      await page.clock.pauseAt(now + 1000);
      await page.evaluate((typed) => {
        const box = document.querySelector("textarea");
        if (box) box.value = typed;
        box?.dispatchEvent(new InputEvent("input", { bubbles: true }));
        const state = Reflect.get(window, "saves") as Saves;
        state.on = false;
        state.release();
      }, text);
    },
    resume: () => page.clock.resume(),
  };
}

const SENTENCES = [
  "The keeper walks along the deck and looks at each joint.",
  "A dry drain does not prove that the wall behind it is dry.",
  "Two lamps on the east side were replaced before the evening.",
  "The wind was calm, so the crew could finish the paint work.",
];

/**
 * A text with this number of pieces for a fake with the normal `pieceChars` of 400: one paragraph
 * for each piece, each different, with different lengths. Below 20 pieces the text can be so short
 * that the page sends it whole.
 */
export function longText(pieces: number): string {
  const paragraphs = Array.from({ length: pieces }, (_, i) => {
    const sentences = Array.from(
      { length: 3 + (i % 3) },
      (_, k) => SENTENCES[(i + k) % SENTENCES.length],
    );
    return `Entry ${i + 1} of the log. ${sentences.join(" ")}`;
  });
  return paragraphs.join("\n\n");
}

/** A text of 24 pieces, and its pieces. */
export const TEXT = longText(24);
export const PIECES = TEXT.split("\n\n");

export const platesIn = (page: Page, state: string) =>
  page.locator(`[data-seg][data-st="${state}"]`);
/** The number of pieces in one plate for a text of `pieces`: a narrow deck groups more of them. */
export async function groupSizeOf(page: Page, pieces: number): Promise<number> {
  const width = await page.locator(".deck").evaluate((deck) => deck.clientWidth);
  return Math.ceil(pieces / maxPlatesFor(width));
}
export const plateOf = (page: Page, number: number) => page.locator(`[data-seg="${number - 1}"]`);
export const rowOf = (page: Page, number: number) => page.locator(`[data-row="${number - 1}"]`);
export const answerOf = (page: Page, number: number) => page.locator(`[data-out="${number - 1}"]`);
export const goOf = (page: Page) => page.getByTestId("go");
export const bannerOf = (page: Page) => page.getByTestId("banner");

/** Opens the page with Russian as the target. A language that the user chose stays. */
export async function open(page: Page) {
  await page.addInitScript(() => {
    const langs = JSON.stringify({ source: "auto", target: "ru" });
    if (!localStorage.getItem("ltbridge.langs.v1"))
      localStorage.setItem("ltbridge.langs.v1", langs);
  });
  await openPage(page);
}

/** Pastes the text, waits for its pieces and starts the run. */
export async function run(page: Page, text = TEXT) {
  await paste(page, text);
  await expect(goOf(page)).toHaveText(/^Translate \d+ pieces$/);
  await goOf(page).click();
}
