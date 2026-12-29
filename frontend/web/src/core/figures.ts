// The numbers of the footer, the plates of the pier and the memory of the speed of a model.
import type { Piece, RunState } from "./runner";
import type { PieceStatus, Price } from "./types";

/** A null figure was not reported. The page shows it as "not reported", never as 0. */
export type Figures = {
  charsDone: number | null;
  charsTotal: number;
  timeMs: number | null;
  leftMs: number | null;
  tokensIn: number | null;
  tokensOut: number | null;
  tokensTotal: number | null;
  /** The input tokens that the engine took from its cache. */
  tokensCached: number | null;
  speed: number | null;
};

const FINISHED: PieceStatus[] = ["ok", "cache", "mark", "fail"];
const MIN_DONE_FOR_ESTIMATE = 3;

const isFinished = (piece: Piece) => FINISHED.includes(piece.status);
const sumChars = (pieces: Piece[]) => pieces.reduce((sum, piece) => sum + piece.chars, 0);

/** The pieces that report both token numbers. */
const reportingTokens = (pieces: Piece[]) =>
  pieces.filter(
    (piece) => piece.stats?.tokensIn !== undefined && piece.stats?.tokensOut !== undefined,
  );

/** The sum of one token field over the pieces that report both token numbers. */
function tokenSum(pieces: Piece[], field: "tokensIn" | "tokensOut"): number | null {
  const reporting = reportingTokens(pieces);
  if (reporting.length === 0) return null;
  return reporting.reduce((sum, piece) => sum + (piece.stats?.[field] ?? 0), 0);
}

/**
 * The cached input tokens of the pieces that `tokenSum` counts. Null = not known: one of them has
 * input tokens and no cached count (docs/cost-headers.md, rule 3). A sum without it would be too low.
 */
function cachedSum(pieces: Piece[]): number | null {
  const reporting = reportingTokens(pieces);
  if (reporting.length === 0) return null;
  let sum = 0;
  for (const { stats } of reporting) {
    // No input tokens, for example a cache hit: nothing can be cached.
    if (stats?.tokensIn === 0) continue;
    if (stats?.tokensInCached === undefined) return null;
    sum += stats.tokensInCached;
  }
  return sum;
}

/**
 * The Cost figure (docs/cost-headers.md, "The page"): the sum of `X-Translate-Cost` of the pieces
 * with an answer, in whole nano-units, with the currency and the date of the price.
 */
export type CostFigure = { nano: bigint; currency: string | null; date: string | null };

/**
 * The cost of the pieces that have an answer. Null = not reported: no piece has an answer yet, one
 * has no cost, a piece failed or was refused (its engine calls are not known), or two have
 * different currencies. It is never 0 for a cost that is not known. A cost of 0 without a currency
 * (a cache hit, a piece with no engine call) adds 0 and does not count for the currency. The date
 * is that of the pieces when they agree, else that of `price` when no piece has one and the
 * currencies agree. A piece that was tried again counts with its last answer only.
 */
export function costOf(pieces: Piece[], price: Price | null = null): CostFigure | null {
  if (pieces.some((piece) => piece.status === "fail" || piece.why === "refused")) return null;
  const answered = pieces.filter((piece) => piece.stats !== null);
  if (answered.length === 0) return null;
  let nano = 0n;
  const currencies = new Set<string>();
  const dates = new Set<string>();
  for (const { stats } of answered) {
    if (stats?.cost === undefined) return null;
    nano += BigInt(stats.cost);
    if (stats.costCurrency !== undefined) currencies.add(stats.costCurrency);
    if (stats.costDate !== undefined) dates.add(stats.costDate);
  }
  if (currencies.size > 1) return null;
  const currency = [...currencies][0] ?? null;
  let date: string | null = dates.size === 1 ? ([...dates][0] ?? null) : null;
  if (dates.size === 0 && price?.effective && (currency === null || currency === price.currency)) {
    date = price.effective;
  }
  return { nano, currency, date };
}

/** A cost in nano-units as an exact decimal of the currency unit, with no trailing zeros. */
export function fmtCost(nano: bigint): string {
  const whole = nano / 1_000_000_000n;
  const part = (nano % 1_000_000_000n).toString().padStart(9, "0").replace(/0+$/, "");
  const wholeText = whole.toLocaleString("en-US");
  return part === "" ? wholeText : `${wholeText}.${part}`;
}

/**
 * The repairs that the finished pieces report. Null = no finished piece reports them, also when no
 * answer had statistics. Before the start (`started` false) nothing is repaired yet, so it is 0.
 */
export function repairsOf(pieces: Piece[], started: boolean): number | null {
  if (!started) return 0;
  const reporting = pieces.filter(
    (piece) => isFinished(piece) && piece.stats?.repairs !== undefined,
  );
  if (reporting.length === 0) return null;
  return reporting.reduce((sum, piece) => sum + (piece.stats?.repairs ?? 0), 0);
}

/**
 * The finished pieces from the cache. Null = no finished piece names a cache state: LTBridge alone
 * has no response cache, so its answers have no `X-Translate-Cache`. Before the start it is 0.
 */
export function cacheOf(pieces: Piece[], started: boolean): number | null {
  if (!started) return 0;
  const reporting = pieces.filter(
    (piece) => isFinished(piece) && (piece.status === "cache" || piece.stats?.cache !== undefined),
  );
  if (reporting.length === 0) return null;
  return reporting.filter((piece) => piece.status === "cache").length;
}

/** `copiedChars` is the size of the pieces that the page copies and does not send. */
export function figures(run: RunState, copiedChars: number, nowMs: number): Figures {
  const { pieces } = run;
  const finished = pieces.filter(isFinished);
  const charsDone = run.phase === "done" ? null : sumChars(finished) + copiedChars;
  const open = run.startedAtMs === null ? 0 : Math.max(0, nowMs - run.startedAtMs);
  const timeMs = run.activeMs + open;

  let leftMs: number | null = null;
  if (run.phase === "running" && run.doneThisRun >= MIN_DONE_FOR_ESTIMATE && timeMs > 0) {
    // A piece that is too long is finished from the start and takes no time.
    const sent = finished.filter((piece) => piece.why !== "too-long");
    // `timeMs` also has the time before a load, so each sent piece counts. After a retry
    // `doneThisRun` can be higher: work that was done again took time too. Its size is not known,
    // so it is the mean.
    const meanChars = sent.length === 0 ? 0 : sumChars(sent) / sent.length;
    const doneChars = meanChars * Math.max(run.doneThisRun, sent.length);
    const left = sumChars(pieces.filter((piece) => !isFinished(piece)));
    if (doneChars > 0) leftMs = Math.round((left / doneChars) * timeMs);
  }

  const tokensIn = tokenSum(pieces, "tokensIn");
  const tokensOut = tokenSum(pieces, "tokensOut");
  const speed = tokensOut !== null && timeMs > 0 ? tokensOut / (timeMs / 1000) : null;

  return {
    charsDone,
    charsTotal: sumChars(pieces) + copiedChars,
    timeMs,
    leftMs,
    tokensIn,
    tokensOut,
    tokensTotal: tokensIn !== null && tokensOut !== null ? tokensIn + tokensOut : null,
    tokensCached: cachedSum(pieces),
    speed,
  };
}

export type Plate = {
  from: number;
  to: number;
  chars: number;
  share: number;
  status: PieceStatus;
};

const WORST: PieceStatus[] = ["fail", "mark", "run", "wait", "cache", "ok"];

/** More plates would be too thin. */
export const MAX_PLATES = 120;

/** One plate for each piece up to `max`. Above, one plate for `ceil(count / max)` neighbours. */
export function groupPlates(pieces: Piece[], max = MAX_PLATES): Plate[] {
  const size = Math.max(1, Math.ceil(pieces.length / max));
  const plates: Plate[] = [];
  for (let at = 0; at < pieces.length; at += size) {
    const group = pieces.slice(at, at + size);
    const chars = sumChars(group);
    const done = sumChars(group.filter(isFinished));
    const status = WORST.find((s) => group.some((piece) => piece.status === s)) ?? "wait";
    plates.push({
      from: at,
      to: at + group.length - 1,
      chars,
      share: chars === 0 ? 0 : done / chars,
      status,
    });
  }
  return plates;
}

/** The narrowest plate and the gap between two plates, in CSS pixels. tokens.css has the same. */
export const MIN_PLATE_PX = 4;
export const PLATE_GAP_PX = 2;

/** The number of plates that fit a deck of this width, at most MAX_PLATES. 0 = not measured yet. */
export function maxPlatesFor(width: number): number {
  if (!(width > 0)) return MAX_PLATES;
  const fit = Math.floor((width + PLATE_GAP_PX) / (MIN_PLATE_PX + PLATE_GAP_PX));
  return Math.max(1, Math.min(MAX_PLATES, fit));
}

/** The piece that a plate selects: the first with no answer, else the first marked one, else the first. */
export function pieceOfPlate(pieces: Piece[], { from, to }: Plate): number {
  const group = pieces.slice(from, to + 1);
  const worst = group.find((p) => p.status === "fail") ?? group.find((p) => p.status === "mark");
  return worst?.i ?? from;
}

/** The share of the sent characters that are finished, whole, from 0 to 100. */
export function percent(run: RunState): number {
  const total = sumChars(run.pieces);
  if (total === 0) return 0;
  // First the product: 29 / 100 * 100 is less than 29.
  return Math.floor((sumChars(run.pieces.filter(isFinished)) * 100) / total);
}

/** The highest multiple of 10 that the progress passed, or null. */
export function spokenStep(before: number, after: number): number | null {
  const step = Math.floor(Math.min(after, 100) / 10) * 10;
  return step > 0 && step > before ? step : null;
}

export type Kv = {
  getItem(k: string): string | null;
  setItem(k: string, v: string): void;
  removeItem?(k: string): void;
};

const SPEED_KEY = "ltbridge.speed.v1";

function readSpeeds(kv: Kv): Record<string, number> {
  try {
    const parsed: unknown = JSON.parse(kv.getItem(SPEED_KEY) ?? "{}");
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) return {};
    return parsed as Record<string, number>;
  } catch {
    return {};
  }
}

/**
 * Keeps the speed of a model for the time estimate of a text: the characters (code points) of the
 * source text of its translated pieces per second of active run time (see `keepSpeed` in the
 * controller). It is not the Speed of the footer, which is output tokens per second. A store that
 * fails is ignored.
 */
export function saveSpeed(kv: Kv | null, model: string, charsPerSecond: number): void {
  if (kv === null || !Number.isFinite(charsPerSecond) || charsPerSecond <= 0) return;
  try {
    kv.setItem(SPEED_KEY, JSON.stringify({ ...readSpeeds(kv), [model]: charsPerSecond }));
  } catch {
    // The memory is optional.
  }
}

export function estimateMs(kv: Kv | null, model: string, chars: number): number | null {
  if (kv === null) return null;
  const speed = readSpeeds(kv)[model];
  if (typeof speed !== "number" || !Number.isFinite(speed) || speed <= 0) return null;
  return Math.round((chars / speed) * 1000);
}

const SHORT_TIME_MS = 10_000;

// "+ 0" makes 0 from -0.
export const fmtNumber = (n: number): string => (Math.round(n) + 0).toLocaleString("en-US");

/** A speed is never shown as 0. Below 10 it has one decimal. */
export function fmtSpeed(perSecond: number): string {
  if (perSecond < 0.1) return "under 0.1";
  const tenths = Math.round(perSecond * 10) / 10;
  return tenths < 10 ? tenths.toFixed(1) : fmtNumber(perSecond);
}

/** The size of a file. 1 KB is 1,000 bytes. */
export function fmtBytes(bytes: number): string {
  if (bytes < 1000) return bytes === 1 ? "1 byte" : `${bytes} bytes`;
  const kilo = Math.round(bytes / 1000);
  if (kilo < 1000) return `${kilo} KB`;
  const mega = bytes / 1e6;
  return `${mega < 9.95 ? mega.toFixed(1) : fmtNumber(mega)} MB`;
}

export function fmtClock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

/** A time that passed. A short one has tenths. */
export function fmtTime(ms: number): string {
  if (ms < 100) return "under 0.1 s";
  return ms < SHORT_TIME_MS ? `${(ms / 1000).toFixed(1)} s` : fmtClock(ms);
}

export function fmtAbout(ms: number): string {
  const seconds = Math.max(1, Math.round(ms / 1000));
  return seconds < 60 ? `about ${seconds} s` : `about ${Math.round(seconds / 60)} min`;
}
