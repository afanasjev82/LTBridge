import { describe, expect, it } from "vitest";
import { createHistory, type HistoryBackend, type HistoryEntry, titleOf } from "./history";
import type { SavedRun } from "./runner";

function memoryBackend(opts: { failPut?: (e: HistoryEntry) => boolean } = {}): HistoryBackend & {
  rows: Map<string, HistoryEntry>;
} {
  const rows = new Map<string, HistoryEntry>();
  return {
    rows,
    async all() {
      return [...rows.values()];
    },
    async put(e) {
      if (opts.failPut?.(e)) throw new Error("full");
      rows.set(e.id, structuredClone(e));
    },
    async remove(id) {
      rows.delete(id);
    },
    async clear() {
      rows.clear();
    },
  };
}

function memoryKv(): { getItem(k: string): string | null; setItem(k: string, v: string): void } {
  const m = new Map<string, string>();
  return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => void m.set(k, v) };
}

function run(text: string): SavedRun {
  return {
    input: { text } as unknown as SavedRun["input"],
    pieces: [],
    activeMs: 1,
  };
}

function entry(id: string, savedMs: number, text = "hello"): HistoryEntry {
  return {
    id,
    savedMs,
    title: "T",
    source: "en",
    target: "de",
    format: "text",
    fileName: null,
    fileBom: false,
    eol: null,
    model: null,
    translated: 1,
    total: 1,
    chars: text.length,
    timeMs: 10,
    tokensIn: null,
    tokensOut: null,
    run: run(text),
    slim: false,
  };
}

const refuses = () => Promise.reject(new Error("refused"));

describe("history", () => {
  // MUTATION: the clean-up keeps max + 5 entries -> observed red
  it("newest first and at most 30", async () => {
    const h = createHistory(memoryBackend(), memoryKv());
    for (let i = 0; i < 31; i++) expect(await h.save(entry(`e${i}`, 1000 + i))).toBe("saved");
    const list = await h.list();
    expect(list).toHaveLength(30);
    expect(list.some((e) => e.id === "e0")).toBe(false);
    expect(list[0]?.savedMs).toBe(1030);
    expect(list.map((e) => e.savedMs)).toEqual(
      [...list.map((e) => e.savedMs)].sort((a, b) => b - a),
    );
  });

  // MUTATION: an update with the switch off returns "off" -> observed red
  it("the switch stops new entries but not updates", async () => {
    const backend = memoryBackend();
    const h = createHistory(backend, memoryKv());
    expect(h.keep()).toBe(true);
    await h.save(entry("a", 1));
    h.setKeep(false);
    expect(h.keep()).toBe(false);
    expect(await h.save(entry("b", 2))).toBe("off");
    expect(backend.rows.has("b")).toBe(false);
    expect(await h.save({ ...entry("a", 3), translated: 5 })).toBe("saved");
    expect(backend.rows.get("a")?.translated).toBe(5);
  });

  it("the switch is kept in the key value store", () => {
    const kv = memoryKv();
    createHistory(memoryBackend(), kv).setKeep(false);
    expect(kv.getItem("ltbridge.keep.v1")).not.toBeNull();
    expect(createHistory(memoryBackend(), kv).keep()).toBe(false);
  });

  const throws = () => {
    throw new Error("refused");
  };
  // MUTATION: a failed write does not set unsaved -> observed red (the two rows with a failed write)
  // MUTATION: setKeep does not set memoryKeep -> observed red (all rows)
  it.each([
    ["the write fails, the store is empty", { getItem: () => null, setItem: throws }],
    ["the write fails, the store has the old value", { getItem: () => "1", setItem: throws }],
    ["the read fails", { getItem: throws, setItem: () => {} }],
    ["the read and the write fail", { getItem: throws, setItem: throws }],
    ["there is no key value store", null],
  ])("the switch can be turned off and on when %s", async (_name, kv) => {
    const backend = memoryBackend();
    const h = createHistory(backend, kv);
    expect(h.keep()).toBe(true);
    h.setKeep(false);
    expect(h.keep()).toBe(false);
    expect(await h.save(entry("a", 1))).toBe("off");
    expect(backend.rows.size).toBe(0);
    h.setKeep(true);
    expect(h.keep()).toBe(true);
    expect(await h.save(entry("a", 1))).toBe("saved");
  });

  // MUTATION: a good write does not clear unsaved -> observed red
  it("after a good write the store decides again", () => {
    const kv = memoryKv();
    let full = true;
    const h = createHistory(memoryBackend(), {
      getItem: kv.getItem,
      setItem: (k, v) => (full ? throws() : kv.setItem(k, v)),
    });
    h.setKeep(false);
    full = false;
    h.setKeep(false);
    expect(createHistory(memoryBackend(), kv).keep()).toBe(false);
    // Another tab turns the switch on.
    createHistory(memoryBackend(), kv).setKeep(true);
    expect(h.keep()).toBe(true);
  });

  // MUTATION: the size check is removed (tooBig = false) -> observed red
  it("an entry above 5 MB keeps only the title and the figures", async () => {
    const backend = memoryBackend();
    const h = createHistory(backend, memoryKv());
    const big = entry("big", 1, "x".repeat(6_000_000));
    expect(await h.save(big)).toBe("slim");
    const stored = backend.rows.get("big");
    expect(stored?.run).toBeNull();
    expect(stored?.slim).toBe(true);
    expect(stored?.title).toBe("T");
    expect(stored?.chars).toBe(6_000_000);
  });

  it("a full store gives a slim entry", async () => {
    const backend = memoryBackend({ failPut: (e) => e.run !== null });
    const h = createHistory(backend, memoryKv());
    expect(await h.save(entry("a", 1))).toBe("slim");
    expect(backend.rows.get("a")?.slim).toBe(true);
  });

  // A full store can refuse an update of a run. The older full entry is the only copy outside the
  // page, so it stays, and the page says that the update was not kept.
  // MUTATION: a failed full put always writes the slim form -> observed red
  it("a failed update keeps the older full entry", async () => {
    let full = false;
    const backend = memoryBackend({ failPut: (e) => full && e.run !== null });
    const h = createHistory(backend, memoryKv());
    expect(await h.save(entry("a", 1, "first"))).toBe("saved");
    full = true;
    expect(await h.save(entry("a", 2, "second"))).toBe("failed");
    expect(backend.rows.get("a")).toEqual(entry("a", 1, "first"));
  });

  // MUTATION: the slim form also when the store cannot be read -> observed red
  it("a failed update fails when the store cannot be read", async () => {
    const backend = memoryBackend({ failPut: (e) => e.run !== null && e.savedMs > 1 });
    const h = createHistory({ ...backend, all: refuses }, memoryKv());
    expect(await h.save(entry("a", 1, "first"))).toBe("saved");
    expect(await h.save(entry("a", 2, "second"))).toBe("failed");
    expect(backend.rows.get("a")).toEqual(entry("a", 1, "first"));
  });

  // MUTATION: each row of the id counts as a full row -> observed red
  it("a failed update of a slim entry gives a slim entry again", async () => {
    const backend = memoryBackend({ failPut: (e) => e.run !== null });
    const h = createHistory(backend, memoryKv());
    expect(await h.save(entry("a", 1))).toBe("slim");
    expect(await h.save(entry("a", 2))).toBe("slim");
    expect(backend.rows.get("a")).toMatchObject({ savedMs: 2, slim: true, run: null });
  });

  // MUTATION: an entry above the limit also looks for a full row -> observed red
  it("an entry above the limit is slim, also over a full entry", async () => {
    const backend = memoryBackend();
    const h = createHistory(backend, memoryKv(), { maxBytes: 2000 });
    expect(await h.save(entry("a", 1))).toBe("saved");
    expect(await h.save(entry("a", 2, "x".repeat(3000)))).toBe("slim");
    expect(backend.rows.get("a")).toMatchObject({ savedMs: 2, slim: true, run: null });
  });

  it("a store that always throws gives failed and no exception", async () => {
    const backend = memoryBackend({ failPut: () => true });
    const h = createHistory(backend, memoryKv());
    expect(await h.save(entry("a", 1))).toBe("failed");
    expect(backend.rows.size).toBe(0);
  });

  it("no backend", async () => {
    const h = createHistory(null, memoryKv());
    expect(h.available).toBe(false);
    expect(await h.list()).toEqual([]);
    expect(await h.save(entry("a", 1))).toBe("failed");
    await h.clear();
  });

  it("clear removes all", async () => {
    const h = createHistory(memoryBackend(), memoryKv());
    await h.save(entry("a", 1));
    await h.save(entry("b", 2));
    expect(await h.clear()).toBe(true);
    expect(await h.list()).toEqual([]);
  });

  // MUTATION: a refused clear gives true -> observed red
  it("clear says when the browser refused", async () => {
    const h = createHistory({ ...memoryBackend(), clear: refuses }, memoryKv());
    await h.save(entry("a", 1));
    expect(await h.clear()).toBe(false);
    expect(await h.list()).toHaveLength(1);
  });

  it("the list is empty when the browser refuses to read", async () => {
    const h = createHistory({ ...memoryBackend(), all: refuses }, memoryKv());
    expect(await h.list()).toEqual([]);
  });

  // MUTATION: read gives the empty list when the browser refuses -> observed red
  it("read says when the browser refuses to read", async () => {
    expect(await createHistory({ ...memoryBackend(), all: refuses }, memoryKv()).read()).toBeNull();
    expect(await createHistory(null, memoryKv()).read()).toEqual([]);
    const h = createHistory(memoryBackend(), memoryKv());
    await h.save(entry("a", 1));
    await h.save(entry("b", 2));
    expect((await h.read())?.map((e) => e.id)).toEqual(["b", "a"]);
  });

  // MUTATION: a failed read gives "off" -> observed red
  it("with the switch off, a save fails when the page cannot look for the entry", async () => {
    const backend = memoryBackend();
    const h = createHistory({ ...backend, all: refuses }, memoryKv());
    h.setKeep(false);
    expect(await h.save(entry("a", 1))).toBe("failed");
    expect(backend.rows.size).toBe(0);
  });

  it("the list is sorted by the time, not by the order of the saves", async () => {
    const h = createHistory(memoryBackend(), memoryKv());
    for (const at of [2, 5, 1, 4, 3]) await h.save(entry(`e${at}`, at));
    expect((await h.list()).map((e) => e.savedMs)).toEqual([5, 4, 3, 2, 1]);
  });

  // MUTATION: the clean-up can remove each entry -> observed red
  it("the clean-up never removes the entry of this save", async () => {
    const h = createHistory(memoryBackend(), memoryKv(), { max: 2 });
    await h.save(entry("a", 10));
    await h.save(entry("b", 11));
    // The clock of the computer went back.
    expect(await h.save(entry("c", 1))).toBe("saved");
    expect((await h.list()).map((e) => e.id)).toEqual(["b", "c"]);
  });

  // MUTATION: the page is asked before the entry is stored -> observed red
  it("the clean-up also leaves the entry that the page names", async () => {
    const h = createHistory(memoryBackend(), memoryKv(), { max: 3 });
    for (const [at, id] of ["a", "b", "c"].entries()) await h.save(entry(id, at));
    let spared: string | null = null;
    const saved = h.save(entry("d", 10), () => spared);
    // The page can choose it while the save runs.
    spared = "a";
    expect(await saved).toBe("saved");
    expect((await h.list()).map((e) => e.id)).toEqual(["d", "c", "a"]);
    await h.save(entry("e", 11), () => null);
    expect((await h.list()).map((e) => e.id)).toEqual(["e", "d", "c"]);
  });

  // MUTATION: the limit counts UTF-16 units -> observed red
  it("the limit counts UTF-8 bytes", async () => {
    const size = JSON.stringify(entry("a", 1, "")).length;
    const save = (text: string, maxBytes: number) =>
      createHistory(memoryBackend(), null, { maxBytes }).save({ ...entry("a", 1, text), chars: 0 });
    expect(await save("x".repeat(100), size + 100)).toBe("saved");
    expect(await save("x".repeat(101), size + 100)).toBe("slim");
    const cyrillic = "\u0436".repeat(100);
    expect(await save(cyrillic, size + 199)).toBe("slim");
    expect(await save(cyrillic, size + 200)).toBe("saved");
  });

  it("the limits can be set", async () => {
    const h = createHistory(memoryBackend(), null, { max: 2 });
    for (let i = 0; i < 4; i++) await h.save(entry(`e${i}`, i));
    expect((await h.list()).map((e) => e.id)).toEqual(["e3", "e2"]);
  });
});

describe("titleOf", () => {
  it("takes the first line with a letter", () => {
    expect(titleOf("\n\n  12 %\nHello world\n", null)).toBe("Hello world");
  });
  it("cuts at 60 code points", () => {
    expect(Array.from(titleOf("a".repeat(200), null))).toHaveLength(60);
    expect(Array.from(titleOf("😀a".repeat(100), null))).toHaveLength(60);
  });
  it("has a fallback", () => {
    expect(titleOf("", null)).toBe("Untitled");
    expect(titleOf("12 34", null)).toBe("Untitled");
  });
  it("prefers the file name", () => {
    expect(titleOf("x", "a.txt")).toBe("a.txt");
  });
});
