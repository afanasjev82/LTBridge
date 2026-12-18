// The built page against the real LTBridge of this branch, with the stub engine behind it.
// Start both first (see playwright.real.config.ts), then: LTB_REAL_URL=<address> pnpm e2e:real
import { readFile } from "node:fs/promises";
import type { Page, Request, Response } from "@playwright/test";
import {
  bannerOf,
  buttonOf,
  expect,
  goOf,
  groupSizeOf,
  longText,
  open,
  paste,
  platesIn,
  resultOf,
  test,
  translate,
} from "../fixtures";

// playwright.real.config.ts refuses to run without LTB_REAL_URL.
const STUB = process.env.LTB_STUB_URL ?? "http://127.0.0.1:8999";

const SHORT = "The bridge opens at eight, and the first boat waits already.";

/** A synthetic text of exactly 40,000 characters that ends with a full stop. */
function text40k(): string {
  let paragraphs = 100;
  while (longText(paragraphs).length < 40_000) paragraphs++;
  return `${longText(paragraphs).slice(0, 39_999)}.`;
}
const LONG = text40k();

/** The answer of the stub engine in the mode `ok`: outside tags `a` -> `ä`, `e` -> `ë`. */
const stubbed = (text: string) =>
  text.replace(/[^<>]+(?=<|$)/g, (run) => run.replaceAll("a", "ä").replaceAll("e", "ë"));

type Mode = "ok" | "echo" | "down";

/** Sets the mode of the stub engine; `delay` is the time of each chat answer, in seconds. */
async function stub(page: Page, mode: Mode, delay = 0) {
  const answer = await page.request.post(`${STUB}/__stub__`, { data: { mode, delay } });
  expect(answer.status()).toBe(200);
}

test.afterEach(async ({ page }) => {
  await stub(page, "ok");
});

const allPlates = (page: Page) => page.locator("[data-seg]");
const notOk = (page: Page) => page.locator('[data-seg]:not([data-st="ok"])');

/** Pastes the text, waits for the plan and starts the run. Returns the number of sent pieces. */
async function runLong(page: Page, text: string): Promise<number> {
  await paste(page, text);
  await expect(goOf(page)).toHaveText(/^Translate [\d,]+ pieces$/, { timeout: 30_000 });
  const label = (await goOf(page).textContent()) ?? "";
  const pieces = Number(label.match(/[\d,]+/)?.[0]?.replaceAll(",", ""));
  await goOf(page).click();
  return pieces;
}

/** Counts the open `/translate` requests of the page, and keeps their bodies. */
function watchTranslate(page: Page) {
  const open = new Set<Request>();
  const bodies: unknown[] = [];
  let peak = 0;
  const isTranslate = (request: Request) => new URL(request.url()).pathname === "/translate";
  page.on("request", (request) => {
    if (!isTranslate(request)) return;
    open.add(request);
    peak = Math.max(peak, open.size);
    bodies.push(JSON.parse(request.postData() ?? "null"));
  });
  page.on("requestfinished", (request) => open.delete(request));
  page.on("requestfailed", (request) => open.delete(request));
  return { bodies, peak: () => peak };
}

async function choose(page: Page, name: string, content: string) {
  const chooser = page.waitForEvent("filechooser");
  await buttonOf(page, "Open a file").click();
  const buffer = Buffer.from(content);
  await (await chooser).setFiles({ name, mimeType: "application/octet-stream", buffer });
}

async function save(page: Page): Promise<{ name: string; bytes: Buffer }> {
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByTestId("download").click(),
  ]);
  return { name: download.suggestedFilename(), bytes: await readFile(await download.path()) };
}

// MUTATION: an inline <style> in the built index.html -> observed red
test("the page loads from the real server", async ({ page }) => {
  const answers: Response[] = [];
  page.on("response", (response) => answers.push(response));
  await open(page);
  await page.evaluate(() => document.fonts.ready);

  const start = answers.find((answer) => new URL(answer.url()).pathname === "/");
  expect(start?.status()).toBe(200);
  expect(start?.headers()["cache-control"]).toContain("no-cache");
  const index = await page.request.get("/index.html");
  expect(index.status()).toBe(200);
  expect(index.headers()["cache-control"]).toContain("no-cache");

  const ui = answers.filter((answer) => new URL(answer.url()).pathname.startsWith("/ui/"));
  expect(ui.length).toBeGreaterThan(2);
  for (const answer of ui) {
    expect(answer.status(), answer.url()).toBe(200);
    expect(answer.headers()["cache-control"], answer.url()).toContain("immutable");
  }
  const fonts = ui.filter((answer) => answer.url().endsWith(".woff2"));
  expect(fonts.length).toBeGreaterThan(0);
  for (const font of fonts) expect(font.headers()["content-type"]).toBe("font/woff2");
  // The fixture fails the test on a violation of the content security policy.
});

// MUTATION: MAX_MODEL_LEN 4096 in stub_engine.py -> observed red
test("info and languages are read", async ({ page }) => {
  await open(page);
  await expect(buttonOf(page, "Target language: Russian")).toBeVisible();
  await buttonOf(page, "Active model: stub-model").click();
  const dialog = page.getByRole("dialog", { name: "Active model" });
  await expect(dialog.getByRole("definition")).toHaveText([
    "stub-model",
    "2,048 tokens",
    // The server permits 8. Over HTTP/1.1 the page sends at most 5.
    "5 pieces",
  ]);

  // Only the list of the server has this name: the fake of the other tests does not.
  await page.keyboard.press("Escape");
  await buttonOf(page, "Target language: Russian").click();
  const list = page.getByRole("dialog");
  await expect(list.getByRole("option", { name: "Chinese (traditional)" })).toBeVisible();
});

// MUTATION: the chat answer of the stub in the mode ok is the unit text -> observed red
test("a short text", async ({ page }) => {
  await open(page);
  await translate(page, SHORT);
  await expect(resultOf(page)).toHaveText(stubbed(SHORT), { useInnerText: true });
  await expect(platesIn(page, "ok")).toHaveCount(1);
  await expect(bannerOf(page)).toHaveCount(0);
  // LTBridge alone has no response cache: its answers name no cache state (the fake option
  // `noCache`).
  const whole = page.getByTestId("panel").getByTestId("whole");
  await expect(whole.locator("dt")).toHaveText([
    "State",
    "Language found",
    "Pieces",
    "From cache",
    "Repairs",
  ]);
  await expect(whole.locator("dd").nth(0)).toHaveText("Translated");
  await expect(whole.locator("dd").nth(2)).toHaveText("1");
  await expect(whole.locator("dd").nth(3)).toHaveText("not reported");
  await expect(whole.locator("dd").nth(4)).toHaveText("0");
});

// MUTATION: `piece: true` left out of the body of a piece in the built page -> observed red
// MUTATION: the count "From cache" of the pieces is fmtNumber(counts().cache) again -> observed red
test("a long text in pieces", async ({ page }) => {
  expect(LONG).toHaveLength(40_000);
  await stub(page, "ok", 0.1);
  const sent = watchTranslate(page);
  await open(page);
  const pieces = await runLong(page, LONG);
  await expect(goOf(page)).toHaveText("New translation", { timeout: 60_000 });
  expect(pieces).toBeGreaterThan(1);
  await expect(notOk(page)).toHaveCount(0);
  await expect(bannerOf(page)).toHaveCount(0);
  // Each plate stands for a group of the same size, and the last group can be smaller.
  const size = await groupSizeOf(page, pieces);
  await expect(allPlates(page)).toHaveCount(Math.ceil(pieces / size));

  // Above 120 pieces a plate stands for more than one piece, so the count is that of the button.
  // The plan of the first long text after an engine failure can have more and smaller pieces
  // (mode `bytes`), because the server counts no tokens then.
  expect(sent.bodies).toHaveLength(pieces);
  for (const body of sent.bodies) expect(body).toMatchObject({ piece: true });
  expect(sent.peak()).toBeGreaterThan(1);
  expect(sent.peak()).toBeLessThanOrEqual(5);
  // LTBridge alone names no cache state, so the count of the pieces is not 0 but not reported.
  const fromCache = page.getByTestId("panel").locator('.kv3 dt:text-is("From cache") + dd');
  await expect(fromCache).toHaveText("not reported");

  const { bytes } = await save(page);
  expect(bytes.toString("utf8")).toBe(stubbed(LONG));
});

const PARAGRAPHS = longText(48).split("\n\n");
const FILES = {
  // CRLF line ends, also inside a paragraph, so the pieces cut at them.
  "log.txt": PARAGRAPHS.map((each) => each.replaceAll(". ", ".\r\n")).join("\r\n\r\n"),
  "manual.html": [
    "<!doctype html>",
    '<html lang="en"><head><meta charset="utf-8"><title>Deck log</title></head><body>',
    ...PARAGRAPHS.map((each, i) => (i % 5 ? `<p>${each}</p>` : `<h2 class="n${i}">${each}</h2>`)),
    "</body></html>",
    "",
  ].join("\n"),
};

/** The reason of a piece that came back unchanged (runner.ts). */
const UNCHANGED = "The server returned the text unchanged. It is possibly not translated";

// The echo engine sends each text back, so the page marks the pieces as possibly not translated
// and the name of the file says "incomplete". Only the bytes of the content count here.
// A piece with no answer, or with a server mark, also keeps its source text in the result. So each
// piece must have an answer: ok, or a mark only because the answer is the same as the source.
// MUTATION: the chat answer of the stub in the mode echo is a translation -> observed red
// MUTATION: the stub closes the connection in the mode echo for each unit with "Entry 1" (entries
// 1 and 10 to 19) -> observed red
for (const [name, content] of Object.entries(FILES)) {
  test(`round trip with the echo engine: ${name}`, async ({ page }) => {
    await stub(page, "echo");
    await open(page);
    await choose(page, name, content);
    await expect(page.getByTestId("file")).toContainText(name);
    await expect(goOf(page)).toHaveText(/^Translate \d+ pieces$/, { timeout: 30_000 });
    const pieces = Number((await goOf(page).textContent())?.match(/\d+/)?.[0]);
    await goOf(page).click();
    await expect(goOf(page)).toHaveText("New translation", { timeout: 60_000 });
    expect(await allPlates(page).count()).toBeGreaterThan(1);

    const answers = page.locator("[data-out]");
    await expect(answers).toHaveCount(pieces);
    await expect(page.locator('[data-out]:not([data-st="ok"]):not([data-st="mark"])')).toHaveCount(
      0,
    );
    const marked = page.locator('[data-out][data-st="mark"]');
    expect(await marked.count()).toBeGreaterThan(0);
    await expect(marked.locator(".nt").filter({ hasNotText: UNCHANGED })).toHaveCount(0);

    const { bytes } = await save(page);
    expect(bytes.equals(Buffer.from(content))).toBe(true);
  });
}

// MUTATION: the stub answers also in the mode down -> observed red
test("engine down", async ({ page }) => {
  test.slow(); // The page tries a piece with no answer again after 2 s and after 8 s.
  await stub(page, "ok", 0.3);
  await open(page);
  await runLong(page, LONG);
  await expect(platesIn(page, "ok").first()).toBeVisible({ timeout: 30_000 });
  await stub(page, "down");

  const banner = bannerOf(page);
  await expect(banner).toContainText(/not translated/, { timeout: 120_000 });
  await expect(goOf(page)).toHaveText("New translation", { timeout: 120_000 });
  const failed = page.locator('[data-seg][data-st="fail"], [data-seg][data-st="mark"]');
  expect(await failed.count()).toBeGreaterThan(0);

  await stub(page, "ok");
  await page.getByRole("button", { name: /^Retry \d+ pieces?$/ }).click();
  await expect(notOk(page)).toHaveCount(0, { timeout: 60_000 });
  await expect(banner).toHaveCount(0);
  const { bytes } = await save(page);
  expect(bytes.toString("utf8")).toBe(stubbed(LONG));
});

// MUTATION: `/bridge/info?m=1` in the built page -> observed red
test("no request leaves the origin", async ({ page, baseURL }) => {
  const origin = new URL(baseURL ?? "").origin;
  const urls: string[] = [];
  page.on("request", (request) => urls.push(request.url()));
  await open(page);
  await runLong(page, LONG);
  await expect(goOf(page)).toHaveText("New translation", { timeout: 60_000 });
  await buttonOf(page, "Active model: stub-model").click();
  await page.keyboard.press("Escape");
  await buttonOf(page, "Light or dark theme").click();
  await page.evaluate(() => document.fonts.ready);

  expect(urls.length).toBeGreaterThan(10);
  for (const url of urls) {
    const parsed = new URL(url);
    expect(parsed.origin, url).toBe(origin);
    expect(parsed.search, url).toBe("");
  }
});
