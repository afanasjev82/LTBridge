// Each state of the page passes the accessibility check, has a focus that is seen, and says more
// than a colour. Also: less motion, a phone of 360 px and a text from right to left.
import AxeBuilder from "@axe-core/playwright";
import type { Locator, Page } from "@playwright/test";
import type { FakeOptions, Scenario } from "../fake/fake";
import type { PieceStatus } from "../src/core/types";
import { STATE } from "../src/ui/words";
import {
  bannerOf,
  boxOf,
  buttonOf,
  expect,
  type Fake,
  goOf,
  groupSizeOf,
  isPhone,
  longText,
  open,
  openPanel,
  panelOf,
  paste,
  plateOf,
  platesIn,
  resultOf,
  run,
  TEXT,
  test,
  translate,
  type,
} from "./fixtures";

const SHORT = "The bridge opens at eight, and the first boat waits already.";

/** The bytes of a text in windows-1251: ASCII and the letters of Russian. */
const in1251 = (text: string) =>
  Buffer.from(Array.from(text, (char) => char.charCodeAt(0)).map((c) => (c < 128 ? c : c - 848)));

async function choose(page: Page, name: string, content: string | Buffer) {
  const chooser = page.waitForEvent("filechooser");
  await buttonOf(page, "Open a file").click();
  const buffer = Buffer.from(content);
  await (await chooser).setFiles({ name, mimeType: "application/octet-stream", buffer });
}

// MUTATION: a gradient behind the h1 in tokens.css (axe cannot measure it) -> observed red
// MUTATION: the centre of the whole text in place of the covered part -> observed red on Linux (model window)
/**
 * The automatic check for WCAG 2.2 AA. Axe puts a contrast that it cannot measure in
 * `incomplete`, and that is no proof. The one accepted case: text of the page that an open window
 * or its backdrop covers ("bgOverlap", and the top element at the centre of the covered part of the
 * text is in the window or lies fixed over the whole page). A small window can cover only a part of
 * a line. The user cannot read that text then, and the window itself is measured. Each other case
 * fails the test.
 */
async function expectNoViolation(page: Page, where: string) {
  const { violations, incomplete } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  const found = violations.map(({ id, nodes }) => ({
    id,
    where,
    nodes: nodes.map(({ target, failureSummary }) => `${target.join(" ")}: ${failureSummary}`),
  }));
  expect(found).toEqual([]);

  const unsure: string[] = [];
  for (const { id, nodes } of incomplete) {
    if (id !== "color-contrast") continue;
    for (const { target, any } of nodes) {
      const selector = target.join(" ");
      const overlap = any.every(
        ({ data }) => (data as { messageKey?: string })?.messageKey === "bgOverlap",
      );
      const underWindow = await page.evaluate((selector) => {
        const element = document.querySelector(selector);
        const window = document.querySelector('[role="dialog"], [role="alertdialog"]');
        if (element === null || window === null || window.contains(element)) return false;
        const box = element.getBoundingClientRect();
        // The part of the text that the window covers; else the whole text (a backdrop covers it).
        const area = window.getBoundingClientRect();
        const left = Math.max(box.left, area.left);
        const right = Math.min(box.right, area.right);
        const high = Math.max(box.top, area.top);
        const low = Math.min(box.bottom, area.bottom);
        const covered = right > left && low > high;
        const top = covered
          ? document.elementFromPoint((left + right) / 2, (high + low) / 2)
          : document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
        if (top === null) return false;
        // The backdrop of a modal window lies fixed over the whole page.
        const cover = top.getBoundingClientRect();
        const isBackdrop =
          getComputedStyle(top).position === "fixed" &&
          cover.width >= innerWidth &&
          cover.height >= innerHeight;
        return window.contains(top) || isBackdrop;
      }, selector);
      if (!(overlap && underWindow)) unsure.push(`${where}: ${selector}`);
    }
  }
  expect(unsure).toEqual([]);
}

/** Plates, tiles and the piers of the rows say their state in words: in the title and the label. */
async function expectMoreThanColour(page: Page) {
  const parts = await page.locator("[data-seg], [data-tile], [data-pier]").evaluateAll((all) =>
    all.map((part) => ({
      st: part.getAttribute("data-st") ?? "",
      title: part.getAttribute("title") ?? "",
      // A plate alone is no button: the bar of the screen reader says its state.
      label: part.getAttribute("aria-label") ?? part.getAttribute("title") ?? "",
    })),
  );
  expect(parts.length).toBeGreaterThan(0);
  for (const { st, title, label } of parts) {
    // "Possibly not translated" names one marked piece; a group says "Not translated".
    const name = new RegExp(STATE[st as PieceStatus] ?? "no state", "i");
    expect(title).toMatch(name);
    expect(label).toMatch(name);
  }
}

/** Marks the parts in `scope` that Tab can reach: seen, enabled, not taken out of the order. */
const tabbablesIn = (scope: Locator) =>
  scope.evaluate((root) => {
    for (const old of document.querySelectorAll("[data-tab], [data-scope]")) {
      old.removeAttribute("data-tab");
      old.removeAttribute("data-scope");
    }
    root.setAttribute("data-scope", "");
    const query = 'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])';
    return [...root.querySelectorAll<HTMLElement>(query)]
      .filter(
        (part) =>
          part.tabIndex >= 0 &&
          !part.matches(":disabled") &&
          !part.closest("[inert]") &&
          part.checkVisibility({ visibilityProperty: true }),
      )
      .map((part, i) => {
        const name = part.getAttribute("aria-label") || part.textContent?.trim() || part.tagName;
        part.dataset.tab = `${i} ${name.slice(0, 50)}`;
        return part.dataset.tab;
      });
  });

/**
 * Tab goes to each part in `scope`, and each has an outline or a frame that is seen. The walk starts at `start`,
 * or at the part that has the focus. It stops when the focus leaves the scope or comes back.
 */
async function expectTabReachesAll(page: Page, scope: Locator, start: Locator | null) {
  const all = await tabbablesIn(scope);
  expect(all.length).toBeGreaterThan(0);
  // A click on a part that takes no focus moves the start of the Tab order there.
  if (start) await start.click({ position: { x: 1, y: 1 } });
  const reached: string[] = [];
  for (let step = 0; step < all.length + 5; step++) {
    if (start || step > 0) await page.keyboard.press("Tab");
    // A window that is not modal closes when the focus leaves it.
    const now = await page.evaluate(() => {
      const part = document.activeElement as HTMLElement | null;
      const root = document.querySelector("[data-scope]");
      if (!part || !root?.contains(part) || part === root) return null;
      const style = getComputedStyle(part);
      // The frame of the selected pane is the focus sign of the text box.
      const pane = part.matches("textarea") && part.closest(".pane[data-selected]");
      const frame = pane && getComputedStyle(pane).borderTopColor === style.outlineColor;
      return {
        key: part.dataset.tab ?? `not marked: ${part.outerHTML.slice(0, 80)}`,
        frame,
        ring: part.matches(":focus-visible") && style.outlineStyle !== "none",
        width: Number.parseFloat(style.outlineWidth),
      };
    });
    if (now === null || reached.includes(now.key)) break;
    reached.push(now.key);
    if (now.frame) continue;
    expect(now.ring, `the focus ring of ${now.key}`).toBe(true);
    expect(now.width, `the outline width of ${now.key}`).toBeGreaterThanOrEqual(2);
  }
  expect(reached.sort()).toEqual(all.sort());
}

type FakeOf = (scenario: Scenario | Scenario[], options?: FakeOptions) => Promise<Fake>;
type Reach = (page: Page, fake: FakeOf) => Promise<"page" | Locator>;

/** Each state: how to reach it, and the part where Tab must reach each control. */
const STATES: [string, Reach][] = [
  [
    "empty",
    async (page, fake) => {
      await fake("normal");
      await open(page);
      return "page";
    },
  ],
  [
    "short",
    async (page, fake) => {
      await fake("normal");
      await open(page);
      await translate(page, SHORT);
      await expect(resultOf(page)).toBeVisible();
      return "page";
    },
  ],
  [
    "planned",
    async (page, fake) => {
      await fake("normal");
      await open(page);
      await paste(page, TEXT);
      await expect(platesIn(page, "wait")).toHaveCount(24);
      return "page";
    },
  ],
  [
    "running",
    async (page, fake) => {
      const server = await fake("normal", { hold: true });
      await open(page);
      await run(page);
      await expect(platesIn(page, "run")).toHaveCount(5);
      server.release(5);
      await expect(platesIn(page, "ok")).toHaveCount(5);
      return "page";
    },
  ],
  [
    "problems",
    async (page, fake) => {
      await fake(["fallbackMark", "networkCut"]);
      await open(page);
      await run(page);
      // The page tries again after 2 s and after 8 s.
      await expect(plateOf(page, 14)).toHaveAttribute("data-st", "fail", { timeout: 20_000 });
      await expect(platesIn(page, "mark")).toHaveCount(2);
      await expect(bannerOf(page)).toContainText("3 pieces are not translated.");
      return "page";
    },
  ],
  [
    "done",
    async (page, fake) => {
      await fake("normal");
      await open(page);
      await run(page);
      await expect(platesIn(page, "ok")).toHaveCount(24);
      return "page";
    },
  ],
  [
    "file",
    async (page, fake) => {
      await fake("normal");
      await open(page);
      await choose(page, "log.txt", TEXT);
      await expect(page.getByTestId("file")).toContainText("log.txt");
      return "page";
    },
  ],
  [
    "stopped",
    async (page, fake) => {
      const server = await fake("normal", { hold: true });
      await open(page);
      await run(page);
      await expect(platesIn(page, "run")).toHaveCount(5);
      server.release(11);
      await expect(platesIn(page, "ok")).toHaveCount(11);
      await page.keyboard.press("Escape");
      await expect(goOf(page)).toHaveText("Continue, 13 left");
      return "page";
    },
  ],
  [
    "key needed",
    async (page, fake) => {
      await fake("key403", { key: "k" });
      await open(page);
      await paste(page, SHORT);
      await goOf(page).click();
      const window = page.getByRole("dialog", { name: "Active model" });
      await expect(window).toContainText("The server needs a key");
      return window;
    },
  ],
  [
    "server down",
    async (page, fake) => {
      await fake("down503");
      await open(page);
      await expect(page.getByTestId("topline")).toContainText("No answer from the server");
      await type(page, SHORT);
      return "page";
    },
  ],
  [
    "no plan",
    async (page, fake) => {
      await fake("noPlan");
      await open(page);
      await paste(page, TEXT);
      await expect(page.getByTestId("topline")).toContainText("This server takes at most");
      return "page";
    },
  ],
  [
    "more than 120 pieces",
    async (page, fake) => {
      await fake("normal");
      await open(page);
      await paste(page, longText(240));
      await expect(goOf(page)).toHaveText("Translate 240 pieces");
      const size = await groupSizeOf(page, 240);
      await expect(platesIn(page, "wait")).toHaveCount(Math.ceil(240 / size));
      await openPanel(page);
      return "page";
    },
  ],
  [
    "recent open",
    async (page, fake) => {
      await fake("fallbackMark");
      await open(page);
      await run(page);
      await expect(bannerOf(page)).toBeVisible();
      await page.reload();
      await openPanel(page);
      const recent = page.getByRole("region", { name: "Recent, on this computer" });
      await expect(recent.getByRole("listitem")).toHaveCount(1);
      return "page";
    },
  ],
  [
    "encoding window",
    async (page, fake) => {
      await fake("normal");
      await open(page);
      await choose(page, "log.txt", in1251(`Мост открыт с восьми часов утра.\r\n\r\n${TEXT}`));
      const window = page.getByRole("dialog", { name: /Choose its encoding/ });
      await expect(window).toBeVisible();
      return window;
    },
  ],
  [
    "model window",
    async (page, fake) => {
      await fake("normal", { keyRequired: true });
      await open(page);
      await buttonOf(page, "Active model: fake-model").click();
      const window = page.getByRole("dialog", { name: "Active model" });
      await expect(window.getByLabel("API key")).toBeVisible();
      return window;
    },
  ],
  [
    "language picker",
    async (page, fake) => {
      await fake("normal");
      await open(page);
      await buttonOf(page, "Source language: Detect language").click();
      const window = page.getByRole("dialog", { name: "Source language" });
      await expect(window.getByRole("option")).toHaveCount(6);
      return window;
    },
  ],
];

for (const [name, reach] of STATES) {
  // MUTATION: no `aria-label` and no `title` on the swap button -> observed red
  // MUTATION: `outline: none` in the `:focus-visible` rule of tokens.css -> observed red
  // MUTATION: no `title` on a tile -> observed red
  test(`state: ${name}`, async ({ page, fake }) => {
    test.slow(name === "problems" || name === "more than 120 pieces");
    const scope = await reach(page, fake);
    await expectNoViolation(page, name);
    await expectMoreThanColour(page);
    if (scope === "page") {
      await expectTabReachesAll(page, page.locator("body"), page.locator("h1"));
      // On a phone the panel lies over the text when it is open.
      if (isPhone(page) && (await panelOf(page).count()) === 0) {
        await openPanel(page);
        await expectNoViolation(page, `${name}, panel open`);
        await expectTabReachesAll(page, panelOf(page), panelOf(page));
      }
    } else {
      await expectTabReachesAll(page, scope, null);
    }
  });
}

test.describe("less motion", () => {
  test.use({ reducedMotion: "reduce" });

  // MUTATION: no `prefers-reduced-motion` block in tokens.css -> observed red
  test("a running plate does not move", async ({ page, fake }) => {
    await fake("normal", { hold: true });
    await open(page);
    await run(page);
    await expect(platesIn(page, "run")).toHaveCount(5);
    const motion = await platesIn(page, "run")
      .first()
      .evaluate((plate) => {
        const after = getComputedStyle(plate, "::after");
        const row = document.querySelector('[data-out][data-st="run"] .sk');
        return {
          plate: getComputedStyle(plate).animationName,
          fill: after.transitionDuration,
          row: row && getComputedStyle(row).animationName,
        };
      });
    expect(motion).toEqual({ plate: "none", fill: "0s", row: "none" });
  });
});

test.describe("from 360 px", () => {
  test.use({ viewport: { width: 360, height: 740 } });

  const fits = async (page: Page) => {
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width).toBeLessThanOrEqual(360);
    await expect(goOf(page)).toBeInViewport({ ratio: 1 });
  };

  // MUTATION: `.foot .btn { flex: 1 }` replaced by `min-width: 400px` -> observed red
  test("empty, running and with problems", async ({ page, fake }) => {
    test.slow();
    const server = await fake("normal", { hold: true });
    await open(page);
    await fits(page);

    await run(page);
    await expect(platesIn(page, "run")).toHaveCount(5);
    await fits(page);

    server.set(["fallbackMark", "networkCut"]);
    server.release();
    await expect(plateOf(page, 14)).toHaveAttribute("data-st", "fail", { timeout: 20_000 });
    await expect(bannerOf(page)).toContainText("pieces are not translated.");
    await fits(page);
  });
});

test.describe("a low window", () => {
  // A phone on its side, or a desktop window at a zoom of 200 %.
  test.use({ viewport: { width: 740, height: 360 } });

  // MUTATION: no `max-height` block for `.page` in tokens.css -> observed red
  test("the whole page scrolls, and Translate is reached", async ({ page, fake }) => {
    await fake("normal");
    await open(page);
    const box = await boxOf(page).boundingBox();
    expect(box?.height ?? 0).toBeGreaterThanOrEqual(160);
    await type(page, SHORT);
    await goOf(page).scrollIntoViewIfNeeded();
    await expect(goOf(page)).toBeInViewport({ ratio: 1 });
    await goOf(page).click();
    await expect(resultOf(page)).toHaveText(SHORT.toUpperCase());
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width).toBeLessThanOrEqual(740);
  });

  // MUTATION: the toast keeps `position: absolute` in the `max-height` block -> observed red
  // MUTATION: no sticky `.toasts` in the `max-height` block (fix round 2) -> observed red
  test("a toast is in view also at the top of a long page", async ({ page, fake }) => {
    await fake("normal");
    await open(page);
    await paste(page, TEXT);
    await expect(page.locator("[data-row]")).toHaveCount(24);
    await page.evaluate(() => window.scrollTo(0, 0));
    // Two dropped files: the first opens, and a toast says so.
    await page.evaluate(() => {
      const dataTransfer = new DataTransfer();
      dataTransfer.items.add(new File(["The text of the file."], "first.txt"));
      dataTransfer.items.add(new File(["Another file."], "second.txt"));
      for (const type of ["dragover", "drop"]) {
        const event = new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer });
        document.querySelector("header")?.dispatchEvent(event);
      }
    });
    const toast = page.locator(".toast");
    await expect(toast).toHaveCount(1);
    // The end of the body is below the window: a toast at that end would be out of view.
    const below = await page.evaluate(
      () => (document.querySelector(".body")?.getBoundingClientRect().bottom ?? 0) - innerHeight,
    );
    expect(below).toBeGreaterThan(100);
    await expect(toast).toBeInViewport({ ratio: 1 });
  });

  // MUTATION: the toast is `position: fixed` in the `max-height` block (the fix of round 1) -> observed red
  test("a toast does not cover Translate at the end of the page", async ({ page, fake }) => {
    await translateIsFreeUnderToast(page, fake);
  });
});

test.describe("a low narrow window", () => {
  test.use({ viewport: { width: 375, height: 500 } });

  // MUTATION: the toast is `position: fixed` in the `max-height` block (the fix of round 1) -> observed red
  test("a toast does not cover Translate at the end of the page", async ({ page, fake }) => {
    await translateIsFreeUnderToast(page, fake);
  });
});

/** A failure toast stays until it is closed: at the end of the page, Translate is still free. */
async function translateIsFreeUnderToast(
  page: Page,
  fake: (scenario: Scenario) => Promise<Fake>,
): Promise<void> {
  await fake("normal");
  await open(page);
  await paste(page, TEXT);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  // Two dropped files: the first opens, and a toast that stays says so.
  await page.evaluate(() => {
    const dataTransfer = new DataTransfer();
    dataTransfer.items.add(new File(["The text of the file."], "first.txt"));
    dataTransfer.items.add(new File(["Another file."], "second.txt"));
    for (const type of ["dragover", "drop"]) {
      const event = new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer });
      document.querySelector("header")?.dispatchEvent(event);
    }
  });
  const toast = page.locator(".toast");
  await expect(toast).toHaveCount(1);
  await expect(toast.getByRole("button", { name: "Close the message" })).toHaveCount(1);
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await expect(goOf(page)).toBeInViewport({ ratio: 1 });
  await expect(toast).toBeInViewport({ ratio: 1 });
  const hit = await goOf(page).evaluate((button) => {
    const box = button.getBoundingClientRect();
    const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
    return top !== null && button.contains(top);
  });
  expect(hit).toBe(true);
}

// MUTATION: no `dir="auto"` on the text box -> observed red
test("right to left", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await type(page, "يفتح الجسر في الساعة الثامنة.");
  await expect(boxOf(page)).toHaveCSS("direction", "rtl");
});
