// The IndexedDB backend of the history. No unit test: the browser tests cover it.

import type { HistoryBackend, HistoryEntry } from "../core/history";

const STORE = "recent";

function wait<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function done(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error ?? new Error("aborted"));
  });
}

export async function openIdbBackend(): Promise<HistoryBackend | null> {
  if (typeof indexedDB === "undefined") return null;
  let db: IDBDatabase;
  try {
    const req = indexedDB.open("ltbridge", 1);
    req.onupgradeneeded = () => {
      req.result.createObjectStore(STORE, { keyPath: "id" });
    };
    db = await wait(req);
  } catch {
    return null;
  }
  const write = async (fn: (s: IDBObjectStore) => void): Promise<void> => {
    const tx = db.transaction(STORE, "readwrite");
    const finished = done(tx);
    fn(tx.objectStore(STORE));
    await finished;
  };
  return {
    async all() {
      const tx = db.transaction(STORE, "readonly");
      return (await wait(tx.objectStore(STORE).getAll())) as HistoryEntry[];
    },
    put: (e) => write((s) => void s.put(e)),
    remove: (id) => write((s) => void s.delete(id)),
    clear: () => write((s) => void s.clear()),
  };
}
