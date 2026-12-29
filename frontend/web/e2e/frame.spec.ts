import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import type { Page } from "@playwright/test";
import { DOUBLE_CLICK_MS } from "../src/ui/timing";
import {
  boxOf,
  buttonOf,
  expect,
  goOf,
  isPhone,
  keptBy,
  longText,
  open,
  openPage,
  openPanel,
  PIECES,
  panelButtonOf,
  panelOf,
  paste,
  platesIn,
  QUIET_MS,
  resultOf,
  run,
  TEST_ERROR,
  test,
  translate,
  type,
} from "./fixtures";

const SIXTY = "The bridge opens at eight, and the first boat waits already.";

const themeOf = (page: Page) => page.locator("html");

// MUTATION: the figures say "not measured" before a run -> observed red
test("the empty page", async ({ page, fake }) => {
  await fake("normal");
  await openPage(page);

  const header = page.getByRole("banner");
  await expect(header.getByRole("heading", { name: "LTBridge" })).toBeVisible();
  await expect(buttonOf(page, "Text")).toHaveAttribute("aria-pressed", "true");
  await expect(buttonOf(page, "HTML")).toHaveAttribute("aria-pressed", "false");
  await expect(buttonOf(page, "Active model: fake-model")).toBeVisible();
  await expect(buttonOf(page, "Light or dark theme")).toBeVisible();
  await expect(buttonOf(page, "Details and recent translations")).toBeVisible();
  // A phone has no room for the name of the model in this row, and no keys.
  await expect(header.getByText("fake-model")).toBeVisible({ visible: !isPhone(page) });
  await expect(buttonOf(page, "Keyboard shortcuts")).toBeVisible({ visible: !isPhone(page) });

  await expect(buttonOf(page, "Source language: Detect language")).toBeVisible();
  await expect(buttonOf(page, "Target language: English")).toBeVisible();
  await expect(buttonOf(page, "Swap languages")).toBeVisible();

  await expect(page.locator("[data-seg]")).toHaveCount(1);
  await expect(page.locator('[data-seg="0"]')).toHaveAttribute("data-st", "wait");
  await expect(boxOf(page)).toHaveAttribute(
    "placeholder",
    "Type or paste a text of any length, or drop a file here",
  );
  for (const name of ["Try a short text", "Try a long text", "Open a file"]) {
    await expect(buttonOf(page, name)).toBeVisible();
  }

  await expect(page.getByTestId("figure-chars")).toHaveText("0");
  for (const name of ["time", "tokens", "speed", "cost"]) {
    await expect(page.getByTestId(`figure-${name}`)).toHaveText("not reported");
  }
  await expect(page.getByTestId("go")).toHaveText("Translate");
  await expect(page.getByTestId("go")).toBeDisabled();
  await expect(page.getByTestId("topline")).toHaveCount(0);

  const { scroll, client } = await themeOf(page).evaluate((html) => ({
    scroll: html.scrollWidth,
    client: html.clientWidth,
  }));
  expect(scroll).toBeLessThanOrEqual(client);
});

test("the header is one row from 360 px on", async ({ page, fake }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await fake("normal");
  await openPage(page);
  await page.evaluate(() => document.fonts.ready);
  expect((await page.getByRole("banner").boundingBox())?.height).toBeLessThan(80);
});

test("a short text", async ({ page, fake }) => {
  const server = await fake("normal");
  await openPage(page);
  expect(SIXTY).toHaveLength(60);
  await translate(page, SIXTY);

  await expect(resultOf(page)).toHaveText(SIXTY.toUpperCase());
  await expect(resultOf(page)).toHaveAttribute("lang", "en");
  await expect(resultOf(page)).toHaveAttribute("dir", "auto");
  await expect(page.locator('[data-seg="0"]')).toHaveAttribute("data-st", "ok");
  await expect(page.getByTestId("figure-chars")).toHaveText("60");
  await expect(page.getByTestId("figure-time")).toHaveText(/\d s$/);
  await expect(page.getByTestId("figure-tokens")).toHaveText("30 total 15 in 15 out");
  // MUTATION: the speed has no unit ("per second") -> observed red
  const speed = page.getByTestId("figure-speed");
  await expect(speed).toHaveText(/^[\d,]+ tok\/s$/);
  await expect(speed).toHaveAccessibleDescription("Output tokens per second, over the whole run");
  await expect(page.locator('.fig div:has(> [data-testid="figure-speed"])')).toHaveAttribute(
    "title",
    "Output tokens per second, over the whole run",
  );
  await expect(page.getByTestId("copy")).toBeVisible();
  await expect(page.getByTestId("download")).toBeVisible();
  expect(server.log.filter((request) => request.path === "/translate_plan")).toEqual([]);
});

// MUTATION: the figure has no cached part -> observed red
test("the tokens figure shows the cached input tokens", async ({ page, fake }) => {
  await fake("normal", { cachedTokens: 12 });
  await openPage(page);
  await translate(page, SIXTY);
  const tokens = page.getByTestId("figure-tokens");
  await expect(tokens).toHaveText("30 total 15 in (12 cached) 15 out");
  await expect(tokens).toHaveAccessibleDescription(
    "Input and output tokens of the engine for this text. " +
      "Cached input tokens show when the engine reports them",
  );
});

test("the tokens figure shows no cached part for 0 cached tokens", async ({ page, fake }) => {
  await fake("normal", { cachedTokens: 0 });
  await openPage(page);
  await translate(page, SIXTY);
  await expect(page.getByTestId("figure-tokens")).toHaveText("30 total 15 in 15 out");
});

test("copy and download give the result", async ({ page, context, fake }) => {
  await fake("normal");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await openPage(page);
  await translate(page, SIXTY);

  await page.getByTestId("copy").click();
  await expect(page.getByText("Copied", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(SIXTY.toUpperCase());

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByTestId("download").click(),
  ]);
  expect(download.suggestedFilename()).toBe("translation.en.txt");
  expect(await readFile(await download.path(), "utf8")).toBe(SIXTY.toUpperCase());
});

const paneOf = (page: Page, name: "Source" | "Translation") =>
  page.getByRole("region", { name, exact: true });

// MUTATION: `.pane .short` without `flex: 1` -> observed red
test("the buttons of the translation are under it, on the line of the source buttons", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await openPage(page);
  await expect(buttonOf(page, "Copy translation")).toHaveCount(0);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();
  for (const name of ["Copy translation", "Download"]) {
    await expect(paneOf(page, "Translation").getByRole("button", { name })).toBeVisible();
    await expect(page.getByRole("contentinfo").getByRole("button", { name })).toHaveCount(0);
  }
  if (isPhone(page)) return;
  const topOf = async (name: string) => (await buttonOf(page, name).boundingBox())?.y ?? Number.NaN;
  const top = await topOf("Copy text");
  for (const name of ["Copy translation", "Download"]) {
    expect(Math.abs((await topOf(name)) - top), name).toBeLessThanOrEqual(1);
  }
});

// MUTATION: no "pointerdown" listener in useSelectedPane -> observed red
test("the pane that the user works in is selected", async ({ page, fake }) => {
  await fake("normal");
  await openPage(page);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();
  const source = paneOf(page, "Source");
  const translation = paneOf(page, "Translation");

  await boxOf(page).click();
  await expect(source).toHaveAttribute("data-selected", "true");
  await expect(translation).not.toHaveAttribute("data-selected");
  await resultOf(page).click();
  await expect(translation).toHaveAttribute("data-selected", "true");
  await expect(source).not.toHaveAttribute("data-selected");
  await page.getByRole("banner").click({ position: { x: 1, y: 1 } });
  await expect(source).not.toHaveAttribute("data-selected");
  await expect(translation).not.toHaveAttribute("data-selected");
  // The keyboard selects a pane too.
  await boxOf(page).focus();
  await expect(source).toHaveAttribute("data-selected", "true");
  await goOf(page).focus();
  await expect(source).not.toHaveAttribute("data-selected");
});

// MUTATION: no `forced-colors` rules in tokens.css -> observed red
test("with forced colours the focus and the selected pane are still seen", async ({
  page,
  fake,
}) => {
  await page.emulateMedia({ forcedColors: "active" });
  await fake("normal");
  await openPage(page);
  await boxOf(page).focus();
  await expect(paneOf(page, "Source")).toHaveAttribute("data-selected", "true");
  await expect(boxOf(page)).toHaveCSS("outline-style", "solid");
  // The outer edge: the browser gives all frames one colour, but not the selected one.
  const edgeOf = (name: "Source" | "Translation") =>
    paneOf(page, name).evaluate((pane) => {
      const { borderTopColor, borderBottomColor } = getComputedStyle(pane);
      return [borderTopColor, borderBottomColor];
    });
  const [selected, other] = [await edgeOf("Source"), await edgeOf("Translation")];
  expect(selected[0]).not.toBe(other[0]);
  expect(selected[1]).not.toBe(other[1]);
});

// MUTATION: a gap of 8 px between the panes -> observed red
test("the two panes have one common line", async ({ page, fake }) => {
  await fake("normal");
  await openPage(page);
  const source = await paneOf(page, "Source").boundingBox();
  const translation = await paneOf(page, "Translation").boundingBox();
  if (!source || !translation) throw new Error("No panes");
  const apart = isPhone(page)
    ? translation.y - (source.y + source.height)
    : translation.x - (source.x + source.width);
  expect(Math.abs(apart)).toBeLessThanOrEqual(1);
});

// MUTATION: `.tools` without its columns -> observed red
test("in the piece view the buttons of the translation are above the answers", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  await run(page);
  await expect(platesIn(page, "ok")).toHaveCount(24);
  const button = await buttonOf(page, "Copy translation").boundingBox();
  const edit = await buttonOf(page, "Edit text").boundingBox();
  if (!button || !edit) throw new Error("No buttons");
  if (isPhone(page)) {
    expect(button.y).toBeGreaterThanOrEqual(edit.y);
    return;
  }
  const text = await page.locator('[data-out="0"] p').boundingBox();
  expect(Math.abs(button.x - (text?.x ?? Number.NaN))).toBeLessThanOrEqual(1);
  expect(Math.abs(button.y - edit.y)).toBeLessThanOrEqual(1);
});

// MUTATION: `.tools` without `align-items: start` -> observed red
test("the buttons of the translation keep their height when the source buttons wrap", async ({
  page,
  fake,
}) => {
  test.skip(isPhone(page), "one column has one row of buttons");
  await page.setViewportSize({ width: 1280, height: 800 });
  await fake("normal");
  await open(page);
  await run(page);
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect(panelOf(page)).toBeVisible();
  const boxOfButton = async (name: string) => {
    const box = await buttonOf(page, name).boundingBox();
    if (!box) throw new Error(`No button ${name}`);
    return box;
  };
  const edit = await boxOfButton("Edit text");
  // Without a second line the test proves nothing.
  expect((await boxOfButton("Clear text")).y).toBeGreaterThanOrEqual(edit.y + edit.height);
  for (const name of ["Copy translation", "Download"]) {
    const { height } = await boxOfButton(name);
    expect(Math.abs(height - edit.height), name).toBeLessThanOrEqual(1);
  }
});

// MUTATION: an <input> in the place of the <textarea> in `toClipboard` -> observed red
test("copy without navigator.clipboard keeps the line breaks", async ({ page, fake }) => {
  await page.addInitScript(() => {
    Object.defineProperty(Navigator.prototype, "clipboard", { get: () => undefined });
  });
  await fake("normal");
  await openPage(page);
  expect(await page.evaluate(() => navigator.clipboard)).toBe(undefined);
  await translate(page, "One line.\nTwo lines.\n\n  Three.");
  const result = "ONE LINE.\nTWO LINES.\n\n  THREE.";
  await expect(resultOf(page)).toHaveText(result, { useInnerText: true });

  await page.getByTestId("copy").click();
  await expect(page.getByText("Copied", { exact: true })).toBeVisible();
  await expect(page.getByTestId("copy")).toBeFocused();
  await boxOf(page).fill("");
  await page.keyboard.press("Control+V");
  await expect(boxOf(page)).toHaveValue(result);
});

// MUTATION: no `draft.flush()` in `hasResult` -> observed red
// MUTATION: `hasResult` says nothing when the change has ended the run -> observed red
test("copy after a change gives no old result", async ({ page, context, fake }) => {
  await fake("normal");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await openPage(page);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();
  await page.evaluate(() => navigator.clipboard.writeText("from before"));

  // The change and the click are in one step, so the page did not read the box yet.
  await page.evaluate(() => {
    const box = document.querySelector("textarea");
    if (box) box.value = "Another text";
    box?.dispatchEvent(new InputEvent("input", { bubbles: true }));
    document.querySelector<HTMLElement>('[data-testid="copy"]')?.click();
  });
  await expect(resultOf(page)).toHaveCount(0);
  await expect(page.getByText("Copied", { exact: true })).toHaveCount(0);
  await expect(page.locator(".toast")).toContainText(
    "There is no translation of the changed text.",
  );
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("from before");
});

// MUTATION: download says "Saved" -> observed red
test("a download after a change gives no old result, a download says that it started", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await openPage(page);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByTestId("download").click(),
  ]);
  expect(download.suggestedFilename()).toBe("translation.en.txt");
  await expect(page.locator(".toast")).toHaveText("The download started");

  let downloads = 0;
  page.on("download", () => downloads++);
  await page.evaluate(() => {
    const box = document.querySelector("textarea");
    if (box) box.value = "Another text";
    box?.dispatchEvent(new InputEvent("input", { bubbles: true }));
    document.querySelector<HTMLElement>('[data-testid="download"]')?.click();
  });
  await expect(page.locator(".toast")).toContainText(
    "There is no translation of the changed text.",
  );
  expect(downloads).toBe(0);
});

// MUTATION: no `draft.flush()` in `go` -> observed red
test("type and translate at once", async ({ page, fake }) => {
  const server = await fake("normal");
  await openPage(page);
  await type(page, "One. ");
  await expect(page.getByTestId("go")).toBeEnabled();
  // Longer than one step of the page, so the text below is the only one that waits.
  await page.waitForTimeout(300);
  await translate(page, SIXTY);

  await expect(resultOf(page)).toBeVisible();
  const sent = server.log.filter((request) => request.path === "/translate");
  expect(sent.map((request) => JSON.parse(request.body).q)).toEqual([
    await boxOf(page).inputValue(),
  ]);
  expect(await boxOf(page).inputValue()).toBe(`One. ${SIXTY}`);
});

test("the samples fill the text box", async ({ page, fake }) => {
  await fake("normal");
  await openPage(page);
  await buttonOf(page, "Try a short text").click();
  await expect(boxOf(page)).toHaveValue(/^The old bridge opens at eight/);
  await expect(boxOf(page)).toBeFocused();
  await expect(buttonOf(page, "Try a short text")).toHaveCount(0);
  await expect(page.getByTestId("go")).toBeEnabled();
});

// MUTATION: a sample does not change the languages -> observed red
test("a sample is translated from English into another language", async ({ page, fake }) => {
  const server = await fake("normal");
  await openPage(page);
  await buttonOf(page, "Try a short text").click();
  await expect(buttonOf(page, "Source language: English")).toBeVisible();
  // This server has no German.
  await expect(buttonOf(page, "Target language: Russian")).toBeVisible();
  await page.getByTestId("go").click();
  await expect(resultOf(page)).toBeVisible();
  expect(JSON.parse(server.log.at(-1)?.body ?? "")).toMatchObject({ source: "en", target: "ru" });

  // A target that fits stays.
  await buttonOf(page, "Target language: Russian").click();
  await page.getByRole("option", { name: "Estonian" }).click();
  await boxOf(page).fill("");
  await buttonOf(page, "Try a long text").click();
  await expect(buttonOf(page, "Source language: English")).toBeVisible();
  await expect(buttonOf(page, "Target language: Estonian")).toBeVisible();
});

// MUTATION: the figures say "measuring" while a run waits for its first answer -> observed red
test("a figure without data says not reported also during a run", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await openPage(page);
  await type(page, SIXTY);
  await goOf(page).click();
  await expect(goOf(page)).toHaveText("Cancel");
  for (const name of ["tokens", "speed", "cost"]) {
    await expect(page.getByTestId(`figure-${name}`)).toHaveText("not reported");
  }
  server.release();
  await expect(resultOf(page)).toBeVisible();
});

// MUTATION: the Footer shows the Cost figure without the word "estimate" -> observed red
test("the cost figure of a server with a price", async ({ page, fake }) => {
  await fake("normal", { price: true });
  await openPage(page);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();
  // 15 tokens in and 15 out at 150 and 600 nano-units: 11,250 nano-units.
  const cost = page.getByTestId("figure-cost");
  await expect(cost).toHaveText("0.00001125 USD estimate, price of 2026-09-10");
  await expect(cost).toHaveAccessibleDescription(/not a bill/);
});

test("the cost figure of cache hits is 0 with no currency", async ({ page, fake }) => {
  await fake("cacheHits", { price: true });
  await openPage(page);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();
  await expect(page.getByTestId("figure-cost")).toHaveText("0 estimate, price of 2026-09-10");
});

test("figures without data say not reported", async ({ page, fake }) => {
  await fake("cacheHits");
  await openPage(page);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();
  await expect(page.locator('[data-seg="0"]')).toHaveAttribute("data-st", "cache");
  await expect(page.getByTestId("figure-tokens")).toHaveText("not reported");
  await expect(page.getByTestId("figure-speed")).toHaveText("not reported");
  await expect(page.getByTestId("figure-cost")).toHaveText("not reported");
});

test("html answers are shown as text", async ({ page, fake }) => {
  const server = await fake("normal");
  await openPage(page);
  await buttonOf(page, "HTML").click();
  await expect(buttonOf(page, "HTML")).toHaveAttribute("aria-pressed", "true");
  await translate(page, "<b>x</b> y");

  // The fake keeps each tag as it is.
  await expect(resultOf(page)).toHaveText("<b>X</b> Y");
  await expect(resultOf(page).locator("b")).toHaveCount(0);
  expect(JSON.parse(server.log.at(-1)?.body ?? "").format).toBe("html");
});

test("an answer without a translation is not shown as a success", async ({ page, fake }) => {
  const server = await fake("unchanged");
  await openPage(page);
  await translate(page, SIXTY);
  await expect(page.locator('[data-seg="0"]')).toHaveAttribute("data-st", "mark");
  await expect(page.getByText("It is possibly not translated")).toBeVisible();

  server.set("normal");
  await buttonOf(page, "Retry").click();
  await expect(resultOf(page)).toHaveText(SIXTY.toUpperCase());
  await expect(page.getByText("It is possibly not translated")).toHaveCount(0);
});

// MUTATION: <Banner /> after the result text -> observed red
// MUTATION: `.note` without `position: sticky` -> observed red
// MUTATION: <Banner /> at the top of the translation pane -> observed red on the phone
test("the message of an answer without a translation stays in view", async ({ page, fake }) => {
  // A small phone shows only a part of the first pane.
  if (isPhone(page)) await page.setViewportSize({ width: 360, height: 640 });
  const server = await fake("unchanged");
  await openPage(page);
  // As long as a text can be that the page sends whole: about 3,900 characters.
  const text = longText(15);
  await translate(page, text);
  await expect(resultOf(page)).toHaveText(text, { useInnerText: true });
  expect(server.log.filter((request) => request.path === "/translate")).toHaveLength(1);

  const message = page.getByTestId("banner");
  await expect(message).toContainText("It is possibly not translated");
  await expect(message).toBeInViewport({ ratio: 1 });
  await expect(buttonOf(page, "Retry")).toBeInViewport({ ratio: 1 });

  // Also for a user who reads the text to its end.
  const main = page.getByRole("main");
  expect(await main.evaluate((box) => box.scrollHeight - box.clientHeight)).toBeGreaterThan(1000);
  await main.evaluate((box) => box.scrollTo(0, box.scrollHeight));
  await expect(message).toBeInViewport({ ratio: 1 });
  await expect(buttonOf(page, "Retry")).toBeInViewport({ ratio: 1 });
});

// MUTATION: `.write` without `isolation: isolate` -> observed red
test("a selected pane does not cover the message above it", async ({ page, fake }) => {
  if (isPhone(page)) await page.setViewportSize({ width: 360, height: 640 });
  await fake("unchanged");
  await openPage(page);
  await translate(page, longText(15));
  const retry = buttonOf(page, "Retry");
  await expect(retry).toBeVisible();
  await resultOf(page).click();
  await expect(paneOf(page, "Translation")).toHaveAttribute("data-selected", "true");
  await page.getByRole("main").evaluate((box) => box.scrollTo(0, box.scrollHeight));
  const onTop = await retry.evaluate((button) => {
    const { left, top, width, height } = button.getBoundingClientRect();
    return button.contains(document.elementFromPoint(left + width / 2, top + height / 2));
  });
  expect(onTop).toBe(true);
});

// MUTATION: the note shows the reason when one piece is bad -> observed red
test("the reason of one piece is not said about a long text", async ({ page, fake }) => {
  // Only the 7th piece gets a mark: the next one would be the 18th.
  const server = await fake("fallbackMark");
  await openPage(page);
  await translate(page, longText(17));
  const message = page.getByTestId("banner");
  await expect(message).toContainText("1 piece is not translated.");
  await expect(message).not.toContainText("source text kept");
  expect(server.log.filter((request) => request.path === "/translate")).toHaveLength(17);
});

// MUTATION: the result is shown when no piece has an answer -> observed red
test("no answer is not shown as a translation", async ({ page, fake }) => {
  const server = await fake("normal");
  await openPage(page);
  server.set("down503");
  await translate(page, SIXTY);
  // The page tries some times before it gives up.
  await expect(page.getByTestId("banner")).toContainText("No answer from the server", {
    timeout: 20_000,
  });
  await expect(page.locator('[data-seg="0"]')).toHaveAttribute("data-st", "fail");
  await expect(page.getByText("There is no translation.")).toBeVisible();
  await expect(resultOf(page)).toHaveCount(0);
  await expect(page.getByTestId("copy")).toHaveCount(0);
});

// MUTATION: `oneClick` calls `act` for each click -> observed red
test("a double click on the main button is one click", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await openPage(page);
  await type(page, SIXTY);
  const button = page.getByTestId("go");
  await button.dblclick();
  // The second click has reached the page when `dblclick` returns.
  await expect(button).toHaveText("Cancel");
  await page.waitForTimeout(QUIET_MS);
  await expect(button).toHaveText("Cancel");
  expect(server.log.filter((request) => request.path === "/translate")).toHaveLength(1);

  // The other way round: the second click on Cancel does not start the run again.
  await button.dblclick();
  await expect(button).toHaveText("Continue, 1 left");
  await page.waitForTimeout(QUIET_MS);
  await expect(button).toHaveText("Continue, 1 left");

  await button.click();
  server.release();
  await expect(resultOf(page)).toHaveText(SIXTY.toUpperCase());
});

// MUTATION: the button does not look at the end of the run -> observed red
// MUTATION: the button does not look for a new text -> observed red
test("a click on Cancel that comes too late does not translate again", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await openPage(page);
  await translate(page, SIXTY);
  const button = page.getByTestId("go");
  await expect(button).toHaveText("Cancel");
  await button.evaluate((element: HTMLElement) => {
    const observer = new MutationObserver(() => {
      observer.disconnect();
      element.click();
    });
    observer.observe(element, { childList: true, characterData: true, subtree: true });
  });
  server.release();
  await expect(resultOf(page)).toHaveText(SIXTY.toUpperCase());
  const sent = () => server.log.filter((request) => request.path === "/translate").length;
  // The next click is no double click, but the run just ended.
  await page.waitForTimeout(DOUBLE_CLICK_MS + 100);
  expect(sent()).toBe(1);

  // A new text can start at once.
  await type(page, "!");
  await button.click();
  await expect.poll(sent).toBe(2);
  server.release();
  await expect(resultOf(page)).toHaveText(`${SIXTY.toUpperCase()}!`);
});

test("cancel and continue", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await openPage(page);
  await translate(page, SIXTY);
  await expect(page.getByTestId("go")).toHaveText("Cancel");
  await expect(page.locator('[data-seg="0"]')).toHaveAttribute("data-st", "run");

  // Esc closes an open window first.
  await buttonOf(page, "Active model: fake-model").click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByTestId("go")).toHaveText("Cancel");

  await page.keyboard.press("Escape");
  await expect(page.getByTestId("go")).toHaveText("Continue, 1 left");
  await page.getByTestId("go").click();
  await expect(page.getByTestId("go")).toHaveText("Cancel");
  server.release();
  await expect(resultOf(page)).toHaveText(SIXTY.toUpperCase());
});

// MUTATION: the button says "Translate" in the phase `need-key` -> observed red
test("a run that needs a key can continue", async ({ page, fake }) => {
  const server = await fake("key403");
  await openPage(page);
  await translate(page, SIXTY);
  const button = page.getByTestId("go");
  await expect(button).toHaveText("Continue, 1 left");
  server.set("normal");
  await button.click();
  await expect(resultOf(page)).toHaveText(SIXTY.toUpperCase());
});

// MUTATION: `onKey` does not look at `event.repeat` -> observed red
test("a key that is held down acts one time", async ({ page, fake }) => {
  await page.addInitScript(() => {
    localStorage.setItem("ltbridge.langs.v1", JSON.stringify({ source: "ru", target: "en" }));
  });
  const server = await fake("normal");
  await openPage(page);
  await type(page, SIXTY);
  await page.keyboard.down("Control");
  await page.keyboard.down("Enter");
  await expect(resultOf(page)).toBeVisible();
  // Playwright sends the second `down` of a key with `repeat`.
  await page.keyboard.down("Enter");
  await page.waitForTimeout(QUIET_MS);
  await page.keyboard.up("Enter");
  expect(server.log.filter((request) => request.path === "/translate")).toHaveLength(1);
  expect(await boxOf(page).inputValue()).toBe(SIXTY);

  await page.keyboard.down("Shift");
  await page.keyboard.down("S");
  await expect(buttonOf(page, "Source language: English")).toBeVisible();
  await page.keyboard.down("S");
  await page.waitForTimeout(QUIET_MS);
  await expect(buttonOf(page, "Source language: English")).toBeVisible();
  await page.keyboard.up("S");
  await page.keyboard.up("Shift");
  await page.keyboard.up("Control");
});

test("languages", async ({ page, fake }) => {
  await fake("normal");
  await openPage(page);
  await expect(buttonOf(page, "Swap languages")).toBeDisabled();

  await buttonOf(page, "Source language: Detect language").click();
  const search = page.getByRole("combobox", { name: "Search languages" });
  const options = page.getByRole("listbox").getByRole("option");
  await expect(options).toHaveText([
    "Detect language",
    "English",
    "Russian",
    "Estonian",
    "Chinese",
    "Arabic",
  ]);
  await expect(options.first()).toHaveAttribute("aria-selected", "true");
  await search.fill("no such");
  await expect(options).toHaveCount(0);
  await expect(page.getByText("No such language.")).toBeVisible();
  await search.fill("RUS");
  await expect(options).toHaveText(["Russian"]);
  await options.first().click();
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await expect(buttonOf(page, "Source language: Russian")).toBeFocused();

  await buttonOf(page, "Swap languages").click();
  await expect(buttonOf(page, "Source language: English")).toBeVisible();
  await page.keyboard.press("Control+Shift+S");
  await expect(buttonOf(page, "Source language: Russian")).toBeVisible();

  // The list works with the keys, and it has no "Detect language" for the target.
  await buttonOf(page, "Target language: English").click();
  await search.fill("");
  await expect(options).toHaveCount(5);
  await search.press("ArrowDown");
  await search.press("ArrowDown");
  await search.press("Enter");
  await expect(buttonOf(page, "Target language: Estonian")).toBeVisible();
});

// MUTATION: the swap button looks only for a detected language -> observed red
test("no swap while the detected language is the target", async ({ page, fake }) => {
  await fake("normal");
  await openPage(page);
  await boxOf(page).focus();
  await page.keyboard.insertText(longText(24));
  await expect(buttonOf(page, "Source language: English detected")).toBeVisible();
  await expect(buttonOf(page, "Target language: English")).toBeVisible();
  await expect(buttonOf(page, "Swap languages")).toBeDisabled();
  await page.keyboard.press("Control+Shift+S");
  await expect(buttonOf(page, "Source language: English detected")).toBeVisible();

  await buttonOf(page, "Target language: English").click();
  await page.getByRole("option", { name: "Russian" }).click();
  await expect(buttonOf(page, "Source language: English detected")).toBeVisible();
  await buttonOf(page, "Swap languages").click();
  await expect(buttonOf(page, "Source language: Russian")).toBeVisible();
  await expect(buttonOf(page, "Target language: English")).toBeVisible();
});

// MUTATION: swapSides does not show the text of the controller in the box -> observed red
test("the swap button makes the finished translation the source text", async ({ page, fake }) => {
  const server = await fake("normal");
  await open(page);
  await expect(buttonOf(page, "Swap languages")).toBeDisabled();
  await translate(page, "Please close the gate.");
  await expect(resultOf(page)).toHaveText("PLEASE CLOSE THE GATE.");
  // The answer to a short text gives the detected language.
  await expect(buttonOf(page, "Source language: English detected")).toBeVisible();

  const swap = buttonOf(page, "Swap languages and texts");
  await expect(swap).toHaveAttribute("title", "Swap languages and texts");
  await swap.click();
  await expect(boxOf(page)).toHaveValue("PLEASE CLOSE THE GATE.");
  await expect(resultOf(page)).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Translation", exact: true })).toHaveText(
    "The translation appears here, piece by piece.",
  );
  await expect(buttonOf(page, "Source language: Russian")).toBeVisible();
  await expect(buttonOf(page, "Target language: English")).toBeVisible();
  await expect(buttonOf(page, "Swap languages")).toBeFocused();
  await expect(page.locator(".toast")).toHaveText("The translation is now the source text");
  await page.waitForTimeout(QUIET_MS);
  expect(server.log.filter((request) => request.path === "/translate")).toHaveLength(1);

  // The key does the same as the button.
  await goOf(page).click();
  await expect(resultOf(page)).toHaveText("PLEASE CLOSE THE GATE.");
  await boxOf(page).fill("Open it.");
  await page.keyboard.press("Control+Enter");
  await expect(resultOf(page)).toHaveText("OPEN IT.");
  await page.keyboard.press("Control+Shift+S");
  await expect(boxOf(page)).toHaveValue("OPEN IT.");
  await expect(buttonOf(page, "Source language: English")).toBeVisible();
});

// MUTATION: `.pop:has(.keys)` has no width of its own -> observed red
// MUTATION: `.keys dd` without `white-space: nowrap`, with the columns of `.kv` -> observed red
test("each shortcut and its keys are on one line", async ({ page, fake }) => {
  test.skip(isPhone(page), "a phone has no button for the shortcuts");
  await fake("normal");
  await openPage(page);
  await page.evaluate(() => document.fonts.ready);
  await buttonOf(page, "Keyboard shortcuts").click();
  const list = page.locator(".pop dl");
  await expect(list.locator("dt").getByText("Swap languages and texts")).toBeVisible();
  // The height of the text itself: a cell of the grid is as high as its row.
  const linesIn = (selector: string) =>
    list.locator(selector).evaluateAll((cells) =>
      cells.map((cell) => {
        const range = document.createRange();
        range.selectNodeContents(cell);
        return { text: cell.textContent, height: range.getBoundingClientRect().height };
      }),
    );
  const cells = await linesIn("dt, dd");
  const one = cells.find(({ text }) => text === "Esc")?.height ?? 0;
  expect(one).toBeGreaterThan(0);
  expect(cells.length).toBeGreaterThan(2);
  for (const { text, height } of cells) {
    expect(Math.abs(height - one), text ?? "").toBeLessThanOrEqual(1);
  }
  await expect(page.locator(".pop")).toBeInViewport({ ratio: 1 });
});

test("the model window", async ({ page, fake }) => {
  await fake("normal");
  await openPage(page);
  await buttonOf(page, "Active model: fake-model").click();
  const dialog = page.getByRole("dialog", { name: "Active model" });
  await expect(dialog.getByRole("definition")).toHaveText([
    "fake-model",
    "8,192 tokens",
    // The server permits 8. Over HTTP/1.1 the page sends at most 5.
    "5 pieces",
  ]);
  await expect(dialog.getByText("The server sets the model.")).toBeVisible();
  await expect(dialog.locator("input")).toHaveCount(0);
});

test("over http/2 the page uses the number of the server", async ({ page, fake }) => {
  await fake("normal", { http: "h2" });
  await openPage(page);
  await buttonOf(page, "Active model: fake-model").click();
  await expect(page.getByRole("definition").last()).toHaveText("8 pieces");
});

test("the panel opens and closes", async ({ page, fake }) => {
  await fake("normal");
  await openPage(page);
  const button = buttonOf(page, "Details and recent translations");
  const panel = page.getByTestId("panel");
  const start = !isPhone(page);
  await expect(button).toHaveAttribute("aria-expanded", String(start));
  await expect(panel).toBeVisible({ visible: start });
  await button.click();
  await expect(button).toHaveAttribute("aria-expanded", String(!start));
  await expect(panel).toBeVisible({ visible: !start });
});

// MUTATION: the light tokens only on :root[data-theme="light"] -> observed red
test("the colours do not need the theme script", async ({ page, fake }) => {
  await fake("normal");
  // A wrong hash in the policy, or a changed file, stops the script in the head.
  await page.route("/", async (route) => {
    const response = await route.fetch();
    const body = (await response.text()).replace(/<script>[^<]*ltbridge\.theme[^<]*<\/script>/, "");
    await route.fulfill({ response, body });
  });
  await openPage(page);
  await expect(themeOf(page)).not.toHaveAttribute("data-theme", /./);
  const colours = () =>
    page.evaluate(() => {
      const style = getComputedStyle(document.body);
      return { bg: style.backgroundColor, ink: style.color };
    });
  for (const [colorScheme, bg, ink] of [
    ["light", "rgb(255, 255, 255)", "rgb(35, 27, 25)"],
    ["dark", "rgb(31, 23, 21)", "rgb(244, 235, 232)"],
  ] as const) {
    await page.emulateMedia({ colorScheme });
    await expect.poll(colours).toEqual({ bg, ink });
  }
});

test.describe("a dark system", () => {
  test.use({ colorScheme: "dark" });

  test("theme: system is the start value, and the choice stays", async ({ page, fake }) => {
    await fake("normal");
    await openPage(page);
    await expect(themeOf(page)).toHaveAttribute("data-theme", "dark");
    // With no choice the page goes with the system.
    await page.emulateMedia({ colorScheme: "light" });
    await expect(themeOf(page)).toHaveAttribute("data-theme", "light");
    await page.emulateMedia({ colorScheme: "dark" });
    await expect(themeOf(page)).toHaveAttribute("data-theme", "dark");

    await buttonOf(page, "Light or dark theme").click();
    await expect(themeOf(page)).toHaveAttribute("data-theme", "light");
    await page.reload();
    await expect(themeOf(page)).toHaveAttribute("data-theme", "light");
  });

  // MUTATION: the choice is only in `localStorage` -> observed red
  test("the choice wins also when the browser keeps nothing", async ({ page, fake }) => {
    await page.addInitScript(() => {
      Object.defineProperty(window, "localStorage", {
        get: () => {
          throw new DOMException("refused", "SecurityError");
        },
      });
    });
    await fake("normal");
    await openPage(page);
    await expect(themeOf(page)).toHaveAttribute("data-theme", "dark");
    await buttonOf(page, "Light or dark theme").click();
    await expect(themeOf(page)).toHaveAttribute("data-theme", "light");
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme });
      // The page gets the event before its next frame.
      await page.evaluate(
        () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
      );
      await expect(themeOf(page)).toHaveAttribute("data-theme", "light");
    }
  });
});

test.describe("a light system", () => {
  test.use({ colorScheme: "light" });

  // MUTATION: the theme is set by main.tsx and not by the script in the head -> observed red
  test("no flash of the wrong theme", async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("ltbridge.theme", "dark"));
    await page.route("**/ui/*.js", (route) => route.abort());
    await page.goto("/");
    await expect(themeOf(page)).toHaveAttribute("data-theme", "dark");
    await expect(page.locator("body")).toHaveCSS("background-color", "rgb(31, 23, 21)");
    await expect(page.locator("#root")).toBeEmpty();
  });
});

// MUTATION: the hash of the text with one more space at its end -> observed red
test("the policy is present and exact", async ({ page, fake }) => {
  await fake("normal");
  await openPage(page);
  const script = page.locator("head script:not([src])");
  await expect(script).toHaveCount(1);
  const text = (await script.textContent()) ?? "";
  const hash = createHash("sha256").update(text).digest("base64");
  await expect(page.locator('meta[http-equiv="Content-Security-Policy"]')).toHaveAttribute(
    "content",
    `default-src 'none'; script-src 'self' 'sha256-${hash}'; style-src 'self'; font-src 'self'; ` +
      "img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'",
  );
});

// MUTATION: main.tsx waits for `openIdbBackend` alone -> observed red
// MUTATION: main.tsx does not attach a store that opens late -> observed red
test("the page starts without a store that does not open, and uses it when it opens", async ({
  page,
  context,
  fake,
}) => {
  // Another page holds the store, and a delete waits for it. So each new `open` waits too.
  const other = await context.newPage();
  await other.goto("/favicon.ico");
  await other.evaluate(
    () =>
      new Promise<void>((done) => {
        const open = indexedDB.open("ltbridge", 1);
        open.onupgradeneeded = () => {
          open.result.createObjectStore("recent", { keyPath: "id" });
        };
        open.onsuccess = () => {
          indexedDB.deleteDatabase("ltbridge").onblocked = () => done();
        };
      }),
  );
  await fake("normal");
  await openPage(page);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();

  // The store opens now, and this page uses it from then on.
  await other.close();
  await openPanel(page);
  await expect(page.getByRole("switch", { name: "Keep recent translations" })).toBeVisible();
  await translate(page, "One more. ");
  await expect(resultOf(page)).toContainText("ONE MORE.");
  await expect.poll(() => keptBy(page)).toBe(1);
});

test("server down at load", async ({ page, fake }) => {
  const server = await fake("down503");
  await openPage(page);
  const line = page.getByTestId("topline");
  await expect(line).toContainText("No answer from the server");
  await type(page, SIXTY);
  await expect(page.getByTestId("figure-chars")).toHaveText("60");

  server.set("normal");
  await line.getByRole("button", { name: "Try again" }).click();
  await expect(line).toHaveCount(0);
  await expect(boxOf(page)).toHaveValue(SIXTY);
  await expect(page.getByTestId("go")).toBeEnabled();
});

test("busy at load", async ({ page, fake }) => {
  await fake("busy429");
  await openPage(page);
  const line = page.getByTestId("topline");
  await expect(line).toHaveText("Waiting for a free place on the server");
  await expect(line).toHaveCount(0, { timeout: 20_000 });
  await expect(buttonOf(page, "Active model: fake-model")).toBeVisible();
});

test("fonts come from the page", async ({ page, fake }) => {
  await fake("normal");
  const fonts: string[] = [];
  page.on("request", (request) => {
    if (request.resourceType() === "font") fonts.push(new URL(request.url()).pathname);
  });
  await openPage(page);
  await page.evaluate(() => document.fonts.ready);
  expect(fonts.length).toBeGreaterThanOrEqual(2);
  for (const path of fonts) expect(path).toMatch(/^\/ui\/[^/]+\.woff2$/);
  const loaded = await page.evaluate(() =>
    [...document.fonts].filter((font) => font.status === "loaded").map((font) => font.family),
  );
  expect(loaded.join()).toContain("Literata Variable");
  expect(loaded.join()).toContain("Golos Text Variable");
});

// MUTATION: no error boundary around App -> observed red
test("after an error the user can copy the text and the result", async ({
  page,
  context,
  fake,
}) => {
  await fake("normal");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await openPage(page);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();
  // A bug in a part of the page: each number that it shows throws.
  await page.evaluate((message) => {
    Number.prototype.toLocaleString = () => {
      throw new Error(message);
    };
  }, TEST_ERROR);
  // The panel shows numbers. On a wide screen it is open, so the first click closes it. The error
  // page can come some time after a click, and then the panel button is gone: click again only
  // when the error page did not come.
  const heading = page.getByRole("heading", { name: "The page stopped because of an error." });
  await expect(async () => {
    if ((await heading.count()) === 0) await panelButtonOf(page).click({ timeout: 1000 });
    await expect(heading).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 10_000 });
  const said = page.getByRole("main").getByRole("status");
  await buttonOf(page, "Copy the text").click();
  await expect(said).toHaveText("The text was copied.");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(SIXTY);
  await buttonOf(page, "Copy the result").click();
  await expect(said).toHaveText("The result was copied.");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(SIXTY.toUpperCase());
});

// MUTATION: the error view says nothing of the pieces that are not translated -> observed red
test("after an error the copy of a stopped run says what is not translated", async ({
  page,
  context,
  fake,
}) => {
  const server = await fake("normal", { hold: true });
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  server.release(2);
  await expect(platesIn(page, "ok")).toHaveCount(2);
  await page.keyboard.press("Escape");
  await expect(goOf(page)).toHaveText("Continue, 22 left");
  await page.evaluate((message) => {
    Number.prototype.toLocaleString = () => {
      throw new Error(message);
    };
  }, TEST_ERROR);
  const heading = page.getByRole("heading", { name: "The page stopped because of an error." });
  // A small screen can show a number first and stop before the click, so the click must not wait.
  for (let click = 0; click < 2 && (await heading.count()) === 0; click++) {
    await page.evaluate(() =>
      document.querySelector<HTMLButtonElement>("[data-panel-button]")?.click(),
    );
  }
  await expect(heading).toBeVisible();
  await buttonOf(page, "Copy the result").click();
  await expect(page.getByRole("main").getByRole("status")).toHaveText(
    "The result was copied. 22 pieces are not translated.",
  );
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  // A piece that is not translated is in the result as its source text.
  expect(copied).toContain(PIECES[23]);
});

/**
 * The box of the brand drawing, and the box of the capital letters of the word beside it: from
 * their top to the baseline. The font gives the baseline: the top of the text area plus its ascent.
 */
const brandBoxesOf = (page: Page) =>
  page.locator("h1.brand").evaluate(async (h1) => {
    await document.fonts.ready;
    const icon = h1.querySelector("svg")?.getBoundingClientRect();
    const word = [...h1.childNodes].find((node) => node.nodeType === Node.TEXT_NODE);
    const context = document.createElement("canvas").getContext("2d");
    if (!icon || !word || !context) throw new Error("No brand");
    const range = document.createRange();
    range.selectNodeContents(word);
    const area = range.getBoundingClientRect();
    context.font = getComputedStyle(h1).font;
    const capitals = (word.textContent ?? "").replace(/[^A-Z]/g, "");
    const metrics = context.measureText(capitals);
    const baseline = area.top + metrics.fontBoundingBoxAscent;
    const top = baseline - metrics.actualBoundingBoxAscent;
    return {
      icon: { height: icon.height, middle: icon.top + icon.height / 2 },
      word: { height: baseline - top, middle: (top + baseline) / 2 },
    };
  });

// MUTATION: the brand icon keeps the box of 24 x 24 (no `.brand .ic` rule) -> observed red
test("the brand drawing and the word have one height and one middle", async ({ page, fake }) => {
  await fake("normal");
  await openPage(page);
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    for (const width of [360, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      const { icon, word } = await brandBoxesOf(page);
      const where = `${colorScheme}, ${width} px`;
      expect(Math.abs(icon.height - word.height), where).toBeLessThanOrEqual(1);
      expect(Math.abs(icon.middle - word.middle), where).toBeLessThanOrEqual(1);
    }
  }
});

/** The top and the height of each button in the row of "Open a file". */
const toolsOf = (page: Page) =>
  page
    .locator("div:has(> [data-open-file])")
    .locator("button")
    .evaluateAll((all) =>
      all.map((button) => {
        const { top, height } = button.getBoundingClientRect();
        return { name: button.textContent, top, height };
      }),
    );

/** One height, and one top in each line. A narrow pane can wrap the row. */
async function expectOneLine(page: Page, where: string) {
  const tools = await toolsOf(page);
  expect(tools.length, where).toBeGreaterThan(1);
  const height = tools[0]?.height ?? 0;
  for (const tool of tools) {
    const line = tools.filter((other) => Math.abs(other.top - tool.top) < height / 2);
    const top = Math.min(...line.map((other) => other.top));
    expect(Math.abs(tool.height - height), `${where}: ${tool.name}`).toBeLessThanOrEqual(1);
    expect(tool.top - top, `${where}: ${tool.name}`).toBeLessThanOrEqual(1);
  }
}

// MUTATION: `.acts` without `display: flex` -> observed red
test("the buttons of the tools row have one top and one height in both views", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  for (const width of [360, 1280]) {
    await page.setViewportSize({ width, height: 800 });
    await expectOneLine(page, `${width} px, the empty writing view`);
  }
  // A paste: after a resize the text box can be inert for a moment (the panel covers it at 360 px).
  await paste(page, SIXTY);
  await expect(buttonOf(page, "Clear text")).toBeEnabled();
  for (const width of [360, 1280]) {
    await page.setViewportSize({ width, height: 800 });
    await expectOneLine(page, `${width} px, the writing view`);
  }
  await run(page);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(buttonOf(page, "Edit text")).toBeVisible();
  for (const width of [360, 1280]) {
    await page.setViewportSize({ width, height: 800 });
    await expectOneLine(page, `${width} px, the piece view`);
  }
  // A wide window has room for all buttons of the source text in one line, also beside the panel.
  await page.setViewportSize({ width: 1380, height: 800 });
  const tops = (await toolsOf(page)).map(({ top }) => top);
  expect(Math.max(...tops) - Math.min(...tops)).toBeLessThanOrEqual(1);
});

/** The buttons under the texts that the toast lies on. */
const underToast = (page: Page) =>
  page.evaluate(() => {
    const over = document.querySelector(".toast")?.getBoundingClientRect();
    if (!over) return ["no toast"];
    return [...document.querySelectorAll(".write .acts button")]
      .filter((button) => {
        const { left, right, top, bottom } = button.getBoundingClientRect();
        return left < over.right && right > over.left && top < over.bottom && bottom > over.top;
      })
      .map((button) => button.textContent);
  });

/** The number of lines that the buttons of the translation take. */
const resultLinesOf = (page: Page) =>
  paneOf(page, "Translation")
    .locator(".acts button")
    .evaluateAll((all) => new Set(all.map((button) => button.getBoundingClientRect().top)).size);

// MUTATION: the toast has `bottom: 78px` in each window -> observed red (two rows)
// MUTATION: the toast goes up for at most two rows -> observed red (three rows)
// MUTATION: the writing view does not remove its variables at its end -> observed red
test("a toast covers no button under the texts, also when the buttons wrap", async ({
  page,
  fake,
}) => {
  test.skip(isPhone(page), "on a phone the page scrolls under the toast: see the tests below");
  await fake("normal");
  await open(page);
  // Without the panel the middle of the window, where the toast is, is the middle of the texts.
  await panelButtonOf(page).click();
  await expect(panelOf(page)).toHaveCount(0);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();
  // A wide toast that stays: a copy of the translation in the same step as a change of the text.
  await page.evaluate(() => {
    const box = document.querySelector("textarea");
    if (box) box.value = "Another text";
    box?.dispatchEvent(new InputEvent("input", { bubbles: true }));
    document.querySelector<HTMLElement>('[data-testid="copy"]')?.click();
  });
  await expect(page.locator(".toast")).toHaveText("There is no translation of the changed text.");

  for (const [rows, width, panel] of [
    [2, 800, false],
    [3, 950, true],
    [1, 1380, false],
  ] as const) {
    await page.setViewportSize({ width, height: 800 });
    if ((await panelOf(page).count()) > 0 !== panel) await panelButtonOf(page).click();
    await expect(panelOf(page)).toHaveCount(panel ? 1 : 0);
    // With another number of rows the test proves nothing.
    await expect.poll(async () => new Set(await toolTopsOf(page)).size).toBe(rows);
    await expect.poll(() => underToast(page), `${rows} rows, ${width} px`).toEqual([]);
    // The buttons of three rows end left of this toast. A wider one would cover the upper row, so
    // the toast must be above it.
    const gap = async () => {
      const box = await page.locator(".toast").boundingBox();
      return Math.min(...(await toolTopsOf(page))) - ((box?.y ?? 0) + (box?.height ?? 0));
    };
    await expect.poll(gap, `${rows} rows, ${width} px`).toBeGreaterThanOrEqual(0);
  }

  // The heights belong to the writing view.
  const heights = () =>
    page.evaluate(() =>
      ["--tools-h", "--tools-last-h"].map((name) =>
        document.documentElement.style.getPropertyValue(name),
      ),
    );
  await expect.poll(heights).toEqual(["40px", "0px"]);
  await paste(page, longText(24));
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect.poll(heights).toEqual(["", ""]);
});

for (const width of [375, 360]) {
  // MUTATION: the toast has `bottom: 78px` in the phone layout -> observed red
  test(`on a phone of ${width} px a toast covers no button of the translation`, async ({
    page,
    context,
    fake,
  }) => {
    test.skip(!isPhone(page), "the layout of a phone");
    await page.setViewportSize({ width, height: 800 });
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    await fake("normal");
    await open(page);
    await translate(page, SIXTY);
    await expect(resultOf(page)).toBeVisible();
    // With one line of buttons the test proves nothing.
    await expect.poll(() => resultLinesOf(page)).toBe(2);
    await page.getByRole("main").evaluate((main) => main.scrollTo(0, main.scrollHeight));
    await expect(page.getByTestId("download")).toBeInViewport({ ratio: 1 });
    await page.getByTestId("copy").click();
    await expect(page.locator(".toast")).toHaveText("Copied");
    expect(await underToast(page)).toEqual([]);
  });
}

// MUTATION: the phone layout uses `--tools-h`, the higher one of the two rows -> observed red
test("guard: on a phone the toast does not go up when only the source buttons wrap", async ({
  page,
  context,
  fake,
}) => {
  test.skip(!isPhone(page), "the layout of a phone");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await fake("normal");
  await open(page);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();
  await expect.poll(async () => new Set(await toolTopsOf(page)).size).toBe(2);
  await expect.poll(() => resultLinesOf(page)).toBe(1);
  await buttonOf(page, "Copy text").click();
  await expect(page.locator(".toast")).toHaveText("Text copied");
  await expect(page.locator(".toast")).toHaveCSS("bottom", "78px");
});

/**
 * The bottom of the frame of an element: its border box, and its outline when the outline is outside
 * of it. The text box has no border and no shadow. The frame of its pane is the sign of the focus.
 */
const frameBottomOf = (page: Page, selector: string) =>
  page.locator(selector).evaluate((element) => {
    const style = getComputedStyle(element);
    const outside =
      style.outlineStyle === "none"
        ? 0
        : Number.parseFloat(style.outlineWidth) + Number.parseFloat(style.outlineOffset);
    return {
      bottom: element.getBoundingClientRect().bottom + Math.max(0, outside),
      shadow: style.boxShadow,
    };
  });

/** The top of each button in the row of "Open a file". */
const toolTopsOf = (page: Page) =>
  page
    .locator("div:has(> [data-open-file])")
    .locator("button")
    .evaluateAll((all) => all.map((button) => button.getBoundingClientRect().top));

/** Between a frame and the buttons under it there is a gap that the eye sees. */
const MIN_GAP_PX = 4;

// MUTATION: the source pane has no gap between the text box and its buttons -> observed red
test("the frame of the text box ends above the buttons under it", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  // At 360 px an open panel lies over the text box, and the text box cannot have the focus.
  if ((await panelOf(page).count()) > 0) await panelButtonOf(page).click();
  await expect(panelOf(page)).toHaveCount(0);
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    for (const width of [360, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      for (const text of ["", "x ".repeat(3000)]) {
        // A paste of a long text would open the piece view.
        await boxOf(page).evaluate((box: HTMLTextAreaElement, value) => {
          box.value = value;
          box.dispatchEvent(new InputEvent("input", { bubbles: true }));
          box.focus();
        }, text);
        await expect(boxOf(page)).toBeFocused();
        const where = `${colorScheme}, ${width} px, ${text === "" ? "empty" : "long text"}`;
        const frame = await frameBottomOf(page, "textarea");
        expect(frame.shadow, where).toBe("none");
        for (const top of await toolTopsOf(page)) {
          expect(top - frame.bottom, where).toBeGreaterThanOrEqual(MIN_GAP_PX);
        }
      }
    }
  }

  // The piece view: the row of buttons is above the rows, so the frame of the first row (the
  // outline of its focused pier) starts under the buttons.
  await paste(page, longText(24));
  await expect(page.locator("[data-row]")).toHaveCount(24);
  for (const width of [360, 1280]) {
    await page.setViewportSize({ width, height: 800 });
    await page.locator('[data-pier="0"]').focus();
    const first = await page.locator('[data-row="0"]').evaluate((row) => {
      const pier = row.querySelector(".pier") as Element;
      const style = getComputedStyle(pier);
      const outside =
        Number.parseFloat(style.outlineWidth) + Number.parseFloat(style.outlineOffset);
      return Math.min(row.getBoundingClientRect().top, pier.getBoundingClientRect().top - outside);
    });
    const bottoms = await page
      .locator("div:has(> [data-open-file])")
      .locator("button")
      .evaluateAll((all) => all.map((button) => button.getBoundingClientRect().bottom));
    for (const bottom of bottoms) {
      expect(first - bottom, `piece view, ${width} px`).toBeGreaterThanOrEqual(MIN_GAP_PX);
    }
  }
});

/** The text box on a phone: room for about four lines of 19 px text. */
const PHONE_BOX_PX = 160;

// MUTATION: no `min-height` on the text box in the phone layout -> observed red (about 99 px)
test("on a phone the text box keeps its height when the buttons under it wrap", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  if ((await panelOf(page).count()) > 0) await panelButtonOf(page).click();
  await expect(panelOf(page)).toHaveCount(0);
  await type(page, SIXTY);
  await expect(buttonOf(page, "Clear text")).toBeVisible();
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    for (const width of [360, 400]) {
      await page.setViewportSize({ width, height: 800 });
      const where = `${colorScheme}, ${width} px`;
      // The buttons wrap: else this test would not show the cause.
      const tops = new Set(await toolTopsOf(page));
      expect(tops.size, where).toBeGreaterThan(1);
      const height = await boxOf(page).evaluate((box) => box.getBoundingClientRect().height);
      expect(height, where).toBeGreaterThanOrEqual(PHONE_BOX_PX);
    }
  }
});
