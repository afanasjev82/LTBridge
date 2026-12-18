// Servers that can do less, or that want a key.
import type { Page } from "@playwright/test";
import {
  bannerOf,
  boxOf,
  buttonOf,
  expect,
  type Fake,
  goOf,
  longText,
  open,
  paste,
  platesIn,
  resultOf,
  TEXT,
  test,
  translate,
  type,
} from "./fixtures";

const SHORT = "The bridge opens at eight, and the first boat waits already.";
const NEEDS_KEY = "The server needs a key";
const NOT_ACCEPTED = "The server did not accept this key";
const KEY = "ltbridge.key.v1";

const lineOf = (page: Page) => page.getByTestId("topline");
const windowOf = (page: Page) => page.getByRole("dialog", { name: "Active model" });
const keyOf = (page: Page) => windowOf(page).getByLabel("API key");
const askedFor = (fake: Fake, path: string) => fake.log.filter((each) => each.path === path);
const storedKey = (page: Page) => page.evaluate((name) => localStorage.getItem(name), KEY);

async function useKey(page: Page, key: string, remember = false) {
  await keyOf(page).fill(key);
  if (remember) await windowOf(page).getByLabel("Remember on this computer").check();
  await windowOf(page).getByRole("button", { name: "Use this key" }).click();
}

// MUTATION: no text is too large -> observed red
test("a server without the plan", async ({ page, fake }) => {
  const server = await fake("noPlan");
  await open(page);
  await paste(page, TEXT);
  const bytes = new TextEncoder().encode(TEXT).length.toLocaleString("en-US");
  await expect(lineOf(page)).toHaveText(
    `This text has ${bytes} bytes. This server takes at most 5,000 bytes.`,
  );
  await expect(goOf(page)).toBeDisabled();
  await page.keyboard.press("Control+Enter");

  // Longer than a short text, so another server would get a question for the plan.
  const text = longText(17);
  expect(text.length).toBeGreaterThan(4000);
  expect(text.length).toBeLessThan(5000);
  await paste(page, text);
  await expect(lineOf(page)).toHaveCount(0);
  await goOf(page).click();
  await expect(resultOf(page)).toHaveText(text.toUpperCase(), { useInnerText: true });
  expect(askedFor(server, "/translate_plan")).toHaveLength(0);
  expect(askedFor(server, "/translate")).toHaveLength(1);
  expect(JSON.parse(askedFor(server, "/translate")[0]?.body ?? "")).toEqual({
    q: text,
    source: "auto",
    target: "ru",
    format: "text",
  });
});

// MUTATION: an answer that repeats the text is `ok` -> observed red
test("unchanged text is not shown as a success", async ({ page, fake }) => {
  const server = await fake("unchanged");
  await open(page);
  await translate(page, SHORT);
  await expect(bannerOf(page)).toContainText(
    "The server returned the text unchanged. It is possibly not translated",
  );
  await expect(platesIn(page, "ok")).toHaveCount(0);
  await expect(platesIn(page, "cache")).toHaveCount(0);
  await buttonOf(page, "Retry").click();
  await expect.poll(() => askedFor(server, "/translate").length).toBe(2);
  await expect(bannerOf(page)).toContainText("It is possibly not translated");
});

// MUTATION: the window does not open by itself -> observed red
// MUTATION: the key is stored without the tick -> observed red
for (const [name, text, pieces] of [
  ["a short text", SHORT, 1],
  ["a long text", TEXT, 24],
] as const) {
  test(`the key: ${name}`, async ({ page, fake }) => {
    const server = await fake("key403", { key: "k" });
    await open(page);
    await paste(page, text);
    await expect(windowOf(page)).toHaveCount(0);
    await goOf(page).click();
    await expect(windowOf(page)).toContainText(NEEDS_KEY);
    await expect(keyOf(page)).toBeFocused();
    await expect(keyOf(page)).toHaveAttribute("type", "password");

    // A wrong key is a new question, and the text stays.
    await useKey(page, "wrong");
    const tried = () => server.log.filter(({ body }) => body.includes('"api_key":"wrong"')).length;
    await expect.poll(tried).toBe(1);
    await expect(windowOf(page)).toContainText(NOT_ACCEPTED);
    await expect(keyOf(page)).toHaveValue("");
    await expect(boxOf(page)).toHaveValue(text);

    // No second click on Translate.
    await useKey(page, "k");
    await expect(windowOf(page)).toHaveCount(0);
    await expect(platesIn(page, "ok")).toHaveCount(pieces);
    await expect(lineOf(page)).toHaveCount(0);
    expect(await page.evaluate(() => Object.values(localStorage))).not.toContain("k");
    expect(await storedKey(page)).toBe(null);

    // The next page does not know the key. With the tick it stays.
    await page.reload();
    await paste(page, text);
    await goOf(page).click();
    await useKey(page, "k", true);
    await expect(platesIn(page, "ok")).toHaveCount(pieces);
    expect(await storedKey(page)).toBe("k");

    await page.reload();
    await paste(page, text);
    await goOf(page).click();
    await expect(platesIn(page, "ok")).toHaveCount(pieces);
    await expect(windowOf(page)).toHaveCount(0);
    expect(page.url()).not.toContain("?");
  });
}

// MUTATION: a plan that nobody waits for opens the window -> observed red
test("the question for the key does not take the focus from the text box", async ({
  page,
  fake,
}) => {
  const server = await fake("key403", { key: "k" });
  await open(page);
  await type(page, TEXT);
  await expect(lineOf(page)).toHaveText(NEEDS_KEY);
  await expect(windowOf(page)).toHaveCount(0);
  await expect(boxOf(page)).toBeFocused();

  // The key can come before the click on Translate.
  await buttonOf(page, "Active model: fake-model").click();
  await useKey(page, "k");
  await expect(goOf(page)).toHaveText("Translate 24 pieces");
  await expect(lineOf(page)).toHaveCount(0);
  expect(askedFor(server, "/translate")).toHaveLength(0);
});

// MUTATION: setKey does not ask for the key again when its plan gets a 403 -> observed red
test("a wrong key before Translate opens the window again", async ({ page, fake }) => {
  const server = await fake("key403", { key: "k" });
  await open(page);
  await type(page, TEXT);
  await expect(lineOf(page)).toHaveText(NEEDS_KEY);
  await buttonOf(page, "Active model: fake-model").click();
  await useKey(page, "wrong");
  await expect(windowOf(page)).toContainText(NOT_ACCEPTED);
  await expect(keyOf(page)).toBeFocused();
  await expect(lineOf(page)).toHaveText(NOT_ACCEPTED);
  await expect(boxOf(page)).toHaveValue(TEXT);
  await useKey(page, "k");
  await expect(goOf(page)).toHaveText("Translate 24 pieces");
  await expect(windowOf(page)).toHaveCount(0);
  expect(askedFor(server, "/translate")).toHaveLength(0);
});

// MUTATION: the box "Remember" is not new when the stored key goes -> observed red
// MUTATION: the box "Remember" starts unchecked -> observed red
test("forget key removes the stored key and the key in use", async ({ page, fake }) => {
  const server = await fake("key403", { key: "k" });
  await page.addInitScript((name) => {
    if (sessionStorage.getItem("started") === null) localStorage.setItem(name, "k");
    sessionStorage.setItem("started", "1");
  }, KEY);
  await open(page);
  await translate(page, SHORT);
  await expect(resultOf(page)).toHaveText(SHORT.toUpperCase());

  await buttonOf(page, "Active model: fake-model").click();
  await expect(windowOf(page).getByLabel("Remember on this computer")).toBeChecked();
  await windowOf(page).getByRole("button", { name: "Forget key" }).click();
  await expect(windowOf(page).getByRole("button", { name: "Forget key" })).toHaveCount(0);
  await expect(keyOf(page)).toBeFocused();
  await expect(windowOf(page).getByLabel("Remember on this computer")).not.toBeChecked();
  expect(await storedKey(page)).toBe(null);
  await page.keyboard.press("Escape");
  await expect(windowOf(page)).toHaveCount(0);

  // The page does not use the key any more.
  await boxOf(page).fill("Another text.");
  await page.keyboard.press("Control+Enter");
  await expect(windowOf(page)).toContainText(NEEDS_KEY);
  const last = server.log.filter(({ path }) => path === "/translate").at(-1);
  expect(JSON.parse(last?.body ?? "{}").api_key).toBe(undefined);
  await page.reload();
  await buttonOf(page, "Active model: fake-model").click();
  await expect(windowOf(page).getByLabel("Remember on this computer")).not.toBeChecked();
});

// MUTATION: the key form is not shown for a stored key -> observed red
// MUTATION: the key form goes away with the stored key -> observed red
test("a stored key can be forgotten on a server that does not ask for one", async ({
  page,
  fake,
}) => {
  await fake("normal");
  await page.addInitScript((name) => localStorage.setItem(name, "k"), KEY);
  await open(page);
  await buttonOf(page, "Active model: fake-model").click();
  await windowOf(page).getByRole("button", { name: "Forget key" }).click();
  expect(await storedKey(page)).toBe(null);
  // The field stays, so that the focus has a place.
  await expect(keyOf(page)).toBeFocused();
});

// MUTATION: the field looks only at `keyRequired` -> observed red
test("a server without the plan that wants a key", async ({ page, fake }) => {
  const server = await fake(["noPlan", "key403"], { key: "k" });
  await open(page);
  await translate(page, SHORT);
  await expect(windowOf(page)).toContainText(NEEDS_KEY);
  await useKey(page, "k");
  await expect(resultOf(page)).toHaveText(SHORT.toUpperCase());
  expect(askedFor(server, "/translate")).toHaveLength(2);
});

// MUTATION: a 413 has another message -> observed red
test("too long for this server", async ({ page, fake }) => {
  const server = await fake("normal", { planStatus: 413 });
  await open(page);
  await paste(page, TEXT);
  await expect(lineOf(page)).toHaveText("too long for this server");
  await goOf(page).click();
  await expect.poll(() => askedFor(server, "/translate_plan").length).toBe(2);
  await expect(lineOf(page)).toHaveText("too long for this server");
  expect(askedFor(server, "/translate")).toHaveLength(0);
});

/** Holds each request to `path` until `free()`. Call it after `fake`. */
async function hold(page: Page, path: string) {
  let free = () => {};
  const gate = new Promise<void>((done) => {
    free = done;
  });
  await page.route(`**${path}`, async (route) => {
    await gate;
    await route.fallback();
  });
  return () => free();
}

// MUTATION: the top line says nothing while the start is slow -> observed red
test("a slow start says that the page connects", async ({ page, fake }) => {
  await fake("normal");
  const free = await hold(page, "/bridge/info");
  await page.goto("/");
  await expect(lineOf(page)).toHaveText("Connecting to the server");
  free();
  await expect(buttonOf(page, "Active model: fake-model")).toBeVisible();
  await expect(lineOf(page)).toHaveCount(0);
});

// MUTATION: the list says "No such language." before the server has answered -> observed red
test("the language list before the server has answered", async ({ page, fake }) => {
  await fake("normal");
  const free = await hold(page, "/languages");
  await page.goto("/");
  await buttonOf(page, "Target language: English").click();
  const list = page.getByRole("dialog");
  await expect(list).toContainText("Loading languages");
  await expect(list).not.toContainText("No such language.");
  free();
  await expect(list.getByRole("option", { name: "Estonian" })).toBeVisible();
  await expect(list).not.toContainText("Loading languages");
});

// MUTATION: the list says "Loading languages" after the start has failed -> observed red
test("the language list after a failed start", async ({ page, fake }) => {
  await fake("normal");
  await page.route("**/languages", (route) =>
    route.fulfill({ status: 500, contentType: "application/json", body: '{"error":"Broken"}' }),
  );
  await page.goto("/");
  await expect(lineOf(page)).toBeVisible();
  await buttonOf(page, "Target language: English").click();
  const list = page.getByRole("dialog");
  await expect(list).toContainText("The languages are not known yet.");
  await expect(list).not.toContainText("Loading languages");
});

// MUTATION: the main button does not show the wait for the plan -> observed red
test("Translate says Preparing while it waits for its plan", async ({ page, fake }) => {
  await fake("normal");
  await open(page);
  const free = await hold(page, "/translate_plan");
  await boxOf(page).fill(TEXT);
  await goOf(page).click();
  await expect(goOf(page)).toHaveText("Preparing");
  await expect(goOf(page)).toHaveAttribute("aria-busy", "true");
  await expect(goOf(page)).toBeDisabled();
  free();
  await expect(platesIn(page, "ok")).toHaveCount(24);
  await expect(goOf(page)).not.toHaveAttribute("aria-busy");
});

// MUTATION: a plan that failed has no "Try again" -> observed red
test("a plan that does not fit can be asked again", async ({ page, fake }) => {
  await fake("normal");
  let bad = true;
  // A plan with one piece of one character does not fit a long text.
  const plan = {
    ...{ bytes: 1, chars: 1, keptAttributeTexts: 0, keptScriptTexts: 0 },
    ...{ pieceChars: 400, requestBytes: 131072, mode: "tokens", offsetUnit: "utf16" },
    pieces: [{ o: 0, n: 1, t: true }],
  };
  await page.route("**/translate_plan", async (route) => {
    if (!bad) return route.fallback();
    await route.fulfill({ contentType: "application/json", body: JSON.stringify(plan) });
  });
  await open(page);
  await paste(page, TEXT);
  await expect(lineOf(page)).toContainText("The server sent a plan that does not fit the text");
  bad = false;
  await lineOf(page).getByRole("button", { name: "Try again" }).click();
  await expect(lineOf(page)).toHaveCount(0);
  await expect(goOf(page)).toHaveText("Translate 24 pieces");
});
