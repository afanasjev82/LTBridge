// A file goes in, its translation comes out as a file: the encoding, the line ends and the name.
import { readFile } from "node:fs/promises";
import type { Page } from "@playwright/test";
import {
  bannerOf,
  boxOf,
  buttonOf,
  expect,
  type Fake,
  goOf,
  isPhone,
  keptBy,
  open,
  openPanel,
  PIECES,
  panelOf,
  paste,
  platesIn,
  QUIET_MS,
  run,
  savesOf,
  TEXT,
  test,
  translate,
} from "./fixtures";

const KEPT = "The text that was on the page is now in Recent.";
const FILE_CHANGED = "The file did not open, because the text changed. Open it again.";
const HTML = PIECES.map((piece) => `<p>${piece}</p>`).join("\n\n");
const CRLF = TEXT.replaceAll(". ", ".\r\n").replaceAll("\n\n", "\r\n\r\n");
const CYRILLIC = "Мост открыт с восьми часов утра.";
/** Shorter than the 2 s after which the page ends a drag that sends no events, 10 times the 100 ms of a leave. */
const SOON_MS = 1000;

const cardOf = (page: Page) => page.getByTestId("file");
const lineOf = (page: Page) => page.getByTestId("topline");
const toastOf = (page: Page) => page.locator(".toast");
const questionOf = (page: Page) =>
  page.getByRole("dialog", { name: "This file is not UTF-8. Choose its encoding." });
const encodingOf = (page: Page) => questionOf(page).getByRole("combobox", { name: "Encoding" });
const formatOf = (page: Page, name: string) =>
  page.getByRole("group", { name: "Format" }).getByRole("button", { name, pressed: true });

type Saves = Awaited<ReturnType<typeof savesOf>>;

const plansOf = (fake: Fake) =>
  fake.log.filter(({ path }) => path === "/translate_plan").map(({ body }) => JSON.parse(body));

/** The bytes of a text in windows-1251: ASCII and the letters of Russian. */
const in1251 = (text: string) =>
  Buffer.from(Array.from(text, (char) => char.charCodeAt(0)).map((c) => (c < 128 ? c : c - 848)));

/** Chooses a file with the button "Open a file". */
async function choose(page: Page, name: string, content: string | Buffer) {
  const chooser = page.waitForEvent("filechooser");
  await buttonOf(page, "Open a file").click();
  const buffer = Buffer.from(content);
  await (await chooser).setFiles({ name, mimeType: "application/octet-stream", buffer });
}

/** Drops a file on a part of the page. The browser must not open it by itself. */
async function drop(
  page: Page,
  name: string,
  content: string | Buffer,
  on = "header",
  more: string[] = [],
) {
  const taken = await page.evaluate(
    ({ name, base64, on, more }) => {
      const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
      const dataTransfer = new DataTransfer();
      dataTransfer.items.add(new File([bytes], name));
      for (const other of more) dataTransfer.items.add(new File(["Another file."], other));
      return ["dragover", "drop"].map((type) => {
        const event = new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer });
        document.querySelector(on)?.dispatchEvent(event);
        return event.defaultPrevented;
      });
    },
    { name, base64: Buffer.from(content).toString("base64"), on, more },
  );
  expect(taken).toEqual([true, true]);
}

/**
 * Sends one drag event with a file to a part of the page. `to` is the part that the drag goes
 * to: a browser gives it to a dragleave inside the page, and gives none when the drag leaves the
 * window. `on` can also be the name of a part that the page kept in `window` (see `keep`).
 */
async function drag(
  page: Page,
  type: "dragenter" | "dragover" | "dragleave",
  on = "header",
  to?: string,
) {
  await page.evaluate(
    ({ type, on, to }) => {
      const kept = window as unknown as Record<string, Element | undefined>;
      const find = (part: string) => kept[part] ?? document.querySelector(part);
      const dataTransfer = new DataTransfer();
      dataTransfer.items.add(new File(["A file."], "log.txt"));
      const relatedTarget = to === undefined ? null : find(to);
      const event = new DragEvent(type, {
        bubbles: true,
        cancelable: true,
        dataTransfer,
        relatedTarget,
      });
      const target = find(on);
      if (!target) throw new Error(`No part ${on}`);
      target.dispatchEvent(event);
    },
    { type, on, to },
  );
}

/** Keeps a part of the page in `window`, so that a test can use it after React removed it. */
async function keep(page: Page, part: string, name: string) {
  await page.evaluate(
    ({ part, name }) => {
      const found = document.querySelector(part);
      if (!found) throw new Error(`No part ${part}`);
      (window as unknown as Record<string, Element>)[name] = found;
    },
    { part, name },
  );
}

/** Translates the pieces of the file that is open. */
async function runFile(page: Page) {
  await expect(goOf(page)).toHaveText("Translate 24 pieces");
  await goOf(page).click();
  await expect(goOf(page)).toHaveText("New translation");
}

async function save(page: Page): Promise<{ name: string; bytes: Buffer }> {
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByTestId("download").click(),
  ]);
  return { name: download.suggestedFilename(), bytes: await readFile(await download.path()) };
}

// MUTATION: the file card shows nothing -> observed red
test("a txt file", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await choose(page, "log.txt", TEXT);
  await expect(cardOf(page)).toContainText("log.txt");
  await expect(cardOf(page)).toContainText(/Text, \d KB, UTF-8/);
  await expect(formatOf(page, "Text")).toBeVisible();
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await runFile(page);
  await expect(cardOf(page)).toBeVisible();
  const { name, bytes } = await save(page);
  expect(name).toBe("log.ru.txt");
  expect(bytes.toString("utf8")).toBe(TEXT.toUpperCase());
});

// MUTATION: the format stays text -> observed red
for (const ext of ["html", "htm"]) {
  test(`a file with the type .${ext} sets the format html`, async ({ page, fake }) => {
    const server = await fake("normal");
    await open(page);
    await drop(page, `manual.${ext}`, HTML);
    await expect(cardOf(page)).toContainText(/HTML, \d KB, UTF-8/);
    await expect(formatOf(page, "HTML")).toBeVisible();
    await runFile(page);
    const { name, bytes } = await save(page);
    expect(name).toBe(`manual.ru.${ext}`);
    expect(bytes.toString("utf8")).toBe(HTML.replace(/[^<>]+(?=<)/g, (t) => t.toUpperCase()));
    expect(plansOf(server)).toMatchObject([{ format: "html" }]);
  });
}

/** An html page: the real server copies its lines of tags only, not only whitespace. */
const PAGE = [
  "<!doctype html>",
  '<html lang="en">',
  "<body>",
  PIECES.map((piece, i) => (i % 5 ? `<p>${piece}</p>` : `<h2 class="n${i}">${piece}</h2>`)).join(
    "\n\n",
  ),
  "</body>",
  "</html>",
  "",
].join("\n");

// MUTATION: the join keeps only the whitespace of a copied piece -> observed red
test("an html file whose plan copies markup", async ({ page, fake }) => {
  const server = await fake("normal", { markupCopies: true });
  await open(page);
  await choose(page, "manual.html", PAGE);
  await runFile(page);
  await expect(platesIn(page, "ok")).toHaveCount(24);
  // The lines of tags only were copied, not sent.
  const sent = server.log
    .filter(({ path }) => path === "/translate")
    .map(({ body }) => JSON.parse(body).q as string);
  expect(sent).toHaveLength(24);
  expect(sent.filter((q) => /<!doctype|<\/?body>|<\/?html/.test(q))).toEqual([]);
  const { name, bytes } = await save(page);
  expect(name).toBe("manual.ru.html");
  expect(bytes.toString("utf8")).toBe(PAGE.replace(/[^<>]+(?=<)/g, (t) => t.toUpperCase()));
});

// MUTATION: the text of the file gets the line ends of the text box -> observed red
test("crlf is kept", async ({ page, fake }) => {
  await fake("normal", { echo: true });
  await open(page);
  await choose(page, "log.txt", CRLF);
  // The text box has only LF, and it was on the page with this text.
  await buttonOf(page, "Edit text").click();
  await expect(boxOf(page)).toHaveValue(CRLF.replaceAll("\r\n", "\n"));
  await runFile(page);
  // The fake sends each text back, so the page calls the pieces not translated.
  const { name, bytes } = await save(page);
  expect(name).toContain(".incomplete-");
  expect(bytes.equals(Buffer.from(CRLF))).toBe(true);
});

// MUTATION: the list does not call `tryEncoding` -> observed red
test("a windows-1251 file asks and shows a preview", async ({ page, fake }) => {
  const server = await fake("normal");
  await open(page);
  const text = `${CYRILLIC}\r\n\r\n${TEXT}`;
  await choose(page, "log.txt", in1251(text));
  await expect(questionOf(page)).toBeVisible();
  await expect(questionOf(page)).toContainText("log.txt");
  await expect(encodingOf(page)).toBeFocused();
  await expect(encodingOf(page)).toHaveValue("windows-1251");
  await expect(encodingOf(page).getByRole("option").first()).toHaveText("windows-1251");
  const preview = questionOf(page).getByTestId("preview");
  await expect(preview).toContainText(CYRILLIC);
  await expect(preview).toHaveAttribute("dir", "auto");

  await encodingOf(page).selectOption("windows-1252");
  await expect(preview).toContainText("Ìîñò");
  await encodingOf(page).selectOption("windows-1251");
  await buttonOf(page, "Use this encoding").click();
  await expect(questionOf(page)).toHaveCount(0);
  await expect(cardOf(page)).toContainText(/Text, \d KB, windows-1251/);
  await expect(goOf(page)).toHaveText("Translate 25 pieces");
  expect(plansOf(server).map(({ q }) => q)).toEqual([text]);

  await goOf(page).click();
  await expect(goOf(page)).toHaveText("New translation");
  expect((await save(page)).bytes.toString("utf8")).toBe(text.toUpperCase());
});

// MUTATION: the number is that of the first encoding -> observed red
test("the question says how many characters do not fit", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await choose(page, "log.txt", Buffer.from([0xcc, 0x98, 0x98]));
  await expect(questionOf(page)).toContainText("2 characters do not fit this encoding");
  await encodingOf(page).selectOption("windows-1252");
  await expect(questionOf(page)).not.toContainText("not fit");
  await encodingOf(page).selectOption("windows-1257");
  await expect(questionOf(page)).toContainText("2 characters do not fit this encoding");
});

// MUTATION: an html file that declares another encoding gets no mark -> observed red
test("an html file that declares another encoding", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  const head = '<meta charset="windows-1257">';
  const file = Buffer.concat([Buffer.from(`${head}\n\n${HTML}\n\n`), Buffer.from([0xe0])]);
  await choose(page, "manual.html", file);
  await expect(encodingOf(page)).toHaveValue("windows-1257");
  await expect(encodingOf(page).getByRole("option").first()).toHaveText("windows-1257");
  await buttonOf(page, "Use this encoding").click();
  await expect(goOf(page)).toHaveText(/^Translate \d+ pieces$/);
  await goOf(page).click();
  await expect(page.getByTestId("download")).toBeVisible();
  await expect(goOf(page)).toHaveText("New translation");
  const { bytes } = await save(page);
  expect([...bytes.subarray(0, 3)]).toEqual([0xef, 0xbb, 0xbf]);
  expect(bytes.subarray(3).toString("utf8").startsWith(head)).toBe(true);
  expect(bytes.toString("utf8").endsWith("Ą")).toBe(true);
});

// MUTATION: the mark of UTF-16LE is not known -> observed red
test("utf-16 with a mark is read with no question", async ({ page, fake }) => {
  const server = await fake("normal");
  await open(page);
  await choose(page, "log.txt", Buffer.from(`﻿${TEXT}`, "utf16le"));
  await expect(cardOf(page)).toContainText("UTF-16LE");
  await expect(questionOf(page)).toHaveCount(0);
  await expect(goOf(page)).toHaveText("Translate 24 pieces");
  expect(plansOf(server).map(({ q }) => q)).toEqual([TEXT]);
});

// MUTATION: "Cancel" opens the file -> observed red
// MUTATION: the keys of the page work under the window -> observed red
test("Cancel in the encoding window leaves the page as it was", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  const file = in1251(CYRILLIC);

  await drop(page, "log.txt", file);
  await expect(questionOf(page)).toBeVisible();
  await buttonOf(page, "Cancel").click();
  await expect(questionOf(page)).toHaveCount(0);

  // Esc closes only the window, and the run goes on.
  await drop(page, "log.txt", file);
  await expect(questionOf(page)).toBeVisible();
  await page.keyboard.press("Control+Enter");
  await page.keyboard.press("Control+Shift+S");
  await page.keyboard.press("Escape");
  await expect(questionOf(page)).toHaveCount(0);

  await expect(cardOf(page)).toHaveCount(0);
  await expect(platesIn(page, "run")).toHaveCount(5);
  server.release();
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect(buttonOf(page, "Target language: Russian")).toBeVisible();
  expect(plansOf(server)).toHaveLength(1);
});

// MUTATION: the size of the text is not checked before it opens -> observed red
test("a file above planBytes", async ({ page, fake }) => {
  const server = await fake("normal", { planBytes: 10_000 });
  await open(page);
  await choose(page, "log.txt", "x".repeat(12_000));
  await expect(lineOf(page)).toHaveText(
    "This text has 12,000 bytes. This server takes at most 10,000 bytes.",
  );
  await expect(cardOf(page)).toHaveCount(0);
  await expect(boxOf(page)).toHaveValue("");

  // The same file can be chosen again, and another one takes the message away.
  await choose(page, "log.txt", TEXT);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(lineOf(page)).toHaveCount(0);
  // The plan of the second file is the proof that the first one asked for none: the page asks in
  // order, so a plan of the first file would come before it.
  expect(plansOf(server).map(({ q }) => q)).toEqual([TEXT]);
});

// MUTATION: a file of an unknown type opens as text -> observed red
test("an unknown type", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await boxOf(page).fill("Please close the gate.");
  await drop(page, "a.docx", "x", "textarea");
  await expect(lineOf(page)).toHaveText(
    "This file type is not known. Known types: .txt, .html, .htm",
  );
  await expect(boxOf(page)).toHaveValue("Please close the gate.");
  await expect(cardOf(page)).toHaveCount(0);
});

// MUTATION: the line for the key comes before the notice -> observed red
test("a refused file gives its message also while a key is missing", async ({ page, fake }) => {
  await fake("key403", { key: "k" });
  await open(page);
  await boxOf(page).fill(TEXT);
  await expect(lineOf(page)).toHaveText("The server needs a key");
  await drop(page, "a.docx", "x");
  await expect(lineOf(page)).toContainText("This file type is not known.");
});

// MUTATION: the name has no mark for an incomplete file -> observed red
test("an incomplete file", async ({ page, fake }) => {
  await fake("fallbackMark");
  await open(page);
  await choose(page, "manual.html", HTML);
  await runFile(page);
  await expect(bannerOf(page)).toContainText("2 pieces are not translated.");
  expect((await save(page)).name).toBe("manual.ru.incomplete-22-of-24.html");
});

// MUTATION: no listener for "drop" on the page -> observed red in each test that drops a file
// MUTATION: openText does not keep the text -> observed red
test("a file dropped during a run", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  server.release(7);
  await expect(platesIn(page, "ok")).toHaveCount(7);
  await drop(page, "manual.html", HTML);
  await expect(toastOf(page)).toHaveText(KEPT);
  await expect(cardOf(page)).toContainText("manual.html");
  await expect(goOf(page)).toHaveText("Translate 24 pieces");
  // A late answer of the old run changes nothing.
  server.release();
  await expect(platesIn(page, "wait")).toHaveCount(24);
  expect(plansOf(server).map(({ q }) => q)).toEqual([TEXT, HTML]);
  expect(await keptBy(page)).toBe(1);
  await openPanel(page);
  await expect(panelOf(page)).toContainText("7 of 24 pieces");
});

// MUTATION: the waiting text of the box is not given before the file opens -> observed red
test("a typed text is kept when a file opens", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await openPanel(page);
  if (isPhone(page)) await buttonOf(page, "Details and recent translations").click();
  const typed = "The text of the user, not translated yet.";
  // Both are in one step, so the page did not read the text box yet.
  await page.evaluate((text) => {
    const box = document.querySelector("textarea");
    if (box) box.value = text;
    box?.dispatchEvent(new InputEvent("input", { bubbles: true }));
    const dataTransfer = new DataTransfer();
    dataTransfer.items.add(new File(["The text of the file."], "log.txt"));
    box?.dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer }));
  }, typed);
  await expect(toastOf(page)).toHaveText(KEPT);
  await expect(boxOf(page)).toHaveValue("The text of the file.");
  // The text box does not give its old text later.
  await page.waitForTimeout(QUIET_MS);
  await expect(cardOf(page)).toBeVisible();
  await expect(boxOf(page)).toHaveValue("The text of the file.");

  await openPanel(page);
  await expect(panelOf(page)).toContainText(typed);
});

/** The user types while the text of now is kept. That text stays, and the file does not open. */
async function typeDuringKeep(page: Page, saves: Saves, openIt: () => Promise<void>) {
  const typed = "The text of the user, not translated yet.";
  const more = `${typed} And one more sentence.`;
  await boxOf(page).fill(typed);
  await saves.hold();
  await openIt();
  await expect.poll(saves.held).toBeGreaterThan(0);
  await saves.typeAndRelease(more);
  await expect.poll(() => keptBy(page)).toBe(1);
  // The page uses the end of the write with no timer, so it has done so by now.
  await page.waitForTimeout(QUIET_MS);
  await expect(boxOf(page)).toHaveValue(more);
  // The text box does not lose the text later.
  await saves.resume();
  await page.waitForTimeout(QUIET_MS);
  await expect(boxOf(page)).toHaveValue(more);
  await expect(cardOf(page)).toHaveCount(0);
  // The page says why the file did not open.
  await expect(toastOf(page)).toHaveText(FILE_CHANGED);
  await openPanel(page);
  await expect(panelOf(page)).toContainText(typed);
}

// MUTATION: page.openFile gives no flush to the controller -> observed red
// MUTATION: makeRoom says nothing when the text changed -> observed red
test("a text typed while the old text is kept stays, and the file does not open", async ({
  page,
  fake,
}) => {
  await fake("normal");
  const saves = await savesOf(page);
  await open(page);
  await typeDuringKeep(page, saves, () => drop(page, "log.txt", "The text of the file."));
});

// MUTATION: page.chooseEncoding gives no flush to the controller -> observed red
test("a text typed after Use this encoding stays, and the file does not open", async ({
  page,
  fake,
}) => {
  await fake("normal");
  const saves = await savesOf(page);
  await open(page);
  await typeDuringKeep(page, saves, async () => {
    await drop(page, "log.txt", in1251(CYRILLIC));
    await buttonOf(page, "Use this encoding").click();
    await expect(questionOf(page)).toHaveCount(0);
  });
});

// MUTATION: a file opens also when the text is not kept -> observed red
test("with the switch off, a file does not take the place of a typed text", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await page.addInitScript(() => localStorage.setItem("ltbridge.keep.v1", "0"));
  await open(page);
  await boxOf(page).fill("Please close the gate.");
  await drop(page, "log.txt", in1251(CYRILLIC));
  await buttonOf(page, "Use this encoding").click();
  await expect(toastOf(page)).toContainText("Nothing was opened");
  await expect(questionOf(page)).toHaveCount(0);
  await expect(boxOf(page)).toHaveValue("Please close the gate.");
  await expect(cardOf(page)).toHaveCount(0);
});

// MUTATION: `editText` drops the file -> observed red
test("Edit text drops the file only after a real change", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await choose(page, "log.txt", CRLF);
  await expect(goOf(page)).toHaveText("Translate 24 pieces");
  await buttonOf(page, "Edit text").click();
  await expect(cardOf(page)).toBeVisible();
  await expect(toastOf(page)).toHaveCount(0);
  await page.keyboard.type("A");
  await expect(cardOf(page)).toHaveCount(0);
  await expect(toastOf(page)).toHaveText("The line ends of the file are not kept after an edit.");
  await expect(goOf(page)).toHaveText("Translate 24 pieces");
});

// MUTATION: each toast closes after 5 s -> observed red
// MUTATION: the toast has no close button -> observed red
test("a message about a loss stays until it is closed, a confirmation goes", async ({
  page,
  context,
  fake,
}) => {
  await fake("normal");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.clock.install();
  await open(page);
  await choose(page, "log.txt", "One line.\r\nTwo lines.");
  await expect(boxOf(page)).toBeFocused();
  await page.keyboard.type("A");
  const lost = "The line ends of the file are not kept after an edit.";
  await expect(toastOf(page)).toHaveText(lost);
  await page.keyboard.press("Control+Enter");
  await expect(page.getByTestId("result")).toBeVisible();
  // A confirmation does not take the place of the message.
  await page.getByTestId("copy").click();
  await page.clock.fastForward(10_000);
  await expect(toastOf(page)).toHaveText(lost);
  await toastOf(page).getByRole("button", { name: "Close the message" }).click();
  await expect(toastOf(page)).toHaveCount(0);

  await page.getByTestId("copy").click();
  await expect(toastOf(page)).toHaveText("Copied");
  await expect(toastOf(page).getByRole("button")).toHaveCount(0);
  await page.clock.fastForward(6000);
  await expect(toastOf(page)).toHaveCount(0);
});

// MUTATION: the focus stays where it was -> observed red
test("the focus goes to the text of the file", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await choose(page, "log.txt", "One line.");
  await expect(boxOf(page)).toHaveValue("One line.");
  await expect(boxOf(page)).toBeFocused();
  await boxOf(page).fill("");
  await choose(page, "log.txt", in1251(CYRILLIC));
  await expect(encodingOf(page)).toBeFocused();
  await buttonOf(page, "Use this encoding").press("Enter");
  await expect(boxOf(page)).toHaveValue(CYRILLIC);
  await expect(boxOf(page)).toBeFocused();
});

// MUTATION: "Open a file" shows only on the empty page -> observed red
// MUTATION: no OpenFile in the tools row of the piece view -> observed red
test("Open a file is there with a text and in the piece view", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await boxOf(page).fill("Please close the gate.");
  await expect(buttonOf(page, "Open a file")).toBeVisible();
  await expect(buttonOf(page, "Try a short text")).toHaveCount(0);
  await paste(page, TEXT);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(buttonOf(page, "Open a file")).toBeVisible();
  await choose(page, "log.txt", "The text of the file.");
  await expect(cardOf(page)).toContainText("log.txt");
  await expect(boxOf(page)).toHaveValue("The text of the file.");
  await expect(toastOf(page)).toHaveText(KEPT);
});

// MUTATION: a leave to no part does not end the sign (relatedTarget === undefined) -> observed red
test("a file over the page shows where it goes", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  const sign = page.getByText("Drop the file to open it");
  await expect(sign).toHaveCount(0);
  await drag(page, "dragenter");
  await drag(page, "dragover");
  await expect(sign).toBeVisible();
  // From the header to the text box: one enter, then one leave to the text box.
  await drag(page, "dragenter", "textarea");
  await drag(page, "dragleave", "header", "textarea");
  await drag(page, "dragover", "textarea");
  await expect(sign).toBeVisible();
  // Out of the window: a leave to no part. The sign goes at once, not after the time of no events.
  await drag(page, "dragleave", "textarea");
  await expect(sign).toHaveCount(0, { timeout: SOON_MS });
  await drag(page, "dragenter");
  await expect(sign).toBeVisible();
  await drop(page, "log.txt", "The text of the file.");
  await expect(sign).toHaveCount(0);
  await expect(boxOf(page)).toHaveValue("The text of the file.");
});

// MUTATION: the old count of enters and leaves (a leave to a removed part is not counted) -> observed red
test("the sign goes when the drag leaves, also when the part under it was removed", async ({
  page,
  fake,
}) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await paste(page, TEXT);
  await goOf(page).click();
  await expect(platesIn(page, "run")).not.toHaveCount(0);
  const sign = page.getByText("Drop the file to open it");
  // The drag comes in over the header, then goes to the waiting lines of the first row.
  await keep(page, '[data-row="0"] i.sk', "waiting");
  await drag(page, "dragenter");
  await drag(page, "dragenter", "waiting");
  await drag(page, "dragleave", "header", "waiting");
  await expect(sign).toBeVisible();
  // The answers come, and React removes the waiting lines that are under the drag.
  server.release();
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect(page.locator('[data-row="0"] i.sk')).toHaveCount(0);
  // The browser sends the leave of the removed lines to them: it does not get to the window.
  await drag(page, "dragenter", '[data-out="0"]');
  await drag(page, "dragleave", "waiting", '[data-out="0"]');
  await drag(page, "dragover", '[data-out="0"]');
  await expect(sign).toBeVisible();
  // Out of the window.
  await drag(page, "dragleave", '[data-out="0"]');
  await expect(sign).toHaveCount(0, { timeout: SOON_MS });
});

// MUTATION: no timer for a drag that sends no more events -> observed red
test("the sign goes when no event of the drag comes to the page", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  const sign = page.getByText("Drop the file to open it");
  // A part of the page that is not React's, so that the test can remove it.
  await page.evaluate(() => {
    const part = document.createElement("div");
    part.id = "part";
    document.body.append(part);
  });
  await keep(page, "#part", "part");
  await drag(page, "dragenter", "part");
  await drag(page, "dragover", "part");
  await expect(sign).toBeVisible();
  // The part under the drag goes, and the drag leaves the window: its leave goes to the removed
  // part, and no event comes to the page after it.
  await page.evaluate(() => document.querySelector("#part")?.remove());
  await drag(page, "dragleave", "part");
  await expect(sign).toHaveCount(0);
});

// MUTATION: no word when more than one file was dropped -> observed red
test("of more than one dropped file the first opens, and the page says so", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  await drop(page, "first.txt", "The text of the first file.", "header", ["second.txt"]);
  await expect(cardOf(page)).toContainText("first.txt");
  await expect(boxOf(page)).toHaveValue("The text of the first file.");
  await expect(toastOf(page)).toContainText("Only the first file was opened.");
});

// MUTATION: each drop is taken, also one without a file -> observed red
test("a text that the user drags is not a file", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await translate(page, "Please close the gate.");
  const taken = await page.evaluate(() => {
    const dataTransfer = new DataTransfer();
    dataTransfer.setData("text/plain", "gate");
    const event = new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer });
    document.querySelector("textarea")?.dispatchEvent(event);
    return event.defaultPrevented;
  });
  expect(taken).toBe(false);
  await expect(lineOf(page)).toHaveCount(0);
});

// MUTATION: the boot line comes before the notice -> observed red
test("a refused file says so also while the server does not answer", async ({ page, fake }) => {
  await fake("down503");
  await open(page);
  await expect(lineOf(page)).toContainText("No answer from the server");
  await expect(lineOf(page).getByRole("button", { name: "Try again" })).toBeVisible();
  await drop(page, "a.docx", "x");
  await expect(lineOf(page)).toHaveText(
    "This file type is not known. Known types: .txt, .html, .htm",
  );
});
