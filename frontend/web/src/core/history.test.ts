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
    await h.clear();
    expect(await h.list()).toEqual([]);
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
