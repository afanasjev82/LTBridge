// The JSON shapes of the server (docs/bridge-api.md) and the words that the page uses for them.

export type Format = "text" | "html";
export type Detected = { confidence: number; language: string };

/** One piece of a plan. `o` and `n` are in UTF-16 units, as JavaScript counts. */
export type PlanPiece = { o: number; n: number; t: boolean; x?: true };
export type Plan = {
  bytes: number;
  chars: number;
  detectedLanguage?: Detected;
  keptAttributeTexts: number;
  keptScriptTexts: number;
  mode: "tokens" | "bytes" | "fixed";
  offsetUnit: "utf16";
  pieceChars: number;
  pieces: PlanPiece[];
  requestBytes: number;
};

/** The price of the model (docs/cost-headers.md, "GET /bridge/info"). Rates per 1,000,000 tokens. */
export type Price = {
  source: "config" | "engine";
  currency: string;
  effective: string | null;
  input: string;
  cachedInput: string;
  output: string;
};

/** `price`: null = no price for the model, undefined = an older server without the field. */
export type BridgeInfo = {
  features: { modelSelect: boolean; piece: boolean; plan: boolean };
  keyRequired: boolean;
  limits: { parallel: number; planBytes: number; requestBytes: number };
  model: { id: string; maxModelLen: number | null };
  price?: Price | null;
  version: string;
};

export type Language = { code: string; name: string; targets: string[] };

export type TranslateRequest = {
  q: string;
  source: string;
  target: string;
  format: Format;
  piece?: true;
  no_cache?: true;
  api_key?: string;
};

/** `legacy` is a server without the plan route, or one with the split off. */
export type ServerCaps =
  | { kind: "bridge"; info: BridgeInfo }
  | { kind: "legacy"; charLimit: number; info: BridgeInfo | null };

/** The `X-Translate-*` headers of one answer. A missing field was not reported. */
export type Stats = {
  timeMs?: number;
  model?: string;
  calls?: number;
  units?: number;
  repairs?: number;
  tokensIn?: number;
  tokensOut?: number;
  cache?: "hit" | "miss" | "bypass";
  /** The cost headers (docs/cost-headers.md), only with `X-Translate-Cost-Protocol: 1`. */
  costProtocol?: 1;
  tokensInCached?: number;
  tokensReasoning?: number;
  /** The estimated cost in whole nano-units (10^-9) of `costCurrency`. */
  cost?: number;
  costCurrency?: string;
  costSource?: "config" | "engine";
  costDate?: string;
};

export type PieceStatus = "wait" | "run" | "ok" | "cache" | "mark" | "fail";
export type Why = "fallback" | "refused" | "too-long" | "unchanged" | "empty";
