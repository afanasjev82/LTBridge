import { describe, expect, it } from "vitest";
import { createFake, type FakeOptions, type Scenario } from "../../fake/fake";
import { fakeFetch } from "../../fake/fetch";
import { backoffMs, createApi, type FetchLike, isPrice, readCost, readStats } from "./api";
import type { TranslateRequest } from "./types";

const UNREADABLE = "The server sent an answer that the page cannot read";
const REQUEST: TranslateRequest = { q: "One two.", source: "auto", target: "ru", format: "text" };

function setup(scenario: Scenario, options?: FakeOptions, key: string | null = null) {
  const fake = createFake(scenario, options);
  return { fake, api: createApi(fakeFetch(fake), () => key) };
}

/** A server that gives the same answer to each request. */
function fixed(status: number, body: string, headers: Record<string, string> = {}) {
  const fetchFn: FetchLike = () => Promise.resolve(new Response(body, { status, headers }));
  return createApi(fetchFn, () => null);
}

describe("the requests", () => {
  it("translate sends the stats header and no query", async () => {
    const { fake, api } = setup("normal");
    await api.translate(REQUEST);
    expect(fake.log).toHaveLength(1);
    expect(fake.log[0]).toMatchObject({ method: "POST", path: "/translate", search: "" });
    expect(fake.log[0]?.headers["x-translate-stats"]).toBe("1");
    expect(fake.log[0]?.headers["content-type"]).toBe("application/json");
    const body = JSON.parse(fake.log[0]?.body ?? "");
    expect(body).toEqual(REQUEST);
    expect(Object.keys(body)).toEqual(["q", "source", "target", "format"]);
  });

  it("piece and no_cache go into the body only when set", async () => {
    const { fake, api } = setup("normal");
    await api.translate({ ...REQUEST, piece: true });
    await api.translate({ ...REQUEST, piece: true, no_cache: true });
    await api.translate({ ...REQUEST, piece: undefined, no_cache: undefined });
    const bodies = fake.log.map((request) => JSON.parse(request.body));
    expect(bodies[0]).toEqual({ ...REQUEST, piece: true });
    expect(bodies[1]).toEqual({ ...REQUEST, piece: true, no_cache: true });
    expect(Object.keys(bodies[2])).toEqual(["q", "source", "target", "format"]);
  });

  it("the key goes into the body only when present", async () => {
    const without = setup("normal");
    await without.api.plan(REQUEST);
    expect(without.fake.log[0]?.body).not.toContain("api_key");

    const { fake, api } = setup("key403", { key: "k" }, "k");
    expect(await api.plan(REQUEST)).toMatchObject({ ok: true });
    expect(await api.translate(REQUEST)).toMatchObject({ ok: true });
    for (const request of fake.log) expect(JSON.parse(request.body).api_key).toBe("k");
  });

  it("the other paths are GET requests without a body", async () => {
    const { fake, api } = setup("normal", { parallel: 3, charLimit: 700 });
    expect(await api.info()).toMatchObject({ ok: true, value: { limits: { parallel: 3 } } });
    expect(await api.settings()).toMatchObject({ ok: true, value: { charLimit: 700 } });
    const languages = await api.languages();
    expect(languages.ok && languages.value.map((language) => language.code)).toEqual([
      "en",
      "ru",
      "et",
      "zh",
      "ar",
    ]);
    const paths = ["/bridge/info", "/frontend/settings", "/languages"];
    expect(fake.log.map((request) => request.path)).toEqual(paths);
    for (const request of fake.log) {
      expect(request).toMatchObject({ method: "GET", search: "", body: "" });
    }
  });
});

describe("a translation", () => {
  it("has the text and the detected language", async () => {
    const answer = await setup("normal").api.translate(REQUEST);
    expect(answer).toMatchObject({
      ok: true,
      value: {
        text: "ONE TWO.",
        fallback: null,
        detected: { confidence: 99, language: "en" },
      },
    });
    const chosen = await setup("normal").api.translate({ ...REQUEST, source: "en" });
    expect(chosen).toMatchObject({ ok: true, value: { detected: null } });
  });

  it("stats are read", async () => {
    const { fake, api } = setup("normal");
    const q = Array.from({ length: 9 }, (_, i) => `Synthetic text ${i}. `.repeat(10)).join("\n\n");
    const plan = await api.plan({ ...REQUEST, q });
    if (!plan.ok) throw new Error("no plan");
    const piece = plan.value.pieces.filter((each) => each.t)[4];
    if (!piece) throw new Error("fewer than 5 pieces");
    const request = { ...REQUEST, q: q.slice(piece.o, piece.o + piece.n), piece: true } as const;

    const miss = await api.translate(request);
    if (!miss.ok) throw new Error("no answer");
    expect(miss.value.stats).toMatchObject({ cache: "miss", model: "fake-model" });
    expect(miss.value.stats.tokensIn).toBeGreaterThan(0);
    expect(miss.value.stats.tokensOut).toBeGreaterThan(0);

    fake.set("cacheHits");
    const hit = await api.translate(request);
    if (!hit.ok) throw new Error("no answer");
    expect(hit.value.stats.cache).toBe("hit");
    expect(hit.value.stats.tokensOut).toBeUndefined();
    expect(hit.value.stats.tokensIn).toBeUndefined();
  });

  // MUTATION: the mark is read by its truth value -> observed red (the empty string)
  it.each([
    ["no key", {}, null],
    ["null", { fallback: null }, null],
    ["a reason", { fallback: "incomplete" }, "incomplete"],
    ["an empty string", { fallback: "" }, ""],
    ["false", { fallback: false }, "false"],
  ])("the mark: %s", async (_name, field, expected) => {
    const answer = await fixed(200, JSON.stringify({ translatedText: "x", ...field })).translate(
      REQUEST,
    );
    expect(answer.ok && answer.value.fallback).toBe(expected);
    expect(answer.ok).toBe(true);
  });
});

describe("the status map", () => {
  it("429 is busy", async () => {
    const error = { kind: "busy", retryAfterS: 1 };
    expect(await setup("busy429").api.translate(REQUEST)).toEqual({ ok: false, error });
    expect(await setup("busy429").api.plan(REQUEST)).toEqual({ ok: false, error });
  });

  it("403 is key", async () => {
    const answer = await setup("key403", { key: "k" }).api.translate(REQUEST);
    expect(answer).toEqual({ ok: false, error: { kind: "key" } });
  });

  it("502, 503, 504 and a cut are gone", async () => {
    for (const status of [502, 503, 504]) {
      const answer = await fixed(status, "").translate(REQUEST);
      expect(answer).toEqual({ ok: false, error: { kind: "gone", status } });
    }
    expect(await setup("down503").api.info()).toEqual({
      ok: false,
      error: { kind: "gone", status: 503 },
    });
    const cut = createApi(
      () => Promise.reject(new TypeError("Failed to fetch")),
      () => null,
    );
    expect(await cut.translate(REQUEST)).toEqual({
      ok: false,
      error: { kind: "gone", status: null },
    });
  });

  it("a cut piece of the fake is gone", async () => {
    const { api } = setup("networkCut", { pieceChars: 8 });
    const words = Array.from({ length: 14 }, (_, i) => `piece${i + 1}`);
    await api.plan({ ...REQUEST, q: words.join("\n\n") });
    expect(await api.translate({ ...REQUEST, q: "piece14", piece: true })).toEqual({
      ok: false,
      error: { kind: "gone", status: null },
    });
    expect(await api.translate({ ...REQUEST, q: "piece13", piece: true })).toMatchObject({
      ok: true,
    });
  });

  it("a connection that breaks in the body is gone", async () => {
    const body = new ReadableStream({ start: (stream) => stream.error(new TypeError("cut")) });
    const api = createApi(
      () => Promise.resolve(new Response(body)),
      () => null,
    );
    expect(await api.translate(REQUEST)).toEqual({
      ok: false,
      error: { kind: "gone", status: null },
    });
  });

  it("404 on the info path is a server without it", async () => {
    expect(await setup("noPlan").api.info()).toEqual({ ok: true, value: null });
    expect(await setup("noPlan").api.plan(REQUEST)).toMatchObject({
      ok: false,
      error: { kind: "refused", status: 404 },
    });
  });

  it.each([
    [400, '{"error":"Invalid request: x"}', "Invalid request: x"],
    [413, "Request Entity Too Large", "too long for this server"],
    [500, "<html>", "HTTP 500"],
    [500, '{"error":5}', "HTTP 500"],
    [204, null, "HTTP 204"],
  ])("%i %s is refused", async (status, body, message) => {
    const api = createApi(
      () => Promise.resolve(new Response(body, { status })),
      () => null,
    );
    expect(await api.translate(REQUEST)).toEqual({
      ok: false,
      error: { kind: "refused", status, message },
    });
  });

  it("an abort is aborted, before and during the request", async () => {
    const { fake, api } = setup("normal", { hold: true });
    const during = new AbortController();
    const answer = api.translate(REQUEST, during.signal);
    during.abort();
    expect(await answer).toEqual({ ok: false, error: { kind: "aborted" } });
    expect(await api.info(AbortSignal.abort())).toEqual({ ok: false, error: { kind: "aborted" } });
    expect(fake.log).toHaveLength(1);
  });
});

describe("a 200 that the page cannot read", () => {
  const refused = { ok: false, error: { kind: "refused", status: 200, message: UNREADABLE } };

  // MUTATION: no check that translatedText is a string -> observed red
  it.each(["<html>", "{}", '{"translatedText": 5}', "null", "[]", ""])(
    "a 200 that is not a translation is refused: %s",
    async (body) => {
      expect(await fixed(200, body).translate(REQUEST)).toEqual(refused);
    },
  );

  it("a plan of another shape is refused", async () => {
    const { fake, api } = setup("normal");
    const good = await api.plan(REQUEST);
    if (!good.ok) throw new Error("no plan");
    expect(fake.log).toHaveLength(1);
    const plan = good.value;
    expect(await fixed(200, JSON.stringify(plan)).plan(REQUEST)).toEqual({ ok: true, value: plan });
    for (const change of [
      { pieces: undefined },
      { pieces: [{ o: 0, n: 8 }] },
      { pieces: [{ o: 0, n: "8", t: true }] },
      { pieces: [{ o: 0.5, n: 8, t: true }] },
      { pieces: [null] },
      { chars: null },
      { offsetUnit: "utf8" },
      { detectedLanguage: "en" },
    ]) {
      const body = JSON.stringify({ ...plan, ...change });
      expect(await fixed(200, body).plan(REQUEST), body).toEqual(refused);
    }
  });

  it("an info of another shape is refused", async () => {
    const good = await setup("normal").api.info();
    if (!good.ok || good.value === null) throw new Error("no info");
    const info = good.value;
    const noLength = { ...info, model: { id: "m", maxModelLen: null } };
    expect(await fixed(200, JSON.stringify(noLength)).info()).toEqual({
      ok: true,
      value: noLength,
    });
    for (const change of [
      { limits: undefined },
      { limits: { ...info.limits, parallel: "8" } },
      { features: {} },
      { model: { id: null, maxModelLen: 1 } },
      { version: 5 },
    ]) {
      const body = JSON.stringify({ ...info, ...change });
      expect(await fixed(200, body).info(), body).toEqual(refused);
    }
  });

  // LibreTranslate says "no limit" with a charLimit of -1.
  // MUTATION: a negative charLimit is refused -> observed red
  it("a negative charLimit is read", async () => {
    const value = { ok: true, value: { charLimit: -1 } };
    expect(await fixed(200, '{"charLimit":-1}').settings()).toEqual(value);
    expect(await fixed(200, '{"charLimit":1.5}').settings()).toEqual(refused);
    expect(await fixed(200, '{"charLimit":"-1"}').settings()).toEqual(refused);
  });

  it("settings and languages of another shape are refused", async () => {
    expect(await fixed(200, "{}").settings()).toEqual(refused);
    expect(await fixed(200, "{}").languages()).toEqual(refused);
    expect(await fixed(200, '[{"code":"en"}]').languages()).toEqual(refused);
  });
});

describe("waiting times", () => {
  // MUTATION: each integer is accepted -> observed red ("61", "86400" and "-1")
  it.each([
    ["1", 1],
    ["0", 0],
    ["60", 60],
    ["61", null],
    ["86400", null],
    ["-1", null],
    ["1.5", null],
    ["Wed, 21 Oct 2026 07:28:00 GMT", null],
    ["", null],
  ])("Retry-After forms: %s", async (value, retryAfterS) => {
    const answer = await fixed(429, "", { "Retry-After": value }).translate(REQUEST);
    expect(answer).toEqual({ ok: false, error: { kind: "busy", retryAfterS } });
  });

  it("no Retry-After gives null", async () => {
    const answer = await fixed(429, "").translate(REQUEST);
    expect(answer).toEqual({ ok: false, error: { kind: "busy", retryAfterS: null } });
  });

  it("backoffMs", () => {
    expect([0, 1, 2, 3, 4, 9].map((attempt) => backoffMs(attempt, null))).toEqual([
      1000, 2000, 4000, 8000, 15000, 15000,
    ]);
    expect(backoffMs(9, 2)).toBe(2000);
    expect(backoffMs(9, 0)).toBe(1000);
  });
});

describe("readStats", () => {
  it("reads each header without regard to case", () => {
    const headers = new Headers({
      "x-translate-stats": "1",
      "X-TRANSLATE-TIME-MS": "1234",
      "X-Translate-Model": "org/model-7b",
      "X-Translate-Calls": "3",
      "X-Translate-Units": "0",
      "X-Translate-Repairs": "2",
      "X-Translate-Tokens-In": "999999999",
      "X-Translate-Tokens-Out": "007",
      "X-Translate-Cache": "bypass",
    });
    expect(readStats(headers)).toEqual({
      timeMs: 1234,
      model: "org/model-7b",
      calls: 3,
      units: 0,
      repairs: 2,
      tokensIn: 999999999,
      tokensOut: 7,
      cache: "bypass",
    });
  });

  it("gives no field for an absent or a bad header", () => {
    const headers = new Headers({
      "X-Translate-Stats": "1",
      "X-Translate-Time-Ms": "-5",
      "X-Translate-Model": "a b",
      "X-Translate-Calls": "1.5",
      "X-Translate-Units": "1234567890",
      "X-Translate-Repairs": "1, 1",
      "X-Translate-Tokens-In": "",
      "X-Translate-Cache": "HIT",
    });
    expect(readStats(headers)).toStrictEqual({});
  });

  it("gives nothing without the version header of protocol 1", () => {
    expect(readStats(new Headers({ "X-Translate-Calls": "3" }))).toStrictEqual({});
  });
});

describe("readCost", () => {
  const COST_GROUP = {
    "X-Translate-Cost": "365778",
    "X-Translate-Cost-Currency": "USD",
    "X-Translate-Cost-Source": "config",
    "X-Translate-Cost-Date": "2026-09-10",
  };

  it("reads the family beside protocol 1 only", () => {
    const headers = new Headers({
      "X-Translate-Stats": "1",
      "X-Translate-Cost-Protocol": "1",
      "X-Translate-Tokens-In-Cached": "576",
      "X-Translate-Tokens-Reasoning": "0",
      ...COST_GROUP,
    });
    expect(readStats(headers)).toStrictEqual({
      costProtocol: 1,
      tokensInCached: 576,
      tokensReasoning: 0,
      cost: 365778,
      costCurrency: "USD",
      costSource: "config",
      costDate: "2026-09-10",
    });
    headers.delete("X-Translate-Stats");
    expect(readStats(headers)).toStrictEqual({});
  });

  // MUTATION: readCost does not test X-Translate-Cost-Protocol -> observed red
  it("gives nothing without the marker", () => {
    expect(readCost(new Headers(COST_GROUP))).toStrictEqual({});
    const two = new Headers({ "X-Translate-Cost-Protocol": "2", ...COST_GROUP });
    expect(readCost(two)).toStrictEqual({});
  });

  it("a hit is the cost 0 with no currency", () => {
    const headers = new Headers({ "X-Translate-Cost-Protocol": "1", "X-Translate-Cost": "0" });
    expect(readCost(headers)).toStrictEqual({ costProtocol: 1, cost: 0 });
  });

  // MUTATION: one bad value drops only that value, not the group -> observed red
  it.each([
    ["X-Translate-Cost", "0.018"],
    ["X-Translate-Cost", "1000000000000000"],
    ["X-Translate-Cost-Currency", "usd"],
    ["X-Translate-Cost-Source", "estimate"],
    ["X-Translate-Cost-Date", "2026-13-01"],
  ])("one bad value (%s: %s) drops the whole cost group", (name, value) => {
    const headers = new Headers({ "X-Translate-Cost-Protocol": "1", ...COST_GROUP });
    headers.set(name, value);
    expect(readCost(headers)).toStrictEqual({ costProtocol: 1 });
  });

  it("a price of the engine has no date", () => {
    const headers = new Headers({ "X-Translate-Cost-Protocol": "1", ...COST_GROUP });
    headers.set("X-Translate-Cost-Source", "engine");
    headers.delete("X-Translate-Cost-Date");
    expect(readCost(headers)).toStrictEqual({
      costProtocol: 1,
      cost: 365778,
      costCurrency: "USD",
      costSource: "engine",
    });
  });

  // MUTATION: the group with a source needs only the forms of its present headers -> observed red
  // (the last three rows)
  // MUTATION: a cost with no source is taken when its number is 0 -> observed red (rows 2 to 4)
  it.each([
    ["12 with no source", "12", null, null, null],
    ["00 with no source", "00", null, null, null],
    ["0 with a currency and no source", "0", "USD", null, null],
    ["0 with a date and no source", "0", null, null, "2026-09-10"],
    ["no currency", "12", null, "engine", null],
    ["source config with no date", "12", "USD", "config", null],
    ["source engine with a date", "12", "USD", "engine", "2026-09-10"],
  ])("a group that no server sends is no cost: %s", (_, cost, currency, source, date) => {
    const headers = new Headers({ "X-Translate-Cost-Protocol": "1", "X-Translate-Cost": cost });
    if (currency !== null) headers.set("X-Translate-Cost-Currency", currency);
    if (source !== null) headers.set("X-Translate-Cost-Source", source);
    if (date !== null) headers.set("X-Translate-Cost-Date", date);
    expect(readCost(headers)).toStrictEqual({ costProtocol: 1 });
  });

  it("a bad token count is absent alone", () => {
    const headers = new Headers({
      "X-Translate-Cost-Protocol": "1",
      "X-Translate-Tokens-In-Cached": "-1",
      "X-Translate-Tokens-Reasoning": "1234567890",
      ...COST_GROUP,
    });
    expect(readCost(headers)).toMatchObject({ cost: 365778 });
    expect(readCost(headers)).not.toHaveProperty("tokensInCached");
    expect(readCost(headers)).not.toHaveProperty("tokensReasoning");
  });
});

describe("the price of /bridge/info", () => {
  const INFO = {
    features: { modelSelect: false, piece: true, plan: true },
    keyRequired: false,
    limits: { parallel: 4, planBytes: 100, requestBytes: 100 },
    model: { id: "m", maxModelLen: 8192 },
    version: "0.6.0",
  };
  const PRICE = {
    source: "engine",
    currency: "USD",
    effective: null,
    input: "0.15",
    cachedInput: "0.003",
    output: "0.6",
    bands: [],
    noBandDates: [],
  };

  it("an older server has no price field", async () => {
    const answer = await fixed(200, JSON.stringify(INFO)).info();
    expect(answer).toMatchObject({ ok: true });
    expect(answer.ok && answer.value).not.toHaveProperty("price");
  });

  it("null and a good price are kept, a bad price is no price", async () => {
    const read = async (price: unknown) => {
      const answer = await fixed(200, JSON.stringify({ ...INFO, price })).info();
      return answer.ok ? answer.value?.price : "failed";
    };
    expect(await read(null)).toBeNull();
    expect(await read(PRICE)).toMatchObject({ source: "engine", output: "0.6" });
    expect(await read({ ...PRICE, currency: "usd" })).toBeNull();
    expect(await read({ ...PRICE, input: "1e-7" })).toBeNull();
    expect(await read("cheap")).toBeNull();
  });

  it("isPrice", () => {
    expect(isPrice({ ...PRICE, source: "config", effective: "2026-09-10" })).toBe(true);
    expect(isPrice({ ...PRICE, effective: "soon" })).toBe(false);
    expect(isPrice({ ...PRICE, source: "gate" })).toBe(false);
  });
});
