// Sends the pieces of a text and decides for each answer whether the piece is translated.
import { type Api, backoffMs, type Result, type TranslateAnswer } from "./api";
import { GONE_STEPS_MS, NO_ANSWER, type Timers } from "./planner";
import { countChars, endsOpen, hasLetters, outsideTags, withoutReferences } from "./text";
import type {
  Detected,
  Format,
  PieceStatus,
  PlanPiece,
  Stats,
  TranslateRequest,
  Why,
} from "./types";

/**
 * One piece to send. `i` is its place in the list, `o` and `n` are in UTF-16 units. `out` is null
 * when there is no text to use: then the source text stays in the result. `againAtMs` is the time
 * before which a waiting piece is not sent. `ms` is the time of the last request.
 *
 * A good translation that is sent again keeps `out`, `stats` and `ms` until a better one comes, and
 * a marked answer with a text keeps them with its `why` until a new text comes. So a piece with the
 * status `wait` or `run` and an `out` has an older result: a marked one when `why` is set.
 * `retryFailed`: the last new try gave no better result, and the older result is still here.
 */
export type Piece = {
  i: number;
  o: number;
  n: number;
  chars: number;
  status: PieceStatus;
  why: Why | null;
  message: string | null;
  out: string | null;
  againAtMs: number | null;
  stats: Stats | null;
  ms: number | null;
  retryFailed: boolean;
  /** The language that the server found for a text that goes whole. */
  detected?: Detected;
};

/** `idle` is for a page without a run. A runner never reports it. */
export type Phase = "idle" | "running" | "stopped" | "need-key" | "done";

/**
 * `pieces: null` is one request with the whole text. `checkUnchanged` says which source texts an
 * answer may not repeat: `any` text with letters, or only a `sentence`, because a product name
 * alone often stays as it is.
 */
export type RunInput = {
  text: string;
  pieces: PlanPiece[] | null;
  source: string;
  target: string;
  format: Format;
  parallel: number;
  checkUnchanged: "any" | "sentence";
};

/**
 * `activeMs` has only the closed parts of the running time. The open part starts at `startedAtMs`.
 * `doneThisRun` counts the pieces that ended since `start` or `load`.
 */
export type RunState = {
  phase: Phase;
  input: RunInput;
  pieces: Piece[];
  parallelNow: number;
  activeMs: number;
  startedAtMs: number | null;
  doneThisRun: number;
};

export type SavedRun = { input: RunInput; pieces: Piece[]; activeMs: number };

type Outcome = Pick<Piece, "status" | "why" | "message" | "out" | "detected">;

const ANSWERS_FOR_ONE_MORE = 10;
const WORDS_OF_A_SENTENCE = 5;
const NO_TEXT = "The server returned no text";
const UNCHANGED = "The server returned the text unchanged. It is possibly not translated";

const CLEAN = {
  status: "wait",
  why: null,
  message: null,
  out: null,
  stats: null,
  ms: null,
  retryFailed: false,
} as const;

const isOpen = (piece: Piece) => piece.status === "wait" || piece.status === "run";
const isGood = ({ status }: Pick<Piece, "status">) => status === "ok" || status === "cache";
const goodStatus = (stats: Stats | null) => (stats?.cache === "hit" ? "cache" : "ok");

/**
 * The older result of an open piece with a text, or null: a good translation, or with a reason a
 * marked answer.
 */
function olderOf(piece: Piece): Piece | null {
  if (!isOpen(piece) || piece.out === null) return null;
  const marked = piece.why !== null;
  if (!marked && piece.message !== null) return null;
  const status = marked ? "mark" : goodStatus(piece.stats);
  return { ...piece, status, againAtMs: null, retryFailed: true };
}

/** A good translation stays until a new good one comes, a marked text until a new text comes. */
function keepsOlder(older: Piece | null, outcome: Outcome): older is Piece {
  if (older === null || isGood(outcome)) return false;
  return older.status !== "mark" || outcome.out === null;
}

/** The input with a number of requests that can work: whole and at least 1. */
function usable(input: RunInput): RunInput {
  const { parallel } = input;
  return { ...input, parallel: Number.isFinite(parallel) ? Math.max(1, Math.floor(parallel)) : 1 };
}

/** The pieces that a run starts with. A too long one is not sent, so it has its mark already. */
export function piecesOf({ text, pieces }: Pick<RunInput, "text" | "pieces">): Piece[] {
  const toSend = pieces?.filter((piece) => piece.t) ?? [{ o: 0, n: text.length, t: true }];
  return toSend.map(({ o, n, x }, i) => ({
    i,
    o,
    n,
    chars: countChars(text.slice(o, o + n)),
    ...CLEAN,
    ...(x && { status: "mark", why: "too-long" }),
    againAtMs: null,
  }));
}

/** The parts of a text that a reader sees. */
const visible = (text: string, format: Format) => (format === "html" ? outsideTags(text) : [text]);

function showsLetters(text: string, format: Format): boolean {
  for (const part of visible(text, format)) if (hasLetters(part)) return true;
  return false;
}

/** True with 5 or more words that hold a letter. A word can go on from one part to the next. */
function isSentence(text: string, format: Format): boolean {
  let words = 0;
  let counted = false; // The word of now is in `words`.
  for (const part of visible(text, format)) {
    for (const [i, word] of part.split(/\s+/).entries()) {
      if (i > 0) counted = false;
      if (counted || !hasLetters(word)) continue;
      counted = true;
      words++;
    }
    if (words >= WORDS_OF_A_SENTENCE) return true;
  }
  return false;
}

/** `any` also counts the letters of a tag: an attribute can hold a text of the user. */
function isRepeated(q: string, { format, checkUnchanged }: RunInput): boolean {
  if (checkUnchanged === "sentence") return isSentence(q, format);
  return hasLetters(format === "html" ? withoutReferences(q) : q);
}

/**
 * A text for the check of an unchanged answer. The server removes the outer whitespace of the
 * answer to a whole text, and a model can repeat a text with other line ends.
 */
const comparable = (text: string) => text.replace(/\r\n?/g, "\n").trim();

/** What a 200 answer is worth. Only a text that can be a translation gives `ok` or `cache`. */
function judge(q: string, answer: TranslateAnswer, input: RunInput): Outcome {
  const { text, fallback, stats } = answer;
  const { format } = input;
  // This check is first and for each piece, also one without letters ("12 500"). So an empty text
  // never takes the place of the source text.
  const lostText = () =>
    format === "html" && !showsLetters(text, format) && showsLetters(q, format);
  if (text.trim() === "" || lostText()) {
    return { status: "mark", why: "empty", message: NO_TEXT, out: null };
  }
  if (fallback !== null) {
    // A marked answer can end inside an open tag. Its source takes the place then: the tag would
    // hide the text of the next piece, which is translated and has no mark.
    const hides = input.pieces !== null && format === "html" && endsOpen(text);
    return { status: "mark", why: "fallback", message: null, out: hides ? null : text };
  }
  if (comparable(text) === comparable(q) && isRepeated(q, input)) {
    return { status: "mark", why: "unchanged", message: UNCHANGED, out: text };
  }
  return { status: goodStatus(stats), why: null, message: null, out: text };
}

export function createRunner(deps: {
  api: Pick<Api, "translate">;
  timers: Timers;
  onChange(s: RunState): void;
}): {
  /** Does nothing while a run is `running`. */
  start(input: RunInput): void;
  cancel(): void;
  resume(): void;
  /**
   * Sends these pieces again, also finished ones. All waiting pieces go on too. A good translation
   * stays until a new good one comes.
   */
  retry(indexes: number[], options?: { noCache?: boolean }): void;
  load(saved: SavedRun): void;
  state(): RunState | null;
  dispose(): void;
} {
  const { api, timers, onChange } = deps;
  let state: RunState | null = null;
  /** The open requests, by piece. A request that is cancelled has no effect any more. */
  const open = new Map<number, AbortController>();
  let alarm = new AbortController();
  /** How often each piece got no translation, since its last result. */
  const tries = new Map<number, { busy: number; gone: number }>();
  const noCache = new Set<number>();
  let goodAnswers = 0;

  function stopAll(): void {
    alarm.abort();
    for (const request of open.values()) request.abort();
    open.clear();
  }

  function clear(): void {
    stopAll();
    tries.clear();
    noCache.clear();
    goodAnswers = 0;
  }

  function report(next: RunState): void {
    state = next;
    onChange(next);
  }

  /** A later retry of this piece starts from new. */
  function forget(i: number): void {
    tries.delete(i);
    noCache.delete(i);
  }

  /**
   * The end of the phase `running`. A new try gets its older result back, but not in `need-key`:
   * then the piece stays open, so that `resume` sends it again with the key.
   */
  function halt(from: RunState, phase: Phase): RunState {
    stopAll();
    const pieces = from.pieces.map((piece): Piece => {
      const older = phase === "need-key" ? null : olderOf(piece);
      if (older) forget(piece.i);
      return older ?? (piece.status === "run" ? { ...piece, status: "wait" } : piece);
    });
    const openMs = from.startedAtMs === null ? 0 : timers.now() - from.startedAtMs;
    return { ...from, phase, pieces, activeMs: from.activeMs + openMs, startedAtMs: null };
  }

  /** The scheduler. Each change of a running run and each alarm goes through here. */
  function run(from: RunState): void {
    alarm.abort();
    if (!from.pieces.some(isOpen)) {
      report(halt(from, "done"));
      return;
    }

    const now = timers.now();
    let free = from.parallelNow - open.size;
    let nextAtMs = Number.POSITIVE_INFINITY;
    const pieces = from.pieces.map((piece): Piece => {
      if (piece.status !== "wait" || free <= 0) return piece;
      if (piece.againAtMs !== null && piece.againAtMs > now) {
        nextAtMs = Math.min(nextAtMs, piece.againAtMs);
        return piece;
      }
      free--;
      void send(from.input, piece);
      return { ...piece, status: "run", againAtMs: null };
    });

    // With no free place the next answer calls the scheduler.
    if (free > 0 && Number.isFinite(nextAtMs)) {
      alarm = new AbortController();
      const { signal } = alarm;
      void timers.sleep(nextAtMs - now, signal).then(() => {
        if (!signal.aborted && state) run(state);
      });
    }
    report({ ...from, phase: "running", pieces, startedAtMs: from.startedAtMs ?? now });
  }

  async function send(input: RunInput, sent: Piece): Promise<void> {
    const { i, o, n } = sent;
    const request = new AbortController();
    open.set(i, request);
    const sentAtMs = timers.now();
    const { source, target, format } = input;
    const q = input.text.slice(o, o + n);
    const body: TranslateRequest = { q, source, target, format };
    if (input.pieces) body.piece = true;
    if (noCache.has(i)) body.no_cache = true;

    let answer: Result<TranslateAnswer>;
    try {
      answer = await api.translate(body, request.signal);
    } catch {
      answer = { ok: false, error: { kind: "gone", status: null } };
    }
    // A late answer, after `cancel`, `load`, `dispose` or a new start, changes nothing.
    if (request.signal.aborted || !state) return;
    open.delete(i);

    const from = state;
    const now = timers.now();
    const change = (patch: Partial<Piece>) =>
      from.pieces.map((piece) => (piece.i === i ? { ...piece, ...patch } : piece));
    const finish = (outcome: Outcome, stats: Stats | null, parallelNow = from.parallelNow) => {
      forget(i);
      const older = olderOf(sent);
      // A new answer has its own language or none, never the one of an older answer.
      const fresh = { detected: undefined, ...outcome, stats, ms: now - sentAtMs };
      const pieces = change(keepsOlder(older, outcome) ? older : fresh);
      run({ ...from, pieces, parallelNow, doneThisRun: from.doneThisRun + 1 });
    };

    if (answer.ok) {
      goodAnswers++;
      const more = goodAnswers % ANSWERS_FOR_ONE_MORE === 0 ? 1 : 0;
      const { detected } = answer.value;
      // The pieces of a plan have the language of the plan.
      const found = input.pieces === null && detected !== null ? { detected } : {};
      const outcome = { ...judge(q, answer.value, input), ...found };
      const parallelNow = Math.min(input.parallel, from.parallelNow + more);
      return finish(outcome, answer.value.stats, parallelNow);
    }

    const { error } = answer;
    const { busy, gone } = tries.get(i) ?? { busy: 0, gone: 0 };
    if (error.kind === "key") return report(halt(from, "need-key"));
    if (error.kind === "refused") {
      return finish({ status: "mark", why: "refused", message: error.message, out: null }, null);
    }
    if (error.kind === "busy") {
      goodAnswers = 0;
      tries.set(i, { busy: busy + 1, gone });
      const againAtMs = now + backoffMs(busy, error.retryAfterS);
      const parallelNow = Math.max(1, Math.floor(from.parallelNow / 2));
      return run({ ...from, pieces: change({ status: "wait", againAtMs }), parallelNow });
    }
    const waitMs = GONE_STEPS_MS[gone];
    if (waitMs === undefined) {
      return finish({ status: "fail", why: null, message: NO_ANSWER, out: null }, null);
    }
    tries.set(i, { busy: 0, gone: gone + 1 });
    run({ ...from, pieces: change({ status: "wait", againAtMs: now + waitMs }) });
  }

  return {
    start(wanted) {
      if (state?.phase === "running") return;
      clear();
      const input = usable(wanted);
      const pieces = piecesOf(input);
      const parallelNow = input.parallel;
      run({
        phase: "running",
        input,
        pieces,
        parallelNow,
        activeMs: 0,
        startedAtMs: null,
        doneThisRun: 0,
      });
    },

    cancel() {
      if (state?.phase !== "running") return;
      const halted = halt(state, "stopped");
      // With only good translations that were sent again, nothing is left to continue.
      report(halted.pieces.some(isOpen) ? halted : { ...halted, phase: "done" });
    },

    resume() {
      if (state?.phase === "stopped" || state?.phase === "need-key") run(state);
    },

    retry(indexes, options) {
      if (!state) return;
      const { pieces } = state;
      // A piece with an open request already gets a new answer.
      const named = new Set(
        indexes.filter((i) => {
          const piece = pieces[i];
          return piece && piece.why !== "too-long" && piece.status !== "run";
        }),
      );
      if (named.size === 0) return;
      if (options?.noCache) for (const i of named) noCache.add(i);
      run({
        ...state,
        pieces: pieces.map((piece): Piece => {
          if (!named.has(piece.i)) return piece;
          // A good translation and a marked text stay until the new try gives a result.
          const kept = isGood(piece) || (piece.status === "mark" && piece.out !== null);
          const older = kept || olderOf(piece) !== null;
          return older ? { ...piece, status: "wait", retryFailed: false } : { ...piece, ...CLEAN };
        }),
      });
    },

    load({ input: saved, pieces, activeMs }) {
      clear();
      const input = usable(saved);
      const loaded = pieces.map((piece): Piece => {
        if (!isOpen(piece)) return piece;
        // The time of the next try belongs to the clock of the older page.
        return olderOf(piece) ?? { ...piece, status: "wait", againAtMs: null };
      });
      report({
        phase: loaded.some(isOpen) ? "stopped" : "done",
        input,
        pieces: loaded,
        parallelNow: input.parallel,
        activeMs,
        startedAtMs: null,
        doneThisRun: 0,
      });
    },

    state: () => state,

    dispose() {
      clear();
      state = null;
    },
  };
}

export function counts(s: Pick<RunState, "pieces">): {
  total: number;
  translated: number;
  cache: number;
  repairs: number;
  notTranslated: number;
  waiting: number;
  running: number;
} {
  const having = (...status: PieceStatus[]) =>
    s.pieces.filter((piece) => status.includes(piece.status)).length;
  return {
    total: s.pieces.length,
    translated: having("ok", "cache"),
    cache: having("cache"),
    repairs: s.pieces.reduce((sum, piece) => sum + (piece.stats?.repairs ?? 0), 0),
    notTranslated: having("mark", "fail"),
    waiting: having("wait"),
    running: having("run"),
  };
}
