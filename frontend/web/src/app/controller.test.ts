import { afterEach, describe, expect, it, vi } from "vitest";
import { createFake, type FakeOptions, fakeTranslate, type Scenario } from "../../fake/fake";
import { fakeFetch } from "../../fake/fetch";
import { manualTimers } from "../../fake/timers";
import type { FetchLike } from "../core/api";
import type { Kv } from "../core/figures";
import type { HistoryBackend, HistoryEntry } from "../core/history";
import { counts } from "../core/runner";
import type { PieceStatus, Plan, TranslateRequest } from "../core/types";
import {
  type AppState,
  canRetryPlan,
  createController,
  type Deps,
  messageOf,
  swapsTexts,
  UNDO_CLEAR_MS,
} from "./controller";
import { LONG_SAMPLE, SHORT_SAMPLE, sampleTarget } from "./samples";

const UNCHANGED = "The server returned the text unchanged. It is possibly not translated";
const NO_FIT = "The server sent a plan that does not fit the text";
const NO_ANSWER = "No answer from the server";
const NOT_ACCEPTED = "The server did not accept this key";
const KEY = "ltbridge.key.v1";
const LANGS = "ltbridge.langs.v1";

const SHORT = "A short synthetic text about a bridge and a river.";
const FILLER = "It has some more words, so that the whole text is long enough for a plan. ".repeat(
  2,
);

/** `count` paragraphs, each with a different text. With 24 it has more than 4000 bytes. */
const paragraphs = (count = 24, word = "Paragraph") =>
  Array.from({ length: count }, (_, i) =>
    `${word} ${i + 1} is about a synthetic topic. ${FILLER}`.trim(),
  ).join("\n\n");
const LONG = paragraphs();
const HTML = LONG.split("\n\n")
  .map((part) => `<p>${part}</p>`)
  .join("\n\n");

const utf8 = (text: string) => new TextEncoder().encode(text);

type App = ReturnType<typeof createController>;
/** Opens a file that the browser reads at once. */
const openFile = (app: App, name: string, bytes: Uint8Array) =>
  app.openFile(name, bytes.length, async () => bytes);

function memoryBackend(opts: { failClear?: boolean; failPut?: (e: HistoryEntry) => boolean } = {}) {
  const rows = new Map<string, HistoryEntry>();
  const backend: HistoryBackend = {
    all: async () => [...rows.values()],
    async put(e) {
      if (opts.failPut?.(e)) throw new Error("full");
      rows.set(e.id, structuredClone(e));
    },
    remove: async (id) => void rows.delete(id),
    async clear() {
      if (opts.failClear) throw new Error("refused");
      rows.clear();
    },
  };
  return { ...backend, rows };
}

function memoryKv() {
  const rows = new Map<string, string>();
  const kv: Kv = {
    getItem: (k) => rows.get(k) ?? null,
    setItem: (k, v) => void rows.set(k, v),
    removeItem: (k) => void rows.delete(k),
  };
  return { ...kv, rows };
}

type Fake = ReturnType<typeof createFake>;
type More = Partial<Deps> & { wrap?: (inner: FetchLike) => FetchLike };

function setup(scenario: Scenario | Scenario[] = "normal", options?: FakeOptions, more?: More) {
  const fake = createFake(scenario, options);
  const timers = manualTimers();
  const kv = memoryKv();
  const backend = memoryBackend();
  let ids = 0;
  const { wrap = (inner: FetchLike) => inner, ...deps } = more ?? {};
  const app = createController({
    fetchFn: wrap(fakeFetch(fake)),
    timers,
    kv,
    backend,
    protocol: "h2",
    newId: () => `id-${++ids}`,
    ...deps,
  });
  const states: AppState[] = [];
  app.store.subscribe(() => states.push(app.store.get()));
  const get = () => app.store.get();

  /** Lets all answers come in that can come without a timer, then moves the clock. */
  const pass = async (ms = 0) => {
    for (let round = 0; round < 40; round++) await timers.advance(0);
    await timers.advance(ms);
    for (let round = 0; round < 40; round++) await timers.advance(0);
  };
  /** Lets a run with any number of pieces come to its end. */
  const finish = async () => {
    for (let round = 0; round < 5000 && get().run?.phase === "running"; round++) {
      await timers.advance(0);
    }
    await pass();
    expect(get().run?.phase).not.toBe("running");
  };
  const having = (...status: PieceStatus[]) =>
    (get().run?.pieces ?? []).filter((each) => status.includes(each.status)).map((each) => each.i);
  return { fake, timers, kv, backend, app, states, get, pass, finish, having };
}

/** The same, after a boot that went well and with Russian as the target. */
async function ready(...args: Parameters<typeof setup>) {
  const parts = setup(...args);
  await parts.app.boot();
  parts.app.setTarget("ru");
  expect(parts.get().boot).toEqual({ kind: "ready" });
  parts.fake.log.length = 0;
  return parts;
}

const bodies = (fake: Fake, path: string): TranslateRequest[] =>
  fake.log.filter((each) => each.path === path).map((each) => JSON.parse(each.body));
const sentTo = (fake: Fake) => bodies(fake, "/translate");
const plansOf = (fake: Fake) => bodies(fake, "/translate_plan");

/** Changes the answers of one path. */
const changed =
  (path: string, change: (body: Record<string, unknown>) => unknown) =>
  (inner: FetchLike): FetchLike =>
  async (input, init) => {
    const answer = await inner(input, init);
    if (input !== path || answer.status !== 200) return answer;
    const { headers } = answer;
    return new Response(JSON.stringify(change(await answer.json())), { status: 200, headers });
  };

afterEach(() => void vi.restoreAllMocks());

describe("boot", () => {
  it("boot reads the server and the languages", async () => {
    const { app, fake, get } = setup("normal", { parallel: 16 });
    expect(get()).toMatchObject({ boot: { kind: "loading" }, source: "auto", target: "en" });
    await app.boot();
    expect(fake.log.map((each) => each.path)).toEqual(["/bridge/info", "/languages"]);
    expect(get()).toMatchObject({ boot: { kind: "ready" }, parallel: 16, notice: null });
    expect(get().caps?.kind).toBe("bridge");
    expect(get().languages).toHaveLength(5);
  });

  it("over HTTP/1.1 at most 5 requests are open", async () => {
    const { app, get } = setup("normal", { parallel: 16 }, { protocol: "http/1.1" });
    await app.boot();
    expect(get().parallel).toBe(5);
  });

  it("a server without the plan gives its own limit", async () => {
    const { app, fake, get } = setup("noPlan", { charLimit: 1234 });
    await app.boot();
    const paths = ["/bridge/info", "/frontend/settings", "/languages"];
    expect(fake.log.map((each) => each.path)).toEqual(paths);
    expect(get()).toMatchObject({ caps: { kind: "legacy", charLimit: 1234 }, parallel: 1 });
  });

  it("boot waits and tries again on 429", async () => {
    const { app, states, get, pass } = setup("busy429");
    const end = app.boot();
    await pass();
    expect(get().boot).toEqual({ kind: "busy" });
    await pass(20_000);
    await end;
    expect(get().boot).toEqual({ kind: "ready" });
    expect(states.some((state) => state.boot.kind === "down")).toBe(false);
  });

  it("boot says the cause when the server is down and keeps the text", async () => {
    const { app, fake, get } = setup("down503");
    app.setText(SHORT, "typed");
    await app.boot();
    expect(get().boot).toEqual({ kind: "down", cause: NO_ANSWER });
    expect(app.text()).toBe(SHORT);
    fake.set("normal");
    await app.boot();
    expect(get().boot).toEqual({ kind: "ready" });
    expect(app.text()).toBe(SHORT);
  });

  it("two calls at one time are one boot", async () => {
    const { app, fake } = setup();
    await Promise.all([app.boot(), app.boot()]);
    expect(fake.log).toHaveLength(2);
  });

  it("a text from before the boot gets its plan and its limit", async () => {
    const { app, fake, get, pass } = setup();
    app.setText(LONG, "pasted");
    await app.translate();
    expect(fake.log).toHaveLength(0);
    await app.boot();
    await pass();
    expect(plansOf(fake)).toHaveLength(1);
    expect(get()).toMatchObject({ view: "pieces", plan: { kind: "ready" }, run: null });

    const small = setup("normal", { planBytes: 10 });
    small.app.setText(SHORT, "typed");
    await small.app.boot();
    expect(small.get().notice).toContain("at most 10 bytes");
  });

  // MUTATION: load leaves `keyNeeded` as it is -> observed red
  it("each 403 at boot asks for the key, and setKey starts the boot again", async () => {
    let refuse = true;
    const { app, states, get, pass } = setup("normal", undefined, {
      wrap: (inner) => async (input, init) =>
        refuse ? new Response("{}", { status: 403 }) : inner(input, init),
    });
    await app.boot();
    expect(get()).toMatchObject({ boot: { kind: "down" }, keyNeeded: true });
    states.length = 0;
    await app.boot();
    expect(states[0]?.keyNeeded).toBe(false);
    expect(get()).toMatchObject({ boot: { kind: "down" }, keyNeeded: true });
    refuse = false;
    app.setKey("k", false);
    await pass();
    expect(get()).toMatchObject({ boot: { kind: "ready" }, keyNeeded: false });
  });
});

describe("the way of a text", () => {
  it("a short text is one request without a plan", async () => {
    const { app, fake, get, pass, finish } = await ready();
    const text = `${"x ".repeat(49)}yz`;
    app.setText(text, "typed");
    expect(get()).toMatchObject({ chars: 100, bytes: 100, plan: { kind: "none" } });
    await app.translate();
    await finish();
    await pass(10_000);
    expect(fake.log.map((each) => each.path)).toEqual(["/translate"]);
    expect(sentTo(fake)).toEqual([{ q: text, source: "auto", target: "ru", format: "text" }]);
    expect(get()).toMatchObject({ way: "short", view: "writing", run: { phase: "done" } });
    expect(app.result()).toBe(text.toUpperCase());
    expect(app.summary()).toBe(null);
  });

  it("a long text is planned 600 ms after typing and at once after a paste", async () => {
    const { app, fake, get, pass } = await ready();
    app.setText(LONG.slice(0, -1), "typed");
    await pass(300);
    app.setText(LONG, "typed");
    await pass(599);
    expect(fake.log).toHaveLength(0);
    expect(get()).toMatchObject({ plan: { kind: "waiting" }, planPieces: null });
    await pass(1);
    expect(plansOf(fake)).toEqual([{ q: LONG, source: "auto", target: "ru", format: "text" }]);
    expect(get()).toMatchObject({ view: "writing", plan: { kind: "ready" }, copiedChars: 46 });
    expect(get().planPieces?.filter((each) => each.t)).toHaveLength(24);
    expect(get().detected?.language).toBe("en");

    app.setText(paragraphs(24, "Pasted"), "pasted");
    expect(get()).toMatchObject({ planPieces: null, copiedChars: 0, detected: null });
    await pass();
    expect(plansOf(fake)).toHaveLength(2);
    expect(get().view).toBe("pieces");
    await pass(10_000);
    expect(plansOf(fake)).toHaveLength(2);
  });

  it("the pieces of a ready plan wait for the start", async () => {
    const { app, get, pass } = await ready("normal", { requestBytes: 600 });
    app.setText(`${LONG}\n\n${"x".repeat(1000)}`, "pasted");
    expect(get().planned).toBe(null);
    await pass();
    expect(get().planned?.map(({ status }) => status)).toEqual([...Array(24).fill("wait"), "mark"]);
    expect(get().planned?.at(-1)).toMatchObject({ i: 24, chars: 1000, why: "too-long" });
    await app.translate();
    expect(get()).toMatchObject({ planned: null, run: { phase: "running" } });
    app.setTarget("et");
    expect(get()).toMatchObject({ planned: null, run: null });
  });

  it("the same text again is no change", async () => {
    const { app, fake, get, pass, finish } = await ready();
    app.setText(LONG, "typed");
    app.setText(LONG, "pasted");
    await pass();
    expect(plansOf(fake)).toHaveLength(1);
    expect(get().view).toBe("pieces");
    await app.translate();
    await finish();
    app.setText(LONG, "typed");
    expect(get().run?.phase).toBe("done");
    expect(plansOf(fake)).toHaveLength(1);
  });

  it("the numbers of texts that stay come from the plan", async () => {
    const { app, get, pass } = await ready("normal", {
      keptAttributeTexts: 12,
      keptScriptTexts: 2,
    });
    app.setText(LONG, "pasted");
    await pass();
    expect(get().kept).toEqual({ attributes: 12, scripts: 2 });
    app.setText(SHORT, "typed");
    expect(get()).toMatchObject({ kept: { attributes: 0, scripts: 0 }, view: "writing" });
  });

  it("one sent piece goes whole", async () => {
    const { app, fake, get, finish } = await ready("normal", { pieceChars: 100_000 });
    const text = "word ".repeat(1000).trim();
    app.setText(`${text}s`, "typed");
    await app.translate();
    await finish();
    expect(sentTo(fake)).toEqual([{ q: `${text}s`, source: "auto", target: "ru", format: "text" }]);
    expect(get()).toMatchObject({ way: "whole", planPieces: null, copiedChars: 0 });
  });

  it("a whole text is not joined with the plan", async () => {
    const { app, get, finish } = await ready("normal", { pieceChars: 100_000, echo: true });
    const text = `  \n${"word ".repeat(1000)}\n\n`;
    app.setText(text, "pasted");
    await app.translate();
    await finish();
    // The server removes the outer whitespace of the answer; the join puts back that of the source.
    expect(get().run?.pieces[0]?.out).toBe(text.trim());
    expect(app.result()).toBe(text);
  });

  it("a text above the request limit goes in pieces also with one sent piece", async () => {
    const { app, fake, get, finish } = await ready("normal", { requestBytes: 5000 });
    const breaks = "\n".repeat(30_000);
    app.setText(SHORT + breaks, "pasted");
    await app.translate();
    await finish();
    expect(sentTo(fake)).toEqual([
      { q: SHORT, source: "en", target: "ru", format: "text", piece: true },
    ]);
    expect(get()).toMatchObject({ way: "pieces", copiedChars: 30_000 });
    expect(app.result()).toBe(SHORT.toUpperCase() + breaks);
  });

  it("a text of whitespace only sends nothing", async () => {
    const { app, fake, get, pass } = await ready("normal", { requestBytes: 5000 });
    app.setText("\n".repeat(30_000), "pasted");
    await pass(10_000);
    await app.translate();
    await pass(10_000);
    expect(fake.log).toHaveLength(0);
    expect(get()).toMatchObject({ run: null, plan: { kind: "none" }, chars: 30_000 });
  });

  it("pieces use the detected language", async () => {
    const { app, fake, get, finish } = await ready();
    app.setText(LONG, "pasted");
    await app.translate();
    expect(get()).toMatchObject({ view: "pieces", way: "pieces", run: { phase: "running" } });
    await finish();
    expect(sentTo(fake)).toHaveLength(24);
    expect(sentTo(fake).every((each) => each.source === "en" && each.piece)).toBe(true);
    expect(app.result()).toBe(fakeTranslate(LONG));

    const same = await ready();
    same.app.setTarget("en");
    same.app.setText(LONG, "pasted");
    await same.app.translate();
    await same.finish();
    expect(sentTo(same.fake).every((each) => each.source === "auto")).toBe(true);
  });

  it("a server without the plan", async () => {
    const { app, fake, get, pass, finish } = await ready("noPlan");
    app.setText("word ".repeat(900), "pasted");
    await app.translate();
    await finish();
    expect(fake.log.map((each) => each.path)).toEqual(["/translate"]);
    expect(get()).toMatchObject({ way: "legacy", run: { phase: "done" } });

    app.setText("word ".repeat(1001), "pasted");
    await app.translate();
    await pass(10_000);
    expect(get().notice).toBe("This text has 5,005 bytes. This server takes at most 5,000 bytes.");
    expect(fake.log).toHaveLength(1);
  });

  // MUTATION: the check is "sentence" for a legacy server -> observed red
  it("unchanged text is not a success", async () => {
    const { app, get, finish } = await ready("unchanged");
    for (const text of [SHORT, "Samsung Galaxy"]) {
      app.setText(text, "typed");
      await app.translate();
      await finish();
      expect(app.summary()).toBe("1 piece is not translated.");
      expect(get().run?.pieces[0]).toMatchObject({ status: "mark", message: UNCHANGED });
    }
  });

  // MUTATION: the check is "any" for each server -> observed red
  it("with the plan, only an unchanged sentence is a mark", async () => {
    const { app, finish } = await ready("normal", { echo: true });
    app.setText("Samsung Galaxy", "typed");
    await app.translate();
    await finish();
    expect(app.summary()).toBe(null);
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    expect(app.summary()).toBe("1 piece is not translated.");
  });

  it("broken UTF-16 is replaced before the plan and the same text is cut", async () => {
    const { app, fake, finish } = await ready();
    app.setText(`a\uD83D${LONG}`, "pasted");
    await app.translate();
    await finish();
    expect(app.text()).toBe(`a�${LONG}`);
    expect(plansOf(fake).every((each) => each.q === `a�${LONG}`)).toBe(true);
    expect(sentTo(fake)[0]?.q.startsWith("a�Paragraph 1 ")).toBe(true);
    expect(sentTo(fake).every((each) => app.text().includes(each.q))).toBe(true);
  });
});

describe("a plan that cannot be used", () => {
  // MUTATION: the run starts with the text in one request after a plan error -> observed red
  it("the plan error is shown and nothing runs", async () => {
    const { app, fake, get, pass } = await ready("normal", undefined, {
      wrap: changed("/translate_plan", (body) => {
        const plan = body as Plan;
        return { ...plan, pieces: plan.pieces.slice(0, -1) };
      }),
    });
    app.setText(LONG, "pasted");
    await app.translate();
    await pass(10_000);
    expect(get()).toMatchObject({ notice: NO_FIT, run: null, planPieces: null });
    expect(sentTo(fake)).toHaveLength(0);
  });

  // MUTATION: `onPlan` does not change the view after an error -> observed red
  it("the text box is there again when the pieces do not come", async () => {
    const { app, fake, get, pass } = await ready();
    app.setText(LONG, "pasted");
    await pass();
    expect(get().view).toBe("pieces");
    fake.set("down503");
    app.setTarget("et");
    await pass();
    expect(get()).toMatchObject({ view: "pieces", planned: null, plan: { kind: "loading" } });
    await pass(10_000);
    expect(get()).toMatchObject({ view: "writing", notice: NO_ANSWER, planned: null });
  });

  it("a plan error can be tried again", async () => {
    const { app, fake, get, pass, finish } = await ready();
    fake.set("down503");
    app.setText(LONG, "typed");
    const end = app.translate();
    await pass(10_000);
    await end;
    expect(plansOf(fake)).toHaveLength(3);
    expect(get()).toMatchObject({ plan: { kind: "error" }, notice: NO_ANSWER, run: null });
    fake.set("normal");
    await app.translate();
    expect(get().notice).toBe(null);
    await finish();
    expect(having24(get())).toBe(24);
  });

  // MUTATION: `translate` uses the plan without a look at the newer change -> observed red
  it("a change at the moment of the plan forgets the translate", async () => {
    const { app, fake, get, pass } = await ready();
    app.setText(LONG, "typed");
    const other = paragraphs(24, "Other");
    const stop = app.store.subscribe(() => {
      if (get().plan.kind !== "ready") return;
      stop();
      app.setText(other, "pasted");
    });
    await app.translate();
    await pass(10_000);
    expect(app.text()).toBe(other);
    expect(get()).toMatchObject({ run: null, plan: { kind: "ready" } });
    expect(sentTo(fake)).toHaveLength(0);
  });

  it("cancel ends the wait for a plan", async () => {
    const { app, fake, get, pass } = await ready();
    fake.set("busy429");
    app.setText(LONG, "pasted");
    const end = app.translate();
    await pass();
    expect(get().plan.kind).toBe("busy");
    app.cancel();
    await pass(10_000);
    await end;
    expect(get()).toMatchObject({ run: null, plan: { kind: "ready" } });
    expect(sentTo(fake)).toHaveLength(0);
  });
});

const having24 = (state: AppState) => (state.run ? counts(state.run).translated : 0);

describe("one run at a time", () => {
  it("translate two times starts one run", async () => {
    const { app, fake, finish } = await ready();
    app.setText(LONG, "typed");
    await Promise.all([app.translate(), app.translate()]);
    await app.translate();
    await finish();
    expect(plansOf(fake)).toHaveLength(1);
    expect(sentTo(fake)).toHaveLength(24);
  });

  it("a change during a run cancels and saves it", async () => {
    const changes: ((app: App) => unknown)[] = [
      (app) => app.setText(paragraphs(24, "New"), "typed"),
      (app) => app.setSource("et"),
      (app) => app.setTarget("et"),
      (app) => app.setFormat("html"),
      (app) => openFile(app, "b.txt", utf8(SHORT)),
      (app) => app.newTranslation(),
    ];
    for (const change of changes) {
      const { app, fake, backend, get, pass, having } = await ready("normal", { hold: true });
      app.setText(LONG, "pasted");
      await app.translate();
      await pass();
      fake.release(11);
      await pass();
      expect(having("ok")).toHaveLength(11);
      await change(app);
      expect(get()).toMatchObject({ run: null, way: null, planPieces: null, entryId: null });
      await pass();
      expect([...backend.rows.values()]).toMatchObject([
        { translated: 11, total: 24, source: "auto", target: "ru", format: "text", fileName: null },
      ]);
      expect(get().history).toHaveLength(1);
      expect(backend.rows.get("id-1")?.run?.input.text).toBe(LONG);
    }
  });

  it("a run without a finished piece is not saved", async () => {
    const { app, backend, get, pass } = await ready("normal", { hold: true });
    app.setText(LONG, "pasted");
    await app.translate();
    await pass();
    app.setTarget("et");
    await pass();
    expect(backend.rows.size).toBe(0);
    expect(get()).toMatchObject({ run: null, plan: { kind: "ready" } });
    expect(get().planPieces).toHaveLength(47);
  });

  // MUTATION: a change does not cancel the run -> observed red
  it("a late answer of the old run does not reach the new state", async () => {
    // This fetch does not look at the signal, so each answer of the old run comes.
    const { app, fake, get, pass } = await ready(
      "normal",
      { hold: true },
      { wrap: (inner) => (input, init) => inner(input, { ...init, signal: undefined }) },
    );
    app.setText(LONG, "pasted");
    await app.translate();
    await pass();
    expect(sentTo(fake)).toHaveLength(8);
    const other = paragraphs(24, "Other");
    app.setText(other, "pasted");
    fake.release();
    await pass(10_000);
    expect(get()).toMatchObject({ run: null, plan: { kind: "ready" }, entryId: null });
    expect(sentTo(fake)).toHaveLength(8);
    expect(app.result()).toBe("");
  });

  it("the same language or format again is no change", async () => {
    const { app, get, finish } = await ready();
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    app.setSource("auto");
    app.setTarget("ru");
    app.setFormat("text");
    expect(get().run?.phase).toBe("done");
  });

  it("cancel, continue, retry and again go to the runner", async () => {
    const { app, fake, get, pass, finish, having } = await ready("normal", { hold: true });
    app.setText(LONG, "pasted");
    await app.translate();
    await pass();
    fake.release(11);
    await pass();
    app.cancel();
    expect(get().run?.phase).toBe("stopped");
    expect(app.summary()).toBe("13 pieces are not translated.");
    app.resume();
    fake.release();
    await finish();
    expect(having("ok")).toHaveLength(24);

    fake.log.length = 0;
    app.again(2);
    await finish();
    expect(sentTo(fake)).toMatchObject([{ no_cache: true }]);
    expect(sentTo(fake)[0]?.q).toContain("Paragraph 3 ");
    app.retry(4);
    await finish();
    expect(sentTo(fake)).toHaveLength(2);
    expect(sentTo(fake)[1]?.no_cache).toBe(undefined);
    app.select(4);
    expect(get().selected).toBe(4);
  });

  // MUTATION: translate looks only for the phase `running` -> observed red
  it("translate goes on with a run that was cancelled", async () => {
    const { app, fake, backend, get, pass, finish, having } = await ready("normal", { hold: true });
    app.setText(LONG, "pasted");
    await app.translate();
    await pass();
    fake.release(11);
    await pass();
    app.cancel();
    await pass();
    const done = having("ok");
    expect(done).toHaveLength(11);
    fake.log.length = 0;

    await app.translate();
    expect(get().run?.phase).toBe("running");
    expect(having("ok")).toEqual(done);
    fake.release();
    await finish();
    expect(having("ok")).toHaveLength(24);
    expect(plansOf(fake)).toHaveLength(0);
    expect(sentTo(fake)).toHaveLength(13);
    expect([...backend.rows.values()]).toMatchObject([{ id: "id-1", translated: 24 }]);
  });

  // MUTATION: goOn does not set the view -> observed red
  it("continue opens the piece view of a run in pieces", async () => {
    const { app, fake, get, pass } = await ready("normal", { hold: true });
    app.setText(LONG, "pasted");
    await app.translate();
    await pass();
    fake.release(5);
    await pass();
    app.cancel();
    for (const action of [() => app.translate(), () => app.resume()]) {
      app.editText();
      expect(get().view).toBe("writing");
      await action();
      expect(get()).toMatchObject({ view: "pieces", run: { phase: "running" } });
      app.cancel();
    }

    // A text that goes whole stays in the text box.
    const whole = await ready("normal", { hold: true, pieceChars: 100_000 });
    whole.app.setText(LONG, "pasted");
    await whole.pass();
    await whole.app.translate();
    whole.app.cancel();
    expect(whole.get()).toMatchObject({ way: "whole", view: "writing" });
    whole.app.resume();
    expect(whole.get()).toMatchObject({ view: "writing", run: { phase: "running" } });
  });

  // MUTATION: showPieces does not look for pieces -> observed red
  it("showPieces opens the piece view only when there are pieces", async () => {
    const { app, get, pass } = await ready();
    app.setText(SHORT, "typed");
    app.showPieces();
    expect(get().view).toBe("writing");
    app.setText(LONG, "pasted");
    await pass();
    app.editText();
    expect(get().view).toBe("writing");
    app.showPieces();
    expect(get().view).toBe("pieces");
  });

  // MUTATION: translate has no branch for a finished run in pieces -> observed red
  it("translate on a finished long text sends only what is not translated", async () => {
    const { app, fake, backend, get, finish, having } = await ready("fallbackMark");
    app.setText(LONG, "pasted");
    await app.translate();
    await finish();
    const good = having("ok");
    expect(good).toHaveLength(22);
    fake.log.length = 0;

    // A server that is down takes no translation away.
    fake.set("down503");
    await app.translate();
    expect(having("ok")).toEqual(good);
    expect(having("run")).toEqual([6, 17]);
    app.cancel();
    expect(having("ok")).toEqual(good);
    await app.translate();
    app.cancel();
    fake.set("normal");
    await app.translate();
    await finish();
    expect(having("ok")).toHaveLength(24);
    const sent = sentTo(fake).map(({ q }) => q.split(" is ")[0]);
    expect(new Set(sent)).toEqual(new Set(["Paragraph 7", "Paragraph 18"]));

    // Nothing is left to send, also in the text box.
    fake.log.length = 0;
    await app.translate();
    app.editText();
    await app.translate();
    await finish();
    expect(fake.log).toHaveLength(0);
    expect(get().run?.phase).toBe("done");
    expect([...backend.rows.values()]).toMatchObject([{ id: "id-1", translated: 24 }]);
  });

  it("translate on a finished short text starts again", async () => {
    const { app, fake, get, finish } = await ready();
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    await app.translate();
    await finish();
    expect(sentTo(fake)).toHaveLength(2);
    expect(get().entryId).toBe("id-2");
  });

  // MUTATION: onThisRun leaves `keyNeeded` as it is -> observed red
  // MUTATION: openEntry of the run of now leaves `keyNeeded` as it is -> observed red
  it("a run that needs a key goes on, and each action asks for the key again", async () => {
    const { app, fake, backend, states, get, pass, finish, having } = await ready("fallbackMark", {
      hold: true,
      key: "k",
    });
    app.setText(LONG, "pasted");
    await app.translate();
    await pass();
    fake.release(11);
    await pass();
    fake.set("key403");
    fake.release();
    await pass();
    expect(get()).toMatchObject({ run: { phase: "need-key" }, keyNeeded: true });
    const done = having("ok");
    expect(done.length).toBeGreaterThan(0);
    expect(having("mark")).toEqual([6, 17]);

    const goodOut = get().run?.pieces[0]?.out;
    expect(goodOut).toBeTruthy();
    /** "Translate again" of the good piece 0: the new try waits for the key with the old text. */
    const again = new Set<number>();
    const actions = [
      () => app.translate(),
      () => app.resume(),
      () => app.retry(6),
      () => {
        again.add(0);
        app.again(0);
      },
      () => app.retryAll(),
    ];
    for (const action of actions) {
      states.length = 0;
      await action();
      await pass();
      // The page opens its key window each time that `keyNeeded` becomes true.
      expect(states[0]?.keyNeeded).toBe(false);
      expect(get()).toMatchObject({ run: { phase: "need-key" }, keyNeeded: true });
      expect(having("ok")).toEqual(done.filter((i) => !again.has(i)));
    }
    expect(get().run?.pieces[0]).toMatchObject({ status: "wait", out: goodOut });
    app.openEntry("id-1");
    expect(get()).toMatchObject({ run: { phase: "need-key" }, keyNeeded: false });

    fake.log.length = 0;
    app.setKey("k", false);
    await finish();
    expect(having("ok")).toHaveLength(24);
    // The new try of piece 0 goes too.
    expect(sentTo(fake)).toHaveLength(24 - done.length + 1);
    expect([...backend.rows.values()]).toMatchObject([{ id: "id-1", translated: 24 }]);
  });
});

describe("the recent translations", () => {
  it("the entry is saved at done and updated after a retry", async () => {
    const { app, fake, backend, get, finish } = await ready("fallbackMark");
    app.setText(LONG, "pasted");
    await app.translate();
    await finish();
    expect(app.summary()).toBe("2 pieces are not translated.");
    expect(app.resultName()).toBe("translation.ru.incomplete-22-of-24.txt");
    expect([...backend.rows.values()]).toMatchObject([
      { id: "id-1", translated: 22, total: 24, model: "fake-model", chars: LONG.length, eol: null },
    ]);
    expect(get().entryId).toBe("id-1");
    fake.set("normal");
    app.retryAll();
    await finish();
    expect([...backend.rows.values()]).toMatchObject([{ id: "id-1", translated: 24 }]);
    expect(get().history).toMatchObject([{ id: "id-1", translated: 24 }]);
    expect(app.summary()).toBe(null);

    // A new run of the same text is another entry.
    app.newTranslation();
    app.setText(LONG, "pasted");
    await app.translate();
    await finish();
    expect([...backend.rows.keys()]).toEqual(["id-1", "id-2"]);
  });

  it("an entry opens with retry and continue", async () => {
    const first = await ready("normal", { hold: true });
    first.app.setText(LONG, "pasted");
    await first.app.translate();
    await first.pass();
    first.fake.release(11);
    await first.pass();
    first.app.cancel();
    await first.pass();

    const { backend } = first;
    const before = backend.rows.get("id-1");
    const { app, fake, get, pass, finish, having } = await ready("normal", undefined, { backend });
    app.setTarget("et");
    await app.openEntry("id-1");
    expect(app.text()).toBe(LONG);
    expect(get()).toMatchObject({
      source: "auto",
      target: "ru",
      format: "text",
      view: "pieces",
      way: "pieces",
      file: null,
      chars: LONG.length,
      copiedChars: 46,
      entryId: "id-1",
      run: { phase: "stopped" },
    });
    expect(having("ok")).toHaveLength(11);
    // To open an entry is not a change of it.
    await pass(10_000);
    expect(backend.rows.get("id-1")).toEqual(before);
    expect(plansOf(fake)).toHaveLength(0);

    app.resume();
    await finish();
    expect(having("ok")).toHaveLength(24);
    expect([...backend.rows.values()]).toMatchObject([{ id: "id-1", translated: 24 }]);
    expect(app.result()).toBe(LONG.toUpperCase());
  });

  // MUTATION: openEntry does not set `detected` -> observed red
  it("an opened entry of Detect language shows the language of its run", async () => {
    const first = await ready();
    first.app.setText(LONG, "pasted");
    await first.app.translate();
    await first.finish();
    first.app.newTranslation();
    first.app.setSource("et");
    first.app.setText(paragraphs(24, "Other"), "pasted");
    await first.app.translate();
    await first.finish();

    const { backend } = first;
    const { app, get } = await ready("normal", undefined, { backend });
    expect(get().detected).toBe(null);
    await app.openEntry("id-1");
    expect(get()).toMatchObject({
      source: "auto",
      detected: { language: "en" },
      run: { input: { source: "en" } },
    });
    // The language was chosen, so nothing was detected.
    await app.openEntry("id-2");
    expect(get()).toMatchObject({ source: "et", detected: null });
  });

  // MUTATION: openEntry does not save the entry again -> observed red
  it("an entry that a clean-up removes while it opens is saved again", async () => {
    const first = await ready();
    first.app.setText(LONG, "pasted");
    await first.app.translate();
    await first.finish();
    const [made] = first.backend.rows.values();
    if (!made) throw new Error("no entry");

    // 30 entries, and the one that opens is the oldest.
    const backend = memoryBackend();
    for (let i = 0; i < 30; i++) {
      backend.rows.set(`old-${i}`, { ...structuredClone(made), id: `old-${i}`, savedMs: i });
    }
    let free = () => {};
    const gate = new Promise<void>((go) => {
      free = go;
    });
    const remove = backend.remove;
    backend.remove = async (id) => {
      await gate;
      await remove(id);
    };
    const { app, get, pass, finish } = await ready("normal", undefined, { backend });
    expect(get().history).toHaveLength(30);
    // The save of this run removes the oldest entry, and that waits for the gate.
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    // The open reads the store after the save, so it waits for the clean-up too.
    const opened = app.openEntry("old-0");
    await pass();
    free();
    await opened;
    expect(get().entryId).toBe("old-0");
    await pass();
    expect(backend.rows.has("old-0")).toBe(true);
    expect(get().history.map((each) => each.id)).toContain("old-0");
    expect(get().history).toHaveLength(30);
    expect(app.text()).toBe(LONG);
  });

  // MUTATION: an opened entry has the line ends LF -> observed red
  it("an opened entry joins with its own plan", async () => {
    // The answers have LF only, so the line ends of the file must come from the join.
    const wrap = changed("/translate", (body) => ({
      ...body,
      translatedText: String(body.translatedText).replaceAll("\r\n", "\n"),
    }));
    const source = LONG.replaceAll(". It", ".\r\nIt").replaceAll("\n\n", "\r\n\r\n");
    const first = await ready("normal", { pieceChars: 400 }, { wrap });
    await openFile(first.app, "a.txt", new Uint8Array([0xef, 0xbb, 0xbf, ...utf8(source)]));
    await first.app.translate();
    await first.finish();
    const result = first.app.result();
    const bytes = first.app.resultBytes();
    expect(result).toBe(source.toUpperCase());
    expect([...bytes.subarray(0, 3)]).toEqual([0xef, 0xbb, 0xbf]);

    const { backend } = first;
    const { app, fake, get, pass } = await ready("normal", { pieceChars: 250 }, { backend, wrap });
    app.openEntry("id-1");
    await pass(60_000);
    expect(app.result()).toBe(result);
    expect(app.resultBytes()).toEqual(bytes);
    expect(app.resultName()).toBe("a.ru.txt");
    expect(get().file).toEqual({
      name: "a.txt",
      kind: "txt",
      bytes: utf8(source).length,
      encoding: "utf-8",
      hadBom: true,
      declared: null,
      eol: "crlf",
    });
    expect(fake.log).toHaveLength(0);
  });

  // MUTATION: openEntry does not clear the plan of the older text -> observed red
  // MUTATION: a ready plan changes `planPieces` while a run is open -> observed red
  it("a translate of an opened entry asks for its own plan and is a new entry", async () => {
    // This server cuts nothing, so the text goes whole.
    const first = await ready("normal", { pieceChars: 100_000 });
    first.app.setText(LONG, "pasted");
    await first.app.translate();
    await first.finish();

    const { backend } = first;
    let ids = 0;
    const more = { backend, newId: () => `new-${++ids}` };
    const { app, fake, states, get, pass, finish } = await ready(
      "normal",
      { pieceChars: 99 },
      more,
    );
    app.setText(paragraphs(24, "Other"), "pasted");
    await pass();
    await app.openEntry("id-1");
    expect(get()).toMatchObject({ way: "whole", planPieces: null });
    // In the piece view a finished run is not started again.
    await app.translate();
    await finish();
    expect(sentTo(fake)).toHaveLength(0);
    app.editText();
    states.length = 0;
    await app.translate();
    await finish();
    expect(plansOf(fake).map((each) => each.q.slice(0, 5))).toEqual(["Other", "Parag"]);
    const before = states.filter((state) => state.entryId === "id-1");
    expect(before.some((state) => state.plan.kind === "ready")).toBe(true);
    expect(before.every((state) => state.planPieces === null)).toBe(true);
    expect(get().planPieces?.length).toBeGreaterThan(47);
    expect(app.result()).toBe(LONG.toUpperCase());
    expect([...backend.rows.values()].map((each) => [each.id, each.translated])).toEqual([
      ["id-1", 1],
      ["new-1", 0], // The text that was on the page.
      ["new-2", get().run?.pieces.length],
    ]);
  });

  it("the entry of the run of now does not go back to its older state", async () => {
    const { app, fake, get, pass, having } = await ready("normal", { hold: true });
    app.setText(LONG, "pasted");
    await app.translate();
    await pass();
    fake.release(3);
    await pass();
    app.cancel();
    await pass();
    app.resume();
    fake.release(5);
    await pass();
    app.openEntry("id-1");
    expect(get().run?.phase).toBe("running");
    expect(having("ok")).toHaveLength(8);
  });

  it("an entry that opens during a run cancels and saves that run", async () => {
    const first = await ready();
    first.app.setText(SHORT, "typed");
    await first.app.translate();
    await first.finish();

    // This fetch does not look at the signal, so each answer of the old run comes.
    const { backend } = first;
    const more: More = {
      backend,
      newId: () => "new",
      wrap: (inner) => (input, init) => inner(input, { ...init, signal: undefined }),
    };
    const { app, fake, get, pass, having } = await ready("normal", { hold: true }, more);
    app.setText(LONG, "pasted");
    await app.translate();
    await pass();
    fake.release(11);
    await pass();
    await app.openEntry("id-1");
    const opened = get().run;
    expect(opened).toMatchObject({ phase: "done", input: { text: SHORT } });
    await pass();
    expect(backend.rows.get("new")).toMatchObject({ translated: 11, total: 24, target: "ru" });
    expect(get().history).toHaveLength(2);

    const sent = sentTo(fake).length;
    fake.release();
    await pass(10_000);
    expect(get()).toMatchObject({ entryId: "id-1", view: "pieces" });
    expect(get().run).toBe(opened);
    expect(having("ok")).toEqual([0]);
    expect(sentTo(fake)).toHaveLength(sent);
    expect(backend.rows.get("new")?.translated).toBe(11);
  });

  // MUTATION: the toast comes for each refused save -> observed red
  it("says one time for each run that the browser refused to keep it", async () => {
    const toast = "This translation could not be kept.";
    const backend = memoryBackend({ failPut: () => true });
    const { app, get, finish } = await ready("normal", undefined, { backend });
    for (const text of [SHORT, "Another text"]) {
      app.setText(text, "typed");
      await app.translate();
      await finish();
      // The second text dropped the first result, which can still be put back.
      const undo = text === SHORT ? "" : " Undo puts back the older translation.";
      expect(get()).toMatchObject({ toast: `${toast}${undo}`, history: [] });
      app.dismissToast();
      app.again(0);
      await finish();
      expect(get()).toMatchObject({ run: { phase: "done" }, toast: null });
    }
  });

  it("the entry of the run of now shows its pieces also when it was kept without them", async () => {
    const backend = memoryBackend({ failPut: (e) => e.run !== null });
    const { app, get, finish } = await ready("normal", undefined, { backend });
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    app.dismissToast();
    const { run } = get();
    expect(get()).toMatchObject({ view: "writing", history: [{ id: "id-1", run: null }] });
    app.openEntry("id-1");
    expect(get()).toMatchObject({ view: "pieces", toast: null });
    expect(get().run).toBe(run);
  });

  describe("an entry that opens over a text that is not translated", () => {
    /** A page with the short text as an entry. */
    async function withEntry(options?: FakeOptions, more?: More) {
      const parts = await ready("normal", options, more);
      parts.fake.release(1);
      parts.app.setText(SHORT, "typed");
      await parts.app.translate();
      await parts.finish();
      expect(parts.get().history).toHaveLength(1);
      return parts;
    }
    const KEPT = "The text that was on the page is now in Recent.";
    const NOT_OPENED =
      "Nothing was opened: the text on the page is not kept and would be lost. Delete it first.";
    const STOPPED = `${NOT_OPENED} The translation was stopped. Click Continue.`;

    // MUTATION: openEntry does not keep the text -> observed red
    // MUTATION: a run with the text of a kept entry is a new entry -> observed red
    // MUTATION: an entry without an answer opens as a run -> observed red
    it("keeps a typed text, and its run is the same entry", async () => {
      const { app, backend, get, pass, finish } = await withEntry();
      app.setTarget("et");
      app.setText(LONG, "typed");
      await app.openEntry("id-1");
      expect(get()).toMatchObject({ entryId: "id-1", run: { phase: "done" }, toast: KEPT });
      expect(app.text()).toBe(SHORT);
      expect(backend.rows.get("id-2")).toMatchObject({
        translated: 0,
        target: "et",
        chars: LONG.length,
        run: { input: { text: LONG } },
      });

      app.dismissToast();
      await app.openEntry("id-2");
      expect(app.text()).toBe(LONG);
      expect(get()).toMatchObject({ run: null, target: "et", entryId: "id-2", toast: null });
      await pass();
      expect(get()).toMatchObject({ view: "pieces", plan: { kind: "ready" } });

      // A second time nothing is saved again.
      const before = backend.rows.get("id-2");
      await app.openEntry("id-1");
      await app.openEntry("id-2");
      expect(backend.rows.get("id-2")).toEqual(before);
      await pass();
      await app.translate();
      await finish();
      expect(app.result()).toBe(LONG.toUpperCase());
      expect([...backend.rows.values()].map((each) => [each.id, each.translated])).toEqual([
        ["id-1", 1],
        ["id-2", 24],
      ]);
    });

    it("a text with a plan is kept with the number of its pieces", async () => {
      const { app, backend, pass } = await withEntry();
      app.setText(LONG, "pasted");
      await pass();
      await app.openEntry("id-1");
      expect(backend.rows.get("id-2")).toMatchObject({ translated: 0, total: 24 });
    });

    // MUTATION: only a text without a run is kept -> observed red
    it("keeps the text of a run with no answer yet", async () => {
      for (const text of [`${SHORT} And more.`, LONG]) {
        const { app, fake, backend, get, pass, finish } = await withEntry({ hold: true });
        app.setText(text, "pasted");
        await app.translate();
        await pass();
        expect(get().run?.phase).toBe("running");
        await app.openEntry("id-1");
        expect(get()).toMatchObject({ run: { input: { text: SHORT } }, toast: KEPT });
        expect(backend.rows.get("id-2")).toMatchObject({ translated: 0 });

        fake.release();
        await app.openEntry("id-2");
        await pass();
        await app.translate();
        await finish();
        expect(app.result()).toBe(text.toUpperCase());
        expect(backend.rows.size).toBe(2);
      }
    });

    it("keeps the file of the text", async () => {
      const { app, get } = await withEntry();
      await openFile(app, "a.txt", utf8("One line.\r\nOne more line."));
      await app.openEntry("id-1");
      expect(get().file).toBe(null);
      await app.openEntry("id-2");
      expect(app.text()).toBe("One line.\r\nOne more line.");
      expect(get().file).toMatchObject({ name: "a.txt", eol: "crlf" });
    });

    // MUTATION: an entry opens also when the text is not kept -> observed red
    // MUTATION: the run is cancelled also when the switch is off -> observed red
    it("does not open while the text cannot be kept", async () => {
      const full = memoryBackend({ failPut: (e) => e.run?.input.text !== SHORT });
      for (const backend of [memoryBackend(), full]) {
        const { app, fake, get, pass } = await withEntry({ hold: true }, { backend });
        if (backend !== full) app.setKeep(false);
        app.setText(LONG, "pasted");
        await app.openEntry("id-1");
        expect(app.text()).toBe(LONG);
        expect(get()).toMatchObject({ run: null, toast: NOT_OPENED });

        await pass();
        await app.translate();
        fake.release(3);
        await pass();
        app.dismissToast();
        await app.openEntry("id-1");
        expect(app.text()).toBe(LONG);
        // The keep stopped the run, so the toast says so.
        const toast = backend === full ? STOPPED : NOT_OPENED;
        expect(get()).toMatchObject({ run: { input: { text: LONG } }, toast });
        expect(get().run?.pieces.filter(({ status }) => status === "ok")).toHaveLength(3);
        expect(get().run?.phase).toBe(backend === full ? "stopped" : "running");

        // Without a text nothing can be lost.
        app.setText(" ", "typed");
        await app.openEntry("id-1");
        expect(app.text()).toBe(SHORT);
      }
    });

    describe("a run that was kept, and goes on", () => {
      /** The long text has an entry with 3 pieces, and 5 more are translated since then. */
      async function goingOn(failPut: (e: HistoryEntry) => boolean = () => false) {
        const backend = memoryBackend({ failPut });
        const parts = await withEntry({ hold: true }, { backend });
        const { app, fake, pass, having } = parts;
        app.setText(LONG, "pasted");
        await app.translate();
        await pass();
        fake.release(3);
        await pass();
        app.cancel();
        await pass();
        expect(backend.rows.get("id-2")).toMatchObject({ translated: 3, slim: false });
        app.resume();
        fake.release(5);
        await pass();
        expect(having("ok")).toHaveLength(8);
        return { ...parts, backend };
      }
      const isLarge = (e: HistoryEntry) => e.translated > 3 && e.run !== null;
      const isLater = (e: HistoryEntry) => e.translated > 3;

      // MUTATION: an older row of the run is enough -> observed red
      // MUTATION: a save that failed counts as kept -> observed red
      it("nothing opens when the browser refuses its larger record", async () => {
        for (const failPut of [isLarge, isLater]) {
          const { app, get, having, finish, fake } = await goingOn(failPut);
          await app.openEntry("id-1");
          expect(app.text()).toBe(LONG);
          expect(get()).toMatchObject({ run: { phase: "stopped" }, toast: STOPPED });
          expect(having("ok")).toHaveLength(8);
          // The same for a run that is stopped already.
          app.dismissToast();
          await app.openEntry("id-1");
          expect(get()).toMatchObject({ entryId: "id-2", toast: NOT_OPENED });

          fake.release();
          app.resume();
          await finish();
          expect(app.result()).toBe(LONG.toUpperCase());
        }
      });

      // MUTATION: only the end of a save marks the entry as not kept -> observed red
      it("a save that is not finished yet counts as no save", async () => {
        for (const failPut of [isLarge, isLater]) {
          const { app, get, having } = await goingOn(failPut);
          app.cancel();
          await app.openEntry("id-1");
          expect(get()).toMatchObject({ entryId: "id-2", toast: NOT_OPENED });
          expect(having("ok")).toHaveLength(8);
        }
      });

      // MUTATION: the end of an older save clears the mark of a newer one -> observed red
      it("the end of an older save says nothing about a newer one", async () => {
        const { app, fake, backend, get, pass, having } = await goingOn(
          (e) => e.translated > 8 || (e.title !== SHORT && e.run === null),
        );
        const { put } = backend;
        const gates: (() => void)[] = [];
        backend.put = async (e) => {
          await new Promise<void>((go) => gates.push(go));
          return put(e);
        };
        app.cancel(); // This save has 8 pieces, and the browser keeps it.
        app.resume();
        fake.release(5);
        await pass();
        app.cancel(); // This one has 13, and the browser refuses it.
        gates.shift()?.();
        await pass();
        expect(get().history).toMatchObject([{ id: "id-2", translated: 8 }, { id: "id-1" }]);

        const opening = app.openEntry("id-1");
        while (gates.length > 0) {
          gates.shift()?.();
          await pass();
        }
        await opening;
        expect(get()).toMatchObject({ entryId: "id-2", toast: NOT_OPENED });
        expect(having("ok")).toHaveLength(13);
      });

      // MUTATION: keepText looks only at the switch -> observed red
      it("is saved before the other entry opens, also with the switch off", async () => {
        for (const keep of [true, false]) {
          const { app, backend, get } = await goingOn();
          app.setKeep(keep);
          await app.openEntry("id-1");
          expect(app.text()).toBe(SHORT);
          expect(get()).toMatchObject({ entryId: "id-1", toast: KEPT });
          expect(backend.rows.get("id-2")).toMatchObject({ translated: 8, slim: false });
        }
      });

      // MUTATION: openEntry leaves the mark of the older save -> observed red
      it("an entry that opens again is the same as its row", async () => {
        const { app, get } = await goingOn(isLater);
        await app.openEntry("id-1");
        app.newTranslation();
        await app.openEntry("id-2");
        app.dismissToast();
        await app.openEntry("id-1");
        expect(get()).toMatchObject({ entryId: "id-1", toast: null });
      });

      // A finished run is kept only by a row (S45).
      // MUTATION: a run that the keep ends in phase done counts as kept -> observed red
      it("a finished translation that is sent again and not kept stays", async () => {
        const backend = memoryBackend({ failPut: (e) => e.title !== SHORT });
        const { app, fake, get, finish } = await withEntry({ hold: true }, { backend });
        fake.release(1);
        app.setText("Another text", "typed");
        await app.translate();
        await finish();
        app.again(0);
        app.dismissToast();
        await app.openEntry("id-1");
        expect(get()).toMatchObject({ run: { phase: "done" }, toast: NOT_OPENED });
        expect(app.text()).toBe("Another text");
      });
    });

    describe("with 30 entries", () => {
      /** The entries are old-1 (the oldest) to old-30. */
      async function withMany() {
        const first = await withEntry();
        const { backend } = first;
        const row = backend.rows.get("id-1");
        if (!row?.run) throw new Error("no entry");
        backend.rows.clear();
        for (let n = 1; n <= 30; n++) {
          const run = { ...row.run, input: { ...row.run.input, text: `Text ${n}.` } };
          backend.rows.set(`old-${n}`, { ...row, id: `old-${n}`, savedMs: n, run });
        }
        const parts = await ready("normal", undefined, { backend });
        await parts.pass();
        expect(parts.get().history.at(-1)?.id).toBe("old-1");
        return { ...parts, backend };
      }

      // MUTATION: the save names no entry to leave -> observed red
      it("a kept text does not remove the entry that opens", async () => {
        const { app, backend, get } = await withMany();
        app.setText("A draft", "typed");
        await app.openEntry("old-1");
        expect(app.text()).toBe("Text 1.");
        expect(get()).toMatchObject({ entryId: "old-1", toast: KEPT });
        expect(get().history).toHaveLength(30);
        // The next oldest one goes.
        expect(backend.rows.has("old-1")).toBe(true);
        expect(backend.rows.has("old-2")).toBe(false);
        expect(backend.rows.get("id-1")?.run?.input.text).toBe("A draft");

        await app.openEntry("old-5");
        await app.openEntry("old-1");
        expect(app.text()).toBe("Text 1.");
      });

      // MUTATION: the save names the entry of its start -> observed red
      it("the last click of two says which entry stays", async () => {
        const { app, backend } = await withMany();
        app.setText("A draft", "typed");
        await Promise.all([app.openEntry("old-30"), app.openEntry("old-1")]);
        expect(app.text()).toBe("Text 1.");
        expect(backend.rows.has("old-1")).toBe(true);
        expect(backend.rows.size).toBe(30);
      });

      // MUTATION: the save does not look at the open entry -> observed red
      it("the save of a finished run does not remove the entry that is open now", async () => {
        const { app, backend, get, pass } = await withMany();
        app.setText("A new text", "typed");
        // The click comes at the moment of the end, before the save.
        const stop = app.store.subscribe(() => {
          if (get().run?.phase !== "done") return;
          stop();
          queueMicrotask(() => void app.openEntry("old-1"));
        });
        await app.translate();
        await pass();
        expect(get().entryId).toBe("old-1");
        expect(backend.rows.has("old-1")).toBe(true);
        expect(backend.rows.get("id-1")?.translated).toBe(1);
        expect(backend.rows.size).toBe(30);
      });
    });

    // MUTATION: openEntry goes on after a change of the text -> observed red
    it("a change that comes first wins, and the last entry of two", async () => {
      const { app, backend, get, finish } = await withEntry();
      app.setText("The second text", "typed");
      await app.translate();
      await finish();
      app.setText("One", "typed");
      const opening = app.openEntry("id-1");
      app.setText("One more", "typed");
      await opening;
      expect(app.text()).toBe("One more");
      const toast = "The translation did not open, because the text changed. Open it again.";
      expect(get()).toMatchObject({ run: null, toast });

      await Promise.all([app.openEntry("id-1"), app.openEntry("id-2")]);
      expect(app.text()).toBe("The second text");
      const texts = [...backend.rows.values()].map((each) => each.run?.input.text);
      // "One" changed to "One more" before its keep began, so only the newer text is kept.
      expect(texts).toEqual([SHORT, "The second text", "One more"]);
    });
  });

  it("a too large translation keeps its title and figures", async () => {
    const backend = memoryBackend({ failPut: (e) => e.run !== null });
    const { app, get, finish } = await ready("normal", undefined, { backend });
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    const large = "This translation is too large to keep. Only its title and figures are kept.";
    expect(get().toast).toBe(large);
    app.dismissToast();
    expect(get().toast).toBe(null);

    app.setText("Another text", "typed");
    await app.openEntry("id-1");
    const slim = "Only the title and the figures of this translation were kept.";
    expect(get()).toMatchObject({ toast: slim, run: null, entryId: null });
    expect(app.text()).toBe("Another text");
  });

  it("clear deletes all, and says when the browser refused", async () => {
    for (const failClear of [false, true]) {
      const backend = memoryBackend({ failClear });
      const { app, get, finish } = await ready("normal", undefined, { backend });
      app.setText(SHORT, "typed");
      await app.translate();
      await finish();
      await app.clearHistory();
      expect(get().history).toHaveLength(failClear ? 1 : 0);
      const refused = "The recent translations could not be deleted.";
      expect(get().toast).toBe(failClear ? refused : null);
    }
  });

  it("the switch stops new entries", async () => {
    const { app, backend, get, finish } = await ready();
    expect(get()).toMatchObject({ keep: true, historyAvailable: true });
    app.setKeep(false);
    expect(get().keep).toBe(false);
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    expect(backend.rows.size).toBe(0);
  });

  it("no storage", async () => {
    const { app, get, finish } = await ready("normal", undefined, { kv: null, backend: null });
    expect(get()).toMatchObject({ historyAvailable: false, history: [] });
    app.setText(LONG, "pasted");
    await app.translate();
    await finish();
    expect(app.result()).toBe(LONG.toUpperCase());
    expect(get()).toMatchObject({ toast: null, history: [] });
    app.setKey("k", true);
    expect(get().keySaved).toBe(false);
  });

  it("a store that throws is no storage", async () => {
    const refuse = () => {
      throw new Error("refused");
    };
    const kv: Kv = { getItem: refuse, setItem: refuse, removeItem: refuse };
    const { app, get, finish } = await ready("key403", { key: "k" }, { kv });
    app.setKey("k", true);
    expect(get()).toMatchObject({ keySaved: false, target: "ru" });
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    expect(app.summary()).toBe(null);
  });
});

describe("the key", () => {
  it("403 asks for the key and the run goes on with it", async () => {
    const { app, fake, kv, get, pass, finish } = await ready("key403", { key: "k" });
    app.setText(SHORT, "typed");
    await app.translate();
    await pass();
    expect(get()).toMatchObject({ run: { phase: "need-key" }, keyNeeded: true });
    app.setKey("wrong", true);
    expect(get()).toMatchObject({ keyNeeded: false, keySaved: true });
    await pass();
    expect(get()).toMatchObject({ run: { phase: "need-key" }, keyNeeded: true });
    app.setKey("k", false);
    await finish();
    expect(get()).toMatchObject({ run: { phase: "done" }, keyNeeded: false, keySaved: false });
    expect(kv.rows.has(KEY)).toBe(false);
    expect(sentTo(fake).map((each) => each.api_key)).toEqual([undefined, "wrong", "k"]);
    expect(get().history).toMatchObject([{ id: "id-1", translated: 1 }]);
  });

  // A server with the split off has /bridge/info but no plan: the page takes the legacy way.
  // MUTATION: capsFrom takes each server with /bridge/info for one with the plan -> observed red
  it("a server with the split off and a key", async () => {
    const { app, fake, get, pass, finish } = await ready("key403", { splitOff: true, key: "k" });
    expect(get().caps).toMatchObject({ kind: "legacy", info: { keyRequired: true } });
    const text = "One two three four five six.\n";
    app.setText(text, "typed");
    await app.translate();
    await pass();
    expect(get()).toMatchObject({ way: "legacy", run: { phase: "need-key" }, keyNeeded: true });
    app.setKey("k", false);
    await finish();
    expect(get()).toMatchObject({ run: { phase: "done" }, keyNeeded: false });
    expect(plansOf(fake)).toHaveLength(0);
    expect(sentTo(fake)).toEqual([
      { q: text, source: "auto", target: "ru", format: "text" },
      { q: text, source: "auto", target: "ru", format: "text", api_key: "k" },
    ]);
    expect(app.result()).toBe(text.toUpperCase());
    expect(app.summary()).toBe(null);
  });

  // MUTATION: setKey asks only for the plan -> observed red
  it("a key after a 403 on the plan", async () => {
    const { app, fake, states, get, finish, pass } = await ready("key403", { key: "k" });
    app.setText(LONG, "typed");
    await app.translate();
    expect(get()).toMatchObject({ keyNeeded: true, notice: null, run: null });
    // The page opens its key window each time that `keyNeeded` becomes true.
    states.length = 0;
    await app.translate();
    expect(states[0]?.keyNeeded).toBe(false);
    expect(get()).toMatchObject({ keyNeeded: true, run: null });
    expect(sentTo(fake)).toHaveLength(0);
    app.setKey("k", false);
    await pass();
    await finish();
    expect(get()).toMatchObject({ keyNeeded: false, run: { phase: "done" } });
    expect(plansOf(fake)).toHaveLength(3);
    expect(having24(get())).toBe(24);
  });

  // MUTATION: onPlan does not look at `wish` -> observed red
  it("a key after a change of the text asks for the plan only", async () => {
    const { app, fake, get, pass } = await ready("key403", { key: "k" });
    app.setText(LONG, "typed");
    await app.translate();
    app.setText(paragraphs(24, "Other"), "pasted");
    await pass();
    expect(get()).toMatchObject({ keyNeeded: false, plan: { kind: "error" } });
    app.setKey("k", false);
    await pass(10_000);
    expect(get()).toMatchObject({ keyNeeded: false, plan: { kind: "ready" }, run: null });
    expect(plansOf(fake).at(-1)?.q).toContain("Other 1 ");
    expect(sentTo(fake)).toHaveLength(0);
  });

  // MUTATION: a change leaves `keyNeeded` as it is -> observed red
  it("a change of the page takes the question for the key back", async () => {
    const first = await ready();
    first.app.setText("Another text", "typed");
    await first.app.translate();
    await first.finish();
    const { backend } = first;
    const changes: ((app: App) => unknown)[] = [
      (app) => app.setText(`${SHORT}!`, "typed"),
      (app) => app.setTarget("et"),
      (app) => app.newTranslation(),
      (app) => app.openEntry("id-1"),
    ];
    for (const change of changes) {
      const more = { backend, newId: () => "new" };
      const { app, states, get, pass } = await ready("key403", { key: "k" }, more);
      app.setText(SHORT, "typed");
      await app.translate();
      await pass();
      expect(get()).toMatchObject({ run: { phase: "need-key" }, keyNeeded: true });
      // An entry opens after the page read the store.
      await change(app);
      expect(get().keyNeeded).toBe(false);
      // So the next 403 is a new question.
      states.length = 0;
      app.setText(LONG, "pasted");
      await pass();
      expect(get()).toMatchObject({ plan: { kind: "error" }, keyNeeded: false });
      await app.translate();
      expect(states[0]?.keyNeeded).toBe(false);
      expect(get()).toMatchObject({ plan: { kind: "error" }, keyNeeded: true });
    }
  });

  // MUTATION: askKey sets `keyRefused` to false -> observed red
  it("a 403 after a key of the user says that the server did not accept it", async () => {
    const { app, get, pass } = await ready("key403", { key: "k" });
    app.setText(SHORT, "typed");
    await app.translate();
    await pass();
    expect(get()).toMatchObject({ run: { phase: "need-key" }, keyNeeded: true, keyRefused: false });
    expect(messageOf(get())).toBe("The server needs a key");
    app.setKey("wrong", false);
    expect(get()).toMatchObject({ keyNeeded: false, keyRefused: false });
    await pass();
    expect(get()).toMatchObject({ run: { phase: "need-key" }, keyNeeded: true, keyRefused: true });
    expect(messageOf(get())).toBe(NOT_ACCEPTED);
    expect(app.text()).toBe(SHORT);
  });

  // MUTATION: setKey does not ask for the key again when its plan gets a 403 -> observed red
  it("the plan that setKey asks for opens the key window again at a 403", async () => {
    const { app, fake, states, get, pass } = await ready("key403", { key: "k" });
    app.setText(LONG, "pasted");
    await pass();
    // A plan while the user types does not open the window.
    expect(get()).toMatchObject({ plan: { kind: "error" }, keyNeeded: false });
    states.length = 0;
    app.setKey("wrong", false);
    await pass();
    expect(states[0]?.keyNeeded).toBe(false);
    expect(get()).toMatchObject({ plan: { kind: "error" }, keyNeeded: true, keyRefused: true });
    expect(messageOf(get())).toBe(NOT_ACCEPTED);
    expect(app.text()).toBe(LONG);
    app.setKey("k", false);
    await pass();
    expect(get()).toMatchObject({ plan: { kind: "ready" }, keyNeeded: false, run: null });
    expect(sentTo(fake)).toHaveLength(0);
  });

  // MUTATION: a 403 at boot sets only `keyNeeded` -> observed red
  it("a wrong key at boot says that the server did not accept it", async () => {
    let refuse = true;
    const { app, get, pass } = setup("normal", undefined, {
      wrap: (inner) => async (input, init) =>
        refuse ? new Response("{}", { status: 403 }) : inner(input, init),
    });
    await app.boot();
    expect(get()).toMatchObject({ keyNeeded: true, keyRefused: false });
    app.setKey("wrong", false);
    await pass();
    expect(get()).toMatchObject({ boot: { kind: "down" }, keyNeeded: true, keyRefused: true });
    refuse = false;
    app.setKey("k", false);
    await pass();
    expect(get()).toMatchObject({ boot: { kind: "ready" }, keyNeeded: false, keyRefused: false });
  });

  // MUTATION: change() always sets `keyNeeded` to false -> observed red
  // MUTATION: retry and again do not look for a run -> observed red
  it("a change keeps the question for the key while the boot needs it", async () => {
    const { app, get } = setup("normal", undefined, {
      wrap: () => async () => new Response("{}", { status: 403 }),
    });
    await app.boot();
    expect(get()).toMatchObject({ boot: { kind: "down" }, keyNeeded: true });
    app.setText(SHORT, "typed");
    expect(get().keyNeeded).toBe(true);
    app.setTarget("et");
    expect(get().keyNeeded).toBe(true);
    app.newTranslation();
    expect(get().keyNeeded).toBe(true);
    // A late click on a button of a piece of a run that is gone does nothing.
    app.retry(0);
    app.again(0);
    expect(get().keyNeeded).toBe(true);
  });

  // MUTATION: forgetKey keeps the key in use -> observed red
  it("forget key removes the stored key and the key in use", async () => {
    const { app, fake, kv, get, pass } = await ready("key403", { key: "k" });
    app.setKey("k", true);
    expect(get().keySaved).toBe(true);
    app.forgetKey();
    expect(get().keySaved).toBe(false);
    expect(kv.rows.get(KEY) ?? "").toBe("");
    app.setText(SHORT, "typed");
    await app.translate();
    await pass();
    expect(sentTo(fake).map((each) => each.api_key)).toEqual([undefined]);
    expect(get()).toMatchObject({ run: { phase: "need-key" }, keyNeeded: true, keyRefused: false });
  });

  it("a remembered key is used by the next page", async () => {
    const { app, kv } = setup();
    app.setKey("k", true);
    expect(kv.rows.get(KEY)).toBe("k");
    const next = await ready("key403", { key: "k" }, { kv });
    expect(next.get().keySaved).toBe(true);
    next.app.setText(SHORT, "typed");
    await next.app.translate();
    await next.finish();
    expect(next.app.summary()).toBe(null);
  });
});

describe("files", () => {
  // MUTATION: the text of the file gets LF line ends -> observed red
  it("the file keeps crlf to the download", async () => {
    const { app, fake, get, finish } = await ready("normal", { echo: true, pieceChars: 5 });
    const bytes = utf8("One.\r\n\r\nTwo.\r\n".repeat(300));
    await openFile(app, "a.txt", bytes);
    await app.translate();
    await finish();
    expect(sentTo(fake)).toHaveLength(600);
    expect(app.resultBytes()).toEqual(bytes);
    expect(app.resultName()).toBe("a.ru.txt");
    expect(get().file).toMatchObject({ kind: "txt", bytes: bytes.length, eol: "crlf" });
  });

  it("an incomplete file has the number in its name", async () => {
    const { app, get, pass, finish } = await ready("fallbackMark");
    await openFile(app, "manual.html", utf8(HTML));
    await pass();
    expect(get()).toMatchObject({ format: "html", view: "pieces", file: { kind: "html" } });
    await app.translate();
    await finish();
    expect(app.resultName()).toBe("manual.ru.incomplete-22-of-24.html");
    expect(get().history).toMatchObject([{ title: "manual.html", fileName: "manual.html" }]);
  });

  it("a file above planBytes is refused with both numbers", async () => {
    const { app, fake, get, pass } = await ready("normal", { planBytes: 10_000 });
    app.setText(SHORT, "typed");
    await openFile(app, "a.txt", utf8("x".repeat(12_000)));
    await pass(10_000);
    const refusal = "This text has 12,000 bytes. This server takes at most 10,000 bytes.";
    expect(get()).toMatchObject({ notice: refusal, file: null });
    expect(app.text()).toBe(SHORT);
    expect(fake.log).toHaveLength(0);
  });

  it("an unknown type lists the known types", async () => {
    const { app, get } = await ready();
    app.setText(SHORT, "typed");
    await openFile(app, "a.docx", utf8("x"));
    const refusal = "This file type is not known. Known types: .txt, .html, .htm";
    expect(get()).toMatchObject({ notice: refusal, file: null });
    expect(app.text()).toBe(SHORT);
  });

  // MUTATION: the line for the key comes before the notice -> observed red
  it("a refused file gives its message also while a key is missing", async () => {
    const { app, get, pass } = await ready("key403", { key: "k" });
    expect(messageOf(get())).toBe(null);
    app.setText(LONG, "pasted");
    await pass();
    expect(messageOf(get())).toBe("The server needs a key");
    await openFile(app, "a.docx", utf8("x"));
    expect(messageOf(get())).toBe("This file type is not known. Known types: .txt, .html, .htm");
    await app.translate();
    expect(messageOf(get())).toBe("The server needs a key");
  });

  it("a file that is not UTF-8 asks for its encoding", async () => {
    const { app, get } = await ready();
    app.setText(SHORT, "typed");
    const bytes = new Uint8Array([0xcc, 0xee, 0xf1, 0xf2, 0x0d, 0x0a, 0xd0, 0xe5, 0xea, 0xe0]);
    await openFile(app, "a.txt", bytes);
    expect(get().ask).toMatchObject({ name: "a.txt", encoding: "windows-1251" });
    expect(get().ask?.choices[0]).toBe("windows-1251");
    expect(get().ask?.preview).toBe("Мост\nРека");
    app.cancelAsk();
    expect(get()).toMatchObject({ ask: null, file: null });
    await app.chooseEncoding("windows-1251"); // No file waits any more.
    expect(app.text()).toBe(SHORT);

    await openFile(app, "a.txt", bytes);
    await app.chooseEncoding("windows-1251");
    expect(app.text()).toBe("Мост\r\nРека");
    expect(get()).toMatchObject({ ask: null, file: { encoding: "windows-1251", eol: "crlf" } });
  });

  // MUTATION: a change of the text leaves the file that waits -> observed red
  it("a file that waits for its encoding is forgotten when the text changes", async () => {
    const first = await ready();
    first.app.setText("Another text", "typed");
    await first.app.translate();
    await first.finish();
    const { backend } = first;
    const changes: [string, (app: App) => unknown][] = [
      ["One more text", (app) => app.setText("One more text", "typed")],
      ["", (app) => app.newTranslation()],
      ["Another text", (app) => app.openEntry("id-1")],
    ];
    for (const before of ["", SHORT]) {
      for (const [after, change] of changes) {
        const more = { backend, newId: () => "new" };
        const { app, get, pass } = await ready("normal", undefined, more);
        app.setText(before, "typed");
        await openFile(app, "a.txt", new Uint8Array([0xcc, 0xee, 0xf1, 0xf2]));
        expect(get().ask?.name).toBe("a.txt");
        await change(app);
        expect(get().ask).toBe(null);
        await pass();
        const { run } = get();
        await app.chooseEncoding("windows-1251");
        expect(app.text()).toBe(after);
        expect(get()).toMatchObject({ ask: null, file: null });
        expect(get().run).toBe(run);
      }
    }
  });

  const KEPT = "The text that was on the page is now in Recent.";
  const NOT_OPENED =
    "Nothing was opened: the text on the page is not kept and would be lost. Delete it first.";
  const CYRILLIC = new Uint8Array([0xcc, 0xee, 0xf1, 0xf2]);

  // MUTATION: the new choice changes only the preview -> observed red
  it("the preview and the number of bad characters follow the chosen encoding", async () => {
    const { app, get } = await ready();
    await openFile(app, "a.txt", new Uint8Array([0xcc, 0x98, 0x98]));
    expect(get().ask).toMatchObject({ encoding: "windows-1251", preview: "М\u0098\u0098", bad: 2 });
    app.tryEncoding("koi8-r");
    expect(get().ask).toMatchObject({ encoding: "koi8-r", preview: "л≤≤", bad: 0 });
    expect(get().ask?.choices[0]).toBe("windows-1251");
    expect(app.text()).toBe("");
    app.cancelAsk();
    app.tryEncoding("windows-1251");
    expect(get().ask).toBe(null);
  });

  // MUTATION: openText does not keep the text -> observed red
  it("a typed text is kept when a file opens, also after the question", async () => {
    const files: [Uint8Array, string][] = [
      [utf8("One line."), "One line."],
      [CYRILLIC, "Мост"],
    ];
    for (const [bytes, after] of files) {
      const { app, backend, get } = await ready();
      app.setText(SHORT, "typed");
      let opened = await openFile(app, "a.txt", bytes);
      if (get().ask) {
        expect(opened).toBe(false);
        expect(backend.rows.size).toBe(0); // "Cancel" must leave the page as it was.
        opened = await app.chooseEncoding("windows-1251");
      }
      expect(opened).toBe(true);
      expect(app.text()).toBe(after);
      expect(get()).toMatchObject({ toast: KEPT, entryId: null, file: { name: "a.txt" } });
      expect([...backend.rows.values()]).toMatchObject([
        { translated: 0, fileName: null, run: { input: { text: SHORT } } },
      ]);
    }
  });

  // MUTATION: makeRoom does not call flush after the keep -> observed red
  it("a text typed while the old text is kept stays, and nothing opens", async () => {
    const FIRST = "First text of the user.";
    const MORE = `${FIRST} And one more sentence.`;
    const ways = ["file", "encoding", "entry"] as const;
    for (const way of ways) {
      const { app, backend, get, pass, finish } = await ready();
      if (way === "entry") {
        app.setText(SHORT, "typed");
        await app.translate();
        await finish();
      }
      app.setText(FIRST, "typed");
      // A question keeps nothing yet.
      if (way === "encoding") expect(await openFile(app, "a.txt", CYRILLIC)).toBe(false);

      // The browser keeps the text only when the test says so.
      const { put } = backend;
      let release = () => {};
      const held = new Promise<void>((go) => {
        release = go;
      });
      backend.put = async (e) => {
        await held;
        return put(e);
      };
      /** The text that the box has and the controller not yet. */
      let waiting: string | null = null;
      const flush = () => {
        if (waiting !== null) app.setText(waiting, "typed");
        waiting = null;
      };

      const opening =
        way === "file"
          ? app.openFile("b.txt", 9, async () => utf8("One line."), flush)
          : way === "encoding"
            ? app.chooseEncoding("windows-1251", flush)
            : app.openEntry("id-1", flush).then(() => false);
      await pass();
      expect(app.text()).toBe(FIRST);
      waiting = MORE;
      release();
      expect(await opening).toBe(false);
      expect(app.text()).toBe(MORE);
      // S43: the page says why the click did nothing.
      const what = way === "entry" ? "The translation" : "The file";
      const toast = `${what} did not open, because the text changed. Open it again.`;
      expect(get()).toMatchObject({ file: null, toast, entryId: null, run: null });
      const texts = [...backend.rows.values()].map((each) => each.run?.input.text);
      expect(texts).toContain(FIRST);
    }
  });

  // MUTATION: openFile does not call flush after the read -> observed red
  it("a text typed while the file is read is kept before the file opens", async () => {
    const FIRST = "First text of the user.";
    const { app, backend, get } = await ready();
    let waiting: string | null = null;
    const flush = () => {
      if (waiting !== null) app.setText(waiting, "typed");
      waiting = null;
    };
    const read = async () => {
      waiting = FIRST;
      return utf8("One line.");
    };
    expect(await app.openFile("a.txt", 9, read, flush)).toBe(true);
    expect(app.text()).toBe("One line.");
    expect(get()).toMatchObject({ toast: KEPT, file: { name: "a.txt" } });
    expect([...backend.rows.values()]).toMatchObject([{ run: { input: { text: FIRST } } }]);
  });

  // MUTATION: a file opens also when the text is not kept -> observed red
  it("a file does not open while the text cannot be kept", async () => {
    for (const bytes of [utf8("One line."), CYRILLIC]) {
      const { app, get } = await ready("normal", undefined, { backend: null });
      app.setText(SHORT, "typed");
      let opened = await openFile(app, "a.txt", bytes);
      if (get().ask) opened = await app.chooseEncoding("windows-1251");
      expect(opened).toBe(false);
      expect(app.text()).toBe(SHORT);
      expect(get()).toMatchObject({ toast: NOT_OPENED, file: null, ask: null });

      // Without a text nothing can be lost.
      app.setText("", "typed");
      opened = await openFile(app, "a.txt", bytes);
      if (get().ask) opened = await app.chooseEncoding("windows-1251");
      expect(opened).toBe(true);
    }
  });

  // MUTATION: a refused text is kept first -> observed red
  it("a refused file leaves a run as it is", async () => {
    const { app, fake, backend, get, pass } = await ready("normal", {
      hold: true,
      planBytes: 10_000,
    });
    app.setText(LONG, "pasted");
    await app.translate();
    fake.release(3);
    await pass();
    const { run } = get();
    for (const [name, size] of [
      ["a.docx", 1],
      ["a.txt", 12_000],
      ["a.txt", 900_000],
    ] as const) {
      expect(await openFile(app, name, utf8("x".repeat(size)))).toBe(false);
      expect(get().notice).not.toBe(null);
      expect(get().run).toBe(run);
    }
    expect(run?.phase).toBe("running");
    expect(backend.rows.size).toBe(0);
  });

  // MUTATION: the bytes of the file count, not those of the text -> observed red
  it("the limit is for the text, not for the bytes of the file", async () => {
    const { app, get } = await ready("normal", { planBytes: 10_000 });
    const text = "x".repeat(9000);
    const utf16 = new Uint8Array([0xff, 0xfe, ...utf8(text.replaceAll("x", "x\0"))]);
    expect(await openFile(app, "a.txt", utf16)).toBe(true);
    expect(get()).toMatchObject({ bytes: 9000, notice: null, file: { bytes: 18_002 } });

    // 6,000 Cyrillic letters have 12,000 bytes in UTF-8.
    await openFile(app, "b.txt", new Uint8Array(6000).fill(0xcc));
    expect(await app.chooseEncoding("windows-1251")).toBe(false);
    const refusal = "This text has 12,000 bytes. This server takes at most 10,000 bytes.";
    expect(get()).toMatchObject({ ask: null, notice: refusal, file: { name: "a.txt" } });
    expect(app.text()).toBe(text);
  });

  // MUTATION: the size is not looked at before the read -> observed red
  it("a file that is much too large is not read", async () => {
    const { app, get } = await ready("normal", { planBytes: 10_000 });
    const read = vi.fn(async () => utf8("x"));
    expect(await app.openFile("a.txt", 3_000_000_000, read)).toBe(false);
    expect(read).not.toHaveBeenCalled();
    expect(get().notice).toContain("3,000,000,000 bytes");
  });

  // MUTATION: a failed read is not caught -> observed red
  it("a file that the browser cannot read says so", async () => {
    const { app, get } = await ready();
    app.setText(SHORT, "typed");
    const opened = await app.openFile("a.txt", 5, () => Promise.reject(new Error("gone")));
    expect(opened).toBe(false);
    expect(get().notice).toBe("The browser could not read this file.");
    expect(app.text()).toBe(SHORT);
  });

  // MUTATION: the read of an older file goes on -> observed red
  it("the last file wins, also when an older one is read later", async () => {
    const { app, get } = await ready();
    const slow = Promise.withResolvers<Uint8Array>();
    const first = app.openFile("a.txt", 3, () => slow.promise);
    // A refused file is no new file.
    await openFile(app, "a.docx", utf8("x"));
    expect(await openFile(app, "b.txt", utf8("Two"))).toBe(true);
    slow.resolve(utf8("One"));
    expect(await first).toBe(false);
    expect(app.text()).toBe("Two");
    expect(get().file?.name).toBe("b.txt");
  });

  it("an html file that declares another encoding starts its download with a mark", async () => {
    const { app, get, finish } = await ready();
    const head = '<meta charset="windows-1251"><p>One</p>';
    await openFile(app, "a.htm", new Uint8Array([...utf8(head), 0xcc]));
    expect(get().ask?.encoding).toBe("windows-1251");
    await app.chooseEncoding("windows-1251");
    await app.translate();
    await finish();
    expect([...app.resultBytes().subarray(0, 3)]).toEqual([0xef, 0xbb, 0xbf]);
    expect(app.result().startsWith('<meta charset="windows-1251">')).toBe(true);
  });

  // MUTATION: editText drops the file -> observed red
  // MUTATION: setText compares the texts with their line ends -> observed red
  it("only a real change of the text drops the file", async () => {
    const { app, get, pass, finish } = await ready();
    const source = LONG.replaceAll("\n", "\r\n");
    const bytes = new Uint8Array([0xef, 0xbb, 0xbf, ...utf8(source)]);
    await openFile(app, "a.txt", bytes);
    await pass();
    expect(get().view).toBe("pieces");
    const { file, planPieces } = get();
    app.editText();
    expect(get()).toMatchObject({ view: "writing", toast: null });
    expect(get().file).toBe(file);
    expect(get().planPieces).toBe(planPieces);

    // A letter that was typed and deleted: the text box gives its own line ends.
    app.setText(LONG, "typed");
    expect(app.text()).toBe(source);
    expect(get()).toMatchObject({ plan: { kind: "ready" }, toast: null });
    expect(get().file).toBe(file);
    await app.translate();
    await finish();
    app.editText();
    app.setText(LONG, "typed");
    expect(get()).toMatchObject({ view: "writing", run: { phase: "done" }, toast: null });
    expect(app.resultBytes()).toEqual(
      new Uint8Array([0xef, 0xbb, 0xbf, ...utf8(source.toUpperCase())]),
    );
    expect(app.resultName()).toBe("a.ru.txt");

    app.setText(`${LONG}!`, "typed");
    const toast = "The line ends of the file are not kept after an edit.";
    expect(get()).toMatchObject({ file: null, run: null, toast });
    expect(app.text()).toBe(`${LONG}!`);
  });

  it("an edit of a text without a file says nothing", async () => {
    const { app, get } = await ready();
    app.setText(SHORT, "typed");
    app.editText();
    app.setText(`${SHORT}!`, "typed");
    expect(get()).toMatchObject({ view: "writing", toast: null });
  });
});

describe("the rest of the page", () => {
  it("swap changes the languages", async () => {
    const { app, kv, get, pass } = await ready();
    app.swap();
    expect(get()).toMatchObject({ source: "auto", target: "ru" });
    app.setText(LONG, "pasted");
    await pass();
    app.swap();
    expect(get()).toMatchObject({ source: "ru", target: "en" });
    app.swap();
    expect(get()).toMatchObject({ source: "en", target: "ru" });

    const next = setup("normal", undefined, { kv });
    expect(next.get()).toMatchObject({ source: "en", target: "ru" });
    kv.rows.set(LANGS, "no json");
    expect(setup("normal", undefined, { kv }).get()).toMatchObject({
      source: "auto",
      target: "en",
    });
  });

  it("swap with a detected language that is also the target", async () => {
    const { app, get, pass } = await ready();
    app.setTarget("en");
    app.setText(LONG, "pasted");
    await pass();
    expect(get()).toMatchObject({ source: "auto", detected: { language: "en" } });
    // MUTATION: swap does not compare the detected language with the target -> observed red
    const before = get();
    app.swap();
    expect(get()).toBe(before);
    app.setTarget("ru");
    await pass();
    app.swap();
    expect(get()).toMatchObject({ source: "ru", target: "en" });
  });

  // MUTATION: onRun does not read the language of the answer -> observed red
  it.each<[string, Scenario]>([
    ["a short text", "normal"],
    ["a server without the plan", "noPlan"],
  ])("the answer to %s gives the detected language", async (_, scenario) => {
    const { app, get, finish } = await ready(scenario);
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    expect(get().detected?.language).toBe("en");
    app.swap();
    expect(get()).toMatchObject({ source: "ru", target: "en" });
  });

  // MUTATION: onRun or shownOf does not look at the confidence -> observed red
  it.each([
    ["short answer", "12345", false],
    ["plan", LONG, true],
  ])("a %s with confidence 0 gives no detected language", async (_, text, planned) => {
    const { app, get, pass, finish } = await ready("normal", undefined, {
      wrap: (inner) => async (input, init) => {
        const response = await inner(input, init);
        if (input !== "/translate" && input !== "/translate_plan") return response;
        const detectedLanguage = { language: "en", confidence: 0 };
        return new Response(JSON.stringify({ ...(await response.json()), detectedLanguage }));
      },
    });
    app.setText(text, "pasted");
    await pass();
    expect(get().plan.kind === "ready").toBe(planned);
    expect(get().detected).toBe(null);
    await app.translate();
    await finish();
    expect(get()).toMatchObject({ run: { phase: "done" }, detected: null });
    const before = get();
    app.swap();
    expect(get()).toBe(before);
    expect(app.text()).toBe(text);
  });

  it("an opened entry of a short text has the detected language of its answer", async () => {
    const { app, get, finish } = await ready();
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    app.newTranslation();
    expect(get().detected).toBe(null);
    await app.openEntry("id-1");
    expect(get()).toMatchObject({ source: "auto", detected: { language: "en" } });
    app.swap();
    expect(app.text()).toBe(SHORT.toUpperCase());
    expect(get()).toMatchObject({ source: "ru", target: "en" });
  });

  // MUTATION: change drops the detected language of a text that stays -> observed red
  // MUTATION: undoClear does not put back the detected language -> observed red
  // MUTATION: start drops the detected language -> observed red
  it("the detected language stays while the text stays", async () => {
    const { app, get, finish } = await ready();
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    app.setTarget("et");
    expect(get()).toMatchObject({ run: null, detected: { language: "en" } });
    app.setFormat("html");
    expect(get().detected?.language).toBe("en");
    app.clearText();
    expect(get().detected).toBe(null);
    app.undoClear();
    expect(get().detected?.language).toBe("en");
    await app.translate();
    expect(get()).toMatchObject({ run: { phase: "running" }, detected: { language: "en" } });
    await finish();
    app.setText(`${SHORT}!`, "typed");
    expect(get().detected).toBe(null);
  });

  // MUTATION: swap changes only the languages -> observed red
  it.each([
    ["en", "text"],
    ["auto", "html"],
  ] as const)("swap makes the answer the source text (%s, %s)", async (source, format) => {
    const { app, fake, backend, get, pass, finish } = await ready();
    app.setSource(source);
    app.setFormat(format);
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    const kept = structuredClone([...backend.rows.values()]);
    app.swap();
    const answer = SHORT.toUpperCase();
    expect(app.text()).toBe(answer);
    expect(get()).toMatchObject({ source: "ru", target: "en", format, run: null });
    expect(get()).toMatchObject({ chars: answer.length, bytes: answer.length, detected: null });
    await pass(10_000);
    expect(sentTo(fake)).toHaveLength(1);
    expect(get()).toMatchObject({ toast: "The translation is now the source text", run: null });
    expect([...backend.rows.values()]).toEqual(kept);
  });

  it("swap of a long answer gets a new plan, as a paste", async () => {
    const { app, fake, get, pass, finish } = await ready();
    app.setText(LONG, "pasted");
    await app.translate();
    await finish();
    app.swap();
    expect(app.text()).toBe(LONG.toUpperCase());
    await pass();
    expect(plansOf(fake).at(-1)).toMatchObject({ q: LONG.toUpperCase(), source: "ru" });
    expect(get()).toMatchObject({ view: "pieces", plan: { kind: "ready" }, run: null });
    expect(sentTo(fake)).toHaveLength(24);
  });

  // MUTATION: the swap says nothing of the pieces that are not translated -> observed red
  // MUTATION: only the failed pieces count, not those with a mark -> observed red
  it.each<[string, Scenario, FakeOptions, string]>([
    ["0 pieces", "normal", {}, ""],
    ["1 piece", "normal", { refusePiece: 3 }, ". 1 piece is not translated."],
    ["3 pieces", "fallbackMark", { refusePiece: 3 }, ". 3 pieces are not translated."],
  ])("swap says that %s are not translated", async (_, scenario, options, end) => {
    const { app, get, pass, finish } = await ready(scenario, options);
    app.setText(LONG, "pasted");
    await app.translate();
    await finish();
    app.swap();
    await pass();
    expect(get().toast).toBe(`The translation is now the source text${end}`);
  });

  // MUTATION: swapsText does not look at the file -> observed red
  it("swap with an open file changes only the languages", async () => {
    const { app, get, finish } = await ready();
    await openFile(app, "a.txt", utf8(SHORT));
    await app.translate();
    await finish();
    app.swap();
    expect(app.text()).toBe(SHORT);
    expect(get()).toMatchObject({ source: "ru", target: "en", file: { name: "a.txt" }, run: null });
  });

  // MUTATION: swapsText does not look at the phase -> observed red
  it("swap in a run, or after it was stopped, changes only the languages", async () => {
    for (const stop of [false, true]) {
      const { app, fake, get, pass } = await ready("normal", { hold: true });
      app.setText(LONG, "pasted");
      await app.translate();
      await pass();
      fake.release(1);
      await pass();
      if (stop) app.cancel();
      expect(get().run?.phase).toBe(stop ? "stopped" : "running");
      expect(get().run?.pieces.some(({ out }) => out)).toBe(true);
      app.swap();
      expect(app.text()).toBe(LONG);
      expect(get()).toMatchObject({ source: "ru", target: "en", run: null });
    }
  });

  it("swap after an edit changes only the languages", async () => {
    const { app, get, finish } = await ready();
    app.setSource("en");
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    app.setText(`${SHORT}!`, "typed");
    app.swap();
    expect(app.text()).toBe(`${SHORT}!`);
    expect(get()).toMatchObject({ source: "ru", target: "en" });
  });

  // MUTATION: swapsText does not need an answer -> observed red
  it("swap after a run with no answer changes only the languages", async () => {
    const { app, get, pass, finish } = await ready("normal", undefined, {
      wrap: (inner) => async (input, init) =>
        input === "/translate"
          ? new Response(JSON.stringify({ error: "No" }), { status: 400 })
          : inner(input, init),
    });
    app.setSource("en");
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    expect(get().run?.phase).toBe("done");
    expect(app.result()).toBe(SHORT);
    expect(swapsTexts(get())).toBe(false);
    app.swap();
    await pass();
    expect(app.text()).toBe(SHORT);
    expect(get()).toMatchObject({ source: "ru", target: "en", toast: null });
  });

  it("swap of a finished run does nothing when the detected language is the target", async () => {
    const { app, get, finish } = await ready();
    app.setTarget("en");
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    const before = get();
    app.swap();
    expect(get()).toBe(before);
    expect(app.text()).toBe(SHORT);
  });

  // MUTATION: MIN_OK_FOR_SPEED is 2 -> observed red
  it("less than 3 good pieces save no speed", async () => {
    for (const { count, saved } of [
      { count: 2, saved: false },
      { count: 3, saved: true },
    ]) {
      const { app, fake, kv, pass, finish } = await ready("normal", {
        hold: true,
        pieceChars: 2000,
      });
      // Each paragraph is one piece of about 1,900 characters.
      const parts = Array.from(
        { length: count },
        (_, i) => `Part ${i + 1}. ${"word ".repeat(380)}`,
      );
      app.setText(parts.map((part) => part.trim()).join("\n\n") + " ".repeat(1000), "pasted");
      await app.translate();
      await pass(5000);
      fake.release();
      await finish();
      expect(sentTo(fake)).toHaveLength(count);
      expect(having24(app.store.get())).toBe(count);
      expect(kv.rows.has("ltbridge.speed.v1")).toBe(saved);
    }
  });

  it("the estimate needs an earlier run", async () => {
    const { app, fake, get, pass, finish } = await ready("normal", { hold: true });
    app.setText(LONG, "pasted");
    await pass();
    expect(get()).toMatchObject({ plan: { kind: "ready" }, estimateMs: null });
    await app.translate();
    await pass(10_000);
    fake.release();
    await finish();
    app.setText(paragraphs(24, "Other"), "pasted");
    await pass();
    const estimate = get().estimateMs ?? 0;
    expect(estimate).toBeGreaterThan(9000);
    expect(estimate).toBeLessThan(11_000);
    app.setText(SHORT, "typed");
    expect(get().estimateMs).toBe(null);
  });

  it("new translation empties the page", async () => {
    const { app, get, pass, finish } = await ready();
    await openFile(app, "a.txt", utf8(LONG));
    await app.translate();
    await finish();
    app.select(3);
    app.newTranslation();
    await pass(10_000);
    expect(app.text()).toBe("");
    expect(app.result()).toBe("");
    expect(get()).toMatchObject({
      chars: 0,
      bytes: 0,
      file: null,
      view: "writing",
      selected: null,
      plan: { kind: "none" },
      target: "ru",
    });
  });

  it("no user text in the console", async () => {
    const methods = ["log", "info", "warn", "error", "debug", "trace"] as const;
    const spies = methods.map((name) => vi.spyOn(console, name).mockImplementation(() => {}));
    const { app, finish } = await ready("fallbackMark");
    app.setText(LONG, "pasted");
    await app.translate();
    await finish();
    expect(app.summary()).toBe("2 pieces are not translated.");
    expect(spies.flatMap((spy) => spy.mock.calls)).toEqual([]);
  });

  it("the samples are one short sentence and a long text", () => {
    expect(SHORT_SAMPLE.length).toBeGreaterThan(20);
    expect(SHORT_SAMPLE).not.toContain("\n");
    expect(LONG_SAMPLE.length).toBeGreaterThanOrEqual(20_000);
    expect(LONG_SAMPLE.length).toBeLessThanOrEqual(30_000);
    const parts = LONG_SAMPLE.split("\n\n");
    expect(new Set(parts).size).toBe(parts.length);
  });

  it("a sample is never translated into its own language", () => {
    const list = (...codes: string[]) =>
      codes.map((code) => ({ code, name: code, targets: codes }));
    expect(sampleTarget("ru", list("en", "ru", "de"))).toBe("ru");
    expect(sampleTarget("en", list("en", "ru", "de"))).toBe("de");
    expect(sampleTarget("en", list("en", "ru", "et"))).toBe("ru");
    // Nothing else is known.
    expect(sampleTarget("en", list("en"))).toBe("en");
    expect(sampleTarget("en", [])).toBe("en");
  });
});

describe("the toast", () => {
  // MUTATION: a short toast takes the place of a lasting one -> observed red
  it("a confirmation never takes the place of a failure, and each toast has its own id", async () => {
    const { app, get } = await ready();
    app.say("Copied", "short");
    expect(get()).toMatchObject({ toast: "Copied", toastShort: true, canUndo: false });
    const first = get().toastId;
    // The same text again is a new toast, so the page shows and says it again.
    app.say("Copied", "short");
    expect(get().toastId).toBeGreaterThan(first);
    const refused = "The browser did not permit the copy.";
    app.say(refused);
    expect(get()).toMatchObject({ toast: refused, toastShort: false });
    app.say("Copied", "short");
    expect(get().toast).toBe(refused);
    // The timer of an older toast closes nothing.
    app.dismissToast(first);
    expect(get().toast).toBe(refused);
    app.dismissToast(get().toastId);
    expect(get().toast).toBe(null);
    app.say("Copied", "short");
    expect(get().toast).toBe("Copied");
  });

  // MUTATION: each toast of the controller is short -> observed red
  it("a message about a loss stays, a keep that went well is short", async () => {
    const full = memoryBackend({ failPut: () => true });
    const { app, get, finish } = await ready("normal", undefined, { backend: full });
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    expect(get()).toMatchObject({
      toast: "This translation could not be kept.",
      toastShort: false,
    });

    const other = await ready();
    other.app.setText(SHORT, "typed");
    await openFile(other.app, "a.txt", utf8("One line.\r\nTwo lines."));
    expect(other.get()).toMatchObject({
      toast: "The text that was on the page is now in Recent.",
      toastShort: true,
    });
    other.app.setText("One line.\nTwo lines!", "typed");
    expect(other.get()).toMatchObject({
      toast: "The line ends of the file are not kept after an edit.",
      toastShort: false,
    });
  });
});

describe("a text that is not kept is never lost without a word", () => {
  const CYRILLIC_BYTES = new Uint8Array([0xcc, 0xee, 0xf1, 0xf2]);
  const NOT_OPENED =
    "Nothing was opened: the text on the page is not kept and would be lost. Delete it first.";
  const STOPPED = `${NOT_OPENED} The translation was stopped. Click Continue.`;
  const KEPT = "The text that was on the page is now in Recent.";
  const FILE_CHANGED = "The file did not open, because the text changed. Open it again.";
  const ENTRY_CHANGED = "The translation did not open, because the text changed. Open it again.";

  /** A page with one entry ("id-1", the short text) and the long text translated to its end. */
  async function finished(how: "no store" | "switch off" | "refused" | "saved") {
    const backend =
      how === "no store"
        ? null
        : memoryBackend({ failPut: (e) => how === "refused" && e.run?.input.text === LONG });
    const parts = await ready("normal", undefined, { backend });
    const { app, finish } = parts;
    if (backend) {
      app.setText(SHORT, "typed");
      await app.translate();
      await finish();
      app.newTranslation();
    }
    if (how === "switch off") app.setKeep(false);
    app.setText(LONG, "pasted");
    await app.translate();
    await finish();
    expect(parts.get().run?.phase).toBe("done");
    app.dismissToast();
    return { ...parts, rows: backend?.rows ?? new Map() };
  }

  // MUTATION: a run in phase done counts as kept -> observed red
  it.each(["no store", "switch off", "refused"] as const)(
    "a finished translation with %s is not replaced by a file or an entry",
    async (how) => {
      const { app, get, rows } = await finished(how);
      const { run } = get();
      expect(await openFile(app, "b.txt", utf8("One line."))).toBe(false);
      expect(app.text()).toBe(LONG);
      expect(get()).toMatchObject({ toast: NOT_OPENED, file: null });
      expect(get().run).toBe(run);
      if (how !== "no store") {
        app.dismissToast();
        await app.openEntry("id-1");
        expect(app.text()).toBe(LONG);
        expect(get()).toMatchObject({ toast: NOT_OPENED });
        expect(get().run).toBe(run);
        expect(get().entryId).not.toBe("id-1");
        expect(rows.has("id-1")).toBe(true);
      }
    },
  );

  it("a finished translation that is saved is replaced with no word", async () => {
    const { app, get, rows } = await finished("saved");
    expect(await openFile(app, "b.txt", utf8("One line."))).toBe(true);
    expect(get()).toMatchObject({ toast: null, file: { name: "b.txt" }, run: null });
    expect(rows.size).toBe(2);
  });

  // MUTATION: `refused` is not cleared after a good save -> observed red
  it("a second refused save says it again after a save that went well", async () => {
    let refuse = true;
    const backend = memoryBackend({ failPut: () => refuse });
    const { app, get, finish } = await ready("normal", undefined, { backend });
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    expect(get().toast).toBe("This translation could not be kept.");
    app.dismissToast();
    refuse = false;
    app.again(0);
    await finish();
    expect(get().toast).toBe(null);
    refuse = true;
    app.again(0);
    await finish();
    expect(get().toast).toBe("This translation could not be kept.");
  });

  // MUTATION: keepText does not say that it stopped the run -> observed red
  it("says that the run was stopped when the keep fails", async () => {
    const backend = memoryBackend({ failPut: (e) => e.run?.input.text === LONG });
    const { app, fake, get, pass } = await ready("normal", { hold: true }, { backend });
    app.setText(LONG, "pasted");
    await app.translate();
    fake.release(5);
    await pass();
    expect(await openFile(app, "b.txt", utf8("One line."))).toBe(false);
    expect(get()).toMatchObject({ toast: STOPPED, run: { phase: "stopped" } });
    expect(app.text()).toBe(LONG);
  });

  // MUTATION: makeRoom says nothing when the text changed -> observed red
  // MUTATION: the toast of a refused keep comes before the check of the change -> observed red
  it.each([
    ["file", false],
    ["encoding", false],
    ["entry", false],
    ["file", true],
    ["entry", true],
  ] as const)(
    "%s: nothing opens when the text changed, and the toast says so (refused keep: %s)",
    async (way, refuse) => {
      const backend = memoryBackend();
      const { app, get, finish, pass } = await ready("normal", undefined, { backend });
      app.setText(SHORT, "typed");
      await app.translate();
      await finish();
      app.newTranslation();
      app.setText("First text of the user.", "typed");
      if (way === "encoding") expect(await openFile(app, "a.txt", CYRILLIC_BYTES)).toBe(false);
      const { put } = backend;
      const held = Promise.withResolvers<void>();
      backend.put = async (e) => {
        await held.promise;
        if (refuse) throw new Error("full");
        return put(e);
      };
      let waiting: string | null = null;
      const flush = () => {
        if (waiting !== null) app.setText(waiting, "typed");
        waiting = null;
      };
      const opening =
        way === "file"
          ? app.openFile("b.txt", 9, async () => utf8("One line."), flush)
          : way === "encoding"
            ? app.chooseEncoding("windows-1251", flush)
            : app.openEntry("id-1", flush).then(() => false);
      await pass();
      waiting = "First text of the user, and more.";
      held.resolve();
      expect(await opening).toBe(false);
      expect(app.text()).toBe("First text of the user, and more.");
      expect(get().toast).toBe(way === "entry" ? ENTRY_CHANGED : FILE_CHANGED);
    },
  );

  // MUTATION: isSaved reads the list of the state -> observed red
  it("a file does not replace a stopped run when another page cleared the history", async () => {
    const { app, fake, backend, get, pass } = await ready("normal", { hold: true });
    app.setText(LONG, "pasted");
    await app.translate();
    fake.release(5);
    await pass();
    app.cancel();
    await pass();
    expect(get().history).toHaveLength(1);
    backend.rows.clear(); // The other page.
    expect(await openFile(app, "b.txt", utf8("One line."))).toBe(true);
    expect(get().toast).toBe(KEPT);
    expect([...backend.rows.values()]).toMatchObject([{ translated: 5, total: 24 }]);
  });

  // MUTATION: openEntry takes the row from the list of the state -> observed red
  it("an entry opens with its row in the store, not with an older copy", async () => {
    const first = await ready("normal", { hold: true });
    first.app.setText(LONG, "pasted");
    await first.app.translate();
    first.fake.release(5);
    await first.pass();
    first.app.cancel();
    await first.pass();
    const { backend } = first;
    const { app, get, pass, having } = await ready("normal", undefined, { backend });
    expect(get().history).toMatchObject([{ id: "id-1", translated: 5 }]);
    // Another page goes on with the entry, and its list is newer than this one.
    const other = await ready("normal", undefined, { backend });
    await other.app.openEntry("id-1");
    other.app.resume();
    await other.finish();
    expect(backend.rows.get("id-1")).toMatchObject({ translated: 24 });
    expect(get().history).toMatchObject([{ id: "id-1", translated: 5 }]);
    await app.openEntry("id-1");
    expect(having("ok")).toHaveLength(24);
    // And the list is read again when the user comes back to the page.
    backend.rows.clear();
    app.refreshHistory();
    await pass();
    expect(get().history).toEqual([]);
  });

  // MUTATION: openEntry saves its entry again after a Clear -> observed red
  it("an entry that opens while the history is cleared is not written back", async () => {
    const { app, backend, get, pass, finish } = await ready();
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    app.newTranslation();
    app.setText("A draft", "typed");
    const { put } = backend;
    const held = Promise.withResolvers<void>();
    backend.put = async (e) => {
      await held.promise;
      return put(e);
    };
    const opening = app.openEntry("id-1");
    await pass();
    const cleared = app.clearHistory();
    held.resolve();
    await Promise.all([opening, cleared]);
    await pass();
    expect(backend.rows.size).toBe(0);
    expect(get().history).toEqual([]);
  });

  // MUTATION: a refused file does not end the read of an older one -> observed red
  // MUTATION: openEntry and newTranslation do not end the read of a file -> observed red
  it("a slow file does not open after a newer refused file or other work", async () => {
    const works: ((app: App) => unknown)[] = [
      (app) => openFile(app, "a.docx", utf8("x")),
      (app) => app.newTranslation(),
      (app) => app.openEntry("id-1"),
    ];
    for (const work of works) {
      const { app, get, finish } = await ready();
      app.setText(SHORT, "typed");
      await app.translate();
      await finish();
      const slow = Promise.withResolvers<Uint8Array>();
      const first = app.openFile("a.txt", 3, () => slow.promise);
      await work(app);
      const text = app.text();
      slow.resolve(utf8("One"));
      expect(await first).toBe(false);
      expect(app.text()).toBe(text);
      expect(get().file).toBe(null);
    }
  });

  // MUTATION: an empty file opens -> observed red
  it("a file with no text changes nothing", async () => {
    for (const bytes of [new Uint8Array(), utf8(" \r\n\t")]) {
      const { app, backend, get } = await ready();
      app.setText(SHORT, "typed");
      expect(await openFile(app, "a.txt", bytes)).toBe(false);
      expect(app.text()).toBe(SHORT);
      expect(get()).toMatchObject({ notice: "This file has no text.", file: null, toast: null });
      expect(backend.rows.size).toBe(0);
    }
  });
});

describe("a result that a change drops", () => {
  const IN_RECENT = "The older translation is in Recent.";
  const REMOVED = "The translation was removed.";
  const NOT_OPENED =
    "Nothing was opened: the text on the page is not kept and would be lost. Delete it first.";
  const UNDO_OLDER = "Undo puts back the older translation.";
  const SWAPPED = "The translation is now the source text";
  type Drop = (app: App) => unknown;
  const drops: [string, Drop][] = [
    ["typing", (app) => app.setText("A new text.", "typed")],
    ["a language", (app) => app.setTarget("et")],
    ["swap", (app) => app.swap()],
    ["the format", (app) => app.setFormat("html")],
    ["New translation", (app) => app.newTranslation()],
    // MUTATION: clearText drops a result without a word (tell = false) -> observed red
    ["Clear text", (app) => app.clearText()],
  ];

  /** The short text in Estonian from English, translated to its end. */
  async function translated(backend: HistoryBackend | null, options?: FakeOptions) {
    const parts = await ready("normal", options, { backend });
    parts.app.setSource("en");
    parts.app.setText(SHORT, "typed");
    await parts.app.translate();
    await parts.finish();
    parts.app.dismissToast();
    return parts;
  }

  // MUTATION: a drop says nothing -> observed red
  it.each(drops)("%s over a saved result gives a short toast", async (name, drop) => {
    const { app, get, pass } = await translated(memoryBackend());
    expect(get().saved).toBe(true);
    drop(app);
    await pass();
    expect(get()).toMatchObject({
      toast: name === "swap" ? SWAPPED : IN_RECENT,
      toastShort: true,
      canUndo: false,
    });
  });

  // MUTATION: undo does not put back the languages and the format -> observed red
  it.each(drops)("%s over a result that is not saved can be undone", async (name, drop) => {
    const { app, get, pass } = await translated(null);
    const before = get();
    expect(before.saved).toBe(false);
    drop(app);
    await pass();
    expect(get()).toMatchObject({
      toast: name === "swap" ? SWAPPED : REMOVED,
      toastShort: false,
      canUndo: true,
    });
    app.undo(get().toastId);
    expect(app.text()).toBe(SHORT);
    const { source, target, format, run, view, way } = get();
    expect({ source, target, format, view, way }).toEqual({
      source: before.source,
      target: before.target,
      format: before.format,
      view: before.view,
      way: before.way,
    });
    expect(run?.phase).toBe("done");
    expect(run?.pieces.map((piece) => piece.out)).toEqual(before.run?.pieces.map((p) => p.out));
    expect(get()).toMatchObject({ toast: null, canUndo: false });
  });

  // MUTATION: the swap says nothing of the pieces that are not translated -> observed red
  // MUTATION: undo does not put back the text -> observed red
  it("a swap with a piece that is not translated can be undone", async () => {
    const { app, get, pass, finish } = await ready("normal", { refusePiece: 3 }, { backend: null });
    app.setText(LONG, "pasted");
    await app.translate();
    await finish();
    const { source, target, run } = get();
    expect(counts(run ?? { pieces: [] }).notTranslated).toBe(1);
    app.swap();
    await pass();
    expect(get()).toMatchObject({
      toast: `${SWAPPED}. 1 piece is not translated.`,
      canUndo: true,
      source: "ru",
      target: "en",
    });
    expect(app.text()).not.toBe(LONG);
    app.undo(get().toastId);
    expect(app.text()).toBe(LONG);
    expect(get()).toMatchObject({ source, target, toast: null, canUndo: false });
    expect(get().run?.pieces).toEqual(run?.pieces);
  });

  // MUTATION: undo puts back no file -> observed red
  it("undo puts back the file card, and a running run as stopped", async () => {
    const { app, get, pass, fake, finish } = await ready(
      "normal",
      { hold: true },
      { backend: null },
    );
    expect(await openFile(app, "log.txt", utf8(LONG))).toBe(true);
    await pass();
    void app.translate();
    fake.release(2);
    await pass();
    expect(get().run?.phase).toBe("running");
    const file = get().file;
    app.newTranslation();
    await pass();
    expect(get()).toMatchObject({ toast: REMOVED, file: null, run: null });
    app.undo(get().toastId);
    expect(app.text()).toBe(LONG);
    expect(get().file).toEqual(file);
    expect(get().run?.phase).toBe("stopped");
    const answered = get().run?.pieces.filter((piece) => piece.out !== null).length ?? 0;
    expect(answered).toBeGreaterThan(0);
    // The run goes on from there.
    fake.release();
    app.resume();
    await finish();
    expect(get().run?.phase).toBe("done");
  });

  // MUTATION: a drop keeps the older Undo -> observed red
  it("a saved drop ends the Undo of the drop before", async () => {
    const backend = memoryBackend({ failPut: (e) => e.target === "ru" });
    const { app, get, pass, finish } = await translated(backend);
    expect(get().saved).toBe(false);
    app.setTarget("et");
    await pass();
    const first = get().toastId;
    expect(get()).toMatchObject({ toast: REMOVED, canUndo: true });
    await app.translate();
    await finish();
    expect(get().saved).toBe(true);
    app.setText("Another text.", "typed");
    await pass();
    expect(get()).toMatchObject({ toast: IN_RECENT, canUndo: false });
    app.undo(first);
    expect(app.text()).toBe("Another text.");
  });

  // MUTATION: undo does not look at the id of the toast -> observed red
  it("there is one level: Undo is gone after the next drop and when the toast is closed", async () => {
    const { app, get, pass } = await translated(null);
    app.setTarget("et");
    await pass();
    const first = get().toastId;
    app.undo(first);
    expect(app.text()).toBe(SHORT);
    // The undone result is dropped again: the new toast has a new id.
    app.setText("Another text.", "typed");
    await pass();
    expect(get().toastId).not.toBe(first);
    app.undo(first);
    expect(app.text()).toBe("Another text.");
    app.dismissToast();
    app.undo(get().toastId);
    expect(app.text()).toBe("Another text.");
    // A text with no answer is no drop, so the next change says nothing.
    app.setText("A third text.", "typed");
    await pass();
    expect(get().toast).toBeNull();
  });

  // MUTATION: a lasting toast after the drop takes the place of the Undo -> observed red
  it("a failure toast after the drop keeps the Undo", async () => {
    const { app, get, pass } = await translated(null);
    app.setText("A new text.", "typed");
    await pass();
    expect(get()).toMatchObject({ toast: REMOVED, canUndo: true });
    // The new text is not kept, so the file does not open.
    expect(await openFile(app, "a.txt", utf8("The text of the file."))).toBe(false);
    await pass();
    const { toast, canUndo, toastShort } = get();
    expect({ toast, canUndo, toastShort }).toEqual({
      toast: `${NOT_OPENED} ${UNDO_OLDER}`,
      canUndo: true,
      toastShort: false,
    });
    app.say("The browser did not permit the copy.");
    expect(get()).toMatchObject({
      toast: `The browser did not permit the copy. ${UNDO_OLDER}`,
      canUndo: true,
    });
    // A confirmation does not take the place of the toast with Undo.
    app.say("Copied", "short");
    expect(get().canUndo).toBe(true);
    app.undo(get().toastId);
    expect(app.text()).toBe(SHORT);
    expect(get().run?.phase).toBe("done");
    expect(get()).toMatchObject({ toast: null, canUndo: false });
  });

  // MUTATION: a new drop keeps the Undo of a toast that names the drop before -> observed red
  it("a new drop ends the Undo of a failure toast too", async () => {
    const backend = memoryBackend({ failPut: (e) => e.target === "ru" });
    const { app, get, pass, finish } = await translated(backend);
    app.setTarget("et");
    await pass();
    const first = get().toastId;
    app.say("The browser did not permit the copy.");
    expect(get().canUndo).toBe(true);
    const second = get().toastId;
    await app.translate();
    await finish();
    expect(get().saved).toBe(true);
    app.setText("Another text.", "typed");
    await pass();
    // The failure toast stays, but there is no Undo for the older translation any more.
    expect(get()).toMatchObject({ toast: "The browser did not permit the copy.", canUndo: false });
    app.undo(first);
    app.undo(second);
    expect(app.text()).toBe("Another text.");
  });

  // MUTATION: undo keeps the result of now without a word -> observed red
  it("undo over a new result that is not saved is a drop too", async () => {
    const { app, get, pass, finish } = await translated(null);
    app.setText("A second text.", "typed");
    await pass();
    const id = get().toastId;
    await app.translate();
    await finish();
    expect(get().toastId).toBe(id);
    app.undo(id);
    expect(app.text()).toBe(SHORT);
    await pass();
    expect(get()).toMatchObject({ toast: REMOVED, canUndo: true });
    app.undo(get().toastId);
    expect(app.text()).toBe("A second text.");
    expect(get().run?.phase).toBe("done");
  });

  // MUTATION: saved stays true after a Clear -> observed red
  it("saved follows the store", async () => {
    const backend = memoryBackend({ failPut: (e) => e.run?.input.text === "Not kept." });
    const { app, get, pass, finish } = await translated(backend);
    expect(get().saved).toBe(true);
    await app.clearHistory();
    expect(get().saved).toBe(false);
    app.setText("Not kept.", "typed");
    await app.translate();
    await finish();
    expect(get().saved).toBe(false);
    app.setText("Kept.", "typed");
    await pass();
    await app.translate();
    await finish();
    expect(get().saved).toBe(true);
  });
});

describe("a server without the plan", () => {
  const NO_PIECES = "This server cannot continue a text in pieces.";

  // MUTATION: goOn, retry, again and retryAll do not look at the server -> observed red
  it("does not go on with a run in pieces of another server", async () => {
    const backend = memoryBackend();
    const first = await ready("normal", { hold: true }, { backend });
    first.fake.release(3);
    first.app.setText(LONG, "pasted");
    await first.pass();
    void first.app.translate();
    await first.pass();
    first.app.cancel();
    await first.pass();
    expect(backend.rows.size).toBe(1);

    const { app, get, fake, pass } = await ready("noPlan", undefined, { backend });
    await app.openEntry("id-1");
    expect(get().run?.phase).toBe("stopped");
    const acts: ((app: App) => unknown)[] = [
      (app) => app.resume(),
      (app) => app.translate(),
      (app) => app.retry(5),
      (app) => app.again(0),
      (app) => app.retryAll(),
    ];
    for (const act of acts) {
      await act(app);
      await pass();
      expect(get().notice).toBe(NO_PIECES);
      expect(sentTo(fake)).toEqual([]);
    }
    expect(get().run?.phase).toBe("stopped");
  });

  // MUTATION: refusesPieces lets a run in pieces go on when the caps are not known -> observed red
  it.each([
    ["the start did not end", false],
    ["the server did not answer the start", true],
  ])("does not go on with a run in pieces when %s", async (_, booted) => {
    const backend = memoryBackend();
    const first = await ready("normal", { hold: true }, { backend });
    first.fake.release(3);
    first.app.setText(LONG, "pasted");
    await first.pass();
    void first.app.translate();
    await first.pass();
    first.app.cancel();
    await first.pass();
    expect(backend.rows.size).toBe(1);

    const { app, get, fake, pass } = setup("down503", undefined, { backend });
    if (booted) await app.boot();
    expect(get().caps).toBeNull();
    app.refreshHistory();
    await pass();
    await app.openEntry("id-1");
    expect(get().run?.phase).toBe("stopped");
    const acts: ((app: App) => unknown)[] = [
      (app) => app.resume(),
      (app) => app.translate(),
      (app) => app.retry(5),
      (app) => app.again(0),
      (app) => app.retryAll(),
    ];
    for (const act of acts) {
      await act(app);
      await pass();
      // The line of the start says why: the page does not know the server yet.
      expect(get().notice).toBeNull();
      expect(sentTo(fake)).toEqual([]);
    }
    expect(get().run?.phase).toBe("stopped");
  });
});

describe("a store that opens late or cannot be read", () => {
  // MUTATION: attachHistory does not read the list -> observed red
  // MUTATION: attachHistory forgets the choice of the switch -> observed red
  it("a store that opens after the start is used from then on", async () => {
    const backend = memoryBackend();
    await backend.put({ ...(await savedEntry()), id: "old" });
    // The browser refuses to keep the choice, so only this page has it.
    const kv: Kv = {
      getItem: () => null,
      setItem: () => {
        throw new Error("refused");
      },
      removeItem: () => {},
    };
    const { app, get, finish } = await ready("normal", undefined, { backend: null, kv });
    expect(get()).toMatchObject({ historyAvailable: false, history: [] });
    app.setKeep(false);
    await app.attachHistory(backend);
    expect(get()).toMatchObject({ historyAvailable: true, keep: false });
    expect(get().history.map((e) => e.id)).toEqual(["old"]);
    app.setKeep(true);
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    expect(backend.rows.size).toBe(2);
  });

  // MUTATION: a read error gives the empty list with no word -> observed red
  it("a list that cannot be read says so, until a read goes well", async () => {
    const backend = memoryBackend();
    let refuse = true;
    const all = backend.all;
    backend.all = async () => {
      if (refuse) throw new Error("refused");
      return all();
    };
    const { app, get, pass } = await ready("normal", undefined, { backend });
    await pass();
    expect(get()).toMatchObject({ historyFailed: true, history: [] });
    refuse = false;
    app.refreshHistory();
    await pass();
    expect(get().historyFailed).toBe(false);
  });
});

/** An entry of a short run, as a page saves it. */
async function savedEntry(): Promise<HistoryEntry> {
  const backend = memoryBackend();
  const { app, finish } = await ready("normal", undefined, { backend });
  app.setText(SHORT, "typed");
  await app.translate();
  await finish();
  const [row] = [...backend.rows.values()];
  if (!row) throw new Error("no entry");
  return row;
}

describe("what the page shows while it waits", () => {
  /** A fetch whose plans wait until `free()`. */
  function heldPlans() {
    let free = () => {};
    let gate = new Promise<void>((done) => {
      free = done;
    });
    const wrap =
      (inner: FetchLike): FetchLike =>
      async (input, init) => {
        if (input === "/translate_plan") await gate;
        return inner(input, init);
      };
    return {
      wrap,
      free: () => free(),
      hold() {
        gate = new Promise<void>((done) => {
          free = done;
        });
      },
    };
  }

  // MUTATION: translate does not set preparing -> observed red
  // MUTATION: NO_RESULT does not end preparing -> observed red
  it("preparing is true while a translate waits for its plan", async () => {
    const plans = heldPlans();
    const { app, get, pass } = await ready("normal", undefined, { wrap: plans.wrap });
    app.setText(LONG, "typed");
    const going = app.translate();
    await pass();
    expect(get().preparing).toBe(true);
    plans.free();
    await going;
    await pass();
    expect(get()).toMatchObject({ preparing: false, run: { input: { text: LONG } } });

    plans.hold();
    app.setText(`${LONG} More.`, "typed");
    void app.translate();
    await pass();
    expect(get().preparing).toBe(true);
    app.setTarget("et");
    expect(get().preparing).toBe(false);
    plans.free();
    await pass();
    expect(get().preparing).toBe(false);
  });

  // MUTATION: retryPlan asks for no plan -> observed red
  it("a failed plan can be asked again", async () => {
    let fail = true;
    const wrap =
      (inner: FetchLike): FetchLike =>
      async (input, init) => {
        if (input === "/translate_plan" && fail) return new Response("", { status: 500 });
        return inner(input, init);
      };
    const { app, get, pass } = await ready("normal", undefined, { wrap });
    app.setText(LONG, "pasted");
    await pass();
    expect(get().plan.kind).toBe("error");
    expect(get().notice).not.toBeNull();
    fail = false;
    app.retryPlan();
    await pass();
    expect(get()).toMatchObject({ plan: { kind: "ready" }, notice: null });
  });

  // MUTATION: canRetryPlan is true for each plan error -> observed red
  it("Try again is for a failure of the server, not for a refusal", () => {
    const error = (message: string) => ({ kind: "error", message }) as const;
    expect(canRetryPlan(error("No answer from the server"))).toBe(true);
    expect(canRetryPlan(error("The server sent a plan that does not fit the text"))).toBe(true);
    expect(canRetryPlan(error("too long for this server"))).toBe(false);
    expect(canRetryPlan(error("The server needs a key"))).toBe(false);
    expect(canRetryPlan({ kind: "loading" })).toBe(false);
  });

  // MUTATION: cancel ends the key question of a run that does not run -> observed red
  it("cancel keeps the key line of a run that waits for its key", async () => {
    const { app, get, pass } = await ready("key403");
    app.setText(SHORT, "typed");
    await app.translate();
    await pass();
    expect(get()).toMatchObject({ run: { phase: "need-key" }, keyNeeded: true });
    app.cancel();
    expect(get().keyNeeded).toBe(true);
    expect(messageOf(get())).toBe("The server needs a key");
  });

  // MUTATION: forgetKey keeps keyRefused -> observed red
  it("forget key also forgets that the server refused it", async () => {
    const { app, get, pass } = await ready("key403", { key: "k" });
    app.setText(SHORT, "typed");
    app.setKey("wrong", false);
    await app.translate();
    await pass();
    expect(get().keyRefused).toBe(true);
    app.forgetKey();
    expect(get().keyRefused).toBe(false);
  });

  // MUTATION: typing does not stop the piece view of a paste -> observed red
  it("a plan that comes while the user types does not open the piece view", async () => {
    const plans = heldPlans();
    const { app, get, pass } = await ready("normal", undefined, { wrap: plans.wrap });
    app.setText(LONG, "pasted");
    await pass();
    // The user types at once. The draft gives the text later.
    app.typing();
    plans.free();
    await pass();
    expect(get()).toMatchObject({ plan: { kind: "ready" }, view: "writing" });
  });
});

describe("clear and undo clear", () => {
  const CRLF = "One line.\r\nTwo lines.";

  /** A file with CRLF, in HTML, with English to Estonian. */
  async function withFile() {
    const parts = await ready();
    parts.app.setSource("en");
    parts.app.setTarget("et");
    await openFile(parts.app, "log.txt", utf8(CRLF));
    parts.app.setFormat("html");
    await parts.pass();
    expect(parts.get()).toMatchObject({ file: { name: "log.txt", eol: "crlf" }, format: "html" });
    return parts;
  }

  // MUTATION: undoClear puts back only the text -> observed red
  // MUTATION: clearText keeps the file -> observed red
  it("a clear empties the text and closes the file; undo puts back all of it", async () => {
    const { app, get, kv, pass } = await withFile();
    app.clearText();
    expect(app.text()).toBe("");
    expect(get()).toMatchObject({ file: null, view: "writing", chars: 0, canUndoClear: true });
    app.undoClear();
    await pass();
    expect(app.text()).toBe(CRLF);
    expect(get()).toMatchObject({
      source: "en",
      target: "et",
      format: "html",
      file: { name: "log.txt", eol: "crlf" },
      view: "writing",
      canUndoClear: false,
    });
    expect(JSON.parse(kv.rows.get(LANGS) ?? "")).toEqual({ source: "en", target: "et" });
    // One level only.
    app.undoClear();
    expect(app.text()).toBe(CRLF);
  });

  // MUTATION: no timer for the offer -> observed red
  it("the offer ends after 30 s", async () => {
    const { app, get, timers } = await ready();
    app.setText(SHORT, "typed");
    app.clearText();
    await timers.advance(UNDO_CLEAR_MS - 1);
    expect(get().canUndoClear).toBe(true);
    await timers.advance(1);
    // MUTATION: the end of the time is not told apart from the other ends -> observed red
    expect(get()).toMatchObject({ canUndoClear: false, undoClearTimedOut: true });
    app.undoClear();
    expect(app.text()).toBe("");
    expect(UNDO_CLEAR_MS).toBe(30_000);
    // The next clear is a new offer.
    app.setText(SHORT, "typed");
    app.clearText();
    expect(get()).toMatchObject({ canUndoClear: true, undoClearTimedOut: false });
  });

  // MUTATION: `typing` does not end the offer -> observed red
  // MUTATION: a new text does not end the offer -> observed red
  it.each<[string, (app: App) => unknown]>([
    ["typing", (app) => app.typing()],
    ["a typed text", (app) => app.setText("New", "typed")],
    ["a paste", (app) => app.setText("New", "pasted")],
    ["a file", (app) => openFile(app, "b.txt", utf8("New"))],
  ])("%s ends the offer", async (_, act) => {
    const { app, get, timers } = await ready();
    app.setText(SHORT, "typed");
    app.clearText();
    await act(app);
    expect(get()).toMatchObject({ canUndoClear: false, undoClearTimedOut: false });
    const now = app.text();
    app.undoClear();
    expect(app.text()).toBe(now);
    // The timer of the ended offer ends no later one.
    app.setText(SHORT, "typed");
    await timers.advance(UNDO_CLEAR_MS / 2);
    app.clearText();
    await timers.advance(UNDO_CLEAR_MS / 2 + 1);
    expect(get().canUndoClear).toBe(true);
  });

  // MUTATION: a change with the same text does not end the offer -> observed red
  it.each<[string, (app: App) => unknown]>([
    ["the source language", (app) => app.setSource("et")],
    ["the target language", (app) => app.setTarget("et")],
    ["a swap", (app) => app.swap()],
    ["the format", (app) => app.setFormat("html")],
  ])("a change of %s ends the offer, and the choice stays", async (_, act) => {
    const { app, get, pass } = await ready();
    app.setSource("en");
    app.setText(SHORT, "typed");
    app.clearText();
    act(app);
    const { source, target, format } = get();
    expect(get().canUndoClear).toBe(false);
    app.undoClear();
    await pass();
    expect(app.text()).toBe("");
    expect(get()).toMatchObject({ source, target, format });
  });

  // MUTATION: openEntry of a sent run does not end the offer (no endUndoClear) -> observed red
  it("an entry that opens from Recent ends the offer", async () => {
    const { app, get, finish } = await ready();
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    expect(get().history.map((entry) => entry.id)).toEqual(["id-1"]);
    app.clearText();
    expect(get().canUndoClear).toBe(true);
    await app.openEntry("id-1");
    expect(app.text()).toBe(SHORT);
    expect(get().canUndoClear).toBe(false);
    app.undoClear();
    expect(get().entryId).toBe("id-1");
  });

  // MUTATION: the Undo of the toast does not end the offer (no endUndoClear in putBack) -> observed red
  it("the Undo of a dropped result ends the offer", async () => {
    const { app, get, finish, pass } = await ready("normal", undefined, { backend: null });
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    app.clearText();
    await pass();
    expect(get()).toMatchObject({ canUndo: true, canUndoClear: true });
    app.undo(get().toastId);
    expect(app.text()).toBe(SHORT);
    expect(get().canUndoClear).toBe(false);
  });

  // MUTATION: undoClear does not put back the result (no putBack) -> observed red
  // MUTATION: putBack does not read the list again (`saved` stays false) -> observed red
  it.each([
    ["saved in Recent", memoryBackend()],
    ["not saved", null],
  ])("undo clear puts back a result %s, and the page looks as before", async (_, backend) => {
    const { app, get, finish, pass } = await ready("normal", undefined, { backend });
    app.setText(LONG, "pasted");
    await pass();
    await app.translate();
    await finish();
    app.select(3);
    const before = get();
    expect(before).toMatchObject({ view: "pieces", saved: backend !== null });
    app.clearText();
    await pass();
    expect(get()).toMatchObject({ run: null, view: "writing", canUndoClear: true });
    app.undoClear();
    await pass();
    expect(app.text()).toBe(LONG);
    const after = get();
    for (const key of [
      "source",
      "target",
      "format",
      "view",
      "way",
      "selected",
      "entryId",
    ] as const) {
      expect(after[key]).toEqual(before[key]);
    }
    expect(after.run?.phase).toBe("done");
    expect(after.run?.pieces).toEqual(before.run?.pieces);
    expect(after.run?.activeMs).toBe(before.run?.activeMs);
    // The toast of the drop and its Undo are gone. A result that the store has is saved again.
    expect(after).toMatchObject({ toast: null, canUndo: false, saved: backend !== null });
    expect(after.history).toHaveLength(backend === null ? 0 : 1);
  });

  // MUTATION: putBack does not end the toast of a drop that waits for the list -> observed red
  it("an undo clear before the toast of its drop: that toast does not come", async () => {
    const { app, get, finish, pass } = await ready("normal", undefined, { backend: null });
    app.setText(SHORT, "typed");
    await app.translate();
    await finish();
    app.dismissToast();
    app.clearText();
    app.undoClear();
    await pass();
    expect(get().run?.phase).toBe("done");
    expect(get()).toMatchObject({ toast: null, canUndo: false });
  });

  // MUTATION: undoClear does not open the pieces of the plan again -> observed red
  it("undo clear in the piece view of a plan opens the pieces again", async () => {
    const { app, get, pass } = await ready();
    app.setText(LONG, "pasted");
    await pass();
    expect(get()).toMatchObject({ view: "pieces", run: null });
    const planned = get().planned?.length;
    app.clearText();
    await pass();
    expect(get().view).toBe("writing");
    app.undoClear();
    await pass();
    expect(get()).toMatchObject({ view: "pieces", run: null });
    expect(get().planned?.length).toBe(planned);
  });

  // MUTATION: clearText does not look at the run -> observed red
  it("there is no clear while a run is active, and none of an empty text", async () => {
    const { app, get, pass } = await ready("normal", { hold: true });
    app.clearText();
    expect(get().canUndoClear).toBe(false);
    app.setText(LONG, "pasted");
    await app.translate();
    await pass();
    expect(get().run?.phase).toBe("running");
    app.clearText();
    expect(app.text()).toBe(LONG);
    expect(get()).toMatchObject({ canUndoClear: false, view: "pieces" });
    app.cancel();
    await pass();
    app.clearText();
    expect(app.text()).toBe("");
    expect(get().canUndoClear).toBe(true);
  });
});
