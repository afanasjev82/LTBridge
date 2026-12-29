// Connects the rules of src/core with the state of the page. It holds the text of the user, so the
// text is never in the state of React.
import { type ApiError, backoffMs, createApi, type FetchLike, type Result } from "../core/api";
import { estimateMs, figures, type Kv, saveSpeed } from "../core/figures";
import {
  badCharacters,
  declaredEncoding,
  decodeAs,
  downloadBom,
  encodeDownload,
  type FileKind,
  formatOf,
  kindOf,
  previewLines,
  sniff,
  typeRefusal,
} from "../core/files";
import { createHistory, type HistoryBackend, type HistoryEntry, titleOf } from "../core/history";
import { detectEol, type Eol, joinResult, resultName } from "../core/join";
import {
  createPlanner,
  NEEDS_KEY,
  NO_ANSWER,
  NO_FIT,
  type PlannerState,
  type Timers,
} from "../core/planner";
import {
  capsFrom,
  chooseWay,
  effectiveParallel,
  SHORT_BYTES,
  sizeRefusal,
  sourceFor,
  type Way,
} from "../core/route";
import {
  counts,
  createRunner,
  type Piece,
  piecesOf,
  type RunInput,
  type RunState,
} from "../core/runner";
import { countChars, utf8Bytes, wellFormed } from "../core/text";
import type {
  Detected,
  Format,
  Language,
  Plan,
  PlanPiece,
  ServerCaps,
  TranslateRequest,
} from "../core/types";
import { createStore } from "./store";

export type Boot =
  | { kind: "loading" }
  | { kind: "busy" }
  | { kind: "down"; cause: string }
  | { kind: "ready" };

export type FileInfo = {
  name: string;
  kind: FileKind;
  bytes: number;
  encoding: string;
  hadBom: boolean;
  declared: string | null;
  eol: Eol;
};

/** The question for the encoding. `preview` and `bad` are those of `encoding`, the choice of now. */
export type Ask = {
  name: string;
  choices: string[];
  encoding: string;
  preview: string;
  /** How many characters do not fit. */
  bad: number;
};

export type AppState = {
  boot: Boot;
  caps: ServerCaps | null;
  languages: Language[];
  parallel: number;
  source: string;
  target: string;
  format: Format;
  view: "writing" | "pieces";
  chars: number;
  bytes: number;
  file: FileInfo | null;
  ask: Ask | null;
  plan: PlannerState;
  planPieces: PlanPiece[] | null;
  /** The pieces of a ready plan that wait for the start. A run has its own. */
  planned: Piece[] | null;
  copiedChars: number;
  kept: { attributes: number; scripts: number };
  detected: Detected | null;
  run: RunState | null;
  way: Way | null;
  selected: number | null;
  notice: string | null;
  /** The text of the toast. Each new toast has a new `toastId`, also with the same text. */
  toast: string | null;
  toastId: number;
  /** A short confirmation closes by itself. Each other toast stays until the user closes it. */
  toastShort: boolean;
  /** The toast has the button "Undo". */
  canUndo: boolean;
  /** Something that the user asked for waits for the key. A plan while the user types does not. */
  keyNeeded: boolean;
  /** The last 403 came with a key, so the server did not accept that key. */
  keyRefused: boolean;
  keySaved: boolean;
  estimateMs: number | null;
  entryId: string | null;
  /** A translate waits for its plan. */
  preparing: boolean;
  /** The store has the text and all pieces of now, so the page can close with no loss. */
  saved: boolean;
  history: HistoryEntry[];
  /** "Undo clear" can put back the text of the last clear, see `clearText`. */
  canUndoClear: boolean;
  /** The last offer of "Undo clear" ended because its time was over, not by an action. */
  undoClearTimedOut: boolean;
  /** The browser refused to read the list. */
  historyFailed: boolean;
  historyAvailable: boolean;
  keep: boolean;
};

/** What the button "Undo" puts back: the text and the state of a result that a change dropped. */
type Dropped = { text: string; state: Partial<AppState> & { run: RunState } };

/**
 * What "Undo clear" puts back. `result` is the result that the clear dropped, with the text and the
 * rest of its state. `stop` ends the timer of the offer.
 */
type Cleared = Pick<AppState, "source" | "target" | "format" | "file" | "view" | "detected"> & {
  text: string;
  result: Dropped | null;
  stop: AbortController;
};

/** How long "Undo clear" is offered after a clear. */
export const UNDO_CLEAR_MS = 30_000;

/** A short confirmation, or a message that stays until the user closes it. */
export type Tone = "short" | "lasting";

export type Deps = {
  fetchFn: FetchLike;
  timers: Timers;
  kv: Kv | null;
  backend: HistoryBackend | null;
  protocol: string | undefined;
  newId(): string;
};

/**
 * Gives the controller the text that the user typed and that it does not have yet (the draft). An
 * open calls it after each wait and before the new text takes the place of the old one. Then a text
 * that was typed during the wait is not lost: it is a change, so nothing opens.
 */
export type Flush = () => void;

const KEY = "ltbridge.key.v1";
const LANGS = "ltbridge.langs.v1";
const MIN_OK_FOR_SPEED = 3;

const TOO_LARGE_TO_KEEP =
  "This translation is too large to keep. Only its title and figures are kept.";
const ONLY_FIGURES = "Only the title and the figures of this translation were kept.";
const NOT_KEPT = "This translation could not be kept.";
const NOT_DELETED = "The recent translations could not be deleted.";
const TEXT_KEPT = "The text that was on the page is now in Recent.";
const NOT_OPENED =
  "Nothing was opened: the text on the page is not kept and would be lost. Delete it first.";
const STOPPED = `${NOT_OPENED} The translation was stopped. Click Continue.`;
const FILE_CHANGED = "The file did not open, because the text changed. Open it again.";
const ENTRY_CHANGED = "The translation did not open, because the text changed. Open it again.";
const NOT_READ = "The browser could not read this file.";
const NO_TEXT = "This file has no text.";
const FILE_DROPPED = "The line ends of the file are not kept after an edit.";
const NO_PIECES = "This server cannot continue a text in pieces.";
const IN_RECENT = "The older translation is in Recent.";
const REMOVED = "The translation was removed.";
const SWAPPED = "The translation is now the source text";
/** The end of a failure toast that takes the place of the toast with "Undo". */
const UNDO_OLDER = "Undo puts back the older translation.";

/**
 * The state without a plan and without a run. `keyNeeded` is also false: the page opens its key
 * window when it becomes true, so each new 403 must find it false.
 */
const NO_RESULT = {
  keyNeeded: false,
  keyRefused: false,
  run: null,
  way: null,
  planPieces: null,
  planned: null,
  copiedChars: 0,
  kept: { attributes: 0, scripts: 0 },
  detected: null,
  selected: null,
  estimateMs: null,
  entryId: null,
  saved: false,
  preparing: false,
} satisfies Partial<AppState>;

const isKeyError = (plan: PlannerState) => plan.kind === "error" && plan.message === NEEDS_KEY;
/** A plan that failed because of the server or the network. A refusal stays the same at a new try. */
export const canRetryPlan = (plan: PlannerState): boolean =>
  plan.kind === "error" && (plan.message === NO_ANSWER || plan.message === NO_FIT);
const isFinished = ({ status }: Piece) => status !== "wait" && status !== "run";
/** A run with at least one answer of the server. */
export const isAnswered = (run: RunState | null) =>
  run?.pieces.some(({ out }) => out !== null) ?? false;
/** The server had its chance. A piece that is too long is finished from the start. */
const wasSent = (piece: Piece) => isFinished(piece) && piece.why !== "too-long";
/** The run did not end and can go on. */
export const isHalted = (run: RunState | null): boolean =>
  run?.phase === "stopped" || run?.phase === "need-key";
/** The page did not start, because the server wants a key. */
const isBootKeyless = ({ boot }: AppState) => boot.kind === "down" && boot.cause === NEEDS_KEY;

/**
 * The finished run of a long text, or of an entry that is shown in pieces. The main button then
 * empties the page for a new text, so `translate` must not send the whole text again.
 */
export const isFinishedInPieces = ({ run, view }: Pick<AppState, "run" | "view">): boolean =>
  run?.phase === "done" && (run.pieces.length > 1 || view === "pieces");

/** The languages after a swap. Null = no swap: it needs a known source that is not the target. */
export function swappedLangs({
  source,
  target,
  detected,
}: Pick<AppState, "source" | "target" | "detected">): { source: string; target: string } | null {
  if (source !== "auto") return { source: target, target: source };
  // A detected language that is the target gives the same language on both sides.
  if (detected === null || detected.language === target) return null;
  return { source: target, target: detected.language };
}

/**
 * True when a swap also makes the translation the source text. Each change of the text ends the
 * run, so a finished run is always that of the text of now. The text of a file stays: the file
 * would close. A run with no answer has only the source text as its result.
 */
export const swapsTexts = (state: AppState): boolean =>
  swappedLangs(state) !== null &&
  state.file === null &&
  state.run?.phase === "done" &&
  state.run.pieces.some(({ out }) => out);

export const NOT_ACCEPTED = "The server did not accept this key";

/** What the page says about the key: it is missing, or the server refused the one that it got. */
export const keyMessageOf = ({ keyRefused }: Pick<AppState, "keyRefused">): string =>
  keyRefused ? NOT_ACCEPTED : NEEDS_KEY;

/** Why the page cannot go on. The question for the key stays, so a notice comes before it. */
export const messageOf = (
  state: Pick<AppState, "notice" | "keyNeeded" | "keyRefused" | "plan">,
): string | null =>
  state.notice ?? (state.keyNeeded || isKeyError(state.plan) ? keyMessageOf(state) : null);

/** A text box has only "\n" as a line end. */
const inBox = (text: string) => text.replace(/\r\n?/g, "\n");

function copiedCharsOf(text: string, pieces: PlanPiece[] | null): number {
  const copied = pieces?.filter((piece) => !piece.t) ?? [];
  return copied.reduce((sum, { o, n }) => sum + countChars(text.slice(o, o + n)), 0);
}

/** The server gives English with confidence 0 when it finds no language. That is no language. */
export const foundOf = (found: Detected | undefined): Detected | null =>
  found && found.confidence > 0 ? found : null;

/** Says how many pieces of the run are not translated. Null = a complete translation. */
function leftWords(run: RunState): string | null {
  const { translated, total } = counts(run);
  const left = total - translated;
  if (left === 0) return null;
  return left === 1 ? "1 piece is not translated." : `${left} pieces are not translated.`;
}

const shownOf = (plan: Plan) => ({
  kept: { attributes: plan.keptAttributeTexts, scripts: plan.keptScriptTexts },
  detected: foundOf(plan.detectedLanguage),
});

const bomOf = (file: FileInfo | null): boolean =>
  file !== null && downloadBom(file.kind, file.hadBom, file.declared);

const lookOf = (bytes: Uint8Array, encoding: string) => ({
  encoding,
  preview: previewLines(bytes, encoding),
  bad: badCharacters(decodeAs(bytes, encoding)),
});

const declaredBy = (kind: FileKind, bytes: Uint8Array) =>
  kind === "html" ? declaredEncoding(bytes) : null;

/** The file data that an entry has. The text of an entry is always UTF-8. */
function fileOf({ fileName, fileBom, eol, run }: HistoryEntry): FileInfo | null {
  if (fileName === null || run === null) return null;
  return {
    name: fileName,
    kind: kindOf(fileName) ?? "txt",
    bytes: utf8Bytes(run.input.text),
    encoding: "utf-8",
    hadBom: fileBom,
    declared: null,
    eol: eol ?? "lf",
  };
}

function causeOf(error: ApiError): string {
  if (error.kind === "key") return NEEDS_KEY;
  return error.kind === "refused" ? error.message : NO_ANSWER;
}

/** The store of the browser can be absent, full or forbidden. The page works without it. */
function memoryOf(kv: Kv | null) {
  return {
    read(name: string): string | null {
      try {
        return kv?.getItem(name) || null; // An empty value is a removed one.
      } catch {
        return null;
      }
    },
    /** True when the browser kept the value. */
    write(name: string, value: string): boolean {
      try {
        kv?.setItem(name, value);
        return kv !== null;
      } catch {
        return false;
      }
    },
    remove(name: string): void {
      try {
        if (kv?.removeItem) kv.removeItem(name);
        else kv?.setItem(name, "");
      } catch {
        // There is no other way to remove it.
      }
    },
  };
}

function readLangs(json: string | null): { source: string; target: string } {
  try {
    const { source, target } = JSON.parse(json ?? "");
    if (typeof source === "string" && typeof target === "string") return { source, target };
  } catch {
    // Not stored yet, or not readable.
  }
  return { source: "auto", target: "en" };
}

export function createController(deps: Deps): {
  store: ReturnType<typeof createStore<AppState>>;
  /** Reads what the server can do. Can be called again, for example after `down`. */
  boot(): Promise<void>;
  text(): string;
  setText(text: string, how: "typed" | "pasted"): void;
  /**
   * Puts the text of a file in the place of the text of now, which is kept first as in `openEntry`.
   * The last file wins. True = the page has the text of the file. When the bytes are not UTF-8 the
   * page asks for the encoding first, and a file that is refused changes nothing. See `Flush`.
   */
  openFile(
    name: string,
    size: number,
    read: () => Promise<Uint8Array>,
    flush?: Flush,
  ): Promise<boolean>;
  /** Shows the file that waits in another encoding. */
  tryEncoding(encoding: string): void;
  /** Opens the file that waits. True = the page has its text. */
  chooseEncoding(encoding: string, flush?: Flush): Promise<boolean>;
  cancelAsk(): void;
  setSource(code: string): void;
  setTarget(code: string): void;
  /**
   * Changes the two languages. A finished translation also becomes the source text, as a paste, see
   * `swapsTexts`. No run starts. Without a known source language nothing changes.
   */
  swap(): void;
  setFormat(f: Format): void;
  /**
   * Goes on with a run that did not end. In a finished run in pieces it sends only the pieces that
   * are not translated, see `isFinishedInPieces`. Else it starts a new run. Resolves when the run
   * has started, or when it is clear that none starts.
   */
  translate(): Promise<void>;
  cancel(): void;
  resume(): void;
  retryAll(): void;
  retry(i: number): void;
  again(i: number): void;
  select(i: number | null): void;
  /** Shows the pieces of the run or of the plan. Without pieces nothing changes. */
  showPieces(): void;
  /** Shows the text box. A file stays until its text really changes. */
  editText(): void;
  newTranslation(): void;
  /**
   * Puts an entry in the place of the text of now. A text that is not translated yet and a run that
   * did not end are kept as an entry first. When the browser does not keep all of it, nothing opens,
   * and a toast says so. See `Flush`.
   */
  openEntry(id: string, flush?: Flush): Promise<void>;
  clearHistory(): Promise<void>;
  /** Reads the list again. Another page can have changed it. */
  refreshHistory(): void;
  /** Uses a store that opened after the start. */
  attachHistory(backend: HistoryBackend): Promise<void>;
  setKeep(on: boolean): void;
  setKey(key: string, remember: boolean): void;
  /** Removes the stored key and the key in use. */
  forgetKey(): void;
  /** Asks again for the plan that failed. */
  retryPlan(): void;
  /** The user types. The draft gives the text later. */
  typing(): void;
  result(): string;
  resultBytes(): Uint8Array;
  resultName(): string;
  /** Says how many pieces are not translated. Null only for a complete translation or no run. */
  summary(): string | null;
  /**
   * Empties the text as a new text does: a file closes, and a result is dropped as by each change.
   * Not while a run is active. For `UNDO_CLEAR_MS`, until the next change of the text, a language
   * or the format, `undoClear` can put back the text, the languages, the format, the file and the
   * result that the clear dropped: the page then looks as before the clear.
   */
  clearText(): void;
  undoClear(): void;
  /** Shows a toast. See `Tone`. */
  say(text: string, tone?: Tone): void;
  /** Closes the toast. With an id only that toast, so the timer of an older one closes nothing. */
  dismissToast(id?: number): void;
  /** Puts back the result that a change dropped, when the toast with this id has "Undo". */
  undo(id: number): void;
} {
  const { timers, kv } = deps;
  const memory = memoryOf(kv);
  let key = memory.read(KEY);
  const api = createApi(deps.fetchFn, () => key);
  let history = createHistory(deps.backend, kv);
  const planner = createPlanner({ api, timers, onChange: onPlan });
  const runner = createRunner({ api, timers, onChange: onRun });

  const store = createStore<AppState>({
    ...NO_RESULT,
    ...readLangs(memory.read(LANGS)),
    boot: { kind: "loading" },
    caps: null,
    languages: [],
    parallel: 1,
    format: "text",
    view: "writing",
    chars: 0,
    bytes: 0,
    file: null,
    ask: null,
    plan: { kind: "none" },
    notice: null,
    toast: null,
    toastId: 0,
    toastShort: false,
    canUndo: false,
    keySaved: key !== null,
    history: [],
    canUndoClear: false,
    undoClearTimedOut: false,
    historyFailed: false,
    historyAvailable: history.available,
    keep: history.keep(),
  });

  let text = "";
  /** The text came from a paste or a file, so a plan with more than one piece opens its view. */
  let opensPieces = false;
  /** The file that waits for its encoding. */
  let asked: { name: string; kind: FileKind; bytes: Uint8Array } | null = null;
  /** The file that the user gave last. An older one can be read later. */
  let lastFile: object | null = null;
  /**
   * A `translate` that waits for its plan, or for the key that the plan needs. Each change of the
   * text, a language or the format drops it, so a run never starts with the plan of an older text.
   */
  let wish: { waitsFor: "plan" | "key" } | null = null;
  /** What `onRun` sets together with a new run. A run that was only opened is not saved again. */
  let arriving: { patch: Partial<AppState>; opened: boolean } | null = null;
  /**
   * The entry, or the file with the id null, that waits until the text of now is kept. Each change
   * of the page drops it.
   */
  let opening: { id: string | null; changed: boolean } | null = null;
  let booting: Promise<void> | null = null;
  /** The work on the history, one job after the other. */
  let jobs: Promise<void> = Promise.resolve();
  /** How many times the user cleared the history. An entry that opened before is not saved again. */
  let clears = 0;
  /** The last result that a change dropped, until the page knows if the store has it. */
  let lastDrop: Dropped | null = null;
  /** The result that the button "Undo" puts back. There is one level only. */
  let undoable: Dropped | null = null;
  /** The text of the last clear, while "Undo clear" is offered. */
  let cleared: Cleared | null = null;
  /** The entries that the browser refused. The page says it one time for each. */
  const refused = new Set<string>();
  /** The last save of each entry, while it runs and after it did not keep the text. */
  const unkept = new Map<string, object>();

  function enqueue(job: () => Promise<void>): Promise<void> {
    jobs = jobs.then(job, job);
    return jobs;
  }

  let toasts = 0;

  /**
   * A new toast. A short confirmation never takes the place of another toast that shows. A lasting
   * toast that takes the place of the toast with "Undo" keeps the button and says what it undoes.
   */
  function toastOf(text: string, tone: Tone = "lasting", undo = false): Partial<AppState> {
    const { toast, toastShort, canUndo } = store.get();
    if (tone === "short" && toast !== null && !toastShort) return {};
    if (tone === "lasting" && !undo && canUndo && undoable !== null) {
      return {
        toast: `${text} ${UNDO_OLDER}`,
        toastId: ++toasts,
        toastShort: false,
        canUndo: true,
      };
    }
    return { toast: text, toastId: ++toasts, toastShort: tone === "short", canUndo: undo };
  }

  const say = (text: string, tone?: Tone) => store.set(toastOf(text, tone));

  /**
   * Each other text ends the offer of "Undo clear": then it would delete a text. So does each other
   * change of a language or the format: then it would undo the choice of the user.
   */
  function endUndoClear(timedOut = false): void {
    if (cleared === null) return;
    cleared.stop.abort();
    cleared = null;
    store.set({ canUndoClear: false, undoClearTimedOut: timedOut });
  }

  /** The page asks for the key. With a key the server has refused that key. */
  const askKey = () => ({ keyNeeded: true, keyRefused: key !== null });

  // The history

  function entryOf(state: AppState, run: RunState, id: string): HistoryEntry {
    const { input, pieces, activeMs } = run;
    const { file, source, target, format } = state;
    const { translated, total } = counts(run);
    const numbers = figures(run, state.copiedChars, timers.now());
    const reported = pieces.find((piece) => piece.stats?.model)?.stats?.model;
    return {
      id,
      savedMs: Date.now(), // The clock of `timers` can start from 0 on each page.
      title: titleOf(input.text, file?.name ?? null),
      source,
      target,
      format,
      fileName: file?.name ?? null,
      fileBom: bomOf(file),
      eol: file?.eol ?? null,
      model: reported ?? (state.caps?.info?.model.id || null),
      translated,
      total,
      chars: numbers.charsTotal,
      timeMs: numbers.timeMs ?? 0,
      tokensIn: numbers.tokensIn,
      tokensOut: numbers.tokensOut,
      run: { input, pieces, activeMs },
      slim: false,
    };
  }

  function save(entry: HistoryEntry): void {
    const mine = {};
    unkept.set(entry.id, mine);
    // The limit must not remove the entry that opens now, or that is open.
    const spared = () => opening?.id ?? store.get().entryId;
    void enqueue(async () => {
      const result = await history.save(entry, spared);
      if (result === "saved" && unkept.get(entry.id) === mine) unkept.delete(entry.id);
      // A later refusal of the same entry is news again.
      if (result === "saved") refused.delete(entry.id);
      const { patch } = await readList();
      if (result === "slim") Object.assign(patch, toastOf(TOO_LARGE_TO_KEEP));
      if (result === "failed" && history.available && !refused.has(entry.id)) {
        refused.add(entry.id);
        Object.assign(patch, toastOf(NOT_KEPT));
      }
      store.set(patch);
    });
  }

  const hasRow = ({ history: list, entryId }: AppState) => list.some(({ id }) => id === entryId);

  /** True when the rows have the entry of now with all its pieces. */
  function savedNow(rows: HistoryEntry[]): boolean {
    const { run, entryId } = store.get();
    if (run?.phase === "running" || entryId === null || unkept.has(entryId)) return false;
    return rows.some((row) => row.id === entryId && !row.slim);
  }

  /** Reads the list. When the browser refuses, the panel says so. */
  async function readList(): Promise<{ rows: HistoryEntry[]; patch: Partial<AppState> }> {
    const read = await history.read();
    const rows = read ?? [];
    return { rows, patch: { history: rows, saved: savedNow(rows), historyFailed: read === null } };
  }

  /** Reads the list from the store, after each save that waits. Another page can have changed it. */
  async function readRows(): Promise<HistoryEntry[]> {
    let rows: HistoryEntry[] = [];
    await enqueue(async () => {
      const read = await readList();
      rows = read.rows;
      store.set(read.patch);
    });
    return rows;
  }

  /**
   * The store holds the text and all pieces of now. An older row of a run is not enough, and a
   * finished run is not kept by itself.
   */
  async function isSaved(): Promise<boolean> {
    return savedNow(await readRows());
  }

  /** The text of now as a run that has sent nothing yet. */
  function unsent({ planPieces, source, target, format, parallel }: AppState): RunState {
    const input: RunInput = {
      text,
      pieces: planPieces,
      source,
      target,
      format,
      parallel,
      checkUnchanged: "sentence",
    };
    return {
      phase: "stopped",
      input,
      pieces: piecesOf(input),
      parallelNow: parallel,
      activeMs: 0,
      startedAtMs: null,
      doneThisRun: 0,
    };
  }

  /** Stops the run and saves the text with its pieces. False = the browser does not keep them. */
  async function keepText(): Promise<boolean> {
    const state = store.get();
    // The switch stops only new entries. The list was read from the store just before.
    if (!history.available || !(history.keep() || hasRow(state))) return false;
    wish = null;
    store.set({ preparing: false });
    if (state.run?.phase === "running") {
      runner.cancel(); // This also saves it.
    } else {
      const entryId = state.entryId ?? deps.newId();
      store.set({ entryId });
      save(entryOf(state, state.run ?? unsent(state), entryId));
    }
    return isSaved();
  }

  /**
   * Keeps the text of now, so that an entry or a file can take its place. Gives what the page says
   * then. Null = nothing opens: the text is not kept, or the user did something else in between.
   * `flush` gives the text that the user typed during the keep. A change of the text ends `opening`,
   * so that text stays on the page. After this the list of the state is that of the store.
   */
  async function makeRoom(id: string | null, flush: Flush): Promise<Partial<AppState> | null> {
    const mine = { id, changed: false };
    opening = mine;
    const empty = isEmpty();
    const saved = await isSaved();
    const running = store.get().run?.phase === "running";
    const kept = empty || saved || (opening === mine && (await keepText()));
    flush();
    if (opening !== mine) {
      // The user does not see the open: the text changed.
      if (mine.changed) say(id === null ? FILE_CHANGED : ENTRY_CHANGED);
      return null;
    }
    if (!kept) {
      // The keep stopped the run, so the user must go on with it.
      say(running && isHalted(store.get().run) ? STOPPED : NOT_OPENED);
      return null;
    }
    return empty || saved ? {} : toastOf(TEXT_KEPT, "short");
  }

  // The plan

  function onPlan(plan: PlannerState): void {
    const { run, caps, chars } = store.get();
    const patch: Partial<AppState> = { plan };
    if (isKeyError(plan)) Object.assign(patch, askKey(), { keyNeeded: wish !== null });
    else if (plan.kind === "error") patch.notice = plan.message;
    // There are no pieces to show, and the text box has the text.
    if (plan.kind === "error" && run === null) patch.view = "writing";
    // A run shows its own pieces, also while a new one waits for its plan.
    if (plan.kind === "ready" && run === null) {
      const { pieces } = plan.plan;
      const model = caps?.info?.model.id;
      Object.assign(patch, shownOf(plan.plan));
      patch.planPieces = pieces;
      patch.planned = piecesOf({ text, pieces });
      patch.copiedChars = copiedCharsOf(text, pieces);
      patch.estimateMs = model ? estimateMs(kv, model, chars) : null;
      if (pieces.filter((piece) => piece.t).length <= 1) patch.view = "writing";
      else if (opensPieces) patch.view = "pieces";
    }
    store.set(patch);
  }

  const isEmpty = () => text.trim() === "";

  function needsPlan(): boolean {
    const { caps, bytes } = store.get();
    if (caps?.kind !== "bridge" || isEmpty() || sizeRefusal(bytes, caps) !== null) return false;
    return bytes > SHORT_BYTES || bytes > caps.info.limits.requestBytes;
  }

  function planRequest(): TranslateRequest {
    const { source, target, format } = store.get();
    return { q: text, source, target, format };
  }

  function askPlan(when: "now" | "later"): void {
    if (!needsPlan()) {
      planner.clear();
      // There are no pieces to show.
      if (store.get().view === "pieces") store.set({ view: "writing" });
    } else if (when === "now") {
      void planner.now(planRequest());
    } else {
      planner.request(planRequest());
    }
  }

  // A change of the text, a language or the format

  /** Ends the run of now. One with a finished piece goes to the history, see `onRun`. */
  function leave(): void {
    wish = null;
    if (opening) opening.changed = true;
    opening = null;
    const { run } = store.get();
    if (run?.phase === "running" && run.pieces.some(isFinished)) runner.cancel();
    runner.dispose();
  }

  /** The result of now, when it has an answer. Call it after `leave`: a run then does not run. */
  function droppedNow(): Dropped | null {
    const state = store.get();
    const { run } = state;
    if (run === null || !isAnswered(run)) return null;
    const { source, target, format, file, view, way, planPieces, copiedChars, kept } = state;
    const { detected, entryId, selected, chars, bytes } = state;
    const parts = { source, target, format, file, view, way, planPieces, copiedChars, kept };
    return { text, state: { ...parts, detected, entryId, selected, chars, bytes, run } };
  }

  /**
   * Tells the user that a change dropped a result. The store has it: a short toast. Else the toast
   * stays and has the button "Undo". A new drop ends the Undo of the one before. `words` take the
   * place of the usual text of the toast.
   */
  function tellDrop(dropped: Dropped, words?: string): void {
    lastDrop = dropped;
    if (undoable !== null) {
      undoable = null;
      // A failure toast that took the place of the toast with "Undo" stays, without the button.
      const { canUndo, toast } = store.get();
      const rest = toast?.endsWith(` ${UNDO_OLDER}`)
        ? toast.slice(0, -UNDO_OLDER.length - 1)
        : null;
      if (canUndo) store.set({ toast: rest, canUndo: false });
    }
    void enqueue(async () => {
      if (lastDrop !== dropped) return;
      const id = dropped.state.entryId ?? null;
      const rows = await history.list();
      if (lastDrop !== dropped) return;
      lastDrop = null;
      const saved =
        id !== null && !unkept.has(id) && rows.some((row) => row.id === id && !row.slim);
      if (saved) return store.set(toastOf(words ?? IN_RECENT, "short"));
      undoable = dropped;
      store.set(toastOf(words ?? REMOVED, "lasting", true));
    });
  }

  /**
   * The old result is not valid any more, and a new plan starts. `tell` = false for an open, which
   * has kept the old text first. `words`: see `tellDrop`. Gives the result that the change dropped,
   * when it told the user.
   */
  function change(
    patch: Partial<AppState>,
    when: "now" | "later" = "now",
    newText = text,
    tell = true,
    words?: string,
  ): Dropped | null {
    leave();
    endUndoClear();
    const dropped = tell ? droppedNow() : null;
    const old = store.get();
    // Without the key the page cannot start, so the question stays.
    const { keyNeeded, keyRefused } = isBootKeyless(old) ? old : NO_RESULT;
    // The language belongs to the text, so it stays when only a language or the format changes.
    const detected = newText === text ? old.detected : null;
    const next = { ...old, ...NO_RESULT, detected, keyNeeded, keyRefused, ...patch };
    if (newText !== text) {
      text = newText;
      next.ask = forgetAsked();
      next.chars = countChars(text);
      next.bytes = utf8Bytes(text);
    }
    next.notice = next.caps && sizeRefusal(next.bytes, next.caps);
    store.set(next);
    if (dropped) tellDrop(dropped, words);
    askPlan(when);
    return dropped;
  }

  /** Gives the new value of `ask`. */
  function forgetAsked(): null {
    asked = null;
    return null;
  }

  function setLangs(source: string, target: string): void {
    const old = store.get();
    if (source === old.source && target === old.target) return;
    memory.write(LANGS, JSON.stringify({ source, target }));
    change({ source, target });
  }

  async function openText(
    bytes: Uint8Array,
    decoded: string,
    info: Omit<FileInfo, "bytes" | "eol">,
    flush: Flush,
  ): Promise<boolean> {
    const next = wellFormed(decoded);
    const { caps } = store.get();
    // The bytes of the file are another number when it is not UTF-8.
    const refusal = next.trim() === "" ? NO_TEXT : caps && sizeRefusal(utf8Bytes(next), caps);
    if (refusal !== null) {
      store.set({ notice: refusal });
      return false;
    }
    const toast = await makeRoom(null, flush);
    if (toast === null) return false;

    opensPieces = true;
    const file = { ...info, bytes: bytes.length, eol: detectEol(decoded) };
    const patch = { ...toast, file, format: formatOf(file.kind), ask: forgetAsked() };
    change(patch, "now", next, false);
    return true;
  }

  /** After an edit the line ends of the text are those of the text box. */
  const withoutFile = (): Partial<AppState> =>
    store.get().file ? { file: null, ...toastOf(FILE_DROPPED) } : {};

  // The run

  function onRun(run: RunState): void {
    const next = { ...store.get(), ...arriving?.patch, run };
    const opened = arriving?.opened ?? false;
    arriving = null;
    // An opened run comes with its own value.
    if (!opened) next.saved = false;
    // A text that goes whole has the language of the answer. A short text has no plan.
    const found = run.input.pieces === null ? foundOf(run.pieces[0]?.detected) : null;
    if (found) next.detected = found;
    if (run.phase === "need-key") Object.assign(next, askKey());
    if (run.phase === "running" || opened) {
      store.set(next);
      return;
    }

    // The entry is made first: a listener of the store can change the text or a language.
    next.entryId ??= deps.newId();
    const entry = entryOf(next, run, next.entryId);
    if (run.phase === "done") keepSpeed(run, next.caps?.info?.model.id);
    store.set(next);
    save(entry);
  }

  function keepSpeed(run: RunState, model: string | undefined): void {
    const ok = run.pieces.filter((piece) => piece.status === "ok");
    // The pieces of an opened entry can come from another model.
    if (!model || ok.length < MIN_OK_FOR_SPEED || run.doneThisRun < ok.length) return;
    const chars = ok.reduce((sum, piece) => sum + piece.chars, 0);
    saveSpeed(kv, model, chars / (run.activeMs / 1000));
  }

  function start(caps: ServerCaps, plan: Plan | null): void {
    const state = store.get();
    const { bytes, source, target, format, parallel, view, selected, run, entryId } = state;
    const way = chooseWay(bytes, caps, plan);
    const pieces = way === "pieces" && plan ? plan.pieces : null;
    const patch: Partial<AppState> = {
      ...NO_RESULT,
      detected: state.detected, // The text is the same.
      ...(plan && shownOf(plan)),
      // The entry of a text that was kept before its first run becomes the entry of this run.
      entryId: run === null ? entryId : null,
      selected,
      way,
      planPieces: pieces,
      copiedChars: copiedCharsOf(text, pieces),
      view: way === "pieces" ? "pieces" : view,
    };
    arriving = { patch, opened: false };
    runner.start({
      text,
      pieces,
      source: sourceFor(way, source, plan, target),
      target,
      format,
      parallel,
      checkUnchanged: way === "legacy" ? "any" : "sentence",
    });
  }

  async function translate(): Promise<void> {
    const { caps, bytes, run } = store.get();
    if (isHalted(run)) return goOn();
    if (isFinishedInPieces(store.get())) return retryAll();
    if (!caps || isEmpty() || sizeRefusal(bytes, caps) !== null) return;
    if (run?.phase === "running" || wish?.waitsFor === "plan") return;

    const mine: NonNullable<typeof wish> = { waitsFor: "plan" };
    wish = mine;
    // `keyNeeded` goes to false first, so the page sees each new 403.
    store.set({ notice: null, keyNeeded: false });
    let plan: PlannerState | null = null;
    if (needsPlan()) {
      plan = planner.state();
      if (plan.kind !== "ready") {
        store.set({ preparing: true });
        plan = await planner.now(planRequest());
      }
    }
    // A change came in between, or the user cancelled. Each of them ends `preparing`.
    if (wish !== mine) return;
    store.set({ preparing: false });
    if (plan && isKeyError(plan)) {
      mine.waitsFor = "key";
      return;
    }
    wish = null;
    if (plan === null) start(caps, null);
    else if (plan.kind === "ready") start(caps, plan.plan);
  }

  /**
   * An action on the run of now. A `translate` that still waits is then not wanted. `keyNeeded` goes
   * to false first, so the page sees a new 403 as a new question.
   */
  function onThisRun(act: () => void): void {
    wish = null;
    store.set({ keyNeeded: false, preparing: false });
    act();
  }

  /**
   * A run in pieces needs the plan of the server, for example after an entry of another server.
   * Before the start ends the page does not know the server: then the line of the start says why.
   */
  function refusesPieces(): boolean {
    const { run, caps } = store.get();
    if (!run?.input.pieces || caps?.kind === "bridge") return false;
    if (caps !== null) store.set({ notice: NO_PIECES });
    return true;
  }

  /** A new try of a piece. A late click on a run that is gone does nothing. */
  function onPiece(act: () => void): void {
    if (store.get().run !== null && !refusesPieces()) onThisRun(act);
  }

  /** The finished pieces stay, and the run keeps its entry in the history. */
  function goOn(): void {
    if (refusesPieces()) return;
    onThisRun(() => {
      const { run, way } = store.get();
      if (!isHalted(run)) return;
      // As at the start, a run in pieces shows them.
      store.set({ notice: null, ...(way === "pieces" && { view: "pieces" }) });
      runner.resume();
    });
  }

  function retryAll(): void {
    const pieces = store.get().run?.pieces ?? [];
    const bad = pieces.filter(({ status }) => status === "mark" || status === "fail");
    if (refusesPieces()) return;
    onThisRun(() => runner.retry(bad.map((piece) => piece.i)));
  }

  // The start of the page

  /** Asks until the server has a free place. Null = the server cannot be used. */
  async function patient<T>(ask: () => Promise<Result<T>>): Promise<{ value: T } | null> {
    for (let attempt = 0; ; attempt++) {
      const answer = await ask();
      if (answer.ok) return answer;
      const { error } = answer;
      if (error.kind !== "busy") {
        store.set({ boot: { kind: "down", cause: causeOf(error) } });
        if (error.kind === "key") store.set(askKey());
        return null;
      }
      store.set({ boot: { kind: "busy" } });
      await timers.sleep(backoffMs(attempt, error.retryAfterS), new AbortController().signal);
    }
  }

  async function load(): Promise<void> {
    void readRows();
    store.set({ boot: { kind: "loading" }, keyNeeded: false, keyRefused: false });
    const info = await patient(() => api.info());
    if (!info) return;
    let caps = capsFrom(info.value, null);
    if (caps.kind === "legacy") {
      const settings = await patient(() => api.settings());
      if (!settings) return;
      caps = capsFrom(info.value, settings.value.charLimit);
    }
    const languages = await patient(() => api.languages());
    if (!languages) return;

    const parallel =
      caps.kind === "bridge" ? effectiveParallel(caps.info.limits.parallel, deps.protocol) : 1;
    store.set({ boot: { kind: "ready" }, caps, parallel, languages: languages.value });
    const { run, bytes } = store.get();
    if (run !== null || wish !== null) return;
    // The user can be faster than the server, so the text is possibly here already.
    const refusal = sizeRefusal(bytes, caps);
    if (refusal !== null) store.set({ notice: refusal });
    askPlan("now");
  }

  function boot(): Promise<void> {
    booting ??= load().finally(() => {
      booting = null;
    });
    return booting;
  }

  /**
   * Puts back a result that a change dropped, with its text and state. The toast of that drop, and
   * its "Undo", go away.
   */
  function putBack(back: Dropped): void {
    undoable = null;
    // The toast of the drop is not there yet.
    if (lastDrop === back) lastDrop = null;
    leave();
    const dropped = droppedNow();
    lastFile = null;
    endUndoClear();
    text = back.text;
    const { run, ...state } = back.state;
    memory.write(LANGS, JSON.stringify({ source: state.source, target: state.target }));
    planner.clear();
    opensPieces = false;
    const { caps } = store.get();
    const notice = caps && sizeRefusal(back.state.bytes ?? 0, caps);
    const patch = { ...NO_RESULT, ...state, notice, ask: forgetAsked(), toast: null };
    arriving = { patch: { ...patch, canUndo: false }, opened: true };
    // A run that was stopped by the change comes back as stopped.
    runner.load({ input: run.input, pieces: run.pieces, activeMs: run.activeMs });
    if (dropped) tellDrop(dropped);
    // The store can have the result: then the page can close with no loss.
    void readRows();
  }

  function result(): string {
    const { run, file } = store.get();
    return run ? joinResult(run.input.text, run.input.pieces, run.pieces, file?.eol) : "";
  }

  return {
    store,
    boot,
    text: () => text,

    setText(given, how) {
      const next = wellFormed(given);
      // The text of a file can have other line ends than the text box.
      const same = next === text || (text.includes("\r") && inBox(next) === inBox(text));
      if (!same) {
        opensPieces = how === "pasted";
        change(withoutFile(), how === "pasted" ? "now" : "later", next);
      } else if (how === "pasted" && planner.state().kind === "waiting") {
        // A paste is also an event of typing, and that one can come first.
        opensPieces = true;
        askPlan("now");
      }
    },

    async openFile(name, size, read, flush = () => {}) {
      const { caps } = store.get();
      const kind = kindOf(name);
      // In UTF-16 a letter can have two bytes and only one in UTF-8, so the text can be half as large.
      const tooLarge = caps && sizeRefusal(size / 2, caps) && sizeRefusal(size, caps);
      const refusal = kind === null ? typeRefusal(name) : tooLarge;
      // A file that the page refuses is also newer than one that is read now.
      const mine = {};
      lastFile = mine;
      if (kind === null || refusal !== null) {
        store.set({ notice: refusal });
        return false;
      }

      const bytes = await read().catch(() => null);
      if (lastFile !== mine) return false;
      if (bytes === null) {
        store.set({ notice: NOT_READ });
        return false;
      }
      // The text of now is kept first, so the controller must have all of it.
      flush();
      opening = null; // What waits is older than this file.

      const found = sniff(bytes, kind);
      if (found.kind === "text") {
        const { encoding, hadBom } = found;
        const declared = declaredBy(kind, bytes);
        return openText(bytes, found.text, { name, kind, encoding, hadBom, declared }, flush);
      }
      asked = { name, kind, bytes };
      const { first, choices } = found;
      store.set({ ask: { name, choices, ...lookOf(bytes, first) } });
      return false;
    },

    tryEncoding(encoding) {
      const { ask } = store.get();
      if (asked && ask) store.set({ ask: { ...ask, ...lookOf(asked.bytes, encoding) } });
    },

    async chooseEncoding(encoding, flush = () => {}) {
      if (asked === null) return false;
      const { name, kind, bytes } = asked;
      store.set({ ask: forgetAsked() });
      const declared = declaredBy(kind, bytes);
      const decoded = decodeAs(bytes, encoding);
      return openText(bytes, decoded, { name, kind, encoding, hadBom: false, declared }, flush);
    },

    cancelAsk: () => store.set({ ask: forgetAsked() }),

    setSource: (code) => setLangs(code, store.get().target),
    setTarget: (code) => setLangs(store.get().source, code),

    swap() {
      const state = store.get();
      const langs = swappedLangs(state);
      if (langs === null) return;
      if (!swapsTexts(state)) return setLangs(langs.source, langs.target);
      const next = wellFormed(result());
      const left = state.run && leftWords(state.run);
      memory.write(LANGS, JSON.stringify(langs));
      // As after a paste: a plan with more than one piece opens its view.
      opensPieces = true;
      change(
        { ...langs, view: "writing" },
        "now",
        next,
        true,
        left === null ? SWAPPED : `${SWAPPED}. ${left}`,
      );
    },

    setFormat(format) {
      if (format !== store.get().format) change({ format });
    },

    translate,
    cancel() {
      // Esc with nothing to stop keeps the line of a run that waits for its key.
      if (store.get().run?.phase !== "running" && wish === null) return;
      onThisRun(() => runner.cancel());
    },

    retryPlan() {
      const { plan, notice } = store.get();
      if (!needsPlan()) return;
      if (plan.kind === "error" && notice === plan.message) store.set({ notice: null });
      void planner.now(planRequest());
    },

    typing() {
      // A plan that comes now must not take the text box away.
      opensPieces = false;
      endUndoClear();
    },
    resume: goOn,
    retry: (i) => onPiece(() => runner.retry([i])),
    again: (i) => onPiece(() => runner.retry([i], { noCache: true })),
    retryAll,

    select: (selected) => store.set({ selected }),

    showPieces() {
      const { run, planned } = store.get();
      if (run !== null || planned !== null) store.set({ view: "pieces" });
    },

    editText() {
      opensPieces = false;
      store.set({ view: "writing" });
    },

    newTranslation() {
      lastFile = null; // A file that is read now is older than this click.
      // The text can be empty already, so this is not only a change of the text.
      change({ file: null, view: "writing", ask: forgetAsked() }, "now", "");
    },

    async openEntry(id, flush = () => {}) {
      lastFile = null; // A file that is read now is older than this click.
      // A Clear after this click wins over the save of the entry again, see below.
      const clearsBefore = clears;
      const { history: list, run: runNow, entryId } = store.get();
      const listed = list.find((each) => each.id === id);
      if (!listed) return;
      // The run of now is newer than its own entry, and complete also when the entry is not.
      if (runNow !== null && entryId === id) {
        return store.set({ view: "pieces", ask: forgetAsked(), keyNeeded: false });
      }
      if (listed.run === null) return say(ONLY_FIGURES);

      const toast = await makeRoom(id, flush);
      if (toast === null) return;
      // The row of the store, which another page can have changed. When the limit removed it at
      // this moment, the copy of the list opens, and it is saved again below.
      const entry = store.get().history.find((each) => each.id === id) ?? listed;
      if (entry.run === null) return say(ONLY_FIGURES);
      unkept.delete(id); // From now on the page has the state of the row.

      const { source, target, format } = entry;
      const { input, pieces } = entry.run;
      const patch: Partial<AppState> = {
        source,
        target,
        format,
        file: fileOf(entry),
        ask: forgetAsked(),
        entryId: id,
        saved: true,
        ...toast,
      };
      // A clean-up of the history can remove the entry at the same moment. Then it is saved again,
      // but not after the user cleared the history.
      void enqueue(async () => {
        const state = store.get();
        if (state.entryId !== id || clears !== clearsBefore) return;
        const rows = await history.list();
        if (!rows.some((row) => row.id === id)) {
          save(entryOf(state, state.run ?? unsent(state), id));
        }
      });
      if (!pieces.some(wasSent)) {
        // Nothing is translated yet, so this is the same as a paste of the text.
        opensPieces = true;
        change({ ...patch, view: "writing" }, "now", input.text, false);
        return;
      }

      leave();
      opensPieces = false;
      endUndoClear();
      text = input.text;
      planner.clear();
      const oneRequest = input.checkUnchanged === "any" ? "legacy" : "whole";
      const ofRun: Partial<AppState> = {
        ...NO_RESULT,
        ...patch,
        bytes: utf8Bytes(text),
        chars: countChars(text),
        notice: null,
        view: "pieces",
        way: input.pieces ? "pieces" : oneRequest,
        // The pieces of "Detect language" went with the language that the plan found. The entry
        // does not have its confidence.
        detected:
          source === "auto" && input.source !== "auto"
            ? { language: input.source, confidence: 0 }
            : null,
        planPieces: input.pieces,
        copiedChars: copiedCharsOf(text, input.pieces),
      };
      arriving = { patch: ofRun, opened: true };
      // The server of now says how many requests can be open.
      const { caps, parallel } = store.get();
      runner.load({ ...entry.run, input: caps ? { ...input, parallel } : input });
    },

    clearHistory: () =>
      enqueue(async () => {
        clears++;
        const cleared = await history.clear();
        const { patch } = await readList();
        store.set({ ...patch, ...(!cleared && toastOf(NOT_DELETED)) });
      }),

    refreshHistory: () => void readRows(),

    async attachHistory(backend) {
      if (history.available) return;
      // The choice of the switch on this page stays.
      const keep = history.keep();
      history = createHistory(backend, kv);
      if (history.keep() !== keep) history.setKeep(keep);
      store.set({ historyAvailable: true, keep: history.keep() });
      await readRows();
    },

    setKeep(on) {
      history.setKeep(on);
      store.set({ keep: history.keep() });
    },

    setKey(next, remember) {
      key = next || null;
      const keySaved = remember && key !== null && memory.write(KEY, key);
      if (!keySaved) memory.remove(KEY);
      store.set({ keySaved, keyNeeded: false, keyRefused: false });

      const state = store.get();
      if (isBootKeyless(state)) void boot();
      else if (wish?.waitsFor === "key") void translate();
      else if (state.run?.phase === "need-key") runner.resume();
      else if (isKeyError(state.plan)) {
        // The user gave this key, so a 403 asks again, as for a translate.
        void planner.now(planRequest()).then((plan) => {
          if (isKeyError(plan) && planner.state() === plan) store.set(askKey());
        });
      }
    },

    forgetKey() {
      key = null;
      memory.remove(KEY);
      store.set({ keySaved: false, keyRefused: false });
    },

    result,
    resultBytes: () => encodeDownload(result(), bomOf(store.get().file)),

    resultName() {
      const { run, file, target, format } = store.get();
      const { translated, total } = run ? counts(run) : { translated: 0, total: 0 };
      return resultName(file?.name ?? null, target, format, translated, total);
    },

    summary() {
      const { run } = store.get();
      return run && leftWords(run);
    },

    say,

    undo(id) {
      const back = undoable;
      const { canUndo, toastId } = store.get();
      if (back === null || !canUndo || toastId !== id) return;
      putBack(back);
    },

    clearText() {
      const { run, source, target, format, file, view, detected } = store.get();
      if (run?.phase === "running" || text === "") return;
      const kept = { text, source, target, format, file, view, detected };
      lastFile = null; // A file that is read now is older than this click.
      const result = change({ file: null, view: "writing", ask: forgetAsked() }, "now", "");
      const mine = { ...kept, result, stop: new AbortController() };
      cleared = mine;
      store.set({ canUndoClear: true, undoClearTimedOut: false });
      void timers.sleep(UNDO_CLEAR_MS, mine.stop.signal).then(() => {
        if (cleared === mine) endUndoClear(true);
      });
    },

    undoClear() {
      const back = cleared;
      if (back === null) return;
      endUndoClear();
      // The page looks as before the clear: with the result, else with the pieces of the plan.
      if (back.result) return putBack(back.result);
      const { source, target, format, file, view, detected } = back;
      memory.write(LANGS, JSON.stringify({ source, target }));
      lastFile = null;
      // As after a paste: the plan opens the pieces again.
      opensPieces = view === "pieces";
      change(
        { source, target, format, file, detected, view: "writing", ask: forgetAsked() },
        "now",
        back.text,
      );
    },

    dismissToast(id) {
      if (id !== undefined && id !== store.get().toastId) return;
      undoable = null;
      store.set({ toast: null, canUndo: false });
    },
  };
}
