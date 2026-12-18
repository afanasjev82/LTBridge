// A text of many pieces: the plan, the run, and above all that an incomplete result says so.
import { readFile } from "node:fs/promises";
import type { Page } from "@playwright/test";
import { DOUBLE_CLICK_MS, JUST_ENDED_MS } from "../src/ui/timing";
import {
  answerOf,
  bannerOf,
  boxOf,
  buttonOf,
  expect,
  goOf,
  groupSizeOf,
  isPhone,
  keptBy,
  longText,
  open,
  PIECES,
  panelButtonOf,
  paste,
  plateOf,
  platesIn,
  resultOf,
  rowOf,
  run,
  TEXT,
  test,
  translate,
  type,
} from "./fixtures";

const KEPT = "Not translated, source text kept";
/** The fake returns the source text with the mark: an answer, so not "source text kept". */
const POSSIBLY = "Possibly not translated";

const timeOf = (page: Page) => page.getByTestId("figure-time");

/** The main button ignores a click that comes too soon after another click or the end of a run. */
async function clickGo(page: Page) {
  await page.waitForTimeout(JUST_ENDED_MS + 100);
  await goOf(page).click();
}

/** Collects each state that a plate has at any time, and each text that a screen reader gets. */
async function record(page: Page) {
  await page.addInitScript(() => {
    const states = new Set<string>();
    const spoken: string[] = [];
    Object.assign(window, { states, spoken });
    const look = () => {
      for (const plate of document.querySelectorAll<HTMLElement>("[data-seg]")) {
        states.add(plate.dataset.st ?? "");
      }
      const text = document.querySelector('[aria-live="polite"]')?.textContent;
      if (text && text !== spoken.at(-1)) spoken.push(text);
    };
    new MutationObserver(look).observe(document, {
      subtree: true,
      childList: true,
      characterData: true,
      attributeFilter: ["data-st"],
    });
  });
  return {
    states: () => page.evaluate(() => [...(Reflect.get(window, "states") as Set<string>)]),
    spoken: () => page.evaluate(() => Reflect.get(window, "spoken") as string[]),
  };
}

// MUTATION: the piece view does not move the focus when it takes the place of the text box -> observed red
test("the focus goes to Edit text when the pieces take the place of the text box", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  await boxOf(page).focus();
  await paste(page, TEXT);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(buttonOf(page, "Edit text")).toBeFocused();
  await expect(
    page.getByRole("status").filter({ hasText: "The text is shown in 24 pieces" }),
  ).toHaveCount(1);

  // A click on a plate moves the focus on purpose: the piece view does not take it.
  await buttonOf(page, "Edit text").click();
  await expect(boxOf(page)).toBeFocused();
  await plateOf(page, 7).click();
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(buttonOf(page, "Edit text")).not.toBeFocused();
});

test("planned", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await paste(page, TEXT);

  await expect(platesIn(page, "wait")).toHaveCount(24);
  await expect(plateOf(page, 7)).toHaveAttribute("title", "Piece 7: Waiting");
  await expect(buttonOf(page, "Piece 7: Waiting").first()).toBeVisible();
  await expect(boxOf(page)).toHaveCount(0);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  for (const number of [1, 12, 24]) {
    await expect(rowOf(page, number)).toContainText(PIECES[number - 1] ?? "none");
  }

  const widths = await page
    .locator("[data-seg]")
    .evaluateAll((plates) => plates.map((plate) => plate.getBoundingClientRect().width));
  const lengths = PIECES.map((piece) => piece.length);
  expect(widths.indexOf(Math.max(...widths))).toBe(lengths.indexOf(Math.max(...lengths)));
  expect(widths.indexOf(Math.min(...widths))).toBe(lengths.indexOf(Math.min(...lengths)));

  await expect(goOf(page)).toHaveText("Translate 24 pieces");
  await expect(page.getByTestId("figure-chars")).toHaveText(TEXT.length.toLocaleString("en-US"));
  await expect(page.getByTestId("copy")).toHaveCount(0);

  await buttonOf(page, "Edit text").click();
  await expect(boxOf(page)).toHaveValue(TEXT);
  await expect(boxOf(page)).toBeFocused();
  await expect(platesIn(page, "wait")).toHaveCount(24);
});

test("above 120 pieces a plate names all its pieces", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await paste(page, longText(240));
  await expect(goOf(page)).toHaveText("Translate 240 pieces");
  // Two pieces in a plate at 1380 px. A narrow deck has more.
  const size = await groupSizeOf(page, 240);
  await expect(platesIn(page, "wait")).toHaveCount(Math.ceil(240 / size));
  const name = `Pieces ${3 * size + 1} to ${4 * size}: Waiting`;
  await expect(plateOf(page, 4)).toHaveAttribute("title", name);
  await expect(buttonOf(page, name)).toBeVisible();
  await expect(page.locator("[data-row]")).toHaveCount(240);
});

test("typing shows the plan without the piece view", async ({ page, fake }) => {
  const server = await fake("normal");
  await open(page);
  await type(page, TEXT.slice(0, 5000));
  await page.waitForTimeout(250);
  await type(page, TEXT.slice(5000));
  await expect(page.locator("[data-seg]")).toHaveCount(1);
  await expect(platesIn(page, "wait")).toHaveCount(24);
  await expect(boxOf(page)).toHaveValue(TEXT);
  await expect(page.locator("[data-row]")).toHaveCount(0);
  await expect(goOf(page)).toHaveText("Translate 24 pieces");
  expect(server.log.filter(({ path }) => path === "/translate_plan")).toHaveLength(1);
});

// MUTATION: the line shows only while the state of the plan is `busy` -> observed red
test("the plan waits for a free place", async ({ page, fake }) => {
  const server = await fake("normal");
  await open(page);
  server.set("busy429");
  const lines = await page.evaluateHandle(() => {
    const seen: (string | null)[] = [];
    new MutationObserver(() => {
      const text = document.querySelector('[data-testid="topline"]')?.textContent ?? null;
      if (text !== seen.at(-1)) seen.push(text);
    }).observe(document, { subtree: true, childList: true, characterData: true });
    return seen;
  });
  await paste(page, TEXT);
  const line = page.getByTestId("topline");
  await expect(line).toHaveText("Waiting for a free place on the server");
  await expect(platesIn(page, "wait")).toHaveCount(24, { timeout: 10_000 });
  await expect(line).toHaveCount(0);
  // Three answers were 429. The line did not go away between them.
  expect(server.log.filter(({ path }) => path === "/translate_plan")).toHaveLength(4);
  const shown = (await lines.jsonValue()).filter((text) => text !== null);
  expect(shown).toEqual(["Waiting for a free place on the server"]);
});

test("the estimate needs an earlier run", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await paste(page, TEXT);
  await expect(platesIn(page, "wait")).toHaveCount(24);
  await expect(timeOf(page)).toHaveText("not reported");
  await goOf(page).click();
  await expect(goOf(page)).toHaveText("New translation");
  await clickGo(page);
  await expect(boxOf(page)).toHaveValue("");
  await expect(boxOf(page)).toBeFocused();
  await expect(page.locator("[data-seg]")).toHaveCount(1);

  await paste(page, longText(30));
  await expect(platesIn(page, "wait")).toHaveCount(30);
  await expect(timeOf(page)).toHaveText(/^about \d+ (s|min)$/);
});

// MUTATION: no `draft.replace` in `newTranslation` -> observed red
test("New translation empties a text box that is open", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await run(page);
  await expect(goOf(page)).toHaveText("New translation");
  await buttonOf(page, "Edit text").click();
  await expect(boxOf(page)).toHaveValue(TEXT);
  await clickGo(page);
  await expect(boxOf(page)).toHaveValue("");
  await expect(goOf(page)).toBeDisabled();
});

test("the detected language is shown", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await paste(page, TEXT);
  const button = page.getByRole("button", { name: "Source language: English detected" });
  await expect(button).toHaveText("English detected");
});

test("running", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  await expect(goOf(page)).toHaveText("Cancel");
  await expect(bannerOf(page)).toHaveCount(0);
  const total = PIECES.join("").length + 23 * 2;
  const chars = page.getByTestId("figure-chars");
  await expect(chars).toHaveText(/^[\d,]+ of [\d,]+$/);
  await expect(chars).toContainText(`of ${total.toLocaleString("en-US")}`);
  const bar = page.getByRole("progressbar");
  await expect(bar).toHaveAttribute("aria-valuenow", "0");

  server.release(5);
  await expect(platesIn(page, "ok")).toHaveCount(5);
  await expect(platesIn(page, "run")).toHaveCount(5);
  for (const number of [1, 5]) {
    await expect(answerOf(page, number)).toHaveText(PIECES[number - 1]?.toUpperCase() ?? "none");
  }
  for (const number of [6, 24]) {
    await expect(answerOf(page, number).locator(".sk")).toHaveCount(3);
    await expect(answerOf(page, number)).toHaveText("");
  }
  await expect(timeOf(page)).toContainText(/about \d+:\d\d left$/);
  const done = PIECES.slice(0, 5).join("").length;
  const percent = Math.floor((done * 100) / PIECES.join("").length);
  await expect(bar).toHaveAttribute("aria-valuenow", String(percent));
  await expect(bar).toHaveAttribute("aria-valuemin", "0");
  await expect(bar).toHaveAttribute("aria-valuemax", "100");
});

test("plates fill out of order", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  server.release(1, "last");
  await expect(plateOf(page, 5)).toHaveAttribute("data-st", "ok");
  await expect(plateOf(page, 1)).toHaveAttribute("data-st", "run");
});

test("done", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await run(page);
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect(goOf(page)).toHaveText("New translation");
  await expect(bannerOf(page)).toHaveCount(0);
  await expect(timeOf(page)).toHaveText(/\d s$/);
  await expect(timeOf(page)).not.toContainText("left");
  await expect(answerOf(page, 24).locator("p")).toHaveAttribute("lang", "ru");
  await expect(page.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
});

test("from cache", async ({ page, fake }) => {
  await fake("cacheHits");
  await open(page);
  await run(page);
  await expect(platesIn(page, "cache")).toHaveCount(3);
  for (const number of [5, 14, 23]) {
    await expect(plateOf(page, number)).toHaveAttribute("data-st", "cache");
    await expect(plateOf(page, number)).toHaveAttribute("title", `Piece ${number}: From cache`);
  }
});

// MUTATION: no banner in the phase `done` -> observed red
// MUTATION: the spoken text always says "translated" -> observed red
test("finished with problems", async ({ page, fake }) => {
  const server = await fake("fallbackMark");
  await open(page);
  const { spoken } = await record(page);
  await page.reload();
  if (isPhone(page)) await panelButtonOf(page).click();
  await run(page);
  const banner = bannerOf(page);
  await expect(banner).toContainText(
    "2 pieces are not translated. The rest of the text is complete.",
  );
  for (const number of [7, 18]) {
    await expect(plateOf(page, number)).toHaveAttribute("data-st", "mark");
    await expect(plateOf(page, number)).toHaveAttribute("title", `Piece ${number}: ${POSSIBLY}`);
    await expect(answerOf(page, number)).toContainText(PIECES[number - 1] ?? "none");
    await expect(answerOf(page, number)).toContainText(POSSIBLY);
    await expect(answerOf(page, number).getByRole("button", { name: "Retry" })).toHaveCount(1);
  }
  await expect(page.getByTestId("panel").locator(".big")).toHaveText("22 of 24");
  // All pieces are finished, but not all are translated.
  await expect.poll(spoken).toContain("100 % finished");
  expect(await spoken()).not.toContain("100 % translated");
  if (isPhone(page)) await panelButtonOf(page).click();

  // Also for a user who reads to the end.
  const main = page.getByRole("main");
  expect(await main.evaluate((box) => box.scrollHeight - box.clientHeight)).toBeGreaterThan(1000);
  await rowOf(page, 24).scrollIntoViewIfNeeded();
  await expect(banner).toBeInViewport({ ratio: 1 });

  server.set("normal");
  await buttonOf(page, "Retry 2 pieces").click();
  await expect(banner).toHaveCount(0);
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect(answerOf(page, 7)).toHaveText(PIECES[6]?.toUpperCase() ?? "none");
  expect(server.log.filter(({ path }) => path === "/translate")).toHaveLength(26);
});

test("one row is tried again", async ({ page, fake }) => {
  const server = await fake("fallbackMark");
  await open(page);
  await run(page);
  await expect(bannerOf(page)).toBeVisible();
  server.set("normal");
  await answerOf(page, 18).getByRole("button", { name: "Retry" }).click();
  await expect(bannerOf(page)).toContainText("1 piece is not translated.");
  await expect(buttonOf(page, "Retry 1 piece")).toBeVisible();
  await expect(answerOf(page, 18)).toHaveText(PIECES[17]?.toUpperCase() ?? "none");
});

test("the banner is also above the text box", async ({ page, fake }) => {
  const server = await fake("fallbackMark");
  await open(page);
  await run(page);
  await expect(bannerOf(page)).toBeVisible();
  await buttonOf(page, "Edit text").click();
  await expect(boxOf(page)).toBeVisible();
  await expect(bannerOf(page)).toContainText("2 pieces are not translated.");
  server.set("normal");
  await buttonOf(page, "Retry 2 pieces").click();
  await expect(bannerOf(page)).toHaveCount(0);
  await expect(resultOf(page)).toHaveText(TEXT.toUpperCase(), { useInnerText: true });
});

// MUTATION: the banner always says that the rest is complete -> observed red
test("the banner does not call a text complete that has no translation", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  // Each answer is the text that came, with the mark.
  await page.route("**/translate", async (route) => {
    const { q } = route.request().postDataJSON();
    const body = JSON.stringify({ translatedText: q, fallback: "incomplete" });
    await route.fulfill({ status: 200, contentType: "application/json", body });
  });
  await run(page);
  await expect(bannerOf(page)).toContainText("24 pieces are not translated.");
  await expect(bannerOf(page)).not.toContainText("complete");
});

// MUTATION: the row of a piece without an answer text shows nothing but the note -> observed red
test("a marked html answer that ends in a tag shows the source", async ({ page, fake }) => {
  await fake("fallbackMark");
  await open(page);
  await buttonOf(page, "HTML").click();
  const html = PIECES.map((piece, i) => (i === 6 ? `${piece} <em` : piece));
  await run(page, html.join("\n\n"));
  await expect(plateOf(page, 7)).toHaveAttribute("data-st", "mark");
  await expect(answerOf(page, 7)).toContainText(html[6] ?? "none");
  await expect(answerOf(page, 7)).toContainText(KEPT);
  await expect(answerOf(page, 7).getByRole("button", { name: "Retry" })).toBeVisible();
});

// MUTATION: a piece without an answer gets the state `mark` -> observed red
test("no answer", async ({ page, fake }) => {
  test.slow(); // The page tries again after 2 s and after 8 s.
  await fake("networkCut");
  await open(page);
  await run(page);
  await expect(plateOf(page, 14)).toHaveAttribute("data-st", "fail", { timeout: 20_000 });
  await expect(answerOf(page, 14)).toContainText("No answer from the server");
  await expect(answerOf(page, 14).getByRole("button", { name: "Retry" })).toBeVisible();
  await expect(bannerOf(page)).toContainText(
    "1 piece is not translated. The rest of the text is complete.",
  );
});

// MUTATION: a 429 ends the piece as a failure -> observed red
test("429 is waiting, not a failure", async ({ page, fake }) => {
  const server = await fake("normal");
  const { states } = await record(page);
  await open(page);
  server.set("busy429");
  await run(page);
  await expect(platesIn(page, "ok")).toHaveCount(24, { timeout: 20_000 });
  expect((await states()).sort()).toEqual(["ok", "run", "wait"]);
  await expect(bannerOf(page)).toHaveCount(0);
});

// MUTATION: cancel ends the run, so nothing is left to continue -> observed red
test("cancel and continue", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  server.release(11);
  await expect(platesIn(page, "ok")).toHaveCount(11);
  await page.keyboard.press("Escape");
  await expect(goOf(page)).toHaveText("Continue, 13 left");
  await expect(platesIn(page, "wait")).toHaveCount(13);
  for (const number of [1, 11]) {
    await expect(answerOf(page, number)).toHaveText(PIECES[number - 1]?.toUpperCase() ?? "none");
  }
  await page.getByTestId("copy").click();
  await expect(page.getByText("13 pieces are not translated.")).toBeVisible();

  await clickGo(page);
  server.release();
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect(goOf(page)).toHaveText("New translation");
});

// MUTATION: the button does not look at the end of the run -> observed red
test("a click on Cancel that comes too late deletes nothing", async ({ page, fake }) => {
  // Without a store for the recent translations the page has the only copy of the result.
  await page.addInitScript(() => {
    Object.defineProperty(window, "indexedDB", { get: () => undefined });
  });
  const server = await fake("normal", { hold: true });
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  await expect(goOf(page)).toHaveText("Cancel");
  // One click at the moment when the button changes, and one that is no double click with it:
  // between DOUBLE_CLICK_MS and JUST_ENDED_MS after it. A timer never fires early, so it is near
  // the first limit: the most room for a late timer.
  const later = DOUBLE_CLICK_MS + 100;
  const clicks = await goOf(page).evaluateHandle((button: HTMLElement, later) => {
    const done: { name: string | null; at: number }[] = [];
    const click = () => {
      done.push({ name: button.textContent, at: performance.now() });
      button.click();
    };
    const observer = new MutationObserver(() => {
      observer.disconnect();
      click();
      setTimeout(click, later);
    });
    observer.observe(button, { childList: true, characterData: true, subtree: true });
    return done;
  }, later);
  server.release();
  await expect(platesIn(page, "ok")).toHaveCount(24);
  const names = async () => (await clicks.jsonValue()).map(({ name }) => name);
  await expect.poll(names).toEqual(["New translation", "New translation"]);
  // A timer of the page can come late on a busy machine. The second click is then no longer
  // in the time after the end of the run, and the test would prove nothing.
  const [first, second] = await clicks.jsonValue();
  const gap = (second?.at ?? 0) - (first?.at ?? 0);
  test.skip(gap >= JUST_ENDED_MS, `The second click came ${Math.round(gap)} ms late.`);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(answerOf(page, 24)).toHaveText(PIECES[23]?.toUpperCase() ?? "none");
  await buttonOf(page, "Edit text").click();
  await expect(boxOf(page)).toHaveValue(TEXT);

  // Later the button does what it says.
  await clickGo(page);
  await expect(boxOf(page)).toHaveValue("");
});

// MUTATION: `translate` has no branch for a finished run in pieces -> observed red
test("Ctrl+Enter on a finished text retries only what is not translated", async ({
  page,
  fake,
}) => {
  const server = await fake("fallbackMark");
  const sent = () => server.log.filter(({ path }) => path === "/translate").length;
  await open(page);
  await run(page);
  await expect(bannerOf(page)).toContainText("2 pieces are not translated.");
  expect(sent()).toBe(24);
  server.set("normal");
  await page.keyboard.press("Control+Enter");
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect(bannerOf(page)).toHaveCount(0);
  expect(sent()).toBe(26);

  await page.keyboard.press("Control+Enter");
  // A later request is the proof that the key sent nothing: the page sends in order, so a request
  // of the key would come before the one of "Translate again".
  await plateOf(page, 3).click();
  await page.getByTestId("card").getByRole("button", { name: "Translate again" }).click();
  await expect.poll(sent).toBe(27);
  await expect(platesIn(page, "ok")).toHaveCount(24);
  expect(JSON.parse(server.log.at(-1)?.body ?? "{}")).toMatchObject({
    q: PIECES[2],
    no_cache: true,
  });
  expect(sent()).toBe(27);
  expect(await keptBy(page)).toBe(1);
});

test("a stopped run with problems does not call the rest complete", async ({ page, fake }) => {
  const server = await fake("fallbackMark", { hold: true });
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  server.release(8);
  await expect(platesIn(page, "mark")).toHaveCount(1);
  await expect(platesIn(page, "ok")).toHaveCount(7);
  await page.keyboard.press("Escape");
  await expect(goOf(page)).toHaveText("Continue, 16 left");
  // The 16 that wait and the one with the mark: the same number as at a copy.
  await expect(bannerOf(page)).toHaveText("17 pieces are not translated.");
});

// MUTATION: the name of the file has no `.incomplete-<n>-of-<total>` -> observed red
// MUTATION: the toast of copy has no number -> observed red
test("copy and download repeat the number", async ({ page, context, fake }) => {
  await fake("fallbackMark");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await open(page);
  await run(page);
  await expect(bannerOf(page)).toBeVisible();
  const result = PIECES.map((piece, i) => (i === 6 || i === 17 ? piece : piece.toUpperCase())).join(
    "\n\n",
  );

  await page.getByTestId("copy").click();
  await expect(page.getByText("Copied. 2 pieces are not translated.")).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied.replaceAll("\r\n", "\n")).toBe(result);

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByTestId("download").click(),
  ]);
  expect(download.suggestedFilename()).toBe("translation.ru.incomplete-22-of-24.txt");
  await expect(page.getByText("The download started. 2 pieces are not translated.")).toBeVisible();
  expect(await readFile(await download.path(), "utf8")).toBe(result);
});

// The real server gives such a plan after an engine failure: it counts no tokens then, so the
// pieces have about 200 characters and a plate can stand for more than one piece.
// MUTATION: the page refuses a plan in the mode `bytes` -> observed red
test("a plan in the mode bytes", async ({ page, fake }) => {
  const server = await fake("normal", { bytesMode: true });
  await open(page);
  const text = longText(90);
  await paste(page, text);
  await expect(goOf(page)).toHaveText(/^Translate \d+ pieces$/);
  const pieces = Number((await goOf(page).textContent())?.match(/\d+/)?.[0]);
  expect(pieces).toBeGreaterThan(120);
  // Above 120 pieces a plate stands for more than one piece. A narrow deck has more in one.
  const plates = Math.ceil(pieces / (await groupSizeOf(page, pieces)));
  await expect(platesIn(page, "wait")).toHaveCount(plates);
  await expect(page.locator("[data-row]")).toHaveCount(pieces);
  await goOf(page).click();
  await expect(goOf(page)).toHaveText("New translation", { timeout: 20_000 });
  await expect(platesIn(page, "ok")).toHaveCount(plates);
  await expect(bannerOf(page)).toHaveCount(0);
  expect(server.log.filter(({ path }) => path === "/translate")).toHaveLength(pieces);
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByTestId("download").click(),
  ]);
  expect(await readFile(await download.path(), "utf8")).toBe(text.toUpperCase());
});

test("kept attribute texts are said", async ({ page, fake }) => {
  const server = await fake("normal", { keptAttributeTexts: 12, keptScriptTexts: 2, hold: true });
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  const main = page.getByRole("main");
  await expect(main).not.toContainText("stay in the source language");
  server.release();
  await expect(main).toContainText("12 attribute texts stay in the source language");
  await expect(main).toContainText("2 scripts have texts that stay in the source language");
  // The result in one piece says the same.
  await buttonOf(page, "Edit text").click();
  await expect(resultOf(page)).toBeVisible();
  await expect(main).toContainText("12 attribute texts stay in the source language");
});

// MUTATION: `Kept` does not look at the way -> observed red
test("a text that goes whole keeps no attribute text", async ({ page, fake }) => {
  const server = await fake("normal", {
    keptAttributeTexts: 12,
    keptScriptTexts: 2,
    pieceChars: 100_000,
  });
  await open(page);
  await translate(page, TEXT);
  await expect(resultOf(page)).toBeVisible();
  expect(server.log.filter(({ path }) => path === "/translate")).toHaveLength(1);
  await expect(page.getByRole("main")).not.toContainText("stay in the source language");
});

// MUTATION: the row has "Retry" -> observed red
// MUTATION: the button of the banner counts each piece that is not translated -> observed red
test("a too long piece", async ({ page, fake }) => {
  const server = await fake("normal", { requestBytes: 600 });
  await open(page);
  await paste(page, `${TEXT}\n\n${"long".repeat(250)}`);
  await expect(page.locator("[data-seg]")).toHaveCount(25);
  await expect(goOf(page)).toHaveText("Translate 24 pieces");
  await goOf(page).click();
  await expect(bannerOf(page)).toHaveText(
    "1 piece is not translated. The rest of the text is complete.",
  );
  await expect(answerOf(page, 25)).toContainText("Not translated, too long");
  await expect(rowOf(page, 25).getByRole("button", { name: "Retry" })).toHaveCount(0);
  await expect(page.getByRole("main").getByRole("button", { name: /^Retry/ })).toHaveCount(0);
  expect(server.log.filter(({ path }) => path === "/translate")).toHaveLength(24);
});

test("the progress bar speaks at each 10 %", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  const { spoken } = await record(page);
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  for (let done = 1; done <= 24; done++) {
    server.release(1);
    await expect(platesIn(page, "ok")).toHaveCount(done);
  }
  const texts = await spoken();
  for (const text of texts) expect(text).toMatch(/^\d+ % translated$/);
  const numbers = texts.map((text) => Number.parseInt(text, 10));
  expect(numbers).toEqual([10, 20, 30, 40, 50, 60, 70, 80, 90, 100]);
});

// MUTATION: no listener for `beforeunload` -> observed red
test("leaving during a run asks first", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  const asked: string[] = [];
  page.on("dialog", (dialog) => {
    asked.push(dialog.type());
    void dialog.dismiss();
  });
  await page.close({ runBeforeUnload: true });
  await expect.poll(() => asked).toEqual(["beforeunload"]);
  // The user stays, and the run goes on.
  server.release();
  await expect(platesIn(page, "ok")).toHaveCount(24);
  // Until the store has the result, the page asks too.
  const asks = () =>
    page.evaluate(() => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event);
      return event.defaultPrevented;
    });
  await expect.poll(asks).toBe(false);
  await page.reload();
  expect(asked).toHaveLength(1);
});

// MUTATION: a change keeps the run -> observed red
test("a change after a run starts a new plan", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await run(page);
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect.poll(() => keptBy(page)).toBe(1);

  await buttonOf(page, "Target language: Russian").click();
  await page.getByRole("option", { name: "Estonian" }).click();
  await expect(platesIn(page, "wait")).toHaveCount(24);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(page.getByRole("main")).not.toContainText(PIECES[0]?.toUpperCase() ?? "none");
  await expect(goOf(page)).toHaveText("Translate 24 pieces");
  await expect(page.getByTestId("copy")).toHaveCount(0);
  expect(await keptBy(page)).toBe(1);
});

test("parallel limit over HTTP/1.1", async ({ page, fake }) => {
  const server = await fake("normal", { parallel: 16, hold: true });
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  server.release();
  await expect(platesIn(page, "ok")).toHaveCount(24);
  expect(server.peak()).toBe(5);
});

// MUTATION: `showPiece` scrolls one time only -> observed red on the phone
test("a plate shows its piece", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await type(page, TEXT);
  await expect(platesIn(page, "wait")).toHaveCount(24);
  // Also from the text box.
  await plateOf(page, 20).click();
  await expect(rowOf(page, 20)).toHaveAttribute("aria-current", "true");
  await expect(plateOf(page, 20)).toHaveAttribute("aria-current", "true");
  await expect(page.locator('[data-pier="19"]')).toBeInViewport();
  await page.locator('[data-pier="20"]').click();
  await expect(plateOf(page, 21)).toHaveAttribute("aria-current", "true");
  await expect(page.locator('[data-seg][aria-current="true"]')).toHaveCount(1);
});
