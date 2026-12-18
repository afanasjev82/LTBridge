// "Copy text", "Clear text" and "Undo clear" for the source text, in the writing view and in the
// piece view.
import type { Page } from "@playwright/test";
import { boxOf, buttonOf, expect, open, paste, run, TEXT, test, type } from "./fixtures";

const CRLF = TEXT.replaceAll(". ", ".\r\n").replaceAll("\n\n", "\r\n\r\n");
const SMALL_CRLF = "One line.\r\nTwo lines.";
const SHORT = "Please close the gate.";
const COPIED = "Text copied";
/** The 30 s of UNDO_CLEAR_MS in controller.ts. */
const UNDO_MS = 30_000;

const copyOf = (page: Page) => buttonOf(page, "Copy text");
const clearOf = (page: Page) => buttonOf(page, "Clear text");
const undoOf = (page: Page) => buttonOf(page, "Undo clear");
const cardOf = (page: Page) => page.getByTestId("file");
/** The status line of the page: the toast. */
const saidOf = (page: Page) => page.locator('.toasts[role="status"]');
const clipboardOf = (page: Page) => page.evaluate(() => navigator.clipboard.readText());

/**
 * The clipboard of Windows has CRLF line ends: it changes each "\n" of a copy, and then the
 * clipboard cannot show which line ends the page gave. This keeps the text that the page gave.
 */
async function recordCopies(page: Page) {
  await page.addInitScript(() => {
    const native = Clipboard.prototype.writeText;
    Clipboard.prototype.writeText = function (text: string) {
      Reflect.set(window, "copied", text);
      return native.call(this, text);
    };
  });
  return () => page.evaluate(() => Reflect.get(window, "copied") as string | undefined);
}

/** Chooses a file with the button "Open a file". */
async function choose(page: Page, name: string, content: string) {
  const chooser = page.waitForEvent("filechooser");
  await buttonOf(page, "Open a file").click();
  const buffer = Buffer.from(content);
  await (await chooser).setFiles({ name, mimeType: "application/octet-stream", buffer });
}

// MUTATION: copyText copies the value of the text box -> observed red
test("Copy text gives the whole text with the line ends of its file, in both views", async ({
  page,
  context,
  fake,
}) => {
  await fake("normal");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const copied = await recordCopies(page);
  await open(page);
  await choose(page, "log.txt", CRLF);
  // The file has 24 pieces, so the piece view opens.
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await copyOf(page).click();
  await expect(saidOf(page)).toHaveText(COPIED);
  expect(await copied()).toBe(CRLF);
  expect(await clipboardOf(page)).toBe(CRLF);

  await page.evaluate(() => navigator.clipboard.writeText("from before"));
  await buttonOf(page, "Edit text").click();
  // The text box has only LF.
  await expect(boxOf(page)).toHaveValue(CRLF.replaceAll("\r\n", "\n"));
  await copyOf(page).click();
  await expect.poll(copied).toBe(CRLF);
  expect(await clipboardOf(page)).toBe(CRLF);
});

// MUTATION: no `draft.flush()` in `draft.text` -> observed red
test("Copy text gives a text that the box did not give yet", async ({ page, context, fake }) => {
  await fake("normal");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await open(page);
  await type(page, "First.");
  await expect(clearOf(page)).toBeEnabled();
  // The input and the click are in one step, so the page did not read the box yet.
  await page.evaluate((text) => {
    const box = document.querySelector("textarea");
    if (box) box.value = text;
    box?.dispatchEvent(new InputEvent("input", { bubbles: true }));
    [...document.querySelectorAll("button")].find((b) => b.textContent === "Copy text")?.click();
  }, SHORT);
  await expect(saidOf(page)).toHaveText(COPIED);
  expect(await clipboardOf(page)).toBe(SHORT);
});

// MUTATION: a refused copy says "Text copied" -> observed red
test("a copy that the browser refuses is not silent", async ({ page, fake }) => {
  await page.addInitScript(() => {
    const refuse = () => Promise.reject(new Error("refused"));
    Object.defineProperty(Navigator.prototype, "clipboard", { get: () => ({ writeText: refuse }) });
    Document.prototype.execCommand = () => false;
  });
  await fake("normal");
  await open(page);
  await type(page, SHORT);
  await copyOf(page).click();
  await expect(saidOf(page)).toHaveText("The browser did not permit the copy.");
});

// MUTATION: the buttons are enabled with no text -> observed red
test("with no text, Copy text and Clear text are disabled", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await expect(copyOf(page)).toBeDisabled();
  await expect(clearOf(page)).toBeDisabled();
  await type(page, SHORT);
  await expect(copyOf(page)).toBeEnabled();
  await expect(clearOf(page)).toBeEnabled();
  await boxOf(page).fill("");
  await expect(copyOf(page)).toBeDisabled();
  await expect(clearOf(page)).toBeDisabled();
});

// MUTATION: undoClear puts back only the text -> observed red
test("Clear text empties the text and closes the file, Undo clear puts back both", async ({
  page,
  context,
  fake,
}) => {
  await fake("normal");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await open(page);
  await choose(page, "log.txt", SMALL_CRLF);
  await expect(cardOf(page)).toContainText("log.txt");
  // The keyboard works as for each other button.
  await clearOf(page).focus();
  await page.keyboard.press("Enter");
  await expect(boxOf(page)).toHaveValue("");
  await expect(cardOf(page)).toHaveCount(0);
  await expect(buttonOf(page, "Try a short text")).toBeVisible();
  await expect(undoOf(page)).toBeFocused();
  await expect(copyOf(page)).toBeDisabled();

  await page.keyboard.press("Enter");
  await expect(boxOf(page)).toHaveValue(SMALL_CRLF.replace("\r\n", "\n"));
  await expect(boxOf(page)).toBeFocused();
  await expect(cardOf(page)).toContainText("log.txt");
  await expect(undoOf(page)).toHaveCount(0);
  await copyOf(page).click();
  expect(await clipboardOf(page)).toBe(SMALL_CRLF);
});

// MUTATION: no TextTools in the tools row of the piece view -> observed red
// MUTATION: the focus stays on the body after a clear -> observed red
test("Clear text in the piece view goes to the empty writing view", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await paste(page, TEXT);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await clearOf(page).click();
  await expect(page.locator("[data-row]")).toHaveCount(0);
  await expect(boxOf(page)).toHaveValue("");
  // The view changed, so the page moves the focus to the button in the place of the one clicked.
  await expect(undoOf(page)).toBeFocused();
  await expect(buttonOf(page, "Try a long text")).toBeVisible();
  await expect(buttonOf(page, "Open a file")).toBeVisible();
  await undoOf(page).click();
  await expect(boxOf(page)).toHaveValue(TEXT);
});

// MUTATION: no timer for the offer -> observed red
// MUTATION: `typing` does not end the offer -> observed red
test("Undo clear goes after 30 s, and when the user types", async ({ page, fake }) => {
  await fake("normal");
  await page.clock.install();
  await open(page);
  await type(page, SHORT);
  await clearOf(page).click();
  await page.clock.fastForward(UNDO_MS - 1000);
  await expect(undoOf(page)).toBeVisible();
  await page.clock.fastForward(2000);
  await expect(undoOf(page)).toHaveCount(0);
  await expect(clearOf(page)).toBeDisabled();

  await type(page, SHORT);
  await clearOf(page).click();
  await expect(undoOf(page)).toBeVisible();
  // The clock stops, so the box does not give its text (after 150 ms): the first key ends the offer.
  const now = await page.evaluate(() => Date.now());
  await page.clock.pauseAt(now + 1000);
  await type(page, "A");
  await expect(undoOf(page)).toHaveCount(0);
  await expect(clearOf(page)).toBeEnabled();
  await page.clock.resume();
  await expect(boxOf(page)).toHaveValue("A");
});

// MUTATION: Clear text is enabled while a run is active -> observed red
test("Clear text is disabled while a run is active", async ({ page, fake }) => {
  await fake("normal", { hold: true });
  await open(page);
  await run(page);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(clearOf(page)).toBeDisabled();
  await expect(copyOf(page)).toBeEnabled();
  await page.keyboard.press("Escape");
  await expect(clearOf(page)).toBeEnabled();
});
