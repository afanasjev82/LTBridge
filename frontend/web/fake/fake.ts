// A fake LTBridge server for the tests: a request goes in, an answer comes out, no network.
// The unit tests use it through `fetch.ts`, the browser tests through `page.route`.
import { countChars, utf8Bytes } from "../src/core/text";
import type {
  BridgeInfo,
  Detected,
  Language,
  Plan,
  PlanPiece,
  TranslateRequest,
} from "../src/core/types";

export type Scenario =
  | "normal"
  | "cacheHits"
  | "fallbackMark"
  | "busy429"
  | "down503"
  | "networkCut"
  | "key403"
  | "noPlan"
  | "unchanged";

export type FakeRequest = {
  method: string;
  path: string;
  search: string;
  headers: Record<string, string>;
  body: string;
};

export type FakeResponse =
  | { status: number; headers: Record<string, string>; body: string }
  | { cut: true };

export type FakeOptions = {
  pieceChars?: number;
  parallel?: number;
  planBytes?: number;
  requestBytes?: number;
  charLimit?: number;
  /** What `/bridge/info` says. Only the scenario `key403` refuses a request. */
  keyRequired?: boolean;
  key?: string;
  /** `/translate` returns the text that it got. */
  echo?: boolean;
  /** Each `/translate` answer waits for `release()`. */
  hold?: boolean;
  /** The protocol that a test gives to the page. The fake itself does not use it. */
  http?: "h2" | "http/1.1";
  keptAttributeTexts?: number;
  keptScriptTexts?: number;
  /** The status of each `/translate_plan` answer. */
  planStatus?: number;
  /** The value of `X-Translate-Repairs` in an answer that is not from the cache. */
  repairs?: number;
  /** The answers have no statistics headers, as an older server. */
  noStats?: boolean;
  /** The server has no response cache, as LTBridge alone: no `X-Translate-Cache` header. */
  noCache?: boolean;
  /** The piece at this place of the last plan gets a 400 with an error text. */
  refusePiece?: number;
  /**
   * In format html a line of tags only (`<body>`, `</ul>`) is copied, not sent, as the real
   * server copies a run of pure markup. Without it the fake copies only whitespace.
   */
  markupCopies?: boolean;
  /**
   * The plan has the mode `bytes` and pieces of about 200 characters, as the first plan of the
   * real server after an engine failure: it counts no tokens then.
   */
  bytesMode?: boolean;
  /**
   * As the real server with its split off: `/bridge/info` says no plan and no piece,
   * `/translate_plan` answers 501, and the field `piece` has no effect.
   */
  splitOff?: boolean;
  /**
   * The server has a configured price (cost protocol 1): `/bridge/info` has `price`, an answer
   * from the engine has the cost group of `PRICE`, and a cache hit has `X-Translate-Cost: 0`.
   */
  price?: boolean;
  /**
   * The engine reports cached input tokens (cost protocol 1): the value of
   * `X-Translate-Tokens-In-Cached` in an answer that is not from the cache.
   */
  cachedTokens?: number;
};

/** The configured price of the fake: 0.15 input, 0.60 output per 1,000,000 tokens. */
export const PRICE = {
  source: "config",
  currency: "USD",
  effective: "2026-09-10",
  input: "0.15",
  cachedInput: "0.15",
  output: "0.60",
  bands: [],
  noBandDates: [],
} as const;

/** The piece size of the real server in the mode `bytes`: its smallest piece size. */
export const BYTES_PIECE_CHARS = 200;
/** The text of a 503 of the real server when its engine does not answer starts so. */
export const UNREACHABLE = "LLM API unreachable:";

const MODEL = "fake-model";
const DETECTED: Detected = { confidence: 99, language: "en" };
const CODES = ["en", "ru", "et", "zh", "ar"];
const NAMES = ["English", "Russian", "Estonian", "Chinese", "Arabic"];
const LANGUAGES: Language[] = CODES.map((code, i) => ({
  code,
  name: NAMES[i] ?? code,
  targets: CODES,
}));

/** Upper case outside `<...>`. */
export function fakeTranslate(q: string): string {
  return q.replace(/(<[^<>]*>)|[^<]+|</g, (part, tag) => (tag ? part : part.toUpperCase()));
}

/** A line of tags only, with no text outside the tags. */
const MARKUP_LINE = /^[ \t\r]*(?:<[^<>]*>[ \t\r]*)+$/;

/**
 * The pieces again, with each line of tags only in a sent piece copied. The parts of a sent piece
 * between such lines are sent, each without its outer whitespace. Neighbouring copies become one.
 */
function copyMarkup(q: string, plan: PlanPiece[], requestBytes: number): PlanPiece[] {
  const out: PlanPiece[] = [];
  const add = (o: number, n: number, t: boolean) => {
    if (n <= 0) return;
    const last = out.at(-1);
    if (!t && last && !last.t) {
      last.n += n;
      return;
    }
    const piece: PlanPiece = { o, n, t };
    if (t && utf8Bytes(q.slice(o, o + n)) > requestBytes) piece.x = true;
    out.push(piece);
  };
  const send = (from: number, to: number) => {
    const text = q.slice(from, to);
    const lead = text.length - text.trimStart().length;
    const core = text.trim().length;
    add(from, lead, false);
    add(from + lead, core, true);
    add(from + lead + core, text.length - lead - core, false);
  };

  for (const piece of plan) {
    if (!piece.t) {
      add(piece.o, piece.n, false);
      continue;
    }
    const end = piece.o + piece.n;
    let from = piece.o; // The start of the part that is not sent yet.
    for (const line of q.slice(piece.o, end).matchAll(/[^\n]+\n?|\n/g)) {
      const start = piece.o + line.index;
      if (!MARKUP_LINE.test(line[0].replace(/\n$/, ""))) continue;
      send(from, start);
      add(start, line[0].length, false);
      from = start + line[0].length;
    }
    send(from, end);
  }
  return out;
}

/**
 * Cuts a text that is too long at its blank lines, then at spaces. All whitespace there is copied.
 * With `markup` (format html and the option `markupCopies`) each line of tags only is copied too.
 */
export function fakePlan(
  q: string,
  pieceChars: number,
  requestBytes: number,
  markup = false,
): Plan {
  const pieces: PlanPiece[] = [];
  const chars = countChars(q);
  const whole = countChars(q.trim()) <= pieceChars;
  let start = 0; // The first word of the open piece,
  let end = 0; // the end of its last word,
  let size = 0; // and its length in characters. 0 = no open piece.

  const copy = (from: number, to: number) => {
    if (to > from) pieces.push({ o: from, n: to - from, t: false });
  };
  const close = () => {
    if (size === 0) return;
    const piece: PlanPiece = { o: start, n: end - start, t: true };
    if (utf8Bytes(q.slice(start, end)) > requestBytes) piece.x = true;
    pieces.push(piece);
  };

  for (const word of q.matchAll(/\S+/g)) {
    const gap = q.slice(end, word.index);
    const blankLine = gap.split("\n").length > 2;
    const grown = size + countChars(gap) + countChars(word[0]);
    if (size > 0 && grown <= pieceChars && (whole || !blankLine)) {
      size = grown;
    } else {
      close();
      copy(end, word.index);
      start = word.index;
      size = countChars(word[0]);
    }
    end = word.index + word[0].length;
  }
  close();
  copy(end, q.length);

  return {
    bytes: utf8Bytes(q),
    chars,
    keptAttributeTexts: 0,
    keptScriptTexts: 0,
    mode: "tokens",
    offsetUnit: "utf16",
    pieceChars: whole ? chars : pieceChars,
    // A text that goes whole is one sent piece, also in format html.
    pieces: markup && !whole ? copyMarkup(q, pieces, requestBytes) : pieces,
    requestBytes,
  };
}

function json(status: number, body: unknown, headers: Record<string, string> = {}): FakeResponse {
  return {
    status,
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(body),
  };
}

export function createFake(scenario: Scenario | Scenario[], options: FakeOptions = {}) {
  const pieceChars = options.pieceChars ?? 400;
  const requestBytes = options.requestBytes ?? 131072;
  const log: FakeRequest[] = [];

  let rules = new Set([scenario].flat());
  /** The requests of each path since the last `set`. */
  let asked = new Map<string, number>();
  /** The pieces to send of the last plan. */
  let sent: { text: string; answered: boolean }[] = [];

  let open = 0;
  let peak = 0;
  /** How many `/translate` answers can go without a wait. */
  let free = options.hold ? 0 : Number.POSITIVE_INFINITY;
  const waiting: (() => void)[] = [];

  function turn(signal?: AbortSignal): Promise<void> {
    if (free > 0) {
      free--;
      return Promise.resolve();
    }
    return new Promise((go) => {
      waiting.push(go);
      signal?.addEventListener("abort", () => {
        const place = waiting.indexOf(go);
        if (place >= 0) waiting.splice(place, 1);
        go();
      });
    });
  }

  const split = options.splitOff !== true;

  function info(now: Set<Scenario>): BridgeInfo {
    return {
      features: { modelSelect: false, piece: split, plan: split },
      keyRequired: now.has("key403") || (options.keyRequired ?? false),
      limits: {
        parallel: options.parallel ?? 8,
        planBytes: options.planBytes ?? 5_000_000,
        requestBytes,
      },
      model: { id: MODEL, maxModelLen: split ? 8192 : null },
      ...(options.price && { price: PRICE }),
      version: "0.5.0",
    };
  }

  function plan(body: TranslateRequest): FakeResponse {
    const status = options.planStatus ?? 200;
    if (status !== 200) return json(status, { error: `The fake answers ${status}` });
    const size = options.bytesMode ? BYTES_PIECE_CHARS : pieceChars;
    const markup = options.markupCopies === true && body.format === "html";
    const made = fakePlan(body.q, size, requestBytes, markup);
    if (options.bytesMode) made.mode = "bytes";
    sent = made.pieces
      .filter((piece) => piece.t)
      .map((piece) => ({ text: body.q.slice(piece.o, piece.o + piece.n), answered: false }));
    return json(200, {
      ...made,
      ...(body.source === "auto" && { detectedLanguage: DETECTED }),
      keptAttributeTexts: options.keptAttributeTexts ?? 0,
      keptScriptTexts: options.keptScriptTexts ?? 0,
    });
  }

  /** The field `piece` counts only with the split on, as on the real server. */
  const isPiece = (body: TranslateRequest) => split && body.piece === true;

  /** The place of a piece in the last plan, from 0. -1 = this text is not a piece of it. */
  function placeOf(body: TranslateRequest): number {
    if (!isPiece(body)) return -1;
    const next = sent.findIndex((piece) => piece.text === body.q && !piece.answered);
    return next >= 0 ? next : sent.findIndex((piece) => piece.text === body.q);
  }

  function translate(body: TranslateRequest, now: Set<Scenario>): FakeResponse {
    const { q } = body;
    const place = placeOf(body);
    if (now.has("networkCut") && place === 13) return { cut: true };
    if (place >= 0 && place === options.refusePiece) {
      return json(400, { error: "The fake refuses this piece" });
    }
    const piece = sent[place];
    if (piece) piece.answered = true;

    const marked = now.has("fallbackMark") && (place === 6 || place === 17);
    const same = marked || now.has("unchanged") || options.echo;
    const text = same ? q : fakeTranslate(q);
    // As the real server, which polishes the answer to a whole text but not to a piece.
    const polished = isPiece(body) ? text : text.trim();
    const hit = now.has("cacheHits") && (!isPiece(body) || place % 9 === 4);
    const tokens = String(Math.ceil(countChars(q) / 4));
    const stats: Record<string, string> = hit
      ? { "X-Translate-Time-Ms": "2", "X-Translate-Cache": "hit" }
      : {
          "X-Translate-Time-Ms": "250",
          "X-Translate-Model": MODEL,
          "X-Translate-Calls": "1",
          "X-Translate-Units": "0",
          "X-Translate-Repairs": String(options.repairs ?? 0),
          "X-Translate-Tokens-In": tokens,
          "X-Translate-Tokens-Out": tokens,
          ...(!options.noCache && { "X-Translate-Cache": "miss" }),
        };
    if (options.price) {
      // 150 + 600 nano-units for each token in and out: the base rates of PRICE.
      const cost = hit
        ? { "X-Translate-Cost": "0" }
        : {
            "X-Translate-Cost": String(Number(tokens) * 750),
            "X-Translate-Cost-Currency": PRICE.currency,
            "X-Translate-Cost-Source": PRICE.source,
            "X-Translate-Cost-Date": PRICE.effective,
          };
      Object.assign(stats, { "X-Translate-Cost-Protocol": "1", ...cost });
    }
    if (options.cachedTokens !== undefined && !hit) {
      Object.assign(stats, {
        "X-Translate-Cost-Protocol": "1",
        "X-Translate-Tokens-In-Cached": String(options.cachedTokens),
      });
    }
    return json(
      200,
      {
        ...(body.source === "auto" && { detectedLanguage: DETECTED }),
        ...(marked && { fallback: "incomplete" }),
        translatedText: polished,
        ...(marked && { untranslatedChars: countChars(q) }),
      },
      options.noStats ? {} : { "X-Translate-Stats": "1", ...stats },
    );
  }

  function answer(req: FakeRequest, now: Set<Scenario>, count: number): FakeResponse {
    if (now.has("down503")) {
      return json(503, { error: `${UNREACHABLE} the fake engine does not answer` });
    }
    if (now.has("busy429") && count <= 3) {
      return json(429, { error: "Too many requests" }, { "Retry-After": "1" });
    }
    const noPlan = now.has("noPlan") || now.has("unchanged");
    const route = `${req.method} ${req.path}`;
    if (route === "GET /languages") return json(200, LANGUAGES);
    if (route === "GET /frontend/settings") {
      return json(200, { charLimit: options.charLimit ?? 5000, keyRequired: false });
    }
    if (route === "GET /bridge/info" && !noPlan) return json(200, info(now));
    if (route === "POST /translate_plan" && !split) return json(501, { error: "Not implemented" });
    if (route === "POST /translate" || (route === "POST /translate_plan" && !noPlan)) {
      const body: TranslateRequest = JSON.parse(req.body);
      // The real server checks the fields before the key.
      if (typeof body.q !== "string" || body.q.trim() === "") {
        return json(400, { error: "Invalid request: missing q parameter" });
      }
      const keyFits = options.key !== undefined && body.api_key === options.key;
      if (now.has("key403") && !keyFits) return json(403, { error: "Invalid API key" });
      return req.path === "/translate" ? translate(body, now) : plan(body);
    }
    return json(404, { error: "Not found" });
  }

  return {
    log,
    /** The highest number of `/translate` requests that were open at one time. */
    peak: () => peak,

    /** `signal` is for a client that closes its connection: the request is then not open any more. */
    async handle(req: FakeRequest, signal?: AbortSignal): Promise<FakeResponse> {
      log.push(req);
      // `set` changes only later requests, so these two are read before the wait.
      const now = rules;
      const count = (asked.get(req.path) ?? 0) + 1;
      asked.set(req.path, count);
      if (req.path !== "/translate") return answer(req, now, count);

      open++;
      peak = Math.max(peak, open);
      await turn(signal);
      open--;
      return signal?.aborted ? { cut: true } : answer(req, now, count);
    },

    /** Lets `count` answers go, also later ones. Without `count`: all, now and later. */
    release(count = Number.POSITIVE_INFINITY, order: "first" | "last" = "first"): void {
      free += count;
      while (free > 0) {
        const go = order === "last" ? waiting.pop() : waiting.shift();
        if (!go) return;
        free--;
        go();
      }
    },

    set(next: Scenario | Scenario[]): void {
      rules = new Set([next].flat());
      asked = new Map();
    },
  };
}
