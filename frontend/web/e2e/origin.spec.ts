// Each request of the page goes to its own origin, with no query string and no word of the text.
import type { Page } from "@playwright/test";
import { JUST_ENDED_MS } from "../src/ui/timing";
import {
  bannerOf,
  buttonOf,
  expect,
  goOf,
  open,
  openPanel,
  platesIn,
  resultOf,
  run,
  TEXT,
  test,
} from "./fixtures";

const FILE = [
  "The harbour pilot boards the ferry before sunrise.",
  "Seagulls circle above the warehouse roofs near the quay.",
  "A cargo manifest lists timber, copper wire and canned peaches.",
].join("\n\n");

/** The words of the texts that a request must not carry, from 5 letters on. */
const WORDS = [...new Set(`${TEXT} ${FILE}`.toLowerCase().match(/\p{L}{5,}/gu))];

async function choose(page: Page, name: string, content: string) {
  const chooser = page.waitForEvent("filechooser");
  await buttonOf(page, "Open a file").click();
  const buffer = Buffer.from(content);
  await (await chooser).setFiles({ name, mimeType: "application/octet-stream", buffer });
}

// MUTATION: `/translate_plan?chars=<length>` in api.ts -> observed red
test("no request leaves the origin of the page", async ({ page, fake, baseURL }) => {
  const origin = new URL(baseURL ?? "").origin;
  const urls: string[] = [];
  page.on("request", (request) => urls.push(request.url()));

  const server = await fake("fallbackMark");
  await open(page);
  await run(page);
  await expect(bannerOf(page)).toContainText("2 pieces are not translated.");
  server.set("normal");
  await buttonOf(page, "Retry 2 pieces").click();
  await expect(platesIn(page, "ok")).toHaveCount(24);

  // The main button ignores a click that comes too soon after the end of a run.
  await page.waitForTimeout(JUST_ENDED_MS + 100);
  await goOf(page).click();
  await choose(page, "harbour.txt", FILE);
  await expect(page.getByTestId("file")).toContainText("harbour.txt");
  // The text of the file goes whole. The keys have no time in which a click is ignored.
  await page.keyboard.press("Control+Enter");
  await expect(resultOf(page)).toBeVisible();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByTestId("download").click(),
  ]);
  expect(download.suggestedFilename()).toBe("harbour.ru.txt");

  await openPanel(page);
  const entries = page
    .getByRole("region", { name: "Recent, on this computer" })
    .getByRole("listitem");
  await expect(entries).toHaveCount(2);
  await entries.nth(1).getByRole("button").click();
  await expect(platesIn(page, "ok")).toHaveCount(24);

  await buttonOf(page, "Active model: fake-model").click();
  await expect(page.getByRole("dialog", { name: "Active model" })).toBeVisible();
  await page.keyboard.press("Escape");
  await buttonOf(page, "Light or dark theme").click();
  await page.evaluate(() => document.fonts.ready);

  expect(urls.length).toBeGreaterThan(30);
  for (const url of urls) {
    const parsed = new URL(url);
    // The origin of a blob: URL is the origin of the page that made it.
    expect(parsed.origin, url).toBe(origin);
    expect(parsed.protocol, url).toMatch(/^(https?|blob):$/);
    expect(parsed.search, url).toBe("");
    const lower = decodeURIComponent(url).toLowerCase();
    expect(
      WORDS.filter((word) => lower.includes(word)),
      url,
    ).toEqual([]);
  }
});
