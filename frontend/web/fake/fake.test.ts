import { describe, expect, it } from "vitest";
import type { Format, Plan, TranslateRequest } from "../src/core/types";
import { createFake, type FakeResponse, fakePlan, fakeTranslate } from "./fake";
import { fakeFetch } from "./fetch";

type Fake = ReturnType<typeof createFake>;

/** `count` paragraphs, each with a different text and shorter than 400 characters. */
function paragraphs(count: number): string {
  const line = (i: number) => `Paragraph ${i + 1} says something about a synthetic topic.`;
  return Array.from({ length: count }, (_, i) => line(i)).join("\n\n");
}

const slices = (q: string, plan: Plan) =>
  plan.pieces.filter((piece) => piece.t).map((piece) => q.slice(piece.o, piece.o + piece.n));

const post = (path: string, body: Partial<TranslateRequest>) => ({
  method: "POST",
  path,
  search: "",
  headers: {},
  body: JSON.stringify({ source: "auto", target: "ru", format: "text", ...body }),
});

const get = (path: string) => ({ method: "GET", path, search: "", headers: {}, body: "" });

async function answer(response: Promise<FakeResponse>) {
  const got = await response;
  if ("cut" in got) throw new Error("the fake cut the connection");
  return { status: got.status, headers: got.headers, json: JSON.parse(got.body) };
}

/** Asks the fake for the plan, so that it knows the numbers of the pieces. */
async function planned(fake: Fake, count = 24): Promise<string[]> {
  const q = paragraphs(count);
  const { json } = await answer(fake.handle(post("/translate_plan", { q })));
  return slices(q, json);
}

const send = (fake: Fake, q: string) => answer(fake.handle(post("/translate", { q, piece: true })));

/** Lets all promises that can go on do so. */
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("fakePlan", () => {
  const html = `<p class="a">One two three</p>\n\n<ul>\n  <li>Four</li>\n</ul>\n`;
  const texts: [string, string][] = [
    ["plain text with CRLF", ` \r\nOne two.\r\n\r\nThree four five six.\r\nSeven.\r\n\r\n`],
    ["HTML", html.repeat(3)],
    ["emoji", "\u{1F600} \u{1F600}\u{1F600} \u{1F468}\u200D\u{1F469}\n\n\u{1F680} end"],
  ];

  // MUTATION: a gap piece that starts one unit later -> observed red
  it.each(texts)("covers the text without a gap: %s", (_name, q) => {
    const plan = fakePlan(q, 12, 131072);
    let end = 0;
    for (const piece of plan.pieces) {
      expect(piece.o).toBe(end);
      expect(piece.n).toBeGreaterThan(0);
      end += piece.n;
    }
    expect(end).toBe(q.length);
    expect(plan.pieces.map((piece) => q.slice(piece.o, piece.o + piece.n)).join("")).toBe(q);
    expect(slices(q, plan).length).toBeGreaterThan(1);
    for (const piece of plan.pieces) {
      const text = q.slice(piece.o, piece.o + piece.n);
      if (piece.t) expect(text).toBe(text.trim());
      else expect(text.trim()).toBe("");
    }
  });

  it("cuts at blank lines, then at spaces", () => {
    const q = "One.\n\nTwo three four five.";
    expect(slices(q, fakePlan(q, 10, 131072))).toEqual(["One.", "Two three", "four five."]);
  });

  it("gives one piece for a text that fits", () => {
    const q = "\nOne.\n\nTwo.\n";
    expect(slices(q, fakePlan(q, 400, 131072))).toEqual(["One.\n\nTwo."]);
  });

  it("marks a piece above the request limit", () => {
    const q = `Short. ${"w".repeat(50)} end`;
    const sent = fakePlan(q, 10, 40).pieces.filter((piece) => piece.t);
    expect(sent.map((piece) => piece.x)).toEqual([undefined, true, undefined]);
  });

  it("copies a text of whitespace only", () => {
    expect(fakePlan(" \n\n ", 400, 131072).pieces).toEqual([{ o: 0, n: 4, t: false }]);
  });

  // As the real server: it copies `<!doctype html>\n<html lang="en">` and `\n</body></html>\n`.
  const PAGE = [
    "<!doctype html>",
    '<html lang="en">',
    "<body>",
    "<p>One two three.</p>",
    "",
    "<ul>",
    "  <li>Four five six.</li>",
    "</ul>",
    "</body>",
    "</html>",
    "",
  ].join("\n");

  // MUTATION: copyMarkup is not called -> observed red
  it("with markup, copies each line of tags only and sends the rest", () => {
    const plan = fakePlan(PAGE, 100, 131072, true);
    expect(slices(PAGE, plan)).toEqual(["<p>One two three.</p>", "<li>Four five six.</li>"]);
    const copies = plan.pieces.filter((piece) => !piece.t);
    expect(copies.map((piece) => PAGE.slice(piece.o, piece.o + piece.n))).toEqual([
      '<!doctype html>\n<html lang="en">\n<body>\n',
      "\n\n<ul>\n  ",
      "\n</ul>\n</body>\n</html>\n",
    ]);
    let end = 0;
    for (const piece of plan.pieces) {
      expect(piece.o).toBe(end);
      end += piece.n;
    }
    expect(end).toBe(PAGE.length);
    // Without markup only whitespace is copied.
    expect(slices(PAGE, fakePlan(PAGE, 100, 131072))[0]).toContain("<!doctype html>");
  });

  // MUTATION: copyMarkup also for a text that goes whole -> observed red
  it("with markup, a text that goes whole is one sent piece", () => {
    expect(slices(PAGE, fakePlan(PAGE, 400, 131072, true))).toEqual([PAGE.trim()]);
  });

  // MUTATION: copyMarkup is not called -> observed red
  it("with markup, a sent part above the request limit is marked", () => {
    const q = `<body>\n<p>${"w".repeat(50)}</p>\n<p>Short.</p>\n</body>`;
    const sent = fakePlan(q, 10, 40, true).pieces.filter((piece) => piece.t);
    expect(sent.map((piece) => piece.x)).toEqual([true, undefined]);
  });
});

describe("fakeTranslate", () => {
  it("changes the case outside the tags", () => {
    expect(fakeTranslate('<a href="x">one</a> 2 < 3 two')).toBe('<a href="x">ONE</a> 2 < 3 TWO');
  });
});

describe("the scenarios", () => {
  // MUTATION: the number of a piece is the number of the request -> observed red
  it("fallbackMark marks the pieces 7 and 18 in each order of the requests", async () => {
    const fake = createFake("fallbackMark");
    // Not 24: there the requests 7 and 18 of the reverse order are the pieces 18 and 7.
    const pieces = await planned(fake, 25);
    expect(pieces).toHaveLength(25);
    const marked: number[] = [];
    for (let i = pieces.length - 1; i >= 0; i--) {
      const q = pieces[i] ?? "";
      const { json } = await send(fake, q);
      if (json.fallback === undefined) continue;
      marked.push(i + 1);
      expect(json).toMatchObject({ fallback: "incomplete", translatedText: q });
      expect(json.untranslatedChars).toBe(q.length);
    }
    expect(marked).toEqual([18, 7]);

    fake.set("normal");
    for (const q of pieces) expect((await send(fake, q)).json.fallback).toBeUndefined();
  });

  it("counts two pieces with the same text one after the other", async () => {
    const fake = createFake("fallbackMark", { pieceChars: 10 });
    const q = Array.from({ length: 8 }, () => "Same text.").join("\n\n");
    await fake.handle(post("/translate_plan", { q }));
    const marks: boolean[] = [];
    for (let i = 0; i < 8; i++) marks.push("fallback" in (await send(fake, "Same text.")).json);
    expect(marks.indexOf(true)).toBe(6);
    expect(marks.lastIndexOf(true)).toBe(6);
  });

  it("cacheHits answers the pieces 5, 14, 23 and a whole text from the cache", async () => {
    const fake = createFake("cacheHits");
    const hits: number[] = [];
    for (const [i, q] of (await planned(fake)).entries()) {
      const { headers } = await send(fake, q);
      if (headers["X-Translate-Cache"] === "hit") hits.push(i + 1);
    }
    expect(hits).toEqual([5, 14, 23]);
    const whole = await answer(fake.handle(post("/translate", { q: "One text." })));
    expect(whole.headers["X-Translate-Cache"]).toBe("hit");
    expect(whole.headers).not.toHaveProperty("X-Translate-Tokens-In");
  });

  // MUTATION: noCache sends `X-Translate-Cache: miss` as before -> observed red
  it("noCache sends statistics without a cache state, as LTBridge with no cache", async () => {
    const fake = createFake("normal", { noCache: true });
    const [first] = await planned(fake);
    for (const q of [first ?? "", "One text."]) {
      const { headers } = await send(fake, q);
      expect(headers).toMatchObject({ "X-Translate-Stats": "1", "X-Translate-Calls": "1" });
      expect(headers).not.toHaveProperty("X-Translate-Cache");
    }
  });

  it("busy429 refuses the first 3 requests of each path, and again after set", async () => {
    const fake = createFake("busy429");
    const statuses = async (path: string) => {
      const got: number[] = [];
      for (let i = 0; i < 4; i++) got.push((await answer(fake.handle(get(path)))).status);
      return got;
    };
    expect(await statuses("/bridge/info")).toEqual([429, 429, 429, 200]);
    expect(await statuses("/languages")).toEqual([429, 429, 429, 200]);
    fake.set("busy429");
    expect(await statuses("/languages")).toEqual([429, 429, 429, 200]);
  });

  it("networkCut cuts each request of piece 14 only", async () => {
    const fake = createFake("networkCut");
    const pieces = await planned(fake);
    const cuts: number[] = [];
    for (const [i, q] of [...pieces, ...pieces].entries()) {
      const got = await fake.handle(post("/translate", { q, piece: true }));
      if ("cut" in got) cuts.push(i % 24);
    }
    expect(cuts).toEqual([13, 13]);
  });

  it("key403 wants the key on the paths with a body", async () => {
    const fake = createFake("key403", { key: "k" });
    const status = async (api_key?: string) =>
      (await answer(fake.handle(post("/translate", { q: "One.", api_key })))).status;
    expect(await status()).toBe(403);
    expect(await status("other")).toBe(403);
    expect(await status("k")).toBe(200);
    expect((await answer(fake.handle(get("/bridge/info")))).json.keyRequired).toBe(true);
    const noKeySet = createFake("key403");
    expect((await answer(noKeySet.handle(post("/translate", { q: "One." })))).status).toBe(403);
  });

  it("noPlan has no plan and no info, and unchanged also returns the text as it is", async () => {
    const fake = createFake("noPlan", { charLimit: 700 });
    expect((await answer(fake.handle(get("/bridge/info")))).status).toBe(404);
    expect((await answer(fake.handle(post("/translate_plan", { q: "One." })))).status).toBe(404);
    expect((await answer(fake.handle(get("/frontend/settings")))).json.charLimit).toBe(700);
    const translated = async () =>
      (await answer(fake.handle(post("/translate", { q: "One." })))).json.translatedText;
    expect(await translated()).toBe("ONE.");
    fake.set("unchanged");
    expect((await answer(fake.handle(get("/bridge/info")))).status).toBe(404);
    expect(await translated()).toBe("One.");
  });

  // As the real server with the split off: it ignores `piece` and polishes each answer.
  // MUTATION: splitOff keeps the plan and the field piece -> observed red
  it("splitOff has info without plan and piece, 501 for the plan, and no pieces", async () => {
    const fake = createFake("key403", { splitOff: true, key: "k" });
    const info = await answer(fake.handle(get("/bridge/info")));
    expect(info).toMatchObject({
      status: 200,
      json: {
        features: { piece: false, plan: false },
        keyRequired: true,
        model: { id: "fake-model", maxModelLen: null },
      },
    });
    // The real server answers 501 before it reads the body or the key.
    expect(await answer(fake.handle(post("/translate_plan", { q: "One." })))).toMatchObject({
      status: 501,
      json: { error: "Not implemented" },
    });
    expect((await answer(fake.handle(post("/translate", { q: "One." })))).status).toBe(403);
    const got = await answer(
      fake.handle(post("/translate", { q: " One.\n", piece: true, api_key: "k" })),
    );
    expect(got).toMatchObject({ status: 200, json: { translatedText: "ONE." } });
  });

  // MUTATION: the fake answers a q of whitespace only with 200 -> observed red
  it.each(["/translate", "/translate_plan"])(
    "%s refuses a q of whitespace only before the key",
    async (path) => {
      const fake = createFake("key403");
      for (const q of ["", " \r\n\t"]) {
        expect(await answer(fake.handle(post(path, { q })))).toMatchObject({
          status: 400,
          json: { error: "Invalid request: missing q parameter" },
        });
      }
    },
  );

  // The real server polishes the answer to a whole text, so its outer whitespace goes.
  // MUTATION: the fake returns each answer with its outer whitespace -> observed red
  it("removes the outer whitespace of an answer to a request without piece", async () => {
    const q = "\r\n  One two.\r\nThree.\n\n";
    const text = async (scenario: "normal" | "unchanged", piece?: boolean) => {
      const fake = createFake(scenario);
      const got = await answer(fake.handle(post("/translate", { q, ...(piece && { piece }) })));
      return got.json.translatedText;
    };
    expect(await text("normal")).toBe("ONE TWO.\r\nTHREE.");
    expect(await text("unchanged")).toBe("One two.\r\nThree.");
    expect(await text("normal", true)).toBe(fakeTranslate(q));
    expect(await text("unchanged", true)).toBe(q);
  });

  it("a list joins the rules of its scenarios", async () => {
    const fake = createFake(["busy429", "fallbackMark"]);
    const pieces = await planned(createFake("normal"));
    for (let i = 0; i < 3; i++) {
      expect(await fake.handle(post("/translate_plan", { q: "One." }))).toMatchObject({
        status: 429,
        headers: { "Retry-After": "1" },
      });
    }
    await planned(fake);
    for (let i = 0; i < 3; i++) expect((await send(fake, pieces[6] ?? "")).status).toBe(429);
    expect((await send(fake, pieces[6] ?? "")).json.fallback).toBe("incomplete");
  });

  // MUTATION: markupCopies also for format text -> observed red
  it("markupCopies copies the lines of tags only in format html", async () => {
    const fake = createFake("normal", { markupCopies: true, pieceChars: 30 });
    const q = "<body>\n<p>One two three.</p>\n\n<p>Four five six.</p>\n</body>";
    const plan = async (format: Format) =>
      (await answer(fake.handle(post("/translate_plan", { q, format })))).json as Plan;
    expect(slices(q, await plan("html"))).toEqual([
      "<p>One two three.</p>",
      "<p>Four five six.</p>",
    ]);
    expect(slices(q, await plan("text"))).toEqual([
      "<body>\n<p>One two three.</p>",
      "<p>Four five six.</p>\n</body>",
    ]);
  });

  // MUTATION: bytesMode keeps the mode tokens -> observed red
  it("bytesMode gives the mode bytes and pieces of about 200 characters", async () => {
    const fake = createFake("normal", { bytesMode: true });
    const q = paragraphs(12).replaceAll("\n\n", " ");
    const { json } = await answer(fake.handle(post("/translate_plan", { q })));
    expect(json).toMatchObject({ mode: "bytes", pieceChars: 200 });
    const sent = slices(q, json);
    expect(sent.length).toBeGreaterThan(3);
    for (const piece of sent) expect(piece.length).toBeLessThanOrEqual(200);
    const normal = createFake("normal");
    expect((await answer(normal.handle(post("/translate_plan", { q })))).json.mode).toBe("tokens");
  });

  // MUTATION: down503 says "Service unavailable" again -> observed red
  it("down503 answers with the text of the real server", async () => {
    const fake = createFake("down503");
    for (const request of [get("/bridge/info"), post("/translate", { q: "One." })]) {
      const { status, json } = await answer(fake.handle(request));
      expect(status).toBe(503);
      expect(json.error).toMatch(/^LLM API unreachable: /);
    }
  });

  it("obeys the options of the plan", async () => {
    const options = { keptAttributeTexts: 12, keptScriptTexts: 2, pieceChars: 5 };
    const fake = createFake("normal", options);
    const { json } = await answer(fake.handle(post("/translate_plan", { q: "One two." })));
    expect(json).toMatchObject({ keptAttributeTexts: 12, keptScriptTexts: 2, pieceChars: 5 });
    expect(json.detectedLanguage).toEqual({ confidence: 99, language: "en" });
    const refused = createFake("normal", { planStatus: 413 });
    expect((await answer(refused.handle(post("/translate_plan", { q: "One." })))).status).toBe(413);
  });
});

describe("hold and release", () => {
  /** Sends pieces that wait, and gives the list of the pieces that got an answer. */
  function start(fake: Fake, pieces: string[]): string[] {
    const done: string[] = [];
    for (const q of pieces) void send(fake, q).then(() => done.push(q));
    return done;
  }

  // MUTATION: release takes the oldest request for "last" too -> observed red
  it("release(1, last) answers the newest waiting request", async () => {
    const fake = createFake("normal", { hold: true });
    const done = start(fake, ["one", "two", "three"]);
    await settle();
    expect(done).toEqual([]);
    fake.release(1, "last");
    await settle();
    expect(done).toEqual(["three"]);
    fake.release(1);
    await settle();
    expect(done).toEqual(["three", "one"]);
  });

  it("a release counts for later requests, and release() for all of them", async () => {
    const fake = createFake("normal", { hold: true });
    fake.release(2);
    const done = start(fake, ["one", "two", "three"]);
    await settle();
    expect(done).toEqual(["one", "two"]);
    fake.release();
    await settle();
    expect(done).toEqual(["one", "two", "three"]);
    expect((await send(fake, "four")).json.translatedText).toBe("FOUR");
  });

  it("set changes only later requests", async () => {
    const fake = createFake("normal", { hold: true });
    const first = send(fake, "one");
    fake.set("down503");
    const second = send(fake, "two");
    fake.release();
    expect((await first).status).toBe(200);
    expect((await second).status).toBe(503);
  });

  it("peak is the highest number of open translate requests", async () => {
    const fake = createFake("normal", { hold: true });
    start(fake, ["one", "two", "three"]);
    fake.release(2);
    await settle();
    start(fake, ["four"]);
    await fake.handle(get("/languages"));
    expect(fake.peak()).toBe(3);
  });

  // MUTATION: handle without the signal -> observed red (the cancelled request stays open)
  it("a cancelled request is not open and takes no release", async () => {
    const fake = createFake("normal", { hold: true });
    const fetchFn = fakeFetch(fake);
    const init = (q: string) => ({ method: "POST", body: post("/translate", { q }).body });
    const abort = new AbortController();
    const old = fetchFn("/translate", { ...init("old"), signal: abort.signal });
    abort.abort();
    await expect(old).rejects.toMatchObject({ name: "AbortError" });
    const next = fetchFn("/translate", init("next"));
    fake.release(1);
    expect(await (await next).json()).toMatchObject({ translatedText: "NEXT" });
    expect(fake.peak()).toBe(1);
  });
});
