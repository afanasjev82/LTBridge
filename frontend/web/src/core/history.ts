// The list of recent translations. The storage is a backend that the page gives in.

import type { Kv } from "./figures";
import type { Eol } from "./join";
import type { SavedRun } from "./runner";
import { utf8Bytes } from "./text";
import type { Format } from "./types";

export type HistoryEntry = {
  id: string;
  savedMs: number;
  title: string;
  source: string;
  target: string;
  format: Format;
  fileName: string | null;
  fileBom: boolean;
  /** The line ends of the file, null without a file. */
  eol: Eol | null;
  model: string | null;
  translated: number;
  total: number;
  chars: number;
  timeMs: number;
  tokensIn: number | null;
  tokensOut: number | null;
  run: SavedRun | null;
  slim: boolean;
};

export type HistoryBackend = {
  all(): Promise<HistoryEntry[]>;
  put(e: HistoryEntry): Promise<void>;
  remove(id: string): Promise<void>;
  clear(): Promise<void>;
};

export type SaveResult = "saved" | "slim" | "off" | "failed";

const KEEP_KEY = "ltbridge.keep.v1";

export function createHistory(
  backend: HistoryBackend | null,
  kv: Kv | null,
  options: { max?: number; maxBytes?: number } = {},
): {
  available: boolean;
  list(): Promise<HistoryEntry[]>;
  /** The same as `list`, but null when the browser refused to read. */
  read(): Promise<HistoryEntry[] | null>;
  /**
   * `spared` gives the id of one more entry that the limit does not remove. It is called after the
   * entry is stored, because the page can choose another entry while the save runs.
   * `slim` is for an entry above the size limit, or for one that the store refused and that has no
   * full entry yet. A refused update of a full entry gives `failed` and keeps the older entry.
   */
  save(e: HistoryEntry, spared?: () => string | null): Promise<SaveResult>;
  /** False when the browser refused: the entries are then still there. */
  clear(): Promise<boolean>;
  keep(): boolean;
  setKeep(on: boolean): void;
} {
  const max = options.max ?? 30;
  const maxBytes = options.maxBytes ?? 5_000_000;
  // The last choice on this page, and whether the store refused it.
  let memoryKeep = true;
  let unsaved = false;

  async function read(): Promise<HistoryEntry[] | null> {
    if (!backend) return [];
    try {
      const rows = await backend.all();
      return [...rows].sort((a, b) => b.savedMs - a.savedMs);
    } catch {
      return null;
    }
  }

  const list = async () => (await read()) ?? [];

  function keep(): boolean {
    // A refused write leaves an old value in the store: the choice of the user wins.
    if (!kv || unsaved) return memoryKeep;
    try {
      return kv.getItem(KEEP_KEY) !== "0";
    } catch {
      return memoryKeep;
    }
  }

  function setKeep(on: boolean): void {
    memoryKeep = on;
    try {
      kv?.setItem(KEEP_KEY, on ? "1" : "0");
      unsaved = false;
    } catch {
      // The value stays in memory for this page.
      unsaved = true;
    }
  }

  /** Removes the oldest entries above the limit, but never `saved` or `spared`, also old ones. */
  async function prune(saved: string, spared: () => string | null): Promise<void> {
    if (!backend) return;
    try {
      const rows = await list();
      const safe = [saved, spared()];
      const others = rows.filter((row) => !safe.includes(row.id));
      const room = max - (rows.length - others.length);
      for (const old of others.slice(Math.max(0, room))) await backend.remove(old.id);
    } catch {
      // A failed clean-up must not fail the save.
    }
  }

  async function save(
    e: HistoryEntry,
    spared: () => string | null = () => null,
  ): Promise<SaveResult> {
    if (!backend) return "failed";
    if (!keep()) {
      try {
        const rows = await backend.all();
        if (!rows.some((row) => row.id === e.id)) return "off";
      } catch {
        return "failed";
      }
    }
    const tooBig = utf8Bytes(JSON.stringify(e)) > maxBytes;
    if (!tooBig) {
      try {
        await backend.put(e);
        await prune(e.id, spared);
        return "saved";
      } catch {
        // The slim form must not take the place of a full entry: that is the only copy of an
        // older state of the run. When the store cannot be read, it can hold one.
        try {
          const rows = await backend.all();
          if (rows.some((row) => row.id === e.id && !row.slim)) return "failed";
        } catch {
          return "failed";
        }
      }
    }
    try {
      await backend.put({ ...e, run: null, slim: true });
      await prune(e.id, spared);
      return "slim";
    } catch {
      return "failed";
    }
  }

  async function clear(): Promise<boolean> {
    try {
      await backend?.clear();
      return true;
    } catch {
      return false;
    }
  }

  return { available: backend !== null, list, read, save, clear, keep, setKeep };
}

export function titleOf(text: string, fileName: string | null): string {
  if (fileName) return fileName;
  for (const line of text.split(/\r\n|\r|\n/)) {
    if (/\p{L}/u.test(line)) return Array.from(line.trim()).slice(0, 60).join("");
  }
  return "Untitled";
}
