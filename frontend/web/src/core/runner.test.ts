import { describe, expect, it } from "vitest";
import {
  createFake,
  type FakeOptions,
  fakePlan,
  fakeTranslate,
  type Scenario,
} from "../../fake/fake";
import { fakeFetch } from "../../fake/fetch";
import { manualTimers } from "../../fake/timers";
import { createApi, type FetchLike, type Result, type TranslateAnswer } from "./api";
import { joinResult } from "./join";
import {
  counts,
  createRunner,
  type Phase,
  type Piece,
  type RunInput,
  type RunState,
} from "./runner";
import type { PieceStatus, PlanPiece, TranslateRequest } from "./types";

const UNCHANGED = "The server returned the text unchanged. It is possibly not translated";
const NO_TEXT = "The server returned no text";
const NO_ANSWER = "No answer from the server";

/** `count` paragraphs, each with a different text. */
const paragraphs = (count: number, word = "Paragraph") =>
  Array.from({ length: count }, (_, i) => `${word} ${i + 1} is about a synthetic topic.`).join(
    "\n\n",
  );

const inputOf = (text: string, pieces: PlanPiece[] | null, more?: Partial<RunInput>): RunInput => ({
  text,
  pieces,
  source: "en",
  target: "ru",
  format: "text",
  parallel: 8,
  checkUnchanged: "any",
  ...more,
});

/** A plan with one piece for each paragraph, without a server. */
const planned = (count: number, more?: Partial<RunInput>, word?: string) => {
  const text = paragraphs(count, word);
  const pieces = [...text.matchAll(/\n+|[^\n]+/g)].map(
    (part): PlanPiece => ({ o: part.index, n: part[0].length, t: part[0].trim() !== "" }),
  );
  return inputOf(text, pieces, more);
};

type Sent = { at: number; i: number; req: TranslateRequest; signal: AbortSignal | undefined };
type Call = (req: TranslateRequest, signal?: AbortSignal) => Promise<Result<TranslateAnswer>>;

/** The runner with a clock of the test. `sent` has each request, its time and its piece number. */
function setup(translate: Call) {
  const timers = manualTimers();
  const states: RunState[] = [];
  const sent: Sent[] = [];
  const runner = createRunner({
    api: {
      translate(req, signal) {
        const i = Number(/\d+/.exec(req.q)?.[0]) - 1;
        sent.push({ at: timers.now(), i, req, signal });
        return translate(req, signal);
      },
    },
    timers,
    onChange: (state) => states.push(state),
  });
  /** The state of now. A test that uses it has started a run. */
  const now = (): RunState => {
    const state = runner.state();
    if (!state) throw new Error("no run");
    return state;
  };
  /** Lets all answers come in that can come without a timer. */
  const pass = async (ms = 0) => {
    for (let round = 0; round < 30; round++) await timers.advance(0);
    await timers.advance(ms);
    for (let round = 0; round < 30; round++) await timers.advance(0);
  };
  const piece = (i: number): Piece => {
    const found = now().pieces[i];
    if (!found) throw new Error(`no piece ${i}`);
    return found;
  };
  const having = (...status: PieceStatus[]) =>
    now()
      .pieces.filter((each) => status.includes(each.status))
      .map((each) => each.i);
  const timesOf = (q: string) => sent.filter((each) => each.req.q === q).map((each) => each.at);
  return { runner, timers, states, sent, now, pass, piece, having, timesOf };
}

const withFetch = (fetchFn: FetchLike) => setup(createApi(fetchFn, () => null).translate);

/** The fake gives the plan first, because it knows the numbers of the pieces only from it. */
async function withFake(scenario: Scenario, options?: FakeOptions, more?: Partial<RunInput>) {
  const fake = createFake("normal", options);
  const text = paragraphs(24);
  const api = createApi(fakeFetch(fake), () => null);
  const answer = await api.plan({ q: text, source: "en", target: "ru", format: "text" });
  if (!answer.ok) throw new Error("no plan");
  const input = inputOf(text, answer.value.pieces, more);
  const slices = answer.value.pieces
    .filter((each) => each.t)
    .map((each) => text.slice(each.o, each.o + each.n));
  expect(slices).toHaveLength(24);
  fake.log.length = 0;
  fake.set(scenario);
  return { fake, input, slices, ...setup(api.translate) };
}

const json = (status: number, body: unknown, headers?: Record<string, string>) =>
  new Response(JSON.stringify(body), { status, headers });

/** A server that answers with `answer`. `count` is the number of the request, from 1. */
function server(answer: (count: number, body: TranslateRequest) => Response): FetchLike {
  let count = 0;
  return async (_path, init) => answer(++count, JSON.parse(String(init?.body)));
}

const good = (body: TranslateRequest) => json(200, { translatedText: fakeTranslate(body.q) });

const range = (from: number, to: number) =>
  Array.from({ length: to - from + 1 }, (_, i) => from + i);

describe("the requests", () => {
  it.each([
    [0, 1],
    [-3, 1],
    [Number.NaN, 1],
    [2.9, 2],
    [Number.POSITIVE_INFINITY, 1],
  ])("the parallel number %d is used as %d", async (parallel, used) => {
    const { runner, now, pass, having, states } = setup(() => new Promise(() => {}));
    runner.start(planned(5, { parallel }));
    expect(having("run")).toHaveLength(used);
    expect(now().parallelNow).toBe(used);
    runner.load({ input: planned(5, { parallel }), pieces: now().pieces, activeMs: 0 });
    expect(now().parallelNow).toBe(used);

    const all = withFetch(server((_, body) => good(body)));
    all.runner.start(planned(24, { parallel }));
    await all.pass();
    // 24 good answers do not raise it above the whole number.
    expect(all.now()).toMatchObject({ phase: "done", parallelNow: used });
    await pass();
    expect(states.every((state) => Number.isInteger(state.parallelNow))).toBe(true);
  });

  it("order and parallel limit", async () => {
    const { fake, input, slices, runner, now, pass, sent, having } = await withFake("normal", {
      hold: true,
    });
    runner.start(input);
    await pass();
    expect(fake.log.map((each) => JSON.parse(each.body).q)).toEqual(slices.slice(0, 8));
    expect(having("run")).toEqual(range(0, 7));
    expect(counts(now())).toMatchObject({ total: 24, running: 8, waiting: 16, translated: 0 });

    fake.release();
    await pass();
    expect(fake.peak()).toBe(8);
    expect(sent.map((each) => each.i)).toEqual(range(0, 23));
    expect(having("ok")).toEqual(range(0, 23));
    expect(now().phase).toBe("done");
    expect(now().pieces.map((each) => each.out)).toEqual(slices.map(fakeTranslate));
    expect(now().doneThisRun).toBe(24);
    // 24 good answers do not raise the number above the one of the input.
    expect(now().parallelNow).toBe(8);
  });

  it("piece requests carry the piece field and one source", async () => {
    const { fake, input, runner, pass } = await withFake("normal", {}, { source: "et" });
    runner.start({ ...input, format: "html" });
    await pass();
    expect(fake.log).toHaveLength(24);
    for (const { body } of fake.log) {
      const { q, ...rest } = JSON.parse(body);
      expect(rest).toEqual({ source: "et", target: "ru", format: "html", piece: true });
    }
  });

  it("one request for a whole text", async () => {
    const { fake, input, runner, now, pass } = await withFake("normal");
    runner.start({ ...input, pieces: null });
    await pass();
    expect(fake.log.map((each) => JSON.parse(each.body))).toEqual([
      { q: input.text, source: "en", target: "ru", format: "text" },
    ]);
    expect(now()).toMatchObject({ phase: "done", pieces: [{ i: 0, o: 0, n: input.text.length }] });
    expect(now().pieces[0]?.out).toBe(fakeTranslate(input.text));
  });

  it("a piece has its place in UTF-16 units and its length in characters", async () => {
    const text = "\u{1F600} one\n\ntwo";
    const { runner, now, pass } = withFetch(server((_, body) => good(body)));
    runner.start(inputOf(text, fakePlan(text, 5, 131072).pieces));
    await pass();
    expect(now().pieces).toMatchObject([
      { i: 0, o: 0, n: 6, chars: 5, out: "\u{1F600} ONE" },
      { i: 1, o: 8, n: 3, chars: 3, out: "TWO" },
    ]);
  });

  // MUTATION: a piece with `x` starts as `wait` -> observed red
  it("a too long piece is never sent", async () => {
    const { input, slices, runner, sent, now, pass, piece } = await withFake("normal");
    const long = input.pieces?.filter((each) => each.t)[4];
    const pieces = input.pieces?.map(
      (each): PlanPiece => (each === long ? { ...each, x: true } : each),
    );
    runner.start({ ...input, pieces: pieces ?? null });
    await pass();
    expect(piece(4)).toMatchObject({ status: "mark", why: "too-long", out: null });
    expect(counts(now())).toMatchObject({ total: 24, translated: 23, notTranslated: 1 });
    const before = now();
    runner.retry([4]);
    await pass();
    expect(runner.state()).toBe(before);

    runner.retry([4, 5]);
    await pass();
    expect(sent.map((each) => each.req.q)).not.toContain(slices[4]);
    expect(sent).toHaveLength(24);
    expect(piece(4)).toMatchObject({ status: "mark", why: "too-long" });
    expect(now().phase).toBe("done");
  });

  it("a plan with no piece to send ends at once", () => {
    const { runner, states, sent } = withFetch(server((_, body) => good(body)));
    runner.start(inputOf("\n\n\n", [{ o: 0, n: 3, t: false }]));
    expect(states).toMatchObject([{ phase: "done", pieces: [], activeMs: 0, startedAtMs: null }]);
    expect(sent).toHaveLength(0);
  });
});

describe("a 200 answer", () => {
  it("cache hits", async () => {
    const { input, runner, now, pass, having } = await withFake("cacheHits");
    runner.start(input);
    await pass();
    expect(having("cache")).toEqual([4, 13, 22]);
    expect(counts(now())).toMatchObject({ cache: 3, translated: 24, notTranslated: 0 });
  });

  // MUTATION: the field `fallback` is not read -> observed red
  it("a marked answer is never ok", async () => {
    const run = await withFake("fallbackMark", {}, { checkUnchanged: "sentence" });
    run.runner.start(run.input);
    await run.pass();
    expect(run.having("mark")).toEqual([6, 17]);
    for (const i of [6, 17]) {
      expect(run.piece(i)).toMatchObject({ why: "fallback", out: run.slices[i] });
    }
    expect(counts(run.now())).toMatchObject({ translated: 22, notTranslated: 2 });
    expect(run.now().phase).toBe("done");
  });

  // MUTATION: the mark is read by its truth value -> observed red
  it("an empty string in fallback is also a mark, and a cache hit does not hide it", async () => {
    const body = { translatedText: "Half a text", fallback: "" };
    const headers = { "X-Translate-Stats": "1", "X-Translate-Cache": "hit" };
    const { runner, pass, piece } = withFetch(server(() => json(200, body, headers)));
    runner.start(planned(1));
    await pass();
    expect(piece(0)).toMatchObject({ status: "mark", why: "fallback", out: "Half a text" });
    expect(piece(0).stats).toEqual({ cache: "hit" });
  });

  describe("a marked html answer that ends inside an open tag", () => {
    const text = "<p>Hi <b>x</b></p>\n\n<p>World</p>";
    const plan: PlanPiece[] = [
      { o: 0, n: 18, t: true },
      { o: 18, n: 2, t: false },
      { o: 20, n: 12, t: true },
    ];
    const translate = async (pieces: PlanPiece[] | null, more: Partial<RunInput>, cut: string) => {
      const run = withFetch(
        server((_count, body) =>
          body.q.startsWith("<p>Hi")
            ? json(200, { translatedText: cut, fallback: "incomplete" })
            : good(body),
        ),
      );
      const input = inputOf(text, pieces, more);
      run.runner.start(input);
      await run.pass();
      expect(run.piece(0)).toMatchObject({ status: "mark", why: "fallback" });
      return joinResult(text, input.pieces, run.now().pieces);
    };

    // MUTATION: the check for an open end is removed -> observed red
    it("gives its source, so the next piece stays visible", async () => {
      const result = await translate(plan, { format: "html" }, "<p>HI <b");
      expect(result).toBe("<p>Hi <b>x</b></p>\n\n<p>WORLD</p>");
    });

    it("is used when its end is closed, when it is the whole text, or when it is plain", async () => {
      expect(await translate(plan, { format: "html" }, "<p>HI <b>x</b></p>")).toBe(
        "<p>HI <b>x</b></p>\n\n<p>WORLD</p>",
      );
      expect(await translate(null, { format: "html" }, "<p>HI <b")).toBe("<p>HI <b");
      expect(await translate(plan, { format: "text" }, "HI <b")).toBe("HI <b\n\n<p>WORLD</p>");
    });
  });

  // MUTATION: no check for an empty answer -> observed red
  it.each(["", " \n"])("an empty answer is a mark: %j", async (translatedText) => {
    for (const fallback of [undefined, "incomplete"]) {
      const { runner, pass, piece } = withFetch(
        server(() => json(200, { translatedText, fallback })),
      );
      runner.start(planned(1));
      await pass();
      // No `out`: the join then gives the source text and not a hole.
      expect(piece(0)).toMatchObject({
        status: "mark",
        why: "empty",
        message: NO_TEXT,
        out: null,
      });
    }
  });

  describe("an unchanged answer", () => {
    const statusOf = async (text: string, more: Partial<RunInput>) => {
      const { runner, pass, piece } = withFetch(
        server((_, body) => json(200, { translatedText: body.q })),
      );
      runner.start(inputOf(text, null, more));
      await pass();
      const { status, why, message, out } = piece(0);
      expect(out).toBe(text);
      if (status === "mark")
        expect({ why, message }).toEqual({ why: "unchanged", message: UNCHANGED });
      return status;
    };
    const SENTENCE = "The red car stops here.";

    // MUTATION: "sentence" checks each text with letters, as "any" -> observed red
    it.each<[string, Partial<RunInput>, PieceStatus, PieceStatus]>([
      ["Samsung Galaxy S24", {}, "ok", "mark"],
      ["Samsung Galaxy S24 Ultra", {}, "ok", "mark"],
      [SENTENCE, {}, "mark", "mark"],
      [
        "\u041E\u043D\u0430 \u0438 \u043E\u043D\n\u0442\u0443\u0442 \u0436\u0438\u0432\u0443\u0442",
        {},
        "mark",
        "mark",
      ],
      ["Size 12 500 x 30 / 40 mm", {}, "ok", "mark"],
      ["12 500 30 40 50 60", {}, "ok", "ok"],
      ['<p class="a b c d e">Samsung</p>', { format: "html" }, "ok", "mark"],
      [`<p class="a">${SENTENCE}</p>`, { format: "html" }, "mark", "mark"],
      [
        "<ul><li>One</li><li>Two</li><li>Three</li><li>Four</li><li>Five</li></ul>",
        { format: "html" },
        "mark",
        "mark",
      ],
      ["<style>p a b c d { color: red }</style>\n<p>Samsung</p>", { format: "html" }, "ok", "mark"],
      ["<!-- one two three four five --><p>Samsung</p>", { format: "html" }, "ok", "mark"],
      ["<p>Black &amp; White &nbsp; Red</p>", { format: "html" }, "ok", "mark"],
      // A tag inside a word does not end it, but a block or a line break does.
      [
        "<p><b>W</b>ater <b>P</b>ump <i>M</i>odel<!-- x --> X</p>",
        { format: "html" },
        "ok",
        "mark",
      ],
      ["One<br>Two<BR/>Three<hr>Four<td>Five", { format: "html" }, "mark", "mark"],
      // "&#65;" is A, "&#160;" is a space.
      ["&#65; &#x42;&#160;&#67; &#1055; &#x41F;", { format: "html" }, "mark", "mark"],
      ["&#1055;&#x41F;", { format: "html" }, "ok", "mark"],
      ["&copy; &reg; &trade; &euro; 5", { format: "html" }, "ok", "ok"],
      // In a plain text they are no references.
      ["&copy; 2024", {}, "ok", "mark"],
    ])("%j", async (text, more, sentence, any) => {
      expect(await statusOf(text, { ...more, checkUnchanged: "sentence" })).toBe(sentence);
      expect(await statusOf(text, { ...more, checkUnchanged: "any" })).toBe(any);
    });

    // The real server removes the outer whitespace of the answer to a whole text. A model can
    // also repeat a text with other line ends.
    // MUTATION: judge compares `text === q` again -> observed red
    it.each<[string, string, string]>([
      [
        "a trailing line break",
        "One two three four five six seven.\n",
        "One two three four five six seven.",
      ],
      [
        "a leading line break",
        "\nOne two three four five six seven.",
        "One two three four five six seven.",
      ],
      [
        "outer whitespace",
        " \r\n One two three four five six. \n\n",
        "One two three four five six.",
      ],
      [
        "CRLF against LF",
        "One two three\r\nfour five six seven eight.",
        "One two three\nfour five six seven eight.",
      ],
      [
        "CR against LF",
        "One two three\rfour five six seven eight.",
        "One two three\nfour five six seven eight.",
      ],
      ["LF against CRLF", "One two three\nfour five six.\n", "One two three\r\nfour five six."],
    ])("is found with %s", async (_name, text, translatedText) => {
      for (const checkUnchanged of ["any", "sentence"] as const) {
        const { runner, pass, piece } = withFetch(server(() => json(200, { translatedText })));
        runner.start(inputOf(text, null, { checkUnchanged }));
        await pass();
        expect(piece(0)).toMatchObject({
          status: "mark",
          why: "unchanged",
          message: UNCHANGED,
          out: translatedText,
        });
      }
    });

    it("is not found when only the outer whitespace is the same", async () => {
      const { runner, pass, piece } = withFetch(
        server(() => json(200, { translatedText: "Eins zwei drei vier fuenf sechs." })),
      );
      runner.start(inputOf("One two three four five six.\n", null));
      await pass();
      expect(piece(0)).toMatchObject({ status: "ok", why: null });
    });

    it("marks each piece of a plan", async () => {
      const { input, runner, pass, having } = await withFake(
        "unchanged",
        {},
        { checkUnchanged: "sentence" },
      );
      runner.start(input);
      await pass();
      expect(having("mark")).toEqual(range(0, 23));
    });
  });

  // MUTATION: no check for letters outside tags -> observed red
  it.each([
    ["<p>Hello</p>", "<p></p>"],
    ["<p>Hello</p>", '<p class="hello"> </p>'],
    ["<p>Hello</p>", "<p>&nbsp;</p>"],
    ["<p>Hello</p>", "<!-- hello --><style>p { color: red }</style>"],
    ["<p>Hello</p>", "<p hello"],
    ["<p>&#1055;&#x43E;</p>", "<p></p>"],
    ["<p>Hello</p>", "<p>&copy;</p>"],
  ])("html without its text is an empty answer: %j -> %j", async (text, translatedText) => {
    for (const fallback of [undefined, "incomplete"]) {
      const { runner, pass, piece } = withFetch(
        server(() => json(200, { translatedText, fallback })),
      );
      runner.start(inputOf(text, null, { format: "html" }));
      await pass();
      expect(piece(0)).toMatchObject({ status: "mark", why: "empty", message: NO_TEXT, out: null });
    }
  });

  it.each([
    ['<img src="car.png">\n<p>12 500</p>', '<img src="car.png">\n<p>12,500</p>', "html"],
    ["<td>&nbsp;</td>", "<td> </td>", "html"],
    ["<td>&copy; 2024</td>", "<td>2024</td>", "html"],
    ["<p>Hello</p>", "<p>&#1055;</p>", "html"],
    ["Hello", "<p></p>", "text"],
  ] as const)("no text was lost: %j -> %j as %s", async (text, translatedText, format) => {
    const { runner, pass, piece } = withFetch(server(() => json(200, { translatedText })));
    runner.start(inputOf(text, null, { format }));
    await pass();
    expect(piece(0)).toMatchObject({ status: "ok", out: translatedText });
  });

  // MUTATION: the check for an empty answer only for a text with letters -> observed red
  it.each(["12 500", "---", "2024-12-17"])(
    "an empty answer is a mark also for a piece without letters: %j",
    async (bare) => {
      const text = `${bare}\n\nword`;
      const pieces = [
        { o: 0, n: bare.length, t: true },
        { o: bare.length, n: 2, t: false },
        { o: bare.length + 2, n: 4, t: true },
      ];
      for (const translatedText of ["", " "]) {
        for (const fallback of [undefined, "incomplete"]) {
          const { runner, now, pass, piece } = withFetch(
            server((_, body) =>
              body.q === bare ? json(200, { translatedText, fallback }) : good(body),
            ),
          );
          runner.start(inputOf(text, pieces, { checkUnchanged: "sentence" }));
          await pass();
          expect(piece(0)).toMatchObject({
            status: "mark",
            why: "empty",
            message: NO_TEXT,
            out: null,
          });
          expect(piece(1)).toMatchObject({ status: "ok", out: "WORD" });
          expect(counts(now())).toMatchObject({ translated: 1, notTranslated: 1 });
        }
      }
    },
  );

  it("a piece without letters can come back unchanged", async () => {
    const { runner, pass, piece } = withFetch(server((_, body) => good(body)));
    runner.start(inputOf("12 500", null));
    await pass();
    expect(piece(0)).toMatchObject({ status: "ok", out: "12 500" });
  });

  it("an answer that is not JSON or has no text is a mark", async () => {
    const answers = [() => new Response("<html>", { status: 200 }), () => json(200, {})];
    for (const answer of answers) {
      const { runner, now, pass, piece } = withFetch(server(answer));
      runner.start(planned(1));
      await pass();
      expect(piece(0)).toMatchObject({ status: "mark", why: "refused", out: null });
      expect(now().phase).toBe("done");
    }
  });

  it("keeps the statistics and the time of the request", async () => {
    const { fake, input, runner, now, pass, piece } = await withFake("normal", { hold: true });
    runner.start(input);
    await pass(700);
    fake.release(1);
    await pass();
    expect(piece(0)).toMatchObject({ ms: 700, stats: { calls: 1, timeMs: 250, cache: "miss" } });
    const repaired = now().pieces.map((each) => ({ ...each, stats: { repairs: 2 } }));
    expect(counts({ ...now(), pieces: repaired }).repairs).toBe(48);
    expect(counts(now()).repairs).toBe(0);
  });
});

describe("429", () => {
  it("429 waits, halves and recovers", async () => {
    const { input, slices, runner, states, now, pass, having, timesOf } = await withFake("busy429");
    runner.start(input);
    await pass();
    const lower = states.filter((state) => state.parallelNow < 8);
    expect(lower[0]?.parallelNow).toBe(4);
    expect(lower[0]?.pieces[0]).toMatchObject({ status: "wait", againAtMs: 1000 });
    expect(having("wait")).toEqual([0, 1, 2]);
    expect(now().phase).toBe("running");

    await pass(999);
    expect(timesOf(slices[0] ?? "")).toEqual([0]);
    await pass(1);
    expect(having("ok")).toEqual(range(0, 23));
    for (const i of [0, 1, 2]) expect(timesOf(slices[i] ?? "")).toEqual([0, 1000]);
    expect(states.flatMap((state) => state.pieces).filter((p) => p.status === "fail")).toEqual([]);
    // Three halvings give 1. Then 24 good answers raise it two times.
    expect(Math.min(...states.map((state) => state.parallelNow))).toBe(1);
    expect(now()).toMatchObject({ phase: "done", parallelNow: 3 });
  });

  // MUTATION: the limit is `input.parallel`, not `parallelNow` -> observed red
  it("starts no request while too many are open after a 429", async () => {
    const { input, runner, states, now, pass } = await withFake("busy429");
    runner.start(input);
    await pass(5000);
    expect(counts(now()).translated).toBe(24);
    let before: RunState | undefined;
    for (const state of states) {
      const starts = state.pieces.some(
        (each, i) => each.status === "run" && before?.pieces[i]?.status !== "run",
      );
      if (starts) expect(counts(state).running).toBeLessThanOrEqual(state.parallelNow);
      before = state;
    }
  });

  it("the 429 steps without Retry-After, with no limit on the tries", async () => {
    const { runner, now, pass, sent } = withFetch(
      server((count, body) => (count <= 8 ? json(429, {}) : good(body))),
    );
    runner.start(planned(1));
    for (let second = 0; second < 80; second++) await pass(1000);
    const times = sent.map((each) => each.at / 1000);
    const steps = times.slice(1).map((at, i) => at - (times[i] ?? 0));
    expect(steps).toEqual([1, 2, 4, 8, 15, 15, 15, 15]);
    expect(now()).toMatchObject({ phase: "done", parallelNow: 1, pieces: [{ status: "ok" }] });
  });

  it("the steps start again after another answer", async () => {
    const status = [429, 429, 503, 429, 200];
    const { runner, pass, sent } = withFetch(
      server((count, body) =>
        status[count - 1] === 200 ? good(body) : json(status[count - 1] ?? 500, {}),
      ),
    );
    runner.start(planned(1));
    for (let second = 0; second < 10; second++) await pass(1000);
    expect(sent.map((each) => each.at)).toEqual([0, 1000, 3000, 5000, 6000]);
  });

  // MUTATION: a 429 does not change the count of good answers -> observed red
  it("a 429 starts the count of good answers again", async () => {
    const { runner, now, pass } = withFetch(
      server((count, body) => (count === 10 ? json(429, {}) : good(body))),
    );
    runner.start(planned(19, { parallel: 4 }));
    await pass(1000);
    // 9 good answers, a 429 (4 -> 2), 10 good answers.
    expect(now()).toMatchObject({ phase: "done", parallelNow: 3 });
    const {
      runner: shorter,
      now: after,
      pass: go,
    } = withFetch(server((count, body) => (count === 10 ? json(429, {}) : good(body))));
    shorter.start(planned(18, { parallel: 4 }));
    await go(1000);
    expect(after()).toMatchObject({ phase: "done", parallelNow: 2 });
  });

  it("Retry-After 0 waits the first step", async () => {
    const { runner, pass, sent } = withFetch(
      server((count, body) => (count <= 2 ? json(429, {}, { "Retry-After": "0" }) : good(body))),
    );
    runner.start(planned(1));
    await pass(5000);
    expect(sent.map((each) => each.at)).toEqual([0, 1000, 2000]);
  });

  it("a later piece goes on while an earlier one waits", async () => {
    const { runner, pass, having } = withFetch(
      server((count, body) => (count === 1 ? json(429, {}, { "Retry-After": "60" }) : good(body))),
    );
    runner.start(planned(5, { parallel: 1 }));
    await pass();
    expect(having("ok")).toEqual([1, 2, 3, 4]);
    expect(having("wait")).toEqual([0]);
  });
});

describe("no answer", () => {
  it("network cut gives two more tries, then fail", async () => {
    const { input, slices, runner, now, pass, piece, having, timesOf } =
      await withFake("networkCut");
    runner.start(input);
    await pass(2000);
    expect(piece(13)).toMatchObject({ status: "wait", againAtMs: 10_000 });
    expect(now().phase).toBe("running");
    await pass(8000);
    await pass(60_000);
    expect(timesOf(slices[13] ?? "")).toEqual([0, 2000, 10_000]);
    expect(piece(13)).toMatchObject({ status: "fail", why: null, message: NO_ANSWER, out: null });
    expect(having("ok")).toHaveLength(23);
    expect(counts(now())).toMatchObject({ translated: 23, notTranslated: 1 });
    expect(now()).toMatchObject({ phase: "done", activeMs: 10_000 });
  });

  it("503 the same", async () => {
    const { input, runner, sent, now, pass, having } = await withFake("down503");
    runner.start(input);
    await pass(10_000);
    expect(having("fail")).toEqual(range(0, 23));
    expect(sent).toHaveLength(72);
    expect(now().phase).toBe("done");
  });

  it("a client that rejects counts as no answer", async () => {
    const { runner, sent, now, pass, piece } = setup(() => Promise.reject(new Error("broken")));
    runner.start(planned(1));
    await pass(10_000);
    expect(sent.map((each) => each.at)).toEqual([0, 2000, 10_000]);
    expect(piece(0)).toMatchObject({ status: "fail", message: NO_ANSWER });
    expect(now().phase).toBe("done");
  });
});

describe("403 and the other errors", () => {
  it("403 stops the run and keeps finished pieces", async () => {
    let key: string | null = null;
    let answered = 0;
    const fetchFn = server((_, body) => {
      if (body.api_key !== "k" && answered >= 5) return json(403, { error: "Invalid API key" });
      answered++;
      return good(body);
    });
    const { runner, now, pass, having, sent } = setup(createApi(fetchFn, () => key).translate);
    runner.start(planned(24));
    await pass(5000);
    expect(now()).toMatchObject({ phase: "need-key", startedAtMs: null, activeMs: 0 });
    expect(having("ok")).toEqual(range(0, 4));
    expect(having("wait")).toEqual(range(5, 23));
    const before = sent.length;
    await pass(60_000);
    expect(sent).toHaveLength(before);

    key = "k";
    runner.resume();
    await pass();
    expect(having("ok")).toEqual(range(0, 23));
    expect(now().phase).toBe("done");
  });

  it("another error marks the piece with the server text", async () => {
    const { runner, now, pass, piece } = withFetch(
      server((count, body) =>
        count === 1 ? json(400, { error: "Invalid request: x" }) : good(body),
      ),
    );
    runner.start(planned(3));
    await pass();
    expect(piece(0)).toMatchObject({
      status: "mark",
      why: "refused",
      message: "Invalid request: x",
      out: null,
    });
    expect(counts(now())).toMatchObject({ translated: 2, notTranslated: 1 });
    expect(now().phase).toBe("done");
  });
});

describe("cancel, continue and retry", () => {
  it("cancel keeps finished pieces and continue ends the run", async () => {
    const run = await withFake("normal", { hold: true });
    const { fake, input, runner, now, pass, having, sent } = run;
    runner.start(input);
    await pass();
    fake.release(6);
    await pass();
    const open = sent.filter((each) => having("run").includes(each.i));
    expect(open).toHaveLength(8);
    runner.cancel();
    expect(open.every((each) => each.signal?.aborted)).toBe(true);
    await pass(60_000);
    expect(having("ok")).toEqual(range(0, 5));
    expect(having("wait")).toEqual(range(6, 23));
    expect(now().phase).toBe("stopped");
    expect(counts(now())).toMatchObject({ waiting: 18, running: 0 });
    expect(sent).toHaveLength(14);

    runner.resume();
    fake.release();
    await pass();
    expect(having("ok")).toEqual(range(0, 23));
    expect(now().phase).toBe("done");
    expect(sent.slice(14).map((each) => each.i)).toEqual(range(6, 23));
  });

  it("activeMs is only the time in which the run runs", async () => {
    const { fake, input, runner, now, pass } = await withFake("normal", { hold: true });
    runner.start(input);
    expect(now()).toMatchObject({ activeMs: 0, startedAtMs: 0 });
    await pass(1000);
    runner.cancel();
    expect(now()).toMatchObject({ activeMs: 1000, startedAtMs: null });
    await pass(5000);
    runner.resume();
    expect(now()).toMatchObject({ activeMs: 1000, startedAtMs: 6000 });
    await pass(2000);
    fake.release();
    await pass(100);
    expect(now()).toMatchObject({ phase: "done", activeMs: 3000, startedAtMs: null });
  });

  it("retry sends only the named pieces", async () => {
    const { fake, input, slices, runner, sent, now, pass, piece } = await withFake("fallbackMark");
    runner.start(input);
    await pass();
    fake.set("normal");
    runner.retry([6, 17]);
    // The marked text stays until the new try gives a text.
    expect(piece(6)).toMatchObject({ status: "run", why: "fallback", out: slices[6] });
    expect(now().phase).toBe("running");
    await pass();
    expect(sent.slice(24).map((each) => each.req.q)).toEqual([slices[6], slices[17]]);
    expect(counts(now())).toMatchObject({ translated: 24, notTranslated: 0 });
    expect(now().phase).toBe("done");

    runner.retry([3], { noCache: true });
    await pass();
    runner.retry([3]);
    await pass();
    expect(sent.slice(26).map((each) => [each.i, each.req.no_cache])).toEqual([
      [3, true],
      [3, undefined],
    ]);
  });

  describe("a good translation that is translated again", () => {
    const value = (text: string, fallback: string | null = null): Result<TranslateAnswer> => ({
      ok: true,
      value: { text, fallback, detected: null, stats: { tokensOut: 9 } },
    });
    const error = (kind: "gone" | "key" | "busy"): Result<TranslateAnswer> => ({
      ok: false,
      error:
        kind === "busy"
          ? { kind, retryAfterS: 1 }
          : kind === "gone"
            ? { kind, status: 503 }
            : { kind },
    });
    /** A run of 3 pieces that ended well. The middle one came from the cache. */
    const finished = async (parallel = 8) => {
      let next: Call | null = null;
      const run = setup((req, signal) => {
        if (next) return next(req, signal);
        const answer = value(fakeTranslate(req.q));
        if (answer.ok) answer.value.stats = { cache: /2/.test(req.q) ? "hit" : "miss", repairs: 1 };
        return Promise.resolve(answer);
      });
      const input = planned(3, { parallel });
      run.runner.start(input);
      await run.pass(70);
      const result = () => joinResult(input.text, input.pieces, run.now().pieces);
      expect(run.now().pieces.map((each) => each.status)).toEqual(["ok", "cache", "ok"]);
      expect(run.now().pieces.map((each) => each.retryFailed)).toEqual([false, false, false]);
      expect(result()).toBe(fakeTranslate(input.text));
      const answerWith = (call: Call) => {
        next = call;
      };
      return { ...run, input, result, answerWith };
    };
    const never: Call = () => new Promise(() => {});

    // MUTATION: the new outcome always takes the place of the old one -> observed red
    it.each<[string, Call, Phase]>([
      ["a marked answer", async () => value("Half", "incomplete"), "done"],
      ["an empty answer", async () => value(""), "done"],
      ["an unchanged answer", async ({ q }) => value(q), "done"],
      [
        "a refused request",
        async () => ({ ok: false, error: { kind: "refused", status: 400, message: "x" } }),
        "done",
      ],
      ["no answer", async () => error("gone"), "done"],
    ])("keeps its old result after %s", async (_name, call, phase) => {
      const { runner, now, pass, result, answerWith } = await finished();
      const before = now().pieces;
      const text = result();
      answerWith(call);
      runner.retry([0, 1], { noCache: true });
      expect(now().pieces.map((each) => each.status)).toEqual(["run", "run", "ok"]);
      expect(result()).toBe(text);
      await pass(10_000);
      expect(now().phase).toBe(phase);
      expect(now().pieces).toEqual([
        { ...before[0], retryFailed: true },
        { ...before[1], retryFailed: true },
        before[2],
      ]);
      expect(counts(now())).toMatchObject({
        translated: 3,
        cache: 1,
        notTranslated: 0,
        repairs: 3,
      });
      expect(result()).toBe(text);
    });

    // MUTATION: `halt` gives an open piece only the status `wait` -> observed red
    it.each<[string, Call]>([
      ["during the request", never],
      ["during the wait after a 429", async () => error("busy")],
      ["during the wait after no answer", async () => error("gone")],
    ])("keeps its old result after a cancel %s", async (_name, call) => {
      const { runner, now, pass, result, answerWith } = await finished(1);
      const before = now().pieces;
      const text = result();
      answerWith(call);
      // With one request at a time the third piece was not sent.
      runner.retry([0, 1, 2]);
      await pass();
      expect(result()).toBe(text);
      runner.cancel();
      expect(now().pieces).toEqual(before.map((each) => ({ ...each, retryFailed: true })));
      // Nothing waits, so there is nothing to continue.
      expect(now().phase).toBe("done");
      expect(result()).toBe(text);
    });

    // A 403 is no result of the new try: the run waits for the key and then sends it again.
    // MUTATION: `halt` gives the older translation back also for need-key -> observed red
    it("is sent again after a 403, when the key comes", async () => {
      const { runner, now, pass, piece, result, sent, answerWith } = await finished();
      const before = now().pieces;
      const text = result();
      answerWith(async () => error("key"));
      runner.retry([0], { noCache: true });
      await pass();
      expect(now().phase).toBe("need-key");
      expect(now().pieces).toEqual([
        { ...before[0], status: "wait", retryFailed: false },
        before[1],
        before[2],
      ]);
      expect(result()).toBe(text);

      const count = sent.length;
      answerWith(async () => value("Better"));
      runner.resume();
      await pass();
      expect(sent.slice(count).map((each) => [each.i, each.req.no_cache])).toEqual([[0, true]]);
      expect(piece(0)).toMatchObject({ status: "ok", out: "Better", retryFailed: false });
      expect(now().phase).toBe("done");
    });

    // MUTATION: `halt` gives no older translation back -> observed red
    it("keeps its old result after a 403 and a cancel of the next try", async () => {
      const { runner, now, pass, answerWith } = await finished();
      const before = now().pieces;
      answerWith(async () => error("key"));
      runner.retry([0, 1]);
      await pass();
      expect(now().phase).toBe("need-key");
      answerWith(never);
      runner.resume();
      runner.cancel();
      expect(now().pieces).toEqual([
        { ...before[0], retryFailed: true },
        { ...before[1], retryFailed: true },
        before[2],
      ]);
      expect(now().phase).toBe("done");
    });

    it("takes a new good translation, and the sign goes away at the next try", async () => {
      const { runner, now, pass, piece, answerWith } = await finished();
      answerWith(async () => value("Half", "incomplete"));
      runner.retry([0]);
      await pass();
      expect(piece(0).retryFailed).toBe(true);
      answerWith(async () => value("Better"));
      runner.retry([0]);
      expect(piece(0)).toMatchObject({ status: "run", retryFailed: false });
      await pass();
      expect(piece(0)).toMatchObject({
        status: "ok",
        out: "Better",
        stats: { tokensOut: 9 },
        retryFailed: false,
      });
      expect(now().phase).toBe("done");
    });

    // MUTATION: the tries and `no_cache` stay after the cancel -> observed red
    it("starts from new after a cancel", async () => {
      const { runner, pass, sent, answerWith } = await finished();
      answerWith(async () => error("gone"));
      runner.retry([0], { noCache: true });
      await pass(2000);
      runner.cancel();
      const before = sent.length;
      runner.retry([0]);
      await pass(10_000);
      const again = sent.slice(before);
      expect(again).toHaveLength(3);
      expect(again.map((each) => each.req.no_cache)).toEqual([undefined, undefined, undefined]);
    });

    it("is not lost by a second retry while it waits", async () => {
      const { runner, now, pass, piece, answerWith } = await finished();
      const before = piece(0);
      answerWith(async () => error("busy"));
      runner.retry([0]);
      await pass();
      expect(piece(0)).toMatchObject({ status: "wait", out: before.out });
      runner.retry([0]);
      runner.cancel();
      expect(now().pieces[0]).toEqual({ ...before, retryFailed: true });
    });

    it("comes back when the run was saved during the new try", async () => {
      const first = await finished();
      const before = first.now().pieces;
      first.answerWith(never);
      first.runner.retry([1]);
      const { input, pieces, activeMs } = first.now();

      const { runner, now } = withFetch(server((_, body) => good(body)));
      runner.load({ input, pieces, activeMs });
      expect(now().phase).toBe("done");
      expect(now().pieces).toEqual([before[0], { ...before[1], retryFailed: true }, before[2]]);
    });
  });

  it("a retry of a marked or failed piece shows its new result", async () => {
    const { runner, pass, piece } = withFetch(
      server((count) => json(200, { translatedText: `Half ${count}`, fallback: "incomplete" })),
    );
    runner.start(planned(1));
    await pass();
    runner.retry([0]);
    // The text of the marked answer stays until the new try gives a text.
    expect(piece(0)).toMatchObject({ status: "run", out: "Half 1", retryFailed: false });
    await pass();
    expect(piece(0)).toMatchObject({ status: "mark", out: "Half 2", retryFailed: false });
  });

  describe("a marked answer with a text that is translated again", () => {
    const HALF = "HALF translated half";
    const marked: Result<TranslateAnswer> = {
      ok: true,
      value: { text: HALF, fallback: "incomplete", detected: null, stats: { tokensOut: 4 } },
    };
    /** A run of 2 pieces. Both have a mark and a part of a translation. */
    const halfDone = async () => {
      let next: Call = async () => marked;
      const run = setup((req, signal) => next(req, signal));
      const input = planned(2);
      run.runner.start(input);
      await run.pass();
      expect(run.now().pieces.map((each) => [each.status, each.out])).toEqual([
        ["mark", HALF],
        ["mark", HALF],
      ]);
      const result = () => joinResult(input.text, input.pieces, run.now().pieces);
      const answerWith = (call: Call) => {
        next = call;
      };
      return { ...run, result, answerWith };
    };

    // MUTATION: `olderOf` gives back only a good translation -> observed red
    it.each<[string, Call, number]>([
      ["no answer", async () => ({ ok: false, error: { kind: "gone", status: 503 } }), 10_000],
      ["an empty answer", async () => ({ ...marked, value: { ...marked.value, text: "" } }), 0],
      [
        "a refused request",
        async () => ({ ok: false, error: { kind: "refused", status: 400, message: "x" } }),
        0,
      ],
    ])("keeps its text after %s", async (_name, call, ms) => {
      const { runner, now, pass, piece, result, answerWith } = await halfDone();
      const before = now().pieces;
      const text = result();
      answerWith(call);
      runner.retry([0]);
      expect(piece(0)).toMatchObject({ status: "run", out: HALF, why: "fallback" });
      expect(result()).toBe(text);
      await pass(ms);
      expect(now().phase).toBe("done");
      expect(now().pieces).toEqual([{ ...before[0], retryFailed: true }, before[1]]);
      expect(result()).toBe(text);
    });

    // MUTATION: `olderOf` gives back only a good translation -> observed red
    it("keeps its text after a cancel", async () => {
      const { runner, now, answerWith } = await halfDone();
      const before = now().pieces;
      answerWith(() => new Promise(() => {}));
      runner.retry([0, 1]);
      runner.cancel();
      expect(now().pieces).toEqual(before.map((each) => ({ ...each, retryFailed: true })));
      expect(now().phase).toBe("done");
    });

    // MUTATION: the older marked text also stays after a new text -> observed red
    it("takes the text of a new answer, also of a new marked one", async () => {
      const { runner, pass, piece, answerWith } = await halfDone();
      answerWith(async () => ({ ...marked, value: { ...marked.value, text: "Other half" } }));
      runner.retry([0]);
      await pass();
      expect(piece(0)).toMatchObject({ status: "mark", out: "Other half", retryFailed: false });
      answerWith(async () => ({ ...marked, value: { ...marked.value, fallback: null } }));
      runner.retry([1]);
      await pass();
      expect(piece(1)).toMatchObject({ status: "ok", why: null, out: HALF, retryFailed: false });
    });
  });

  it("a failed piece gets all its tries again", async () => {
    const { input, slices, runner, pass, piece, timesOf } = await withFake("networkCut");
    runner.start(input);
    await pass(10_000);
    runner.retry([13]);
    await pass(10_000);
    expect(timesOf(slices[13] ?? "")).toEqual([0, 2000, 10_000, 10_000, 12_000, 20_000]);
    expect(piece(13).status).toBe("fail");
  });

  it("retry of a waiting piece keeps the time that the server asked for", async () => {
    const { runner, pass, sent } = withFetch(
      server((count, body) => (count === 1 ? json(429, {}, { "Retry-After": "30" }) : good(body))),
    );
    runner.start(planned(1));
    await pass(1000);
    runner.retry([0]);
    await pass(60_000);
    expect(sent.map((each) => each.at)).toEqual([0, 30_000]);
  });

  it("no_cache stays when the piece must wait", async () => {
    const { runner, pass, sent } = withFetch(
      server((count, body) => (count === 2 ? json(429, {}) : good(body))),
    );
    runner.start(planned(1));
    await pass();
    runner.retry([0], { noCache: true });
    await pass(1000);
    expect(sent.map((each) => each.req.no_cache)).toEqual([undefined, true, true]);
  });

  it("calls that do not fit the phase do nothing", async () => {
    const { fake, input, runner, states, sent, now, pass } = await withFake("normal", {
      hold: true,
    });
    runner.cancel();
    runner.resume();
    runner.retry([0]);
    expect(runner.state()).toBeNull();
    expect(states).toHaveLength(0);

    runner.start(input);
    const running = now();
    runner.start({ ...input, target: "et" });
    runner.resume();
    runner.retry([]);
    runner.retry([99, -1]);
    expect(now()).toBe(running);
    // A piece with an open request is not sent a second time.
    runner.retry([0]);
    expect(now()).toBe(running);
    await pass();
    expect(sent).toHaveLength(8);

    fake.release();
    await pass();
    const done = now();
    runner.cancel();
    runner.resume();
    expect(now()).toBe(done);
  });
});

describe("an older run", () => {
  it("a late answer changes nothing", async () => {
    const { fake, input, runner, now, pass } = await withFake("normal", { hold: true });
    runner.start(input);
    await pass();
    runner.cancel();
    const other = planned(24, {}, "Another");
    runner.start(other);
    fake.release();
    await pass();
    const sources = other.pieces?.filter((each) => each.t) ?? [];
    expect(now().pieces.map((each) => each.out)).toEqual(
      sources.map((each) => fakeTranslate(other.text.slice(each.o, each.o + each.n))),
    );
  });

  // MUTATION: the answer of a cancelled request is used -> observed red
  it("a late answer changes nothing, also from a client that does not stop", async () => {
    const answers: (() => void)[] = [];
    const { runner, states, pass } = setup(
      ({ q }) =>
        new Promise((done) => {
          const value = { text: `late ${q}`, fallback: null, detected: null, stats: {} };
          answers.push(() => done({ ok: true, value }));
        }),
    );
    const answerAll = async () => {
      for (const answer of answers.splice(0)) answer();
      await pass();
    };
    const steps = [
      () => runner.cancel(),
      () => {
        runner.cancel();
        runner.resume();
      },
      () => {
        runner.cancel();
        runner.start(planned(3, {}, "Another"));
      },
      () => runner.load({ input: planned(2), pieces: [], activeMs: 0 }),
      () => runner.dispose(),
    ];
    for (const step of steps) {
      runner.cancel();
      runner.start(planned(3));
      const late = answers.splice(0);
      step();
      const before = runner.state();
      const reported = states.length;
      for (const answer of late) answer();
      await pass();
      expect(runner.state()).toBe(before);
      expect(states).toHaveLength(reported);
      await answerAll();
    }
    expect(runner.state()).toBeNull();
  });

  it("a wait that ends after cancel sends nothing", async () => {
    const { runner, pass, sent, now } = withFetch(server(() => json(503, {})));
    runner.start(planned(2));
    await pass();
    runner.cancel();
    await pass(60_000);
    expect(sent).toHaveLength(2);
    expect(now().phase).toBe("stopped");
    runner.resume();
    await pass();
    runner.dispose();
    await pass(60_000);
    expect(sent).toHaveLength(4);
  });

  it("dispose and load cancel the open requests", () => {
    const { runner, sent } = setup(() => new Promise(() => {}));
    runner.start(planned(2));
    runner.load({ input: planned(1), pieces: [], activeMs: 0 });
    runner.start(planned(1));
    runner.dispose();
    expect(sent.map((each) => each.signal?.aborted)).toEqual([true, true, true]);
  });
});

describe("the state", () => {
  // MUTATION: each change copies all pieces -> observed red
  it("only the changed piece object is new", async () => {
    for (const { parallel, same } of [
      { parallel: 24, same: 23 },
      // Here the answer also starts the next piece.
      { parallel: 8, same: 22 },
    ]) {
      const { fake, input, runner, now, pass } = await withFake(
        "normal",
        { hold: true },
        { parallel },
      );
      runner.start(input);
      await pass();
      const before = now();
      fake.release(1);
      await pass();
      expect(now().pieces).not.toBe(before.pieces);
      expect(now().pieces.filter((each, i) => each === before.pieces[i])).toHaveLength(same);
      expect(before.pieces[0]?.status).toBe("run");
    }
  });

  it("load restores a saved run", async () => {
    const first = await withFake("fallbackMark");
    first.runner.start(first.input);
    await first.pass();
    const { input, pieces, activeMs } = first.now();
    const saved = JSON.parse(JSON.stringify({ input, pieces, activeMs: activeMs + 500 }));

    const { runner, now, pass, sent, states } = withFetch(server((_, body) => good(body)));
    runner.load(saved);
    expect(states).toHaveLength(1);
    expect(now()).toMatchObject({ phase: "done", activeMs: 500, parallelNow: 8 });
    expect(now().pieces).toEqual(pieces);
    runner.retry([6, 17]);
    await pass();
    expect(sent.map((each) => each.i)).toEqual([6, 17]);
    expect(counts(now())).toMatchObject({ translated: 24, notTranslated: 0 });
  });

  // MUTATION: `olderOf` looks only at `out` -> observed red
  it("load does not take the text of a marked answer for a good translation", async () => {
    const first = await withFake("fallbackMark");
    first.runner.start(first.input);
    await first.pass();
    const { input, pieces, activeMs } = first.now();
    const open = pieces.map((each): Piece => (each.i === 6 ? { ...each, status: "wait" } : each));
    expect(open[6]).toMatchObject({ why: "fallback", out: first.slices[6] });

    const { runner, now, pass, piece } = withFetch(server((_, body) => good(body)));
    runner.load({ input, pieces: open, activeMs });
    // The new try did not end: the marked answer comes back, as a mark.
    expect(piece(6)).toEqual({ ...pieces[6], retryFailed: true });
    expect(now().phase).toBe("done");
    runner.retry([6]);
    await pass();
    expect(piece(6)).toMatchObject({ status: "ok", out: fakeTranslate(first.slices[6] ?? "") });
  });

  it("a loaded run that did not end is stopped and can continue", async () => {
    const { fake, input, runner, now, pass } = await withFake("busy429", { hold: true });
    runner.start(input);
    fake.release(4);
    await pass();
    const { pieces, activeMs } = now();
    expect(pieces[0]).toMatchObject({ status: "wait", againAtMs: 1000 });

    const second = withFetch(server((_, body) => good(body)));
    second.runner.load({ input, pieces, activeMs });
    expect(second.now().phase).toBe("stopped");
    expect(second.having("run")).toEqual([]);
    // The time of the next try is a time of the older clock.
    expect(second.now().pieces.every((each) => each.againAtMs === null)).toBe(true);
    expect(second.sent).toHaveLength(0);
    second.runner.resume();
    await second.pass();
    expect(second.having("ok")).toEqual(range(0, 23));
    expect(second.sent).toHaveLength(23);
  });
});

describe("the language that the server found", () => {
  const found = { confidence: 87, language: "et" };
  const detecting = server((_, body) =>
    json(200, { translatedText: fakeTranslate(body.q), detectedLanguage: found }),
  );

  // MUTATION: the runner does not keep the language of the answer -> observed red
  it("a text that goes whole keeps it", async () => {
    const { runner, now, pass } = withFetch(detecting);
    runner.start(inputOf("Paragraph 1 is a text.", null, { source: "auto" }));
    await pass();
    expect(now().phase).toBe("done");
    expect(now().pieces[0]?.detected).toEqual(found);
  });

  // MUTATION: a new answer keeps the language of the older one -> observed red
  it("a new answer without a language does not keep the older one", async () => {
    let withLanguage = true;
    const { runner, now, pass } = withFetch(
      server((_, body) =>
        json(200, {
          translatedText: fakeTranslate(body.q),
          ...(withLanguage && { detectedLanguage: found }),
        }),
      ),
    );
    runner.start(inputOf("Paragraph 1 is a text.", null, { source: "auto" }));
    await pass();
    expect(now().pieces[0]?.detected).toEqual(found);
    withLanguage = false;
    runner.retry([0]);
    // During the new try the older translation and its language stay.
    expect(now().pieces[0]?.detected).toEqual(found);
    await pass();
    expect(now().pieces[0]?.status).toBe("ok");
    expect(now().pieces[0]?.detected).toBeUndefined();
  });

  // MUTATION: each answer keeps its language -> observed red
  it("the pieces of a plan do not keep it", async () => {
    const { runner, now, pass } = withFetch(detecting);
    runner.start(planned(3, { source: "auto" }));
    await pass();
    expect(now().phase).toBe("done");
    expect(now().pieces.every((piece) => piece.detected === undefined)).toBe(true);
  });
});
