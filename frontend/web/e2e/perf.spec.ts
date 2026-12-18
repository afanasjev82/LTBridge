// A text of 1,000,000 characters: no step blocks the page for more than 200 ms. The project
// desktop-light-perf runs this file alone, after all other tests.
import type { Page } from "@playwright/test";
import {
  boxOf,
  buttonOf,
  expect,
  goOf,
  open,
  paste,
  plateOf,
  platesIn,
  rowOf,
  test,
} from "./fixtures";

test.skip(!!process.env.CI, "measured on the development machine only");

/** The longest time that one task of the page may take, and one wheel step until its paint. */
const LIMIT_MS = 200;
const PIECE_CHARS = 2000;
const PIECES = 500;

const SENTENCES = [
  "The keeper walks along the deck and looks at each joint.",
  "A dry drain does not prove that the wall behind it is dry.",
  "Two lamps on the east side were replaced before the evening.",
  "The wind was calm, so the crew could finish the paint work.",
];

/** 500 paragraphs, each one piece: 1,000,000 characters with the blank lines between them. */
function millionChars(): string {
  const paragraphs = Array.from({ length: PIECES }, (_, i) => {
    const length = i === PIECES - 1 ? PIECE_CHARS : PIECE_CHARS - 2;
    let text = `Entry ${i + 1} of the log.`;
    for (let k = 0; text.length < length; k++) text += ` ${SENTENCES[(i + k) % SENTENCES.length]}`;
    return `${text.slice(0, length - 1)}.`;
  });
  return paragraphs.join("\n\n");
}

type Slow = { at: string; ms: number };

/** Records each long task of the page with the name of the step in which it started. */
async function watchLongTasks(page: Page) {
  await page.addInitScript(() => {
    const tasks: { start: number; ms: number }[] = [];
    Reflect.set(window, "longTasks", tasks);
    new PerformanceObserver((list) => {
      for (const { startTime, duration } of list.getEntries()) {
        tasks.push({ start: startTime, ms: duration });
      }
    }).observe({ type: "longtask", buffered: true });
    addEventListener("wheel", (event) => Reflect.set(window, "wheelAt", event.timeStamp), {
      capture: true,
      passive: true,
    });
  });
  const steps: { at: string; start: number }[] = [{ at: "load", start: 0 }];
  return {
    step: async (at: string) => {
      steps.push({ at, start: await page.evaluate(() => performance.now()) });
    },
    /** The tasks are reported a moment after their end. */
    async slow(): Promise<Slow[]> {
      await page.waitForTimeout(500);
      const tasks = await page.evaluate(
        () => Reflect.get(window, "longTasks") as { start: number; ms: number }[],
      );
      return tasks.map(({ start, ms }) => ({
        at: steps.findLast((step) => step.start <= start)?.at ?? "load",
        ms: Math.round(ms),
      }));
    },
  };
}

/** The time from a wheel event to the next frame of the page. */
const paintAfterWheel = (page: Page) =>
  page.evaluate(
    () =>
      new Promise<number>((done) => {
        requestAnimationFrame((frame) => done(frame - (Reflect.get(window, "wheelAt") as number)));
      }),
  );

// MUTATION: `Array.from(controller.text()).slice(o, o + n).join("")` for the source of a row in
// Pieces.tsx -> observed red (long tasks of 1.5 s)
test("one million characters", async ({ page, fake }) => {
  test.setTimeout(180_000);
  const text = millionChars();
  expect(text).toHaveLength(1_000_000);
  const perf = await watchLongTasks(page);
  const server = await fake("normal", { pieceChars: PIECE_CHARS, hold: true });
  await open(page);

  await perf.step("paste");
  await paste(page, text);
  await expect(goOf(page)).toHaveText(`Translate ${PIECES} pieces`, { timeout: 20_000 });
  // At most 120 plates, each for a group of neighbours.
  await expect(platesIn(page, "wait")).toHaveCount(100);

  await perf.step("edit");
  await buttonOf(page, "Edit text").click();
  await boxOf(page).press("Control+End");
  await page.waitForTimeout(300);
  await perf.step("type");
  for (let key = 0; key < 20; key++) await page.keyboard.press("x");
  await expect(page.getByTestId("figure-chars")).toHaveText("1,000,020");
  // The last paragraph is too long for one piece now.
  await expect(goOf(page)).toHaveText(`Translate ${PIECES + 1} pieces`, { timeout: 20_000 });

  await perf.step("piece view");
  await plateOf(page, 1).click();
  await expect(rowOf(page, 1)).toHaveAttribute("aria-current", "true");

  await perf.step("scroll");
  const main = page.getByRole("main");
  const box = await main.boundingBox();
  if (box === null) throw new Error("no main");
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  // The rows that were not in view yet have an estimated height, so each step looks again.
  // A row that comes into view gets its real height one frame later.
  const left = (down: boolean) =>
    main.evaluate(async (part, down) => {
      for (let frame = 0; frame < 2; frame++) await new Promise(requestAnimationFrame);
      return down ? part.scrollHeight - part.clientHeight - part.scrollTop : part.scrollTop;
    }, down);
  const paints: number[] = [];
  const wheel = async (delta: number) => {
    await page.mouse.wheel(0, delta);
    paints.push(await paintAfterWheel(page));
  };
  for (const down of [true, false]) {
    const sign = down ? 1 : -1;
    for (let step = 0; step < 9; step++) await wheel((sign * (await left(down))) / (10 - step));
    // The last step goes to the end, also when the rows that came into view are higher.
    await expect
      .poll(async () => {
        await wheel(sign * 10_000_000);
        return left(down);
      })
      .toBeLessThan(2);
    await expect(rowOf(page, down ? PIECES + 1 : 1)).toBeInViewport();
  }
  for (const ms of paints) expect(ms).toBeLessThanOrEqual(LIMIT_MS);

  await perf.step("run");
  await goOf(page).click();
  await expect(goOf(page)).toHaveText("Cancel");
  const done = page.locator('[data-out][data-st="ok"]');
  for (let piece = 1; piece <= 50; piece++) {
    server.release(1);
    await expect(done).toHaveCount(piece);
  }

  await perf.step("select");
  const field = page.getByRole("spinbutton", { name: "Go to piece" });
  await field.fill("400");
  await field.press("Enter");
  await expect(rowOf(page, 400)).toHaveAttribute("aria-current", "true");
  await expect(rowOf(page, 400)).toBeInViewport();

  expect((await perf.slow()).filter(({ ms }) => ms > LIMIT_MS)).toEqual([]);
});
