import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import type { Page } from "@playwright/test";
import { expect, longText, openPage, test } from "./fixtures";

const SIXTY = "The bridge opens at eight, and the first boat waits already.";

const boxOf = (page: Page) => page.getByRole("textbox", { name: "Text to translate" });
const resultOf = (page: Page) => page.getByTestId("result");
const buttonOf = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const themeOf = (page: Page) => page.locator("html");
const isPhone = (page: Page) => (page.viewportSize()?.width ?? 0) < 760;

/** Puts the text into the box as one input of the keyboard. */
async function type(page: Page, text: string) {
  await boxOf(page).focus();
  await page.keyboard.insertText(text);
}

async function translate(page: Page, text: string) {
  await type(page, text);
  await page.keyboard.press("Control+Enter");
}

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
  for (const name of ["time", "tokens", "speed"]) {
    await expect(page.getByTestId(`figure-${name}`)).toHaveText("not measured");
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
  await expect(page.getByTestId("figure-tokens")).toHaveText("15 in 15 out");
  await expect(page.getByTestId("figure-speed")).toHaveText(/^[\d,]+ per second$/);
  await expect(page.getByTestId("copy")).toBeVisible();
  await expect(page.getByTestId("download")).toBeVisible();
  expect(server.log.filter((request) => request.path === "/translate_plan")).toEqual([]);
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

// MUTATION: no `draft.flush()` in `hasResult` -> observed red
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
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("from before");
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

test("figures without data say not reported", async ({ page, fake }) => {
  await fake("cacheHits");
  await openPage(page);
  await translate(page, SIXTY);
  await expect(resultOf(page)).toBeVisible();
  await expect(page.locator('[data-seg="0"]')).toHaveAttribute("data-st", "cache");
  await expect(page.getByTestId("figure-tokens")).toHaveText("not reported");
  await expect(page.getByTestId("figure-speed")).toHaveText("not reported");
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

// MUTATION: <Problem /> after the result text -> observed red
// MUTATION: `.note` without `position: sticky` -> observed red
// MUTATION: <Problem /> at the top of the translation pane -> observed red on the phone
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

  const message = page.getByTestId("problem");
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

// MUTATION: the result is shown when no piece has an answer -> observed red
test("no answer is not shown as a translation", async ({ page, fake }) => {
  const server = await fake("normal");
  await openPage(page);
  server.set("down503");
  await translate(page, SIXTY);
  // The page tries some times before it gives up.
  await expect(page.getByTestId("problem")).toContainText("No answer from the server", {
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
  await page.waitForTimeout(600);
  await expect(button).toHaveText("Cancel");
  expect(server.log.filter((request) => request.path === "/translate")).toHaveLength(1);

  // The other way round: the second click on Cancel does not start the run again.
  await button.dblclick();
  await expect(button).toHaveText("Continue, 1 left");
  await page.waitForTimeout(600);
  await expect(button).toHaveText("Continue, 1 left");

  await button.click();
  server.release();
  await expect(resultOf(page)).toHaveText(SIXTY.toUpperCase());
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
