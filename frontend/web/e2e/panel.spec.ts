// The details panel: the tiles, the card of one piece, the keyboard, and a text of very many pieces.
import type { Page } from "@playwright/test";
import {
  answerOf,
  bannerOf,
  boxOf,
  expect,
  goOf,
  groupSizeOf,
  inText,
  isPhone,
  longText,
  open,
  openPanel,
  PIECES,
  panelButtonOf,
  panelOf,
  paste,
  plateOf,
  platesIn,
  resultOf,
  rowOf,
  run,
  test,
  translate,
} from "./fixtures";

const tilesIn = (page: Page) => page.locator("[data-tile]");
const tileOf = (page: Page, number: number) => page.locator(`[data-tile="${number - 1}"]`);
const cardOf = (page: Page) => page.getByTestId("card");
const windowOf = (page: Page) => page.getByRole("dialog");
const pierOf = (page: Page, number: number) => page.locator(`[data-pier="${number - 1}"]`);
/** The value of one line of the card. */
const lineOf = (page: Page, name: string) => cardOf(page).locator(`dt:text-is("${name}") + dd`);

async function closePanel(page: Page) {
  if (!isPhone(page)) await panelButtonOf(page).click();
  await expect(panelOf(page)).toHaveCount(0);
}

/** A click on a tile. On a phone the panel then closes, and the card window shows the piece. */
async function pickTile(page: Page, number: number) {
  await openPanel(page);
  await tileOf(page, number).click();
  await expect(panelOf(page)).toHaveCount(isPhone(page) ? 0 : 1);
}

async function expectSelected(page: Page, number: number) {
  // On a phone the tiles are in the panel, which a tile click closed.
  await openPanel(page);
  for (const part of [tileOf(page, number), plateOf(page, number), rowOf(page, number)]) {
    await expect(part).toHaveAttribute("aria-current", "true");
  }
  await expect(page.locator('[aria-current="true"]')).toHaveCount(3);
}

test("the plan in the panel", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await openPanel(page);
  await expect(panelOf(page)).toContainText("A long text shows its pieces here.");
  await paste(page, longText(24));
  await expect(panelOf(page).locator(".big")).toHaveText("24 pieces");
  const lengths = PIECES.map((piece) => piece.length);
  const sizes = `${Math.min(...lengths)} to ${Math.max(...lengths)} characters each`;
  await expect(panelOf(page)).toContainText(sizes);
  await expect(tilesIn(page)).toHaveCount(24);
  await expect(tileOf(page, 7)).toHaveText("7");
  await expect(tileOf(page, 7)).toHaveAttribute("title", "Piece 7: Waiting");
  await expect(cardOf(page)).toHaveCount(0);
});

test("the number of translated pieces follows the run", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await openPanel(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  server.release(5);
  await expect(panelOf(page).locator(".big")).toHaveText("5 of 24");
  await expect(panelOf(page)).toContainText(/pieces, \d+ % of the text/);
  // On a phone the first Esc closes the panel over the text, the second one stops the run.
  if (isPhone(page)) await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");
  await openPanel(page);
  await expect(panelOf(page)).toContainText("stopped, finished pieces kept");
});

test("a click selects the piece in all three places", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await paste(page, longText(24));
  await openPanel(page);
  await pickTile(page, 9);
  await expectSelected(page, 9);
  await expect(rowOf(page, 9)).toBeInViewport();

  await plateOf(page, 20).click();
  await expectSelected(page, 20);
  await expect(rowOf(page, 20)).toBeInViewport();

  // On a phone the panel lies over the rows.
  if (isPhone(page)) await panelButtonOf(page).click();
  // A click on the source text edits it, so the answer selects the piece.
  await answerOf(page, 21).click({ position: { x: 20, y: 20 } });
  if (isPhone(page)) await panelButtonOf(page).click();
  await expectSelected(page, 21);
  await expect(windowOf(page)).toHaveCount(0);
  await expect(cardOf(page)).toContainText("Piece 21 of 24");
});

// MUTATION: the row does not look at the selection of the user -> observed red
test("a text that the user marks selects no piece", async ({ page, fake }) => {
  test.skip(isPhone(page), "There is no mouse.");
  await fake("normal");
  await open(page);
  await paste(page, longText(24));
  const box = await rowOf(page, 2).locator(".src").boundingBox();
  if (!box) throw new Error("no row");
  await page.mouse.move(box.x + 40, box.y + 30);
  await page.mouse.down();
  await page.mouse.move(box.x + 200, box.y + 30, { steps: 4 });
  await page.mouse.up();
  expect(await page.evaluate(() => String(getSelection()))).not.toBe("");
  await expect(rowOf(page, 2)).not.toHaveAttribute("aria-current");
});

// MUTATION: a number that was not reported is 0 -> observed red
test("the card shows the figures", async ({ page, fake }) => {
  await fake("cacheHits");
  await open(page);
  await run(page);
  await expect(goOf(page)).toHaveText("New translation");
  await openPanel(page);

  await pickTile(page, 3);
  const size = PIECES[2]?.length ?? 0;
  await expect(cardOf(page)).toContainText("Piece 3 of 24");
  await expect(lineOf(page, "State")).toHaveText("Translated");
  await expect(lineOf(page, "Characters")).toHaveText(String(size));
  await expect(lineOf(page, "Time")).toHaveText(/\d s$/);
  await expect(lineOf(page, "Tokens out")).toHaveText(String(Math.ceil(size / 4)));
  await expect(lineOf(page, "Repairs")).toHaveText("0");

  // An answer from the cache brings no tokens. The page never shows a 0 for that.
  await pickTile(page, 5);
  await expect(lineOf(page, "State")).toHaveText("From cache");
  await expect(lineOf(page, "Tokens out")).toHaveText("not reported");
  await expect(cardOf(page).getByRole("button")).toHaveText("Translate again");
});

test("a piece that waits has no figures and no button", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await paste(page, longText(24));
  await openPanel(page);
  await tileOf(page, 3).click();
  await expect(lineOf(page, "State")).toHaveText("Waiting");
  await expect(cardOf(page).locator("dt")).toHaveText(["State", "Characters"]);
  await expect(cardOf(page).getByRole("button")).toHaveCount(0);
});

// MUTATION: "Translate again" calls `controller.retry` -> observed red
test("translate again sends no_cache", async ({ page, fake }) => {
  const server = await fake("normal");
  await open(page);
  await run(page);
  await expect(goOf(page)).toHaveText("New translation");
  await openPanel(page);
  await pickTile(page, 3);
  const before = server.log.length;
  await cardOf(page).getByRole("button", { name: "Translate again" }).click();
  await expect.poll(() => server.log.length).toBe(before + 1);
  const body = JSON.parse(server.log.at(-1)?.body ?? "");
  expect(body).toMatchObject({ no_cache: true, q: PIECES[2], piece: true });
  await expect(plateOf(page, 3)).toHaveAttribute("data-st", "ok");
});

// MUTATION: the row does not look at `retryFailed` -> observed red
test("a new try that fails keeps the good translation and says so", async ({ page, fake }) => {
  const server = await fake("normal");
  await open(page);
  await run(page);
  await expect(goOf(page)).toHaveText("New translation");
  await openPanel(page);
  await pickTile(page, 7);
  server.set("fallbackMark");
  await cardOf(page).getByRole("button", { name: "Translate again" }).click();
  const said = "The new try gave no better result. The older translation stays.";
  await expect(answerOf(page, 7)).toContainText(said);
  // On a phone the card window closed after the click. The panel has the card too.
  await openPanel(page);
  await expect(cardOf(page)).toContainText(said);
  await expect(answerOf(page, 7)).toContainText(PIECES[6]?.toUpperCase() ?? "none");
  await expect(panelOf(page).locator(".big")).toHaveText("24 of 24");
  await expect(bannerOf(page)).toHaveCount(0);
});

test("retry this piece", async ({ page, fake }) => {
  test.slow(); // The page tries again after 2 s and after 8 s.
  const server = await fake("networkCut");
  await open(page);
  await run(page);
  await expect(bannerOf(page)).toBeVisible({ timeout: 20_000 });
  server.set("normal");
  await openPanel(page);
  await pickTile(page, 14);
  await expect(lineOf(page, "State")).toHaveText("No answer from the server");
  const before = server.log.length;
  await cardOf(page).getByRole("button", { name: "Retry this piece" }).click();
  await expect(bannerOf(page)).toHaveCount(0);
  await expect(plateOf(page, 14)).toHaveAttribute("data-st", "ok");
  expect(server.log).toHaveLength(before + 1);
});

// MUTATION: the card does not look at `why` -> observed red
test("the card of a too long piece has no retry", async ({ page, fake }) => {
  await fake("normal", { requestBytes: 600 });
  await open(page);
  await openPanel(page);
  await run(page, `${longText(24)}\n\n${"long".repeat(250)}`);
  await expect(bannerOf(page)).toBeVisible();
  await tileOf(page, 25).click();
  await expect(lineOf(page, "State")).toHaveText("Not translated, too long");
  await expect(cardOf(page).locator("dt")).toHaveText(["State", "Characters"]);
  await expect(cardOf(page).getByRole("button")).toHaveCount(0);
});

// MUTATION: each plate and each tile is a tab stop -> observed red
test("arrow keys move between plates and between tiles", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await paste(page, longText(24));
  await openPanel(page);
  for (const partOf of [plateOf, tileOf]) {
    await partOf(page, 2).focus();
    await page.keyboard.press("ArrowRight");
    await expect(partOf(page, 3)).toBeFocused();
    await expectSelected(page, 3);
    await expect(rowOf(page, 3)).toBeInViewport();
    await page.keyboard.press("ArrowLeft");
    await page.keyboard.press("ArrowLeft");
    await expect(partOf(page, 1)).toBeFocused();
    await page.keyboard.press("ArrowLeft");
    await expect(partOf(page, 1)).toBeFocused();
    await expectSelected(page, 1);
    await partOf(page, 24).focus();
    await page.keyboard.press("ArrowRight");
    await expect(partOf(page, 24)).toBeFocused();
  }
  await expect(page.locator('[data-seg]:not([tabindex="-1"])')).toHaveCount(1);
  await expect(page.locator('[data-tile]:not([tabindex="-1"])')).toHaveCount(1);
  // The tab stop is the selected piece.
  await pickTile(page, 9);
  await openPanel(page);
  await expect(plateOf(page, 9)).toHaveAttribute("tabindex", "0");
  await expect(tileOf(page, 9)).toHaveAttribute("tabindex", "0");
});

// MUTATION: the tiles show each piece -> observed red
// MUTATION: a plate click selects the first piece of the plate -> observed red
test("above 120 pieces", async ({ page, fake }) => {
  const server = await fake("fallbackMark", { hold: true });
  await open(page);
  await openPanel(page);
  await paste(page, longText(300));
  await expect(goOf(page)).toHaveText("Translate 300 pieces");
  const size = await groupSizeOf(page, 300);
  expect(size).toBeGreaterThanOrEqual(3);
  await expect(page.locator("[data-seg]")).toHaveCount(Math.ceil(300 / size));
  await expect(plateOf(page, 1)).toHaveAttribute("title", `Pieces 1 to ${size}: Waiting`);
  await expect(tilesIn(page)).toHaveCount(0);

  const field = panelOf(page).getByLabel("Go to piece");
  await field.fill("250");
  await field.press("Enter");
  await expect(rowOf(page, 250)).toBeInViewport();
  await expect(rowOf(page, 250)).toHaveAttribute("aria-current", "true");
  await expect(cardOf(page)).toContainText("Piece 250 of 300");
  // On a phone "Go to piece" closed the panel, and the card window shows the piece.
  await openPanel(page);
  await field.fill("301");
  await field.press("Enter");
  await expect(cardOf(page)).toContainText("Piece 250 of 300");

  await goOf(page).click();
  await expect(tilesIn(page)).toHaveText(["1", "2", "3", "4", "5"]);
  server.release(1);
  await expect(tilesIn(page)).toHaveText(["2", "3", "4", "5", "6"]);
  const share = await plateOf(page, 1).evaluate((plate) => plate.style.getPropertyValue("--p"));
  expect(share).toMatch(/^[\d.]+%$/);
  expect(Number.parseFloat(share)).toBeGreaterThan(0);
  expect(Number.parseFloat(share)).toBeLessThan(100);

  server.release();
  await expect(goOf(page)).toHaveText("New translation", { timeout: 20_000 });
  await expect(tilesIn(page)).toHaveText(["7", "18"]);
  await expect(panelOf(page).locator(".big")).toHaveText("298 of 300");

  // The plate of pieces 16 to 18 (or more) selects piece 18, which is not translated.
  await plateOf(page, Math.floor(17 / size) + 1).click();
  await expect(cardOf(page)).toContainText("Piece 18 of 300");
  await expect(rowOf(page, 18)).toHaveAttribute("aria-current", "true");
});

test.describe("a narrow deck", () => {
  test.use({ viewport: { width: 360, height: 740 } });

  // MUTATION: groupPlates in Bridge.tsx without maxPlatesFor -> observed red
  test("a plate stays at least 4 px wide, and the plates fit", async ({ page, fake }) => {
    await fake("normal");
    await open(page);
    await paste(page, longText(120));
    await expect(goOf(page)).toHaveText("Translate 120 pieces");
    const widths = await page
      .locator("[data-seg]")
      .evaluateAll((all) => all.map((plate) => plate.getBoundingClientRect().width));
    expect(widths.length).toBeLessThan(120);
    expect(Math.min(...widths)).toBeGreaterThanOrEqual(4);
    const deck = page.locator(".deck");
    const fits = await deck.evaluate((element) => element.scrollWidth <= element.clientWidth);
    expect(fits).toBe(true);
  });
});

// MUTATION: a group with a piece that waits is filled as a whole -> observed red
test("a group of pieces is filled by its share", async ({ page, fake }) => {
  test.skip(isPhone(page), "A narrow deck has more pieces in a plate. 1380 px has three.");
  const server = await fake("normal", { hold: true });
  await open(page);
  await run(page, longText(300));
  await expect(platesIn(page, "run")).toHaveCount(2);
  const fill = (number: number) =>
    plateOf(page, number).evaluate(
      (plate) =>
        Number.parseFloat(getComputedStyle(plate, "::after").width) /
        plate.getBoundingClientRect().width,
    );
  server.release(4);
  await expect.poll(() => fill(2)).toBeGreaterThan(0.2);
  await page.keyboard.press("Escape");
  // Of the pieces 4 to 6 one is translated, and the others wait.
  await expect(plateOf(page, 2)).toHaveAttribute("data-st", "wait");
  await expect.poll(() => fill(1)).toBeCloseTo(1, 1);
  await expect.poll(() => fill(2)).toBeGreaterThan(0.2);
  expect(await fill(2)).toBeLessThan(0.5);
  expect(await fill(3)).toBe(0);
});

test("the counts", async ({ page, fake }) => {
  const server = await fake("cacheHits");
  await open(page);
  await openPanel(page);
  const countOf = (name: string) => panelOf(page).locator(`.kv3 dt:text-is("${name}") + dd`);
  await run(page);
  await expect(countOf("From cache")).toHaveText("3");
  await expect(countOf("Repairs")).toHaveText("0");
  await expect(countOf("Not translated")).toHaveText("0");

  server.set("fallbackMark");
  await page.reload();
  await openPanel(page);
  await run(page);
  await expect(countOf("Not translated")).toHaveText("2");
  await expect(countOf("From cache")).toHaveText("0");
  await expect(panelOf(page)).toContainText("pieces translated, 2 not translated");
});

// MUTATION: the card is only in the panel -> observed red
// MUTATION: the arrow keys open the card -> observed red
// MUTATION: the panel button keeps the place of the last click -> observed red
test("with the panel closed the card opens at the clicked part", async ({ page, fake }) => {
  const server = await fake("normal");
  await open(page);
  await run(page);
  await expect(goOf(page)).toHaveText("New translation");
  await closePanel(page);

  await plateOf(page, 3).click();
  await expect(windowOf(page)).toContainText("Piece 3 of 24");
  await plateOf(page, 9).click();
  await expect(windowOf(page)).toContainText("Piece 9 of 24");
  await expect(windowOf(page)).toHaveCount(1);
  await expect(windowOf(page)).toBeInViewport({ ratio: 1 });
  await page.keyboard.press("Escape");
  await expect(windowOf(page)).toHaveCount(0);

  await pierOf(page, 10).scrollIntoViewIfNeeded();
  await answerOf(page, 10).click({ position: { x: 20, y: 20 } });
  await expect(windowOf(page)).toContainText("Piece 10 of 24");
  await expect(windowOf(page)).toBeInViewport({ ratio: 1 });
  const before = server.log.length;
  await windowOf(page).getByRole("button", { name: "Translate again" }).click();
  await expect(windowOf(page)).toHaveCount(0);
  await expect.poll(() => server.log.length).toBe(before + 1);

  // With the keys the focus stays on the plates, and Enter opens the card.
  await plateOf(page, 2).focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await expect(plateOf(page, 4)).toBeFocused();
  await expect(windowOf(page)).toHaveCount(0);
  await page.keyboard.press("Enter");
  await expect(windowOf(page)).toContainText("Piece 4 of 24");
  await expect(windowOf(page).getByRole("button", { name: "Translate again" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(plateOf(page, 4)).toBeFocused();
  await expect(windowOf(page)).toHaveCount(0);

  // With the panel open the card is there, and no window opens.
  await panelButtonOf(page).click();
  await expect(cardOf(page)).toContainText("Piece 4 of 24");
  await plateOf(page, 5).click();
  await expect(cardOf(page)).toContainText("Piece 5 of 24");
  await expect(windowOf(page)).toHaveCount(0);
  await panelButtonOf(page).click();
  await expect(windowOf(page)).toHaveCount(0);
});

// MUTATION: the card opens at the pier -> observed red
// MUTATION: a click of the keyboard also uses the place of the pointer -> observed red
test("the card opens at the pointer, also in a row that is higher than the window", async ({
  page,
  fake,
}) => {
  await fake("normal", { pieceChars: 6000 });
  await open(page);
  await run(page, longText(120).replaceAll("\n\n", " "));
  await expect(goOf(page)).toHaveText("New translation");
  await closePanel(page);
  // On a phone the answer is under the source text, which is higher than the window.
  await answerOf(page, 1).evaluate((answer) => answer.scrollIntoView());
  const row = await answerOf(page, 1).boundingBox();
  if (!row) throw new Error("no row");
  const y = row.y + 60;
  await page.mouse.click(row.x + 30, y);
  await expect(windowOf(page)).toBeInViewport({ ratio: 1 });
  const card = await windowOf(page).boundingBox();
  if (!card) throw new Error("no card");
  expect(Math.min(Math.abs(card.y - y), Math.abs(card.y + card.height - y))).toBeLessThan(12);
  await page.keyboard.press("Escape");
  await expect(windowOf(page)).toHaveCount(0);
  await pierOf(page, 1).focus();
  await page.keyboard.press("Enter");
  await expect(windowOf(page)).toBeInViewport({ ratio: 1 });
  const pier = await pierOf(page, 1).boundingBox();
  const byKey = await windowOf(page).boundingBox();
  if (!pier || !byKey) throw new Error("no pier or no card");
  expect(Math.abs(byKey.x - (pier.x + pier.width / 2))).toBeLessThan(12);
});

// MUTATION: the row handles each click in it -> observed red
test("a retry in a row opens no card", async ({ page, fake }) => {
  const server = await fake("fallbackMark");
  await open(page);
  await run(page);
  await expect(bannerOf(page)).toBeVisible();
  await closePanel(page);
  server.set("normal");
  await answerOf(page, 7).getByRole("button", { name: "Retry" }).click();
  await expect(platesIn(page, "ok")).toHaveCount(23);
  await expect(windowOf(page)).toHaveCount(0);
});

test("phone", async ({ page, fake }) => {
  test.skip(!isPhone(page), "The panel is beside the text.");
  await fake("normal");
  await open(page);
  await paste(page, longText(24));
  await expect(platesIn(page, "wait")).toHaveCount(24);
  const button = panelButtonOf(page);
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(panelOf(page)).toHaveCount(0);
  const before = await page.getByRole("main").boundingBox();

  await button.click();
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await expect(tilesIn(page)).toHaveCount(24);
  await expect(tileOf(page, 24)).toBeInViewport({ ratio: 1 });
  // The text below it does not change its size.
  expect(await page.getByRole("main").boundingBox()).toEqual(before);

  await button.click();
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(panelOf(page)).toHaveCount(0);
});

// MUTATION: the opacity rule of a group is gone -> observed red
// MUTATION: a running group has no inset outline -> observed red
test("a running group has its own sign and a full share", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await run(page, longText(300));
  const group = page.locator('[data-seg][data-group][data-st="run"]').first();
  await expect(group).toBeVisible();
  const { sign, share } = await group.evaluate((plate) => ({
    sign: getComputedStyle(plate, "::before").boxShadow,
    share: getComputedStyle(plate, "::after").opacity,
  }));
  expect(sign).toContain("inset");
  expect(sign).toContain("2px");
  expect(share).toBe("1");
  server.release();
  await expect(goOf(page)).toHaveText("New translation", { timeout: 20_000 });
});

for (const [name, options, repairs] of [
  ["the sum of the finished pieces", { repairs: 2 }, "48"],
  ["not reported without statistics", { noStats: true }, "not reported"],
] as const) {
  // MUTATION: the panel counts the repairs with counts() again -> observed red
  test(`the repairs: ${name}`, async ({ page, fake }) => {
    await fake("normal", options);
    await open(page);
    await openPanel(page);
    const countOf = (what: string) => panelOf(page).locator(`.kv3 dt:text-is("${what}") + dd`);
    await paste(page, longText(24));
    // Before the start nothing is repaired.
    await expect(countOf("Repairs")).toHaveText("0");
    await goOf(page).click();
    await expect(goOf(page)).toHaveText("New translation");
    await expect(countOf("Repairs")).toHaveText(repairs);
    await tileOf(page, 3).click();
    await expect(lineOf(page, "Repairs")).toHaveText(repairs === "48" ? "2" : repairs);
  });
}

for (const [name, options, cache] of [
  ["a cache state in the answers", {}, "0"],
  // LTBridge alone has no response cache, so its answers name no cache state.
  ["no cache state", { noCache: true }, "not reported"],
  ["no statistics", { noStats: true }, "not reported"],
] as const) {
  // MUTATION: the count "From cache" is fmtNumber(counts().cache) again -> observed red
  test(`the count from cache: ${name}`, async ({ page, fake }) => {
    await fake("normal", options);
    await open(page);
    await openPanel(page);
    const countOf = (what: string) => panelOf(page).locator(`.kv3 dt:text-is("${what}") + dd`);
    await paste(page, longText(24));
    // Before the start nothing is from the cache.
    await expect(countOf("From cache")).toHaveText("0");
    await goOf(page).click();
    await expect(goOf(page)).toHaveText("New translation");
    await expect(countOf("From cache")).toHaveText(cache);
  });
}

// MUTATION: the card shows the message as the state -> observed red
test("the card of a refused piece has the state and the error on its own line", async ({
  page,
  fake,
}) => {
  await fake("normal", { refusePiece: 4 });
  await open(page);
  await run(page);
  await expect(bannerOf(page)).toBeVisible();
  await openPanel(page);
  await tileOf(page, 5).click();
  await expect(lineOf(page, "State")).toHaveText("Not translated, source text kept");
  await expect(cardOf(page).getByTestId("card-message")).toHaveText("The fake refuses this piece");
  // A piece without an answer has no second line with the same words.
  await expect(answerOf(page, 5)).toContainText("The fake refuses this piece");
});

// MUTATION: tryPiece does not give the waiting text first -> observed red
test("a new try after a change of the text sends nothing", async ({ page, fake }) => {
  test.skip(isPhone(page), "The panel lies over the text box.");
  const server = await fake("normal");
  await page.clock.install();
  await open(page);
  await openPanel(page);
  await run(page);
  await expect(goOf(page)).toHaveText("New translation");
  await tileOf(page, 3).click();
  await page.getByRole("button", { name: "Edit text", exact: true }).click();
  const now = await page.evaluate(() => Date.now());
  await page.clock.pauseAt(now + 1000);
  // The text box gives this text after 150 ms, and the clock does not move.
  await boxOf(page).evaluate((box: HTMLTextAreaElement) => {
    box.value = "Another text.";
    box.dispatchEvent(new InputEvent("input", { bubbles: true }));
  });
  const sent = server.log.filter(({ path }) => path === "/translate").length;
  await cardOf(page).getByRole("button", { name: "Translate again" }).click();
  await expect(boxOf(page)).toHaveValue("Another text.");
  await expect(goOf(page)).toHaveText("Translate");
  expect(server.log.filter(({ path }) => path === "/translate")).toHaveLength(sent);
  await page.clock.resume();
});

// MUTATION: tryPiece does not move the focus -> observed red
test("after a new try in the panel the focus is on the tile of the piece", async ({
  page,
  fake,
}) => {
  const server = await fake("fallbackMark");
  await open(page);
  await run(page);
  await expect(bannerOf(page)).toBeVisible();
  await openPanel(page);
  server.set("normal");
  // A plate keeps the panel open, also on a phone: a tile there opens the card window.
  await plateOf(page, 7).click();
  await cardOf(page).getByRole("button", { name: "Retry this piece" }).click();
  await expect(tileOf(page, 7)).toBeFocused();
  await plateOf(page, 3).click();
  await cardOf(page).getByRole("button", { name: "Translate again" }).click();
  await expect(tileOf(page, 3)).toBeFocused();
  await expect(platesIn(page, "ok")).toHaveCount(23);
});

// MUTATION: tryPiece does not move the focus -> observed red
test("after a new try in the window the focus is on the pier of the piece", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  await run(page);
  await expect(goOf(page)).toHaveText("New translation");
  await closePanel(page);
  await answerOf(page, 10).click({ position: { x: 20, y: 20 } });
  await windowOf(page).getByRole("button", { name: "Translate again" }).click();
  await expect(windowOf(page)).toHaveCount(0);
  await expect(pierOf(page, 10)).toBeFocused();
});

// MUTATION: the tiles do not look for a lost focus -> observed red
// MUTATION: partOfPiece gives the pier also under the open panel of a phone -> observed red
test("when the tile with the focus goes away, the pier of the piece gets the focus", async ({
  page,
  fake,
}) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await openPanel(page);
  await run(page, longText(300));
  await expect(tilesIn(page)).toHaveText(["1", "2", "3", "4", "5"]);
  await tileOf(page, 1).focus();
  server.release(1);
  await expect(tilesIn(page)).toHaveText(["2", "3", "4", "5", "6"]);
  // On a phone the open panel lies over the pier: the panel button gets the focus.
  await expect(isPhone(page) ? panelButtonOf(page) : pierOf(page, 1)).toBeFocused();
  server.release();
});

// MUTATION: a run that is stopped still shows Retry in the row -> observed red
// MUTATION: a run that is stopped still shows Retry this piece in the card -> observed red
// MUTATION: a run that is stopped still shows Translate again in the card -> observed red
test("a stopped run has no Retry, Continue is the next step", async ({ page, fake }) => {
  const server = await fake("fallbackMark", { hold: true });
  await open(page);
  await openPanel(page);
  await run(page);
  server.release(10);
  await expect(answerOf(page, 7)).toContainText("Possibly not translated");
  // While the run goes on, the card of a good piece has "Translate again". A plate keeps the
  // panel open, also on a phone.
  await plateOf(page, 1).click();
  await expect(cardOf(page)).toContainText("Piece 1 of");
  await expect(cardOf(page).getByRole("button", { name: "Translate again" })).toHaveCount(1);
  // On a phone the first Esc closes the panel over the text, the second one stops the run.
  if (isPhone(page)) await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");
  await expect(goOf(page)).toHaveText(/^Continue/);
  await openPanel(page);
  // A new try of a good piece sends all waiting pieces too, so it is not there either.
  await expect(cardOf(page).getByRole("button", { name: "Translate again" })).toHaveCount(0);
  await expect(answerOf(page, 7).getByRole("button", { name: "Retry" })).toHaveCount(0);
  await plateOf(page, 7).click();
  await expect(cardOf(page).getByRole("button", { name: "Retry this piece" })).toHaveCount(0);
  server.release();
  // The keyboard: a second click on the main button within 500 ms is ignored.
  await page.keyboard.press("Control+Enter");
  await expect(goOf(page)).toHaveText("New translation");
  await expect(answerOf(page, 7).getByRole("button", { name: "Retry" })).toHaveCount(1);
  await expect(cardOf(page).getByRole("button", { name: "Retry this piece" })).toHaveCount(1);
  await plateOf(page, 1).click();
  await expect(cardOf(page).getByRole("button", { name: "Translate again" })).toHaveCount(1);
});

for (const [name, scenario, noCache, cache, repairs, state] of [
  ["normal", "normal", false, "No", "0", "Translated"],
  ["cacheHits", "cacheHits", false, "Yes", "not reported", "From cache"],
  // LTBridge alone has no response cache, so its answers name no cache state.
  ["no cache", "normal", true, "not reported", "0", "Translated"],
] as const) {
  // MUTATION: a text that goes whole shows the sentence for a long text -> observed red
  // MUTATION: no row "State" in the list of a text that goes whole -> observed red
  // MUTATION: the fake ignores `noCache` -> observed red in the row "no cache"
  test(`the panel of a text that goes whole: ${name}`, async ({ page, fake }) => {
    await fake(scenario, { noCache });
    await open(page);
    await openPanel(page);
    await expect(panelOf(page)).toContainText("A long text shows its pieces here.");
    await inText(page, () =>
      boxOf(page).fill("The keeper walks along the deck and looks at each joint."),
    );
    await page.keyboard.press("Control+Enter");
    await expect(page.getByTestId("result")).toBeVisible();
    const whole = panelOf(page).getByTestId("whole");
    await expect(whole.locator("dt")).toHaveText([
      "State",
      "Language found",
      "Pieces",
      "From cache",
      "Repairs",
    ]);
    await expect(whole.locator("dd")).toHaveText([state, "English, 99 %", "1", cache, repairs]);
    await expect(panelOf(page)).not.toContainText("A long text shows its pieces here.");
  });
}

// The server gives English with confidence 0 when it finds no language.
// MUTATION: the row does not look at the confidence of the answer -> observed red
test("the panel says that a failed detection of the language is not reported", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  await page.route("**/translate", async (route) => {
    const detectedLanguage = { language: "en", confidence: 0 };
    const body = JSON.stringify({ translatedText: "54321", detectedLanguage });
    await route.fulfill({ status: 200, contentType: "application/json", body });
  });
  await translate(page, "12345");
  await expect(resultOf(page)).toHaveText("54321");
  await openPanel(page);
  const row = page.getByTestId("whole").locator('dt:has-text("Language found") + dd');
  await expect(row).toHaveText("not reported");
});

test.describe("a small screen", () => {
  // At 900 px and less the panel lies over the text.
  test.use({ viewport: { width: 400, height: 800 } });

  // MUTATION: the main stays reachable under the open panel -> observed red
  // MUTATION: Esc cancels the run while the panel is open -> observed red
  test("the panel covers the text: the text is inert, and Esc closes the panel first", async ({
    page,
    fake,
  }) => {
    const server = await fake("normal", { hold: true });
    await open(page);
    await run(page);
    await expect(platesIn(page, "run")).toHaveCount(5);
    await panelButtonOf(page).click();
    await expect(panelOf(page)).toBeVisible();
    await expect(page.getByRole("main")).toHaveAttribute("inert");
    await page.keyboard.press("Escape");
    await expect(panelOf(page)).toHaveCount(0);
    await expect(panelButtonOf(page)).toBeFocused();
    await expect(page.getByRole("main")).not.toHaveAttribute("inert");
    await expect(goOf(page)).toHaveText("Cancel");
    await page.keyboard.press("Escape");
    await expect(goOf(page)).toHaveText(/^Continue/);
    server.release();
  });

  // MUTATION: a tile click on a small screen leaves the panel open -> observed red
  // MUTATION: one scroll, and one more after two frames (the code before the scroll loop) -> observed red on Linux
  test("a tile click closes the panel, and the card window shows the piece", async ({
    page,
    fake,
  }) => {
    await fake("normal");
    await open(page);
    await run(page);
    await panelButtonOf(page).click();
    await tileOf(page, 7).click();
    await expect(panelOf(page)).toHaveCount(0);
    await expect(windowOf(page)).toContainText("Piece 7 of 24");
    await expect(rowOf(page, 7)).toBeInViewport();
    await expect(rowOf(page, 7)).toHaveAttribute("aria-current", "true");
    await page.keyboard.press("Escape");
    await expect(windowOf(page)).toHaveCount(0);
    await expect(goOf(page)).toHaveText("New translation");
  });
});

/** Paragraphs of about 330 characters: each one is one piece, and 13 of them are not short. */
const paragraphs = (count: number) =>
  Array.from(
    { length: count },
    (_, i) =>
      `Entry ${i + 1} of the log. The keeper walks along the deck and looks at each joint. ` +
      "A dry drain does not prove that the wall behind it is dry. Two lamps on the east side " +
      "were replaced before the evening. The wind was calm, so the crew could finish the paint " +
      "work. The keeper writes each repair in the log before the night.",
  ).join("\n\n");

/** The vertical places of the parts of the headline of the panel, from the top. */
const stackOf = (page: Page) =>
  panelOf(page).evaluate((panel) => {
    const boxOf = (selector: string) => {
      const part = panel.querySelector(selector);
      if (!part) throw new Error(`no ${selector}`);
      return part.getBoundingClientRect();
    };
    const labels = [...panel.querySelectorAll(".kv3 dt")].map((dt) => dt.getBoundingClientRect());
    return {
      number: boxOf(".big").bottom,
      captionTop: boxOf(".big + p").top,
      caption: boxOf(".big + p").bottom,
      tilesTop: boxOf(".tiles").top,
      tiles: boxOf(".tiles").bottom,
      labelsTop: Math.min(...labels.map((label) => label.top)),
      labels: labels.length,
    };
  });

// The screenshot of a user (1430 px, dark, 13 pieces) seemed to show the tiles over the caption
// and the labels. That was a frame that the user drew. This test keeps the order.
// MUTATION: `.tiles { margin-block: -16px }` -> observed red
for (const count of [1, 13, 30]) {
  test(`the caption, the tiles and the labels do not overlap: ${count} pieces`, async ({
    page,
    fake,
  }) => {
    await fake("normal");
    await open(page);
    if (count === 1) {
      // One piece shows its tile in the piece view: an entry from the recent translations.
      await translate(page, "Please close the gate before the night.");
      await expect(resultOf(page)).toBeVisible();
      await openPanel(page);
      await page.locator("[data-entry]").first().click();
      await expect(rowOf(page, 1)).toBeVisible();
    } else {
      await run(page, count === 13 ? paragraphs(13) : longText(30));
    }
    await openPanel(page);
    await expect(panelOf(page).locator(".big")).toHaveText(`${count} of ${count}`);
    await expect(tilesIn(page)).toHaveCount(count);
    const widths = isPhone(page) ? [400] : [1280, 1440];
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme });
      for (const width of widths) {
        await page.setViewportSize({ width, height: 900 });
        const where = `${colorScheme}, ${width} px, ${count} pieces`;
        const at = await stackOf(page);
        expect(at.labels, where).toBe(3);
        expect(at.number, where).toBeLessThanOrEqual(at.captionTop);
        expect(at.caption, where).toBeLessThanOrEqual(at.tilesTop);
        expect(at.tiles, where).toBeLessThanOrEqual(at.labelsTop);
      }
    }
  });
}
