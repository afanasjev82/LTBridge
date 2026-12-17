// Sends the pieces of a text and decides for each answer whether the piece is translated.
import { type Api, backoffMs, type TranslateAnswer } from "./api";
import { GONE_STEPS_MS, NO_ANSWER, type Timers } from "./planner";
import { countChars, endsOpen, hasLetters } from "./text";
import type { Format, PieceStatus, PlanPiece, Stats, TranslateRequest, Why } from "./types";

/**
 * One piece to send. `i` is its place in the list, `o` and `n` are in UTF-16 units. `out` is null
 * when there is no text to use: then the source text stays in the result. `againAtMs` is the time
 * before which a waiting piece is not sent. `ms` is the time of the last request.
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
};

/** `idle` is for a page without a run. A runner never reports it. */
export type Phase = "idle" | "running" | "stopped" | "need-key" | "done";

/** `pieces: null` is one request with the whole text. `checkUnchanged` is on if it is not `false`. */
export type RunInput = {
  text: string;
  pieces: PlanPiece[] | null;
  source: string;
  target: string;
  format: Format;
  parallel: number;
  checkUnchanged?: boolean;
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

type Outcome = Pick<Piece, "status" | "why" | "message" | "out">;

const ANSWERS_FOR_ONE_MORE = 10;
const NO_TEXT = "The server returned no text";
const UNCHANGED = "The server returned the text unchanged. It is possibly not translated";

const CLEAN = {
  status: "wait",
  why: null,
  message: null,
  out: null,
  stats: null,
  ms: null,
} as const;

const isOpen = (piece: Piece) => piece.status === "wait" || piece.status === "run";

function piecesOf({ text, pieces }: RunInput): Piece[] {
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

/** What a 200 answer is worth. Only a text that can be a translation gives `ok` or `cache`. */
function judge(q: string, answer: TranslateAnswer, input: RunInput): Outcome {
  const { text, fallback, stats } = answer;
  // This check is first and for each piece, also one without letters ("12 500"). So an empty text
  // never takes the place of the source text.
  if (text.trim() === "") {
    return { status: "mark", why: "empty", message: NO_TEXT, out: null };
  }
  if (fallback !== null) {
    // A marked answer can end inside an open tag. Its source takes the place then: the tag would
    // hide the text of the next piece, which is translated and has no mark.
    const hides = input.pieces !== null && input.format === "html" && endsOpen(text);
    return { status: "mark", why: "fallback", message: null, out: hides ? null : text };
  }
  if (input.checkUnchanged !== false && text === q && hasLetters(q)) {
    return { status: "mark", why: "unchanged", message: UNCHANGED, out: text };
  }
  const status = stats.cache === "hit" ? "cache" : "ok";
  return { status, why: null, message: null, out: text };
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
  /** Sends these pieces again, also finished ones. All waiting pieces go on too. */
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

  /** The end of the phase `running`. */
  function halt(from: RunState, phase: Phase): RunState {
    stopAll();
    const pieces = from.pieces.map(
      (piece): Piece => (piece.status === "run" ? { ...piece, status: "wait" } : piece),
    );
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

  async function send(input: RunInput, { i, o, n }: Piece): Promise<void> {
    const request = new AbortController();
    open.set(i, request);
    const sentAtMs = timers.now();
    const { source, target, format } = input;
    const q = input.text.slice(o, o + n);
    const body: TranslateRequest = { q, source, target, format };
    if (input.pieces) body.piece = true;
    if (noCache.has(i)) body.no_cache = true;

    const answer = await api.translate(body, request.signal);
    // A late answer, after `cancel`, `load`, `dispose` or a new start, changes nothing.
    if (request.signal.aborted || !state) return;
    open.delete(i);

    const from = state;
    const now = timers.now();
    const change = (patch: Partial<Piece>) =>
      from.pieces.map((piece) => (piece.i === i ? { ...piece, ...patch } : piece));
    const finish = (outcome: Outcome, stats: Stats | null, parallelNow = from.parallelNow) => {
      tries.delete(i);
      noCache.delete(i);
      const pieces = change({ ...outcome, stats, ms: now - sentAtMs });
      run({ ...from, pieces, parallelNow, doneThisRun: from.doneThisRun + 1 });
    };

    if (answer.ok) {
      goodAnswers++;
      const more = goodAnswers % ANSWERS_FOR_ONE_MORE === 0 ? 1 : 0;
      const outcome = judge(q, answer.value, input);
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
    start(input) {
      if (state?.phase === "running") return;
      clear();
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
      if (state?.phase === "running") report(halt(state, "stopped"));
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
        pieces: pieces.map((piece) => (named.has(piece.i) ? { ...piece, ...CLEAN } : piece)),
      });
    },

    load({ input, pieces, activeMs }) {
      clear();
      // The time of the next try belongs to the clock of the older page.
      const loaded = pieces.map(
        (piece): Piece => (isOpen(piece) ? { ...piece, status: "wait", againAtMs: null } : piece),
      );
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

export function counts(s: RunState): {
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
