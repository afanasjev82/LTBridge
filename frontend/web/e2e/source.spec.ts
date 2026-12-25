// "Copy text", "Clear text" and "Undo clear" for the source text, in the writing view and in the
// piece view. A click on the source text of a piece opens the text box at that place.
import type { Page } from "@playwright/test";
import { SOURCE_CLICK_MS } from "../src/ui/timing";
import {
  answerOf,
  boxOf,
  buttonOf,
  expect,
  goOf,
  isPhone,
  open,
  PIECES,
  paste,
  plateOf,
  QUIET_MS,
  resultOf,
  rowOf,
  run,
  TEXT,
  test,
  translate,
  type,
} from "./fixtures";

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

// MUTATION: the buttons are shown with no text -> observed red
test("with no text, Copy text and Clear text are not shown", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await expect(buttonOf(page, "Open a file")).toBeVisible();
  await expect(copyOf(page)).toHaveCount(0);
  await expect(clearOf(page)).toHaveCount(0);
  await type(page, SHORT);
  await expect(copyOf(page)).toBeEnabled();
  await expect(clearOf(page)).toBeEnabled();
  await boxOf(page).fill("");
  await expect(copyOf(page)).toHaveCount(0);
  await expect(clearOf(page)).toHaveCount(0);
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
  await expect(copyOf(page)).toHaveCount(0);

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
test("Clear text in the piece view goes to the empty writing view, and back", async ({
  page,
  fake,
}) => {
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
  // The page looks as before the clear: the plan opens the pieces again.
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(buttonOf(page, "Edit text")).toBeFocused();
  await buttonOf(page, "Edit text").click();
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
  await expect(clearOf(page)).toHaveCount(0);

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

/** The status line of the source tools, for a screen reader. */
const toolsSaidOf = (page: Page) => page.locator("p.sr-only[role=status]", { hasText: /\S/ });

// MUTATION: the end of the time does not move the focus -> observed red
// MUTATION: the end of the time says nothing -> observed red
test("when the time ends on Undo clear, the focus goes to the text box", async ({ page, fake }) => {
  await fake("normal");
  await page.clock.install();
  await open(page);
  await type(page, SHORT);
  await clearOf(page).click();
  await expect(undoOf(page)).toBeFocused();
  await page.clock.fastForward(UNDO_MS + 1000);
  await expect(undoOf(page)).toHaveCount(0);
  await expect(boxOf(page)).toBeFocused();
  await expect(toolsSaidOf(page)).toHaveText("Undo is no longer possible");

  // The focus was not on the button: it stays where it is.
  await type(page, SHORT);
  await clearOf(page).click();
  await buttonOf(page, "Open a file").focus();
  await page.clock.fastForward(UNDO_MS + 1000);
  await expect(undoOf(page)).toHaveCount(0);
  await expect(buttonOf(page, "Open a file")).toBeFocused();
});

// MUTATION: a change of a language with the same text does not end the offer -> observed red
test("a change of a language after a clear ends Undo clear, and the choice stays", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  await type(page, SHORT);
  await clearOf(page).click();
  await buttonOf(page, "Target language: Russian").click();
  await page.getByRole("combobox", { name: "Search languages" }).fill("Estonian");
  await page.getByRole("listbox").getByRole("option").first().click();
  await expect(buttonOf(page, "Target language: Estonian")).toBeVisible();
  await expect(undoOf(page)).toHaveCount(0);
  await expect(boxOf(page)).toHaveValue("");
  await buttonOf(page, "HTML").click();
  await expect(buttonOf(page, "Target language: Estonian")).toBeVisible();
});

// MUTATION: undoClear does not put back the result (no putBack) -> observed red
test("Undo clear puts back the translation that the clear dropped", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await translate(page, SHORT);
  await expect(resultOf(page)).toHaveText(SHORT.toUpperCase());
  const tokens = await page.getByTestId("figure-tokens").textContent();
  await clearOf(page).click();
  await expect(resultOf(page)).toHaveCount(0);
  await undoOf(page).click();
  await expect(resultOf(page)).toHaveText(SHORT.toUpperCase());
  await expect(page.getByTestId("figure-tokens")).toHaveText(tokens ?? "");
  await expect(boxOf(page)).toHaveValue(SHORT);
  await expect(boxOf(page)).toBeFocused();

  // A long text: the rows and their answers come back.
  await boxOf(page).fill("");
  await run(page);
  await expect(goOf(page)).toHaveText("New translation");
  await clearOf(page).click();
  await expect(page.locator("[data-row]")).toHaveCount(0);
  await undoOf(page).click();
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(answerOf(page, 5)).toHaveText(PIECES[4]?.toUpperCase() ?? "");
  await expect(answerOf(page, 24)).toHaveText(PIECES[23]?.toUpperCase() ?? "");
  await expect(goOf(page)).toHaveText("New translation");
});

// Click to edit

const sourceOf = (page: Page, number: number) => rowOf(page, number).locator(".src");
const rowsOf = (page: Page) => page.locator("[data-row]");
/** A text box has only "\n" as a line end. */
const inBox = (text: string) => text.replace(/\r\n?/g, "\n");
const WORD = "keeper";

/** The sent pieces of the next plan, with their places in the text (in UTF-16 units). */
function nextPlan(page: Page) {
  const answer = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/translate_plan",
  );
  return async () => {
    type Pieces = { pieces: { o: number; n: number; t: boolean }[] };
    const { pieces } = (await (await answer).json()) as Pieces;
    return pieces.filter((piece) => piece.t);
  };
}

/** The first `text` in the source text of a piece: its place there and its box on the screen. */
async function find(page: Page, number: number, text: string) {
  await sourceOf(page, number).scrollIntoViewIfNeeded();
  return sourceOf(page, number).evaluate((source, text) => {
    const node = source.firstChild as Text;
    const at = node.data.indexOf(text);
    const range = document.createRange();
    range.setStart(node, at);
    range.setEnd(node, at + text.length);
    const { left, right, top, bottom } = range.getBoundingClientRect();
    return { at, left, right, x: (left + right) / 2, y: (top + bottom) / 2 };
  }, text);
}

/** The caret of the text box, and if its line is in the view of the box. */
const caretOf = (page: Page) =>
  boxOf(page).evaluate((box: HTMLTextAreaElement) => {
    // A copy of the box up to the caret, with a mark at the caret.
    const style = getComputedStyle(box);
    const copy = document.createElement("div");
    for (const name of ["font", "letterSpacing", "wordSpacing", "tabSize"] as const) {
      copy.style[name] = style[name];
    }
    for (const name of ["paddingTop", "paddingLeft", "paddingRight"] as const) {
      copy.style[name] = style[name];
    }
    Object.assign(copy.style, {
      position: "absolute",
      visibility: "hidden",
      boxSizing: "border-box",
      width: `${box.clientWidth}px`,
      whiteSpace: "pre-wrap",
      overflowWrap: "break-word",
    });
    copy.textContent = box.value.slice(0, box.selectionStart);
    const mark = document.createElement("span");
    mark.textContent = "|";
    copy.append(mark);
    document.body.append(copy);
    const { offsetTop: top, offsetHeight: height } = mark;
    copy.remove();
    const { scrollTop, clientHeight } = box;
    // The mark is in the middle of its line.
    const line = Number.parseFloat(style.lineHeight);
    const lineBottom = top + height + (line - height) / 2;
    return {
      start: box.selectionStart,
      end: box.selectionEnd,
      scrollTop,
      inView: top >= scrollTop && top + height <= scrollTop + clientHeight,
      /** The room under the caret line, in lines, to the bottom edge of the box. */
      linesBelow: (scrollTop + clientHeight - lineBottom) / line,
    };
  });

/** Shows the pieces again with a click on a plate. On a phone the card window then closes. */
async function showPieces(page: Page, number: number) {
  await plateOf(page, number).click();
  await expect(rowsOf(page)).toHaveCount(24);
  if (!isPhone(page)) return;
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
}

/** The time between the clicks of a double click of a person. */
const PERSON_MS = 150;

/** Waits until a click that waits for a second click would have opened the text box. */
const pastDoubleClick = (page: Page) => page.waitForTimeout(SOURCE_CLICK_MS + QUIET_MS);

/**
 * Stops the time of the page, after `page.clock.install()`: only `page.clock.runFor` moves it. A
 * click on a source text waits 250 ms for the next action, and a busy computer can need longer than
 * that between two steps of a test.
 */
const stopTime = async (page: Page) =>
  page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000);

/** As `pastDoubleClick`, when the time of the page stands. */
const runPastDoubleClick = (page: Page) => page.clock.runFor(SOURCE_CLICK_MS + QUIET_MS);

// MUTATION: a click on the source text selects the piece (the old click) -> observed red
// MUTATION: the caret goes to the start of the piece (no placeIn) -> observed red
// MUTATION: the focus comes before the caret, so the text box does not scroll to it -> observed red
test("a click in a word of a piece opens the text box with the caret in that word", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  const plan = nextPlan(page);
  await paste(page, TEXT);
  await expect(rowsOf(page)).toHaveCount(24);
  await expect(sourceOf(page, 3)).toHaveAttribute("title", "Click to edit");
  await expect(sourceOf(page, 3)).toHaveCSS("cursor", "text");
  const third = (await plan())[2];
  if (!third) throw new Error("no piece 3");
  const word = await find(page, 3, WORD);
  const at = third.o + word.at;
  expect(TEXT.slice(at, at + WORD.length)).toBe(WORD);

  await page.mouse.click(word.x, word.y);
  await expect(boxOf(page)).toBeFocused();
  await expect(boxOf(page)).toHaveValue(TEXT);
  const caret = await caretOf(page);
  expect(caret.end).toBe(caret.start);
  // The browser can put the caret at either side of the letter that the click hit.
  expect(caret.start).toBeGreaterThanOrEqual(at);
  expect(caret.start).toBeLessThanOrEqual(at + WORD.length);
  expect(caret.inView).toBe(true);
  await expect(boxOf(page)).toBeInViewport();
  // A click on the source text selects no piece.
  await expect(page.locator('[data-seg][aria-current="true"]')).toHaveCount(0);

  // Piece 20 is far below the first lines of the box: the box scrolls to the caret.
  await showPieces(page, 20);
  const far = await find(page, 20, WORD);
  await page.mouse.click(far.x, far.y);
  await expect(boxOf(page)).toBeFocused();
  const scrolled = await caretOf(page);
  expect(scrolled.start).toBeGreaterThan(TEXT.indexOf("Entry 20 "));
  expect(scrolled.scrollTop).toBeGreaterThan(0);
  expect(scrolled.inView).toBe(true);
  // The line below the caret line is in view too.
  expect(scrolled.linesBelow).toBeGreaterThanOrEqual(1);
});

// MUTATION: the caret is the place in the text of the controller (no boxPlace) -> observed red
test("in a file with CRLF line ends the caret is at the clicked character", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  const plan = nextPlan(page);
  await choose(page, "log.txt", CRLF);
  await expect(rowsOf(page)).toHaveCount(24);
  const third = (await plan())[2];
  if (!third) throw new Error("no piece 3");
  const word = await find(page, 3, WORD);
  // The place of the word in the text box: each CRLF before it is one unit shorter there.
  const at = inBox(CRLF.slice(0, third.o + word.at)).length;
  expect(at).toBeLessThan(third.o + word.at);

  await page.mouse.click(word.x, word.y);
  await expect(boxOf(page)).toBeFocused();
  await expect(boxOf(page)).toHaveValue(inBox(CRLF));
  const caret = await caretOf(page);
  expect(inBox(CRLF).slice(at, at + WORD.length)).toBe(WORD);
  expect(caret.start).toBeGreaterThanOrEqual(at);
  expect(caret.start).toBeLessThanOrEqual(at + WORD.length);
  expect(caret.inView).toBe(true);
});

// MUTATION: the text box opens at the first click, with no wait for a second one -> observed red
// MUTATION: a click after a drag opens the text box (no look at the selection) -> observed red
test("a selection in a source text keeps the piece view", async ({ page, fake }) => {
  test.skip(isPhone(page), "There is no mouse.");
  await page.clock.install();
  await fake("normal");
  await open(page);
  await paste(page, TEXT);
  await expect(rowsOf(page)).toHaveCount(24);

  const phrase = "keeper walks along";
  const part = await find(page, 3, phrase);
  await page.mouse.move(part.left + 1, part.y);
  await page.mouse.down();
  await page.mouse.move(part.right - 1, part.y, { steps: 5 });
  await page.mouse.up();
  await pastDoubleClick(page);
  await expect(rowsOf(page)).toHaveCount(24);
  await expect(boxOf(page)).toHaveCount(0);
  expect(await page.evaluate(() => String(getSelection()))).toBe(phrase);

  // A double click selects a word, and a triple click the text of the piece. A person clicks
  // again some time after the first click.
  const word = await find(page, 3, "drain");
  await stopTime(page);
  const clicks = async (count: number) => {
    for (let click = 1; click <= count; click++) {
      if (click > 1) await page.clock.runFor(PERSON_MS);
      await page.mouse.click(word.x, word.y, { clickCount: click });
    }
    await runPastDoubleClick(page);
  };
  await clicks(2);
  await expect(rowsOf(page)).toHaveCount(24);
  expect((await page.evaluate(() => String(getSelection()))).trim()).toBe("drain");
  await clicks(3);
  await expect(rowsOf(page)).toHaveCount(24);
  expect(await page.evaluate(() => String(getSelection()))).toContain("A dry drain");
  await expect(boxOf(page)).toHaveCount(0);
});

// MUTATION: a click on the answer opens the text box too (".pc" in the place of ".src") -> observed red
test("a click on the answer or on the pier still selects the piece", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await run(page);
  await expect(goOf(page)).toHaveText("New translation");
  await answerOf(page, 5).click({ position: { x: 20, y: 20 } });
  await expect(rowOf(page, 5)).toHaveAttribute("aria-current", "true");
  // On a phone the card of the piece opens in a window.
  await page.keyboard.press("Escape");
  await rowOf(page, 7).locator(".pier").click();
  await expect(rowOf(page, 7)).toHaveAttribute("aria-current", "true");
  await page.keyboard.press("Escape");
  await pastDoubleClick(page);
  await expect(rowsOf(page)).toHaveCount(24);
  await expect(boxOf(page)).toHaveCount(0);
});

// MUTATION: a click on the source text does nothing while a run is active -> observed red
test("during a run a click on the source text does what Edit text does", async ({ page, fake }) => {
  await fake("normal", { hold: true });
  await open(page);
  await run(page);
  await expect(rowsOf(page)).toHaveCount(24);
  await expect(goOf(page)).toHaveText("Cancel");
  const state = async () => ({
    rows: await rowsOf(page).count(),
    value: await boxOf(page).inputValue(),
    focused: await boxOf(page).evaluate((box) => box === document.activeElement),
    go: await goOf(page).textContent(),
  });

  const word = await find(page, 3, WORD);
  await page.mouse.click(word.x, word.y);
  await expect(boxOf(page)).toBeFocused();
  const byClick = await state();
  const caret = await caretOf(page);
  expect(caret.start).toBeGreaterThan(0);

  // Back to the pieces, and the button.
  await showPieces(page, 3);
  await buttonOf(page, "Edit text").click();
  await expect(boxOf(page)).toBeFocused();
  expect(await state()).toEqual(byClick);
  expect(byClick).toEqual({ rows: 0, value: TEXT, focused: true, go: "Cancel" });
});

const isPressed = (page: Page, number: number) =>
  sourceOf(page, number).evaluate((source) => source.classList.contains("pressed"));

// MUTATION: no onPointerDown on the row (no pressed look) -> observed red
// MUTATION: `.row .src.pressed` without the box-shadow and background -> observed red
// MUTATION: no pointerup listener in onPress -> observed red (at the double click, and also with
//   the double click part removed: at the pointer that goes up outside of the row)
test("the source text looks pressed from the pointer down until the text box opens", async ({
  page,
  fake,
}) => {
  await page.clock.install();
  await fake("normal");
  await open(page);
  await paste(page, TEXT);
  await expect(rowsOf(page)).toHaveCount(24);
  const word = await find(page, 3, WORD);
  const before = await sourceOf(page, 3).evaluate((source) => getComputedStyle(source).boxShadow);

  await stopTime(page);
  await page.mouse.move(word.x, word.y);
  await page.mouse.down();
  // At once, with no wait: the class is set in the handler of the pointer down.
  expect(await isPressed(page, 3)).toBe(true);
  await expect(sourceOf(page, 3)).not.toHaveCSS("box-shadow", before);
  await expect(sourceOf(page, 3)).not.toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  await page.mouse.up();
  // It waits for a second click, and still looks pressed.
  await page.clock.runFor(SOURCE_CLICK_MS - 1);
  expect(await isPressed(page, 3)).toBe(true);
  await page.clock.runFor(1);
  await expect(boxOf(page)).toBeFocused();
  await page.clock.resume();

  // A double click selects a word, and the text looks normal again.
  await showPieces(page, 3);
  if (isPhone(page)) return;
  const drain = await find(page, 3, "drain");
  await stopTime(page);
  await page.mouse.click(drain.x, drain.y);
  await page.clock.runFor(PERSON_MS);
  await page.mouse.click(drain.x, drain.y, { clickCount: 2 });
  await runPastDoubleClick(page);
  await expect(rowsOf(page)).toHaveCount(24);
  expect(await isPressed(page, 3)).toBe(false);
  await page.clock.resume();

  // A pointer that goes up outside of the row makes no click on it: the text looks normal again.
  // Not on the selected word: a drag of a selection is a drop, and the browser cancels the pointer.
  await page.evaluate(() => getSelection()?.removeAllRanges());
  const keeper = await find(page, 3, WORD);
  await page.mouse.move(keeper.x, keeper.y);
  await page.mouse.down();
  expect(await isPressed(page, 3)).toBe(true);
  const plate = await plateOf(page, 10).boundingBox();
  if (!plate) throw new Error("no plate");
  await page.mouse.move(plate.x + plate.width / 2, plate.y + plate.height / 2, { steps: 3 });
  await page.mouse.up();
  await expect.poll(() => isPressed(page, 3)).toBe(false);
  await pastDoubleClick(page);
  await expect(rowsOf(page)).toHaveCount(24);
});

// MUTATION: no capture listener for the pointer down while the click waits -> observed red
// MUTATION: no capture listener for the keys while the click waits -> observed red
test("a click on a plate or a key while a source click waits keeps the piece view", async ({
  page,
  fake,
}) => {
  await page.clock.install();
  await fake("normal");
  await open(page);
  await paste(page, TEXT);
  await expect(rowsOf(page)).toHaveCount(24);
  const word = await find(page, 3, WORD);
  const plate = await plateOf(page, 10).boundingBox();
  if (!plate) throw new Error("no plate");

  await stopTime(page);
  await page.mouse.click(word.x, word.y);
  await page.mouse.click(plate.x + plate.width / 2, plate.y + plate.height / 2);
  await runPastDoubleClick(page);
  await page.clock.resume();
  await expect(boxOf(page)).toHaveCount(0);
  await expect(rowsOf(page)).toHaveCount(24);
  await expect(plateOf(page, 10)).toHaveAttribute("aria-current", "true");
  await expect(rowOf(page, 10)).toHaveAttribute("aria-current", "true");
  expect(await isPressed(page, 3)).toBe(false);
  // On a phone the plate opened the card of the piece in a window.
  if (isPhone(page)) {
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
  }

  const again = await find(page, 3, WORD);
  await stopTime(page);
  await page.mouse.click(again.x, again.y);
  await page.keyboard.press("Shift");
  await runPastDoubleClick(page);
  await expect(boxOf(page)).toHaveCount(0);
  await expect(rowsOf(page)).toHaveCount(24);
  expect(await isPressed(page, 3)).toBe(false);
});

// MUTATION: `.row .pc:hover` (the source text has the hover background again) -> observed red
// MUTATION: no hover background (`.row .pc:not(.src):hover` removed) -> observed red
test("only the answer has a hover background", async ({ page, fake }) => {
  test.skip(isPhone(page), "There is no mouse.");
  await fake("normal");
  await open(page);
  await paste(page, TEXT);
  await expect(rowsOf(page)).toHaveCount(24);
  const none = "rgba(0, 0, 0, 0)";
  await sourceOf(page, 3).hover({ position: { x: 20, y: 10 } });
  await expect(sourceOf(page, 3)).toHaveCSS("background-color", none);
  await answerOf(page, 3).hover({ position: { x: 20, y: 10 } });
  await expect(answerOf(page, 3)).not.toHaveCSS("background-color", none);
});

// MUTATION: Pieces waits DOUBLE_CLICK_MS (500 ms) in the place of SOURCE_CLICK_MS -> observed red
test("the text box opens SOURCE_CLICK_MS after a click on the source text", async ({
  page,
  fake,
}) => {
  await page.clock.install();
  await fake("normal");
  await open(page);
  await paste(page, TEXT);
  await expect(rowsOf(page)).toHaveCount(24);
  const word = await find(page, 3, WORD);
  await stopTime(page);
  await page.mouse.click(word.x, word.y);
  await page.clock.runFor(SOURCE_CLICK_MS - 1);
  await expect(boxOf(page)).toHaveCount(0);
  expect(await isPressed(page, 3)).toBe(true);
  await page.clock.runFor(1);
  await expect(boxOf(page)).toBeFocused();
});

// Chromium scrolls the caret line to about the middle of the box at the focus. Firefox and WebKit
// scroll it only to the bottom edge. This test makes the focus do that, so the page must scroll.
// MUTATION: no showCaretLine in editText -> observed red (0 lines below the caret line)
test("after a click on the source text the line below the caret line is in view", async ({
  page,
  fake,
}) => {
  await page.addInitScript(() => {
    const native = HTMLElement.prototype.focus;
    HTMLTextAreaElement.prototype.focus = function (this: HTMLTextAreaElement, options) {
      native.call(this, options);
      const style = getComputedStyle(this);
      const copy = document.createElement("div");
      for (const name of ["font", "letterSpacing", "wordSpacing", "tabSize"] as const) {
        copy.style[name] = style[name];
      }
      for (const name of ["paddingTop", "paddingLeft", "paddingRight"] as const) {
        copy.style[name] = style[name];
      }
      Object.assign(copy.style, {
        position: "absolute",
        visibility: "hidden",
        boxSizing: "border-box",
        width: `${this.clientWidth}px`,
        whiteSpace: "pre-wrap",
        overflowWrap: "break-word",
      });
      copy.textContent = this.value.slice(0, this.selectionStart);
      const mark = document.createElement("span");
      mark.textContent = "|";
      copy.append(mark);
      document.body.append(copy);
      const line = Number.parseFloat(style.lineHeight);
      const bottom = mark.offsetTop + mark.offsetHeight + (line - mark.offsetHeight) / 2;
      copy.remove();
      this.scrollTop = bottom - this.clientHeight;
    };
  });
  await fake("normal");
  await open(page);
  await paste(page, TEXT);
  await expect(rowsOf(page)).toHaveCount(24);
  await showPieces(page, 20);
  const far = await find(page, 20, WORD);
  await page.mouse.click(far.x, far.y);
  await expect(boxOf(page)).toBeFocused();
  const caret = await caretOf(page);
  expect(caret.start).toBeGreaterThan(TEXT.indexOf("Entry 20 "));
  expect(caret.inView).toBe(true);
  expect(caret.linesBelow).toBeGreaterThanOrEqual(1);
});
