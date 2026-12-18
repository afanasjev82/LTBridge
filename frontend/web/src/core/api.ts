// The client of the server API. It returns each failure as a value: no call rejects.
import type {
  BridgeInfo,
  Detected,
  Language,
  Plan,
  PlanPiece,
  Stats,
  TranslateRequest,
} from "./types";

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export type ApiError =
  | { kind: "busy"; retryAfterS: number | null }
  | { kind: "key" }
  | { kind: "gone"; status: number | null }
  | { kind: "refused"; status: number; message: string }
  | { kind: "aborted" };
export type Result<T> = { ok: true; value: T } | { ok: false; error: ApiError };

/** `fallback` is null only for a complete translation. An empty string is also a mark. */
export type TranslateAnswer = {
  text: string;
  fallback: string | null;
  detected: Detected | null;
  stats: Stats;
};

export type Api = {
  /** null = a server without this path. */
  info(signal?: AbortSignal): Promise<Result<BridgeInfo | null>>;
  settings(signal?: AbortSignal): Promise<Result<{ charLimit: number }>>;
  languages(signal?: AbortSignal): Promise<Result<Language[]>>;
  plan(req: TranslateRequest, signal?: AbortSignal): Promise<Result<Plan>>;
  translate(req: TranslateRequest, signal?: AbortSignal): Promise<Result<TranslateAnswer>>;
};

const LONGEST_RETRY_AFTER_S = 60;
const LAST_STEP_MS = 15_000;
const FIRST_STEP_MS = 1000;
const STEPS_MS = [FIRST_STEP_MS, 2000, 4000, 8000];

/** The wait before the next try, at least the first step. `attempt` counts from 0. */
export function backoffMs(attempt: number, retryAfterS: number | null): number {
  if (retryAfterS !== null) return Math.max(FIRST_STEP_MS, retryAfterS * 1000);
  return STEPS_MS[attempt] ?? LAST_STEP_MS;
}

/** Only whole seconds from 0 to 60. A date or a long wait gives null. */
function readRetryAfter(headers: Headers): number | null {
  const value = headers.get("Retry-After") ?? "";
  if (!/^[0-9]+$/.test(value)) return null;
  const seconds = Number(value);
  return seconds <= LONGEST_RETRY_AFTER_S ? seconds : null;
}

/** The statistics of protocol 1 (docs/stats-headers.md). A bad value counts as absent. */
export function readStats(headers: Headers): Stats {
  const stats: Stats = {};
  if (headers.get("X-Translate-Stats") !== "1") return stats;

  const numbers = [
    ["timeMs", "Time-Ms"],
    ["calls", "Calls"],
    ["units", "Units"],
    ["repairs", "Repairs"],
    ["tokensIn", "Tokens-In"],
    ["tokensOut", "Tokens-Out"],
  ] as const;
  for (const [field, name] of numbers) {
    const value = headers.get(`X-Translate-${name}`) ?? "";
    if (/^[0-9]{1,9}$/.test(value)) stats[field] = Number(value);
  }
  const model = headers.get("X-Translate-Model") ?? "";
  if (/^[A-Za-z0-9._:/@+-]{1,96}$/.test(model)) stats.model = model;
  const cache = headers.get("X-Translate-Cache");
  if (cache === "hit" || cache === "miss" || cache === "bypass") stats.cache = cache;
  return stats;
}

// The shapes of the answers. A proxy or an older server can send any JSON with status 200.

type Json = Record<string, unknown>;

const isObject = (v: unknown): v is Json =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const isString = (v: unknown): v is string => typeof v === "string";
const isFlag = (v: unknown): v is boolean => typeof v === "boolean";
const isCount = (v: unknown): v is number => Number.isSafeInteger(v) && Number(v) >= 0;

const isDetected = (v: unknown): v is Detected =>
  isObject(v) && typeof v.confidence === "number" && isString(v.language);

const isPiece = (v: unknown): v is PlanPiece =>
  isObject(v) && isCount(v.o) && isCount(v.n) && isFlag(v.t) && (v.x === undefined || v.x === true);

const isPlan = (v: unknown): v is Plan =>
  isObject(v) &&
  [v.bytes, v.chars, v.keptAttributeTexts, v.keptScriptTexts, v.pieceChars, v.requestBytes].every(
    isCount,
  ) &&
  (v.mode === "tokens" || v.mode === "bytes" || v.mode === "fixed") &&
  v.offsetUnit === "utf16" &&
  (v.detectedLanguage === undefined || isDetected(v.detectedLanguage)) &&
  Array.isArray(v.pieces) &&
  v.pieces.every(isPiece);

const isInfo = (v: unknown): v is BridgeInfo =>
  isObject(v) &&
  isObject(v.features) &&
  [v.features.modelSelect, v.features.piece, v.features.plan, v.keyRequired].every(isFlag) &&
  isObject(v.limits) &&
  [v.limits.parallel, v.limits.planBytes, v.limits.requestBytes].every(isCount) &&
  isObject(v.model) &&
  isString(v.model.id) &&
  (v.model.maxModelLen === null || isCount(v.model.maxModelLen)) &&
  isString(v.version);

/** A negative `charLimit` is "no limit" (LibreTranslate sends -1). */
const isSettings = (v: unknown): v is { charLimit: number } =>
  isObject(v) && Number.isSafeInteger(v.charLimit);

const isLanguage = (v: unknown): v is Language =>
  isObject(v) &&
  isString(v.code) &&
  isString(v.name) &&
  Array.isArray(v.targets) &&
  v.targets.every(isString);

const isLanguages = (v: unknown): v is Language[] => Array.isArray(v) && v.every(isLanguage);

type TranslateBody = { translatedText: string; fallback?: unknown; detectedLanguage?: unknown };
const isTranslateBody = (v: unknown): v is TranslateBody =>
  isObject(v) && isString(v.translatedText);

/** The value of a JSON text, or undefined when it is not JSON. */
function parse(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

function fail<T>(error: ApiError): Result<T> {
  return { ok: false, error };
}

function errorOf(status: number, headers: Headers, body: unknown): ApiError {
  switch (status) {
    case 429:
      return { kind: "busy", retryAfterS: readRetryAfter(headers) };
    case 403:
      return { kind: "key" };
    case 502:
    case 503:
    case 504:
      return { kind: "gone", status };
    case 413:
      return { kind: "refused", status, message: "too long for this server" };
    default: {
      const message = isObject(body) && isString(body.error) ? body.error : "";
      return { kind: "refused", status, message: message || `HTTP ${status}` };
    }
  }
}

/** `getKey` gives the API key of the user, or null. The page reads it again for each request. */
export function createApi(fetchFn: FetchLike, getKey: () => string | null): Api {
  async function call<T>(
    path: string,
    init: RequestInit,
    fits: (body: unknown) => body is T,
  ): Promise<Result<{ body: T; headers: Headers }>> {
    let response: Response;
    let text: string;
    try {
      response = await fetchFn(path, init);
      text = await response.text();
    } catch {
      return fail(init.signal?.aborted ? { kind: "aborted" } : { kind: "gone", status: null });
    }
    if (init.signal?.aborted) return fail({ kind: "aborted" });
    const body = parse(text);
    if (response.status !== 200) return fail(errorOf(response.status, response.headers, body));
    if (!fits(body)) {
      const message = "The server sent an answer that the page cannot read";
      return fail({ kind: "refused", status: 200, message });
    }
    return { ok: true, value: { body, headers: response.headers } };
  }

  async function get<T>(
    path: string,
    fits: (body: unknown) => body is T,
    signal?: AbortSignal,
  ): Promise<Result<T>> {
    const answer = await call(path, { method: "GET", signal }, fits);
    return answer.ok ? { ok: true, value: answer.value.body } : answer;
  }

  function post(
    req: TranslateRequest,
    signal?: AbortSignal,
    headers: Record<string, string> = {},
  ): RequestInit {
    const { q, source, target, format } = req;
    const body: TranslateRequest = { q, source, target, format };
    if (req.piece) body.piece = true;
    if (req.no_cache) body.no_cache = true;
    const key = getKey();
    if (key !== null) body.api_key = key;
    return {
      method: "POST",
      headers: { "Content-Type": "application/json", ...headers },
      body: JSON.stringify(body),
      signal,
    };
  }

  return {
    async info(signal) {
      const answer = await get("/bridge/info", isInfo, signal);
      const missing = !answer.ok && answer.error.kind === "refused" && answer.error.status === 404;
      return missing ? { ok: true, value: null } : answer;
    },

    settings: (signal) => get("/frontend/settings", isSettings, signal),

    languages: (signal) => get("/languages", isLanguages, signal),

    async plan(req, signal) {
      const answer = await call("/translate_plan", post(req, signal), isPlan);
      return answer.ok ? { ok: true, value: answer.value.body } : answer;
    },

    async translate(req, signal) {
      const init = post(req, signal, { "X-Translate-Stats": "1" });
      const answer = await call("/translate", init, isTranslateBody);
      if (!answer.ok) return answer;
      const { body, headers } = answer.value;
      const mark = body.fallback ?? null;
      const value: TranslateAnswer = {
        text: body.translatedText,
        fallback: mark === null || isString(mark) ? mark : JSON.stringify(mark),
        detected: isDetected(body.detectedLanguage) ? body.detectedLanguage : null,
        stats: readStats(headers),
      };
      return { ok: true, value };
    },
  };
}
