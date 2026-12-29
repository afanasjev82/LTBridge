import { describe, expect, it } from "vitest";
import {
  cacheOf,
  costOf,
  estimateMs,
  figures,
  fmtAbout,
  fmtBytes,
  fmtClock,
  fmtCost,
  fmtNumber,
  fmtSpeed,
  fmtTime,
  groupPlates,
  type Kv,
  MAX_PLATES,
  maxPlatesFor,
  percent,
  pieceOfPlate,
  repairsOf,
  saveSpeed,
  spokenStep,
} from "./figures";
import type { Phase, Piece, RunState } from "./runner";
import type { PieceStatus, Price, Stats } from "./types";

const PRICE_OF_SERVER: Price = {
  source: "config",
  currency: "USD",
  effective: "2026-09-10",
  input: "0.15",
  cachedInput: "0.15",
  output: "0.60",
};

const piece = (i: number, status: PieceStatus, chars = 100, more?: Partial<Piece>): Piece => ({
  i,
  o: i * chars,
  n: chars,
  chars,
  status,
  why: null,
  message: null,
  out: null,
  againAtMs: null,
  stats: null,
  ms: null,
  retryFailed: false,
  ...more,
});

const runOf = (pieces: Piece[], more?: Partial<RunState>): RunState => ({
  phase: "running" as Phase,
  input: {
    text: "",
    pieces: null,
    source: "en",
    target: "ru",
    format: "text",
    parallel: 4,
    checkUnchanged: "any",
  },
  pieces,
  parallelNow: 4,
  activeMs: 0,
  startedAtMs: null,
  doneThisRun: 0,
  ...more,
});

const memory = (): Kv => {
  const map = new Map<string, string>();
  return { getItem: (k) => map.get(k) ?? null, setItem: (k, v) => void map.set(k, v) };
};

describe("figures", () => {
  // MUTATION: tokenSum returns 0 instead of null for no reporting piece -> observed red
  it("not reported, never zero", () => {
    const run = runOf(
      [0, 1, 2].map((i) => piece(i, "cache")),
      { phase: "done", activeMs: 5000 },
    );
    const f = figures(run, 0, 0);
    expect(f.tokensIn).toBeNull();
    expect(f.tokensOut).toBeNull();
    expect(f.speed).toBeNull();
  });

  it("token sums and speed", () => {
    const pieces = [0, 1, 2].map((i) =>
      piece(i, "ok", 100, { stats: { tokensIn: 100, tokensOut: 200 } }),
    );
    const f = figures(runOf(pieces, { phase: "done", activeMs: 6000 }), 0, 0);
    expect(f.tokensIn).toBe(300);
    expect(f.tokensOut).toBe(600);
    expect(f.speed).toBe(100);
  });

  it("the total of the tokens is input and output together", () => {
    const pieces = [
      piece(0, "ok", 100, { stats: { tokensIn: 33, tokensOut: 25 } }),
      piece(1, "ok", 100, { stats: { tokensIn: 7 } }),
      piece(2, "wait"),
    ];
    expect(figures(runOf(pieces), 0, 0).tokensTotal).toBe(58);
    expect(figures(runOf(pieces.slice(1)), 0, 0).tokensTotal).toBeNull();
  });

  const cachedOf = (...stats: (Stats | null)[]) =>
    figures(runOf(stats.map((s, i) => piece(i, "ok", 100, { stats: s }))), 0, 0).tokensCached;

  // MUTATION: a missing cached count is 0 -> observed red
  it("cached tokens are known only when each piece with input tokens reports them", () => {
    const known = { tokensIn: 10, tokensOut: 5, tokensInCached: 4 };
    const zero = { tokensIn: 10, tokensOut: 5, tokensInCached: 0 };
    const unknown = { tokensIn: 10, tokensOut: 5 };
    expect(cachedOf(known, known)).toBe(8);
    expect(cachedOf(known, zero)).toBe(4);
    expect(cachedOf(zero)).toBe(0);
    expect(cachedOf(known, unknown)).toBeNull();
    expect(cachedOf()).toBeNull();
  });

  it("a piece with no input tokens has 0 cached tokens", () => {
    const known = { tokensIn: 10, tokensOut: 5, tokensInCached: 4 };
    const hit = { tokensIn: 0, tokensOut: 0 };
    expect(cachedOf(known, hit)).toBe(4);
    expect(cachedOf(hit)).toBe(0);
  });

  it("cached tokens count over the same pieces as the token sums", () => {
    const known = { tokensIn: 10, tokensOut: 5, tokensInCached: 4 };
    expect(cachedOf(known, null, { tokensIn: 10, tokensInCached: 9 })).toBe(4);
    expect(cachedOf(null, { tokensIn: 10, tokensInCached: 9 })).toBeNull();
  });

  it("speed is null when no time passed", () => {
    const pieces = [piece(0, "ok", 100, { stats: { tokensIn: 1, tokensOut: 2 } })];
    expect(figures(runOf(pieces, { phase: "done" }), 0, 0).speed).toBeNull();
  });

  it("characters during and after a run", () => {
    const pieces = Array.from({ length: 24 }, (_, i) => piece(i, i < 7 ? "ok" : "wait"));
    const f = figures(runOf(pieces), 50, 0);
    expect(f.charsDone).toBe(750);
    expect(f.charsTotal).toBe(2450);
    expect(figures(runOf(pieces, { phase: "done" }), 50, 0).charsDone).toBeNull();
  });

  it("time is the closed part plus the open part", () => {
    const run = runOf([piece(0, "wait")], { activeMs: 1000, startedAtMs: 5000 });
    expect(figures(run, 0, 7500).timeMs).toBe(3500);
  });

  it("time left only after the third finished piece", () => {
    const make = (done: number) =>
      runOf(
        Array.from({ length: 24 }, (_, i) => piece(i, i < done ? "ok" : "wait")),
        { activeMs: 3000, doneThisRun: done },
      );
    expect(figures(make(2), 0, 0).leftMs).toBeNull();
    expect(figures(make(3), 0, 0).leftMs).toBe(21000);
  });

  // MUTATION: the mean is taken from all finished pieces -> observed red
  it("a piece that is too long to send does not change the time left", () => {
    const pieces = [
      piece(0, "mark", 500_000, { why: "too-long" }),
      ...Array.from({ length: 103 }, (_, i) => piece(i + 1, i < 3 ? "ok" : "wait", 1000)),
    ];
    const run = runOf(pieces, { activeMs: 30_000, doneThisRun: 3 });
    expect(figures(run, 0, 0).leftMs).toBe(1_000_000);
  });

  // MUTATION: the mean times doneThisRun only -> observed red
  it("the time left of a loaded run counts the pieces of its earlier part", () => {
    const pieces = Array.from({ length: 100 }, (_, i) => piece(i, i < 63 ? "ok" : "wait", 1000));
    const run = runOf(pieces, { activeMs: 63_000, doneThisRun: 3 });
    expect(figures(run, 0, 0).leftMs).toBe(37_000);
  });

  // MUTATION: the mean times the number of sent pieces only -> observed red
  it("the time left counts the work that was done again", () => {
    const pieces = Array.from({ length: 10 }, (_, i) => piece(i, i < 4 ? "ok" : "wait"));
    const run = runOf(pieces, { activeMs: 8000, doneThisRun: 8 });
    expect(figures(run, 0, 0).leftMs).toBe(6000);
  });

  // MUTATION: a piece with a mark is not a sent piece -> observed red
  it("a sent piece with a mark counts in the rate", () => {
    const pieces = [
      piece(0, "mark", 100, { why: "fallback" }),
      piece(1, "mark", 100, { why: "refused" }),
      piece(2, "ok"),
      piece(3, "fail"),
      ...Array.from({ length: 8 }, (_, i) => piece(i + 4, "wait")),
    ];
    // One of the four ended before a load.
    const run = runOf(pieces, { activeMs: 4000, doneThisRun: 3 });
    expect(figures(run, 0, 0).leftMs).toBe(8000);
  });

  it("no time left when each sent piece waits again", () => {
    const pieces = [
      piece(0, "mark", 500_000, { why: "too-long" }),
      ...[1, 2, 3].map((i) => piece(i, "wait")),
    ];
    const run = runOf(pieces, { activeMs: 3000, doneThisRun: 3 });
    expect(figures(run, 0, 0).leftMs).toBeNull();
  });

  it("no time left outside a running phase", () => {
    const run = runOf(
      Array.from({ length: 24 }, (_, i) => piece(i, i < 3 ? "ok" : "wait")),
      { activeMs: 3000, doneThisRun: 3, phase: "stopped" },
    );
    expect(figures(run, 0, 0).leftMs).toBeNull();
  });
});

describe("repairsOf", () => {
  const reports = (repairs?: number) => ({ stats: { timeMs: 1, repairs } });

  // MUTATION: repairsOf does not look for a finished piece -> observed red
  it("is the sum of the finished pieces that report it", () => {
    const pieces = [
      piece(0, "ok", 100, reports(2)),
      piece(1, "cache", 100, reports()),
      piece(2, "mark", 100, reports(1)),
      // A new try keeps the figures of the older answer. That piece is not finished.
      piece(3, "run", 100, reports(5)),
      piece(4, "wait"),
    ];
    expect(repairsOf(pieces, true)).toBe(3);
  });

  // MUTATION: a run with no reported repairs gives 0 -> observed red
  it("is not reported when no finished piece reports it", () => {
    expect(repairsOf([piece(0, "ok", 100, reports()), piece(1, "fail")], true)).toBeNull();
    // A run without statistics headers.
    expect(repairsOf([piece(0, "ok"), piece(1, "ok")], true)).toBeNull();
    expect(repairsOf([piece(0, "run", 100, reports(1)), piece(1, "wait")], true)).toBeNull();
  });

  // MUTATION: repairsOf does not look at `started` -> observed red
  it("is 0 only before the start", () => {
    expect(repairsOf([piece(0, "wait"), piece(1, "wait")], false)).toBe(0);
  });
});

describe("cacheOf", () => {
  const named = (cache: "hit" | "miss") => ({ stats: { timeMs: 1, cache } });

  // MUTATION: cacheOf counts only the answers with `X-Translate-Cache: hit` -> observed red
  it("counts the finished pieces from the cache when an answer names a cache state", () => {
    const pieces = [
      piece(0, "cache", 100, named("hit")),
      piece(1, "ok", 100, named("miss")),
      piece(2, "cache", 100, named("hit")),
      // A new try keeps the figures of the older answer. That piece is not finished.
      piece(3, "run", 100, named("hit")),
      piece(4, "wait"),
    ];
    expect(cacheOf(pieces, true)).toBe(2);
    expect(cacheOf([piece(0, "ok", 100, named("miss")), piece(1, "fail")], true)).toBe(0);
    // An opened entry of an older page can have the state with no statistics.
    expect(cacheOf([piece(0, "cache"), piece(1, "ok")], true)).toBe(1);
  });

  // MUTATION: a run with no cache state gives 0 -> observed red
  it("is not reported when no finished piece names a cache state", () => {
    // LTBridge alone: statistics without `X-Translate-Cache`.
    expect(cacheOf([piece(0, "ok", 100, { stats: { timeMs: 1 } }), piece(1, "mark")], true)).toBe(
      null,
    );
    // A run without statistics headers.
    expect(cacheOf([piece(0, "ok"), piece(1, "ok")], true)).toBeNull();
    expect(cacheOf([piece(0, "run", 100, named("miss")), piece(1, "wait")], true)).toBeNull();
  });

  // MUTATION: cacheOf does not look at `started` -> observed red
  it("is 0 only before the start", () => {
    expect(cacheOf([piece(0, "wait"), piece(1, "wait")], false)).toBe(0);
  });
});

describe("plates", () => {
  const list = (n: number) => Array.from({ length: n }, (_, i) => piece(i, "ok"));

  it("one plate for each piece up to 120", () => {
    const plates = groupPlates(list(120));
    expect(plates).toHaveLength(120);
    expect(plates[5]).toMatchObject({ from: 5, to: 5 });
  });

  it("121 pieces give 61 plates", () => {
    expect(groupPlates(list(121))).toHaveLength(61);
  });

  it("1000 pieces give at most 120 plates and no gap", () => {
    const plates = groupPlates(list(1000));
    expect(plates.length).toBeLessThanOrEqual(120);
    expect(plates[0]?.from).toBe(0);
    expect(plates.at(-1)?.to).toBe(999);
    plates.slice(1).forEach((plate, i) => {
      expect(plate.from).toBe((plates[i]?.to ?? -2) + 1);
    });
  });

  it("a group shows the worst state and its share", () => {
    const plates = groupPlates([piece(0, "ok"), piece(1, "mark"), piece(2, "wait")], 1);
    expect(plates).toHaveLength(1);
    expect(plates[0]).toMatchObject({ status: "mark", chars: 300 });
    expect(plates[0]?.share).toBeCloseTo(2 / 3);
  });

  // MUTATION: two neighbours of the order change places -> observed red (each pair)
  it.each<[PieceStatus, PieceStatus]>([
    ["fail", "mark"],
    ["mark", "run"],
    ["run", "wait"],
    ["wait", "cache"],
    ["cache", "ok"],
  ])("%s is worse than %s", (worse, better) => {
    expect(groupPlates([piece(0, better), piece(1, worse)], 1)[0]?.status).toBe(worse);
    expect(groupPlates([piece(0, worse), piece(1, better)], 1)[0]?.status).toBe(worse);
  });

  // MUTATION: percent divides before it multiplies -> observed red
  it("percent has no rounding error", () => {
    for (let done = 0; done <= 100; done++) {
      expect(percent(runOf([piece(0, "ok", done), piece(1, "wait", 100 - done)]))).toBe(done);
    }
  });

  it("percent is whole and by characters", () => {
    const pieces = [piece(0, "ok", 100), piece(1, "wait", 200)];
    expect(percent(runOf(pieces))).toBe(33);
    expect(percent(runOf([]))).toBe(0);
  });

  // MUTATION: maxPlatesFor gives MAX_PLATES for each width -> observed red
  it("a narrow deck has fewer plates, each at least 4 px wide with a 2 px gap", () => {
    expect(maxPlatesFor(0)).toBe(MAX_PLATES);
    expect(maxPlatesFor(1268)).toBe(MAX_PLATES);
    // 331 px: 55 plates of 4 px and 54 gaps of 2 px are 328 px.
    expect(maxPlatesFor(331)).toBe(55);
    expect(maxPlatesFor(3)).toBe(1);
    for (const width of [10, 100, 331, 500, 719, 720]) {
      const count = maxPlatesFor(width);
      expect(count * 4 + (count - 1) * 2).toBeLessThanOrEqual(width);
    }
    expect(groupPlates(list(120), maxPlatesFor(331)).length).toBeLessThanOrEqual(55);
  });

  // MUTATION: pieceOfPlate gives the first piece of the plate -> observed red
  it("a plate selects its first piece with no answer, else its first marked one", () => {
    const pieces = [
      piece(0, "ok"),
      piece(1, "mark"),
      piece(2, "fail"),
      piece(3, "mark"),
      piece(4, "run"),
      piece(5, "ok"),
    ];
    const [first, second] = groupPlates(pieces, 2);
    if (!first || !second) throw new Error("two plates");
    expect(pieceOfPlate(pieces, first)).toBe(2);
    expect(pieceOfPlate(pieces, second)).toBe(3);
    const good = [piece(0, "ok"), piece(1, "run"), piece(2, "wait")];
    const [only] = groupPlates(good, 1);
    if (!only) throw new Error("one plate");
    expect(pieceOfPlate(good, only)).toBe(0);
  });
});

describe("spokenStep", () => {
  it("gives the highest multiple of 10 passed", () => {
    expect(spokenStep(8, 12)).toBe(10);
    expect(spokenStep(12, 19)).toBeNull();
    expect(spokenStep(19, 41)).toBe(40);
    expect(spokenStep(95, 100)).toBe(100);
  });
});

describe("speed memory", () => {
  it("the estimate needs a saved speed", () => {
    const kv = memory();
    expect(estimateMs(kv, "m", 60000)).toBeNull();
    saveSpeed(kv, "m", 500);
    expect(estimateMs(kv, "m", 60000)).toBe(120000);
    expect(estimateMs(kv, "other", 60000)).toBeNull();
    expect(estimateMs(null, "m", 5)).toBeNull();
  });

  // MUTATION: the catch of saveSpeed replaced by finally -> observed red
  it("a throwing or broken store gives no estimate and no error", () => {
    const bad: Kv = {
      getItem: () => {
        throw new Error("x");
      },
      setItem: () => {
        throw new Error("x");
      },
    };
    expect(() => saveSpeed(bad, "m", 5)).not.toThrow();
    expect(estimateMs(bad, "m", 5)).toBeNull();
    const junk: Kv = { getItem: () => "{not json", setItem: () => {} };
    expect(estimateMs(junk, "m", 5)).toBeNull();
    saveSpeed(junk, "m", 5);
  });

  it("ignores a speed that is not a positive number", () => {
    const kv = memory();
    saveSpeed(kv, "m", 0);
    saveSpeed(kv, "m", Number.NaN);
    expect(estimateMs(kv, "m", 100)).toBeNull();
  });
});

describe("formats", () => {
  it("formats numbers, clocks and spans", () => {
    expect(fmtNumber(153202)).toBe("153,202");
    expect(fmtClock(124000)).toBe("2:04");
    expect(fmtAbout(120000)).toBe("about 2 min");
    expect(fmtAbout(40000)).toBe("about 40 s");
  });

  it("a short time has tenths, and is never 0", () => {
    expect([0, 99, 100, 5000, 61_000].map(fmtTime)).toEqual([
      "under 0.1 s",
      "under 0.1 s",
      "0.1 s",
      "5.0 s",
      "1:01",
    ]);
  });

  // MUTATION: fmtNumber without the rounding -> observed red
  it("a number is whole", () => {
    expect(fmtNumber(99.6)).toBe("100");
    expect(fmtNumber(1234.4)).toBe("1,234");
  });

  // MUTATION: without the "+ 0" -> observed red
  it("a number is never -0", () => {
    expect(fmtNumber(-0)).toBe("0");
    expect(fmtNumber(-0.4)).toBe("0");
  });

  // MUTATION: one decimal only below 9 -> observed red
  it.each([
    [0, "under 0.1"],
    [0.0999, "under 0.1"],
    [0.1, "0.1"],
    [0.96, "1.0"],
    [9.94, "9.9"],
    [9.96, "10"],
    [10.4, "10"],
    [1234.5, "1,235"],
  ])("a speed is never 0: %d -> %s", (speed, shown) => {
    expect(fmtSpeed(speed)).toBe(shown);
  });

  // MUTATION: 1 KB is 1,024 bytes -> observed red
  it.each([
    [0, "0 bytes"],
    [1, "1 byte"],
    [999, "999 bytes"],
    [1000, "1 KB"],
    [151_400, "151 KB"],
    [999_499, "999 KB"],
    [999_500, "1.0 MB"],
    [4_960_000, "5.0 MB"],
    [12_300_000, "12 MB"],
  ])("a file of %d bytes is %s", (bytes, shown) => {
    expect(fmtBytes(bytes)).toBe(shown);
  });

  // MUTATION: the least time is 0 s -> observed red
  it("a span is at least 1 s", () => {
    expect(fmtAbout(0)).toBe("about 1 s");
    expect(fmtAbout(400)).toBe("about 1 s");
    expect(fmtAbout(1400)).toBe("about 1 s");
  });
});

describe("costOf", () => {
  const priced = (i: number, cost: number, more: Partial<Stats> = {}) =>
    piece(i, "ok", 100, {
      stats: { cost, costCurrency: "USD", costSource: "config", costDate: "2026-09-10", ...more },
    });
  const hit = (i: number) => piece(i, "cache", 100, { stats: { cost: 0 } });

  // MUTATION: costOf adds the cost of a piece with an answer and no cost as 0 -> observed red
  it("not reported when one answered piece has no cost", () => {
    expect(costOf([priced(0, 5), piece(1, "ok", 100, { stats: {} })])).toBeNull();
    expect(costOf([piece(0, "wait")])).toBeNull();
    expect(costOf([])).toBeNull();
  });

  // MUTATION: costOf skips a failed or refused piece -> observed red
  it("not reported when a piece failed or was refused", () => {
    expect(costOf([priced(0, 5), piece(1, "fail")])).toBeNull();
    expect(costOf([priced(0, 5), piece(1, "mark", 100, { why: "refused" })])).toBeNull();
    expect(costOf([priced(0, 5), piece(1, "wait")])).toMatchObject({ nano: 5n });
  });

  it("adds the answered pieces exactly", () => {
    const pieces = [priced(0, 999_999_999_999_999), priced(1, 1), hit(2), piece(3, "wait")];
    expect(costOf(pieces)).toEqual({
      nano: 1_000_000_000_000_000n,
      currency: "USD",
      date: "2026-09-10",
    });
  });

  // MUTATION: the currency of the first piece is taken without a check -> observed red
  it("two currencies are not reported; a hit does not count for the currency", () => {
    expect(costOf([priced(0, 5), priced(1, 5, { costCurrency: "EUR" })])).toBeNull();
    expect(costOf([priced(0, 5), hit(1)])).toMatchObject({ nano: 5n, currency: "USD" });
  });

  it("all hits are 0 with no currency, and the date of the price", () => {
    const price = { ...PRICE_OF_SERVER };
    expect(costOf([hit(0), hit(1)])).toEqual({ nano: 0n, currency: null, date: null });
    expect(costOf([hit(0)], price)).toEqual({ nano: 0n, currency: null, date: "2026-09-10" });
    expect(costOf([hit(0)], { ...price, effective: null })?.date).toBeNull();
  });

  it("pieces with two dates show no date", () => {
    const pieces = [priced(0, 5), priced(1, 5, { costDate: "2026-10-01" })];
    expect(costOf(pieces)).toEqual({ nano: 10n, currency: "USD", date: null });
  });

  it("fmtCost is exact", () => {
    expect(fmtCost(365_778n)).toBe("0.000365778");
    expect(fmtCost(1_500_000_000n)).toBe("1.5");
    expect(fmtCost(0n)).toBe("0");
    expect(fmtCost(999_999_999_999_999n)).toBe("999,999.999999999");
  });
});
