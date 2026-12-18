// The recent translations in the panel. Each test uses the real IndexedDB of its own browser window.
import type { Page } from "@playwright/test";
import {
  answerOf,
  bannerOf,
  boxOf,
  buttonOf,
  expect,
  type Fake,
  goOf,
  inText,
  isPhone,
  keptBy,
  open,
  openPanel,
  PIECES,
  panelButtonOf,
  panelOf,
  platesIn,
  QUIET_MS,
  resultOf,
  run,
  savesOf,
  TEXT,
  test,
  translate,
} from "./fixtures";

const TITLE = "Entry 1 of the log.";
const NONE = "No recent translations.";
const ENTRY_CHANGED = "The translation did not open, because the text changed. Open it again.";
const WARN = { light: "rgb(148, 98, 0)", dark: "rgb(242, 193, 78)" };

const recentOf = (page: Page) => page.getByRole("region", { name: "Recent, on this computer" });
const entriesIn = (page: Page) => recentOf(page).getByRole("listitem");
const switchOf = (page: Page) => page.getByRole("switch", { name: "Keep recent translations" });
const sentTo = (fake: Fake) => fake.log.filter(({ path }) => path === "/translate").length;

/** Opens the page again, as on another day. On a phone the panel is closed then. */
async function reload(page: Page) {
  await page.reload();
  await openPanel(page);
}

/** On a phone the panel lies over the text, so it goes away. */
async function openEntry(page: Page, i = 0) {
  await entriesIn(page).nth(i).getByRole("button").click();
  await expect(panelOf(page)).toHaveCount(isPhone(page) ? 0 : 1);
}

/** Translates one short text in the text box. The key has no time in which it is ignored. */
async function translateShort(page: Page, text: string) {
  await inText(page, async () => {
    await boxOf(page).fill(text);
    await page.keyboard.press("Control+Enter");
    await expect(resultOf(page)).toHaveText(text.toUpperCase());
  });
}

test.afterEach("the text is not in the URL", ({ page, baseURL }, info) => {
  // A skipped test opens no page.
  if (info.status === "skipped") return;
  expect(page.url()).toBe(`${baseURL}/`);
});

// MUTATION: the line looks at the choice of the user only -> observed red
// MUTATION: the panel stays open on the phone -> observed red
test("a finished run is saved and stays after a reload", async ({ page, fake }) => {
  const server = await fake("normal");
  await open(page);
  await openPanel(page);
  await expect(recentOf(page)).toContainText(NONE);
  await page.reload();
  await run(page);
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect.poll(() => keptBy(page)).toBe(1);

  await reload(page);
  await expect(entriesIn(page)).toHaveCount(1);
  await expect(entriesIn(page)).toContainText(TITLE);
  // The user chose "Detect language". The entry knows what the server found.
  await expect(entriesIn(page)).toContainText("English to Russian, 24 pieces");
  await expect(recentOf(page)).not.toContainText(NONE);

  await openEntry(page);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(answerOf(page, 24)).toHaveText(PIECES[23]?.toUpperCase() ?? "none");
  await expect(buttonOf(page, "Target language: Russian")).toBeVisible();
  expect(sentTo(server)).toBe(24);
});

// MUTATION: the line has the name of the button -> observed red
test("a text with no detected language says so", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await openPanel(page);
  await translateShort(page, "Please close the gate.");
  await expect(entriesIn(page)).toContainText("Please close the gate.");
  await expect(entriesIn(page)).toContainText("Detected language to Russian, 1 piece");
});

// MUTATION: the line has no class for the warning colour -> observed red
test("an incomplete entry shows the number in the warning colour", async ({ page, fake }) => {
  await fake("fallbackMark");
  await open(page);
  await run(page);
  await expect(bannerOf(page)).toBeVisible();
  await openPanel(page);
  const number = entriesIn(page).getByText("22 of 24 pieces", { exact: true });
  const theme = await page.locator("html").getAttribute("data-theme");
  await expect(number).toHaveCSS("color", theme === "dark" ? WARN.dark : WARN.light);
});

// MUTATION: the end of a retry does not save -> observed red
test("an entry opens in the piece view, and retry works from there", async ({ page, fake }) => {
  const server = await fake("fallbackMark");
  await open(page);
  await run(page);
  await expect(bannerOf(page)).toBeVisible();
  await expect.poll(() => keptBy(page)).toBe(1);

  await reload(page);
  await openEntry(page);
  await expect(page.locator("[data-row]")).toHaveCount(24);
  await expect(platesIn(page, "mark")).toHaveCount(2);
  await expect(bannerOf(page)).toContainText("2 pieces are not translated.");
  server.set("normal");
  await buttonOf(page, "Retry 2 pieces").click();
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect(bannerOf(page)).toHaveCount(0);
  expect(sentTo(server)).toBe(26);

  if (isPhone(page)) await panelButtonOf(page).click();
  await expect(entriesIn(page)).toHaveCount(1);
  await expect(entriesIn(page)).toContainText("English to Russian, 24 pieces");
});

// MUTATION: `.side section` without its column -> observed red
test("a long title does not make the panel wider", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await openPanel(page);
  await translateShort(page, "Please close the lane under the tower before the evening comes.");
  await expect(entriesIn(page)).toHaveCount(1);
  const { scroll, client } = await panelOf(page).evaluate((panel) => ({
    scroll: panel.scrollWidth,
    client: panel.clientWidth,
  }));
  expect(scroll).toBeLessThanOrEqual(client);
  await expect(buttonOf(page, "Clear")).toBeInViewport({ ratio: 1 });
});

// MUTATION: only a run that is done is saved -> observed red
test("a cancelled run is saved, and continue works after a reload", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await run(page);
  await expect(platesIn(page, "run")).toHaveCount(5);
  server.release(11);
  await expect(platesIn(page, "ok")).toHaveCount(11);
  await page.keyboard.press("Escape");
  await expect(goOf(page)).toHaveText("Continue, 13 left");
  await expect.poll(() => keptBy(page)).toBe(1);

  await reload(page);
  await expect(entriesIn(page)).toContainText("11 of 24 pieces");
  await openEntry(page);
  await expect(platesIn(page, "ok")).toHaveCount(11);
  await expect(goOf(page)).toHaveText("Continue, 13 left");
  await goOf(page).click();
  server.release();
  await expect(platesIn(page, "ok")).toHaveCount(24);
  for (const number of [1, 11, 12, 24]) {
    await expect(answerOf(page, number)).toHaveText(PIECES[number - 1]?.toUpperCase() ?? "none");
  }

  if (isPhone(page)) await panelButtonOf(page).click();
  await expect(entriesIn(page)).toHaveCount(1);
  await expect(entriesIn(page)).toContainText("English to Russian, 24 pieces");
});

// MUTATION: no `draft.flush()` before `openEntry` -> observed red
test("an entry opens also when the text box has a new text", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await run(page);
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect.poll(() => keptBy(page)).toBe(1);
  await reload(page);
  await expect(entriesIn(page)).toHaveCount(1);

  // Both are in one step, so the page did not read the text box yet.
  await page.evaluate(() => {
    const box = document.querySelector("textarea");
    if (box) box.value = "Another text";
    box?.dispatchEvent(new InputEvent("input", { bubbles: true }));
    document.querySelector<HTMLElement>("[data-entry]")?.click();
  });
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await page.waitForTimeout(QUIET_MS);
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await buttonOf(page, "Edit text").click();
  await expect(boxOf(page)).toHaveValue(TEXT);
});

// MUTATION: openEntry does not keep the text -> observed red
// MUTATION: no `draft.show()` after `openEntry` -> observed red
test("a typed text that is not translated is kept when an entry opens", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await translateShort(page, "Please close the gate.");
  const typed = "The second text, not translated yet.";
  await boxOf(page).fill(typed);
  await openPanel(page);
  await openEntry(page);
  await expect(page.locator(".toast")).toHaveText(
    "The text that was on the page is now in Recent.",
  );
  await expect(answerOf(page, 1)).toHaveText("PLEASE CLOSE THE GATE.");

  // An edit of a translated text is also such a text.
  await buttonOf(page, "Edit text").click();
  await expect(boxOf(page)).toHaveValue("Please close the gate.");
  await boxOf(page).fill("EDIT Please close the gate.");
  if (isPhone(page)) await panelButtonOf(page).click();
  await expect(entriesIn(page)).toHaveCount(2);
  await expect(entriesIn(page).first()).toContainText(typed);
  await expect(entriesIn(page).first()).toContainText("0 of 1 piece");
  await openEntry(page);
  await expect(boxOf(page)).toHaveValue(typed);

  // Both are open in the text box, so the box itself changes its text.
  if (isPhone(page)) await panelButtonOf(page).click();
  await expect(entriesIn(page)).toHaveCount(3);
  await openEntry(page);
  await expect(boxOf(page)).toHaveValue("EDIT Please close the gate.");
  await page.keyboard.press("Control+Enter");
  await expect(resultOf(page)).toHaveText("EDIT PLEASE CLOSE THE GATE.");
  expect(await keptBy(page)).toBe(3);
});

// MUTATION: Entry.open gives no flush to openEntry -> observed red
// MUTATION: makeRoom says nothing when the text changed -> observed red
test("a text typed while the old text is kept stays, and the entry does not open", async ({
  page,
  fake,
}) => {
  await fake("normal");
  const saves = await savesOf(page);
  await open(page);
  await translateShort(page, "Please close the gate.");
  // An entry with no translation opens at once in the text box.
  const first = "The second text, not translated yet.";
  await boxOf(page).fill(first);
  await openPanel(page);
  await openEntry(page);
  await buttonOf(page, "Edit text").click();
  await expect(boxOf(page)).toHaveValue("Please close the gate.");

  const typed = "The third text, typed now.";
  const more = `${typed} And one more sentence.`;
  await boxOf(page).fill(typed);
  if (isPhone(page)) await panelButtonOf(page).click();
  await expect(entriesIn(page).first()).toContainText(first);
  await saves.hold();
  await entriesIn(page).first().getByRole("button").click();
  await expect.poll(saves.held).toBeGreaterThan(0);
  await saves.typeAndRelease(more);
  await expect.poll(() => keptBy(page)).toBe(3);
  // The page uses the end of the write with no timer, so it has done so by now.
  await page.waitForTimeout(QUIET_MS);
  await expect(boxOf(page)).toHaveValue(more);
  // The text box does not lose the text later.
  await saves.resume();
  await page.waitForTimeout(QUIET_MS);
  await expect(boxOf(page)).toHaveValue(more);
  await expect(entriesIn(page)).toHaveCount(3);
  await expect(entriesIn(page).first()).toContainText(typed);
  await expect(page.locator(".toast")).toHaveText(ENTRY_CHANGED);
});

// MUTATION: only a text without a run is kept -> observed red
test("a short run with no answer yet is kept when an entry opens", async ({ page, fake }) => {
  const server = await fake("normal", { hold: true });
  server.release(1);
  await open(page);
  await translateShort(page, "Please close the gate.");
  const second = "The second text, in flight now.";
  await boxOf(page).fill(second);
  await page.keyboard.press("Control+Enter");
  await expect.poll(() => sentTo(server)).toBe(2);
  await openPanel(page);
  await openEntry(page);
  server.release();
  await expect(answerOf(page, 1)).toHaveText("PLEASE CLOSE THE GATE.");

  if (isPhone(page)) await panelButtonOf(page).click();
  await expect(entriesIn(page)).toHaveCount(2);
  await expect(entriesIn(page).first()).toContainText(second);
  await openEntry(page);
  await expect(boxOf(page)).toHaveValue(second);
  await goOf(page).click();
  await expect(resultOf(page)).toHaveText(second.toUpperCase());
  expect(await keptBy(page)).toBe(2);
});

// MUTATION: an entry opens also when the text is not kept -> observed red
test("with the switch off, an entry does not take the place of a typed text", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  await openPanel(page);
  await translateShort(page, "Please close the gate.");
  await expect(entriesIn(page)).toHaveCount(1);
  await switchOf(page).click();
  await inText(page, () => boxOf(page).fill("The second text, not translated yet."));
  await entriesIn(page).getByRole("button").click();
  await expect(page.locator(".toast")).toContainText("Nothing was opened");
  await expect(boxOf(page)).toHaveValue("The second text, not translated yet.");
  await expect(panelOf(page)).toBeVisible();
  expect(await keptBy(page)).toBe(1);

  await inText(page, () => boxOf(page).fill(""));
  await openEntry(page);
  await expect(answerOf(page, 1)).toHaveText("PLEASE CLOSE THE GATE.");
});

// MUTATION: the line does not look at `slim` -> observed red
test("an entry without its text says so", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await translateShort(page, "Please close the gate.");
  await expect.poll(() => keptBy(page)).toBe(1);
  // The same as the page keeps of a translation that is too large.
  await page.evaluate(
    () =>
      new Promise<void>((done) => {
        const open = indexedDB.open("ltbridge");
        open.onsuccess = () => {
          const change = open.result.transaction("recent", "readwrite");
          const store = change.objectStore("recent");
          const all = store.getAll();
          all.onsuccess = () => store.put({ ...all.result[0], run: null, slim: true });
          change.oncomplete = () => {
            open.result.close();
            done();
          };
        };
      }),
  );
  await reload(page);
  await expect(entriesIn(page)).toContainText("title and figures only");
  await entriesIn(page).getByRole("button").click();
  await expect(
    page.getByText("Only the title and the figures of this translation were kept."),
  ).toBeVisible();
  await expect(boxOf(page)).toHaveValue("");
  // Nothing opened, so the panel stays.
  await expect(panelOf(page)).toBeVisible();
});

// MUTATION: "Clear" only reads the list again -> observed red
test("clear deletes all", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await openPanel(page);
  await translateShort(page, "One text.");
  await translateShort(page, "Two texts.");
  await expect(entriesIn(page)).toHaveCount(2);
  await buttonOf(page, "Clear").click();
  await buttonOf(page, "Delete 2 translations").click();
  await expect(entriesIn(page)).toHaveCount(0);
  await expect(recentOf(page)).toContainText(NONE);
  // The translation on the page stays.
  await expect(resultOf(page)).toHaveText("TWO TEXTS.");
  expect(await keptBy(page)).toBe(0);
  await reload(page);
  await expect(recentOf(page)).toContainText(NONE);
});

/** True when the page asks the browser to ask the user before it closes. */
const asksBeforeLeaving = (page: Page) =>
  page.evaluate(() => {
    const event = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  });

// MUTATION: the toast has no button "Undo" -> observed red
// MUTATION: the page asks before leaving only during a run -> observed red
test("a result that is not saved asks before leaving, and a change of it can be undone", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await page.addInitScript(() => localStorage.setItem("ltbridge.keep.v1", "0"));
  await open(page);
  await translateShort(page, "Please close the gate.");
  expect(await asksBeforeLeaving(page)).toBe(true);
  await boxOf(page).fill("Another text.");
  const toast = page.locator(".toast");
  await expect(toast).toContainText("The translation was removed.");
  expect(await asksBeforeLeaving(page)).toBe(false);
  await toast.getByRole("button", { name: "Undo" }).click();
  await expect(boxOf(page)).toHaveValue("Please close the gate.");
  await expect(resultOf(page)).toHaveText("PLEASE CLOSE THE GATE.");
  await expect(toast).toHaveCount(0);
  expect(await asksBeforeLeaving(page)).toBe(true);
});

// MUTATION: a drop of a saved result says nothing -> observed red
test("a saved result does not ask before leaving, and a change of it says where it is", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await open(page);
  await translateShort(page, "Please close the gate.");
  await expect.poll(() => keptBy(page)).toBe(1);
  await expect.poll(() => asksBeforeLeaving(page)).toBe(false);
  await boxOf(page).fill("Another text.");
  const toast = page.locator(".toast");
  await expect(toast).toHaveText("The older translation is in Recent.");
  await expect(toast.getByRole("button")).toHaveCount(0);
});

// MUTATION: the page does not read the list at visibilitychange -> observed red
test("the list is read again when the user comes back to the page", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await openPanel(page);
  await translateShort(page, "One text.");
  await expect(entriesIn(page)).toHaveCount(1);
  // Another page of the same browser deletes the history.
  await page.evaluate(
    () =>
      new Promise<void>((done, fail) => {
        const open = indexedDB.open("ltbridge");
        open.onerror = () => fail(open.error);
        open.onsuccess = () => {
          const tx = open.result.transaction("recent", "readwrite");
          tx.objectStore("recent").clear();
          tx.oncomplete = () => {
            open.result.close();
            done();
          };
        };
      }),
  );
  await expect(entriesIn(page)).toHaveCount(1);
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect(recentOf(page)).toContainText(NONE);
});

// MUTATION: the first click on "Clear" deletes -> observed red
// MUTATION: the global Esc handler cancels also for an armed "Clear" -> observed red
test("clear asks first, and goes back after 5 s, at Esc and when the focus goes", async ({
  page,
  fake,
}) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await openPanel(page);
  server.release(2);
  await translateShort(page, "One text.");
  await translateShort(page, "Two texts.");
  const clear = recentOf(page).getByRole("button", { name: /^(Clear|Delete)/ });
  await clear.click();
  await expect(clear).toHaveText("Delete 2 translations");
  await expect(entriesIn(page)).toHaveCount(2);
  expect(await keptBy(page)).toBe(2);
  await expect(clear).toHaveText("Clear", { timeout: 7000 });

  // Esc gives "Clear" back, and a run goes on.
  await inText(page, async () => {
    await boxOf(page).fill("Three texts.");
    await page.keyboard.press("Control+Enter");
  });
  await expect(platesIn(page, "run")).toHaveCount(1);
  await clear.click();
  await expect(clear).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(clear).toHaveText("Clear");
  await expect(platesIn(page, "run")).toHaveCount(1);

  await clear.click();
  await page.keyboard.press("Shift+Tab");
  await expect(clear).toHaveText("Clear");
  await expect(entriesIn(page)).toHaveCount(2);
  server.release();
  await expect(resultOf(page)).toHaveText("THREE TEXTS.");
});

// MUTATION: a refused clear empties the list on the page -> observed red
// MUTATION: a refused clear shows no toast -> observed red
test("a clear that the browser refuses says so", async ({ page, fake }) => {
  await fake("normal");
  await page.addInitScript(() => {
    IDBObjectStore.prototype.clear = () => {
      throw new DOMException("The test refuses this", "InvalidStateError");
    };
  });
  await open(page);
  await openPanel(page);
  await translateShort(page, "One text.");
  await buttonOf(page, "Clear").click();
  await buttonOf(page, "Delete 1 translation").click();
  await expect(
    page.getByRole("status").getByText("The recent translations could not be deleted."),
  ).toBeVisible();
  await expect(entriesIn(page)).toHaveCount(1);
  expect(await keptBy(page)).toBe(1);
});

// MUTATION: no aria-current on the open entry -> observed red
test("the open entry is marked", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await openPanel(page);
  await translateShort(page, "One text.");
  await translateShort(page, "Two texts.");
  // The newest is first, and it is the one on the page.
  await expect(entriesIn(page).nth(0).getByRole("button")).toHaveAttribute(
    "aria-current",
    "location",
  );
  await expect(recentOf(page).locator("[aria-current]")).toHaveCount(1);
  await openEntry(page, 1);
  await openPanel(page);
  await expect(entriesIn(page).nth(1).getByRole("button")).toHaveAttribute(
    "aria-current",
    "location",
  );
  await expect(recentOf(page).locator("[aria-current]")).toHaveCount(1);
});

// MUTATION: the panel closes and nothing gets the focus -> observed red
test("an entry that opens on a phone gives the focus to the panel button", async ({
  page,
  fake,
}) => {
  test.skip(!isPhone(page), "The panel stays open beside the text.");
  await fake("normal");
  await open(page);
  await openPanel(page);
  await translateShort(page, "One text.");
  await translateShort(page, "Two texts.");
  await openEntry(page, 1);
  await expect(panelButtonOf(page)).toBeFocused();
});

// MUTATION: the switch changes only itself -> observed red
// MUTATION: `save` in history.ts does not look at the switch -> observed red
test("the switch stops new entries", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await openPanel(page);
  await expect(switchOf(page)).toBeChecked();
  await translateShort(page, "One text.");
  await expect(entriesIn(page)).toHaveCount(1);

  await switchOf(page).click();
  await expect(switchOf(page)).not.toBeChecked();
  await translateShort(page, "Two texts.");
  await expect(entriesIn(page)).toHaveCount(1);

  await reload(page);
  await expect(switchOf(page)).not.toBeChecked();
  await expect(entriesIn(page)).toHaveCount(1);
  await translateShort(page, "Three texts.");

  // The page saves one after the other. When the save of "Four texts." is done, a save of
  // "Three texts." would be done too: so the count after it is the proof, with no fixed wait.
  await switchOf(page).click();
  await translateShort(page, "Four texts.");
  await expect(entriesIn(page)).toHaveCount(2);
  await expect(entriesIn(page).first()).toContainText("Four texts.");
  expect(await keptBy(page)).toBe(2);
});

// MUTATION: the history keeps 31 -> observed red
test("at most 30", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  await openPanel(page);
  for (let number = 1; number <= 31; number++) {
    await translateShort(page, `Text number ${number}.`);
  }
  await expect(entriesIn(page).first()).toContainText("Text number 31.");
  await expect(entriesIn(page)).toHaveCount(30);
  await expect(entriesIn(page).last()).toContainText("Text number 2.");
  expect(await keptBy(page)).toBe(30);
});

// MUTATION: the save names no entry to leave -> observed red
test("the oldest of 30 stays when it opens over a typed text", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  for (let number = 1; number <= 30; number++) {
    await translateShort(page, `Text number ${number}.`);
  }
  await expect.poll(() => keptBy(page)).toBe(30);
  await boxOf(page).fill("A typed text.");
  await openPanel(page);
  await openEntry(page, 29);
  await expect(answerOf(page, 1)).toHaveText("TEXT NUMBER 1.");

  await reload(page);
  await expect(entriesIn(page)).toHaveCount(30);
  await expect(entriesIn(page).first()).toContainText("A typed text.");
  await expect(entriesIn(page).last()).toContainText("Text number 1.");
});

// MUTATION: the panel does not look at `historyAvailable` -> observed red
test("no IndexedDB", async ({ page, fake }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, "indexedDB", { get: () => undefined });
  });
  await fake("normal");
  await open(page);
  await openPanel(page);
  const message = "Recent translations are not available in this browser";
  await expect(recentOf(page)).toContainText(message);
  await expect(switchOf(page)).toHaveCount(0);
  await translate(page, "Please close the gate.");
  await expect(resultOf(page)).toHaveText("PLEASE CLOSE THE GATE.");
  await expect(recentOf(page)).toContainText(message);
  // The page does not say it again for each translation.
  await expect(page.locator(".toast")).toHaveCount(0);
});

// MUTATION: the panel shows no word when the list cannot be read -> observed red
test("a list that the browser cannot read says so", async ({ page, fake }) => {
  await fake("normal");
  await page.addInitScript(() => {
    IDBObjectStore.prototype.getAll = () => {
      throw new Error("refused");
    };
  });
  await open(page);
  await openPanel(page);
  await expect(recentOf(page)).toContainText("The recent translations could not be read.");
  await expect(recentOf(page)).not.toContainText(NONE);
});

// MUTATION: main.tsx does not attach a store that opens late -> observed red
test("the page starts before the store opens, and uses the store when it opens", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await page.addInitScript(() => {
    // The store waits, as when another page holds it.
    let go = () => {};
    const gate = new Promise<void>((done) => {
      go = done;
    });
    Reflect.set(window, "openStore", () => go());
    const native = IDBFactory.prototype.open;
    const onsuccess = Object.getOwnPropertyDescriptor(IDBRequest.prototype, "onsuccess");
    IDBFactory.prototype.open = function (this: IDBFactory, ...args: [string, number?]) {
      const request = native.apply(this, args);
      Object.defineProperty(request, "onsuccess", {
        get: () => onsuccess?.get?.call(request),
        set(handler: ((event: Event) => void) | null) {
          const later = (event: Event) => void gate.then(() => handler?.call(request, event));
          onsuccess?.set?.call(request, handler && later);
        },
      });
      return request;
    };
  });
  await open(page);
  await openPanel(page);
  await expect(switchOf(page)).toHaveCount(0);
  await translateShort(page, "Please close the gate.");
  await page.evaluate(() => (Reflect.get(window, "openStore") as () => void)());
  await expect(switchOf(page)).toBeVisible();
  await expect(recentOf(page)).toContainText(NONE);
  await translateShort(page, "One more text.");
  await expect(entriesIn(page)).toHaveCount(1);
});

// MUTATION: "Clear" can be used with no entries -> observed red
// MUTATION: "Clear" stays armed when the number changes -> observed red
// MUTATION: Esc does not give "Clear" back when it has no focus -> observed red
// MUTATION: the Esc of the page looks for "Clear" only at the focus -> observed red
test("clear needs entries, goes back when the number changes, and at Esc with no focus", async ({
  page,
  fake,
}) => {
  const server = await fake("normal", { hold: true });
  await open(page);
  await openPanel(page);
  const clear = recentOf(page).getByRole("button", { name: /^(Clear|Delete)/ });
  await expect(clear).toBeDisabled();
  server.release(1);
  await translateShort(page, "One text.");
  await expect(clear).toBeEnabled();

  // Another page adds an entry while "Clear" asks.
  await clear.click();
  await expect(clear).toHaveText("Delete 1 translation");
  await page.evaluate(
    () =>
      new Promise<void>((done, fail) => {
        const open = indexedDB.open("ltbridge");
        open.onerror = () => fail(open.error);
        open.onsuccess = () => {
          const store = open.result.transaction("recent", "readwrite").objectStore("recent");
          const all = store.getAll();
          all.onsuccess = () => {
            const [row] = all.result;
            store.put({ ...row, id: "another", savedMs: row.savedMs - 1 });
            store.transaction.oncomplete = () => {
              open.result.close();
              done();
            };
          };
        };
      }),
  );
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect(entriesIn(page)).toHaveCount(2);
  await expect(clear).toHaveText("Clear");

  // Some browsers give a button no focus at a click. Esc then also gives "Clear" back.
  await inText(page, async () => {
    await boxOf(page).fill("Three texts.");
    await page.keyboard.press("Control+Enter");
  });
  await expect(platesIn(page, "run")).toHaveCount(1);
  await clear.evaluate((button: HTMLElement) => button.click());
  await expect(clear).toHaveText("Delete 2 translations");
  await expect(clear).not.toBeFocused();
  await page.keyboard.press("Escape");
  await expect(clear).toHaveText("Clear");
  await expect(platesIn(page, "run")).toHaveCount(1);
  server.release();
  await expect(resultOf(page)).toHaveText("THREE TEXTS.");
});
