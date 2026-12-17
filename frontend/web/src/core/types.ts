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

export type BridgeInfo = {
  features: { modelSelect: boolean; piece: boolean; plan: boolean };
  keyRequired: boolean;
  limits: { parallel: number; planBytes: number; requestBytes: number };
  model: { id: string; maxModelLen: number | null };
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
};

export type PieceStatus = "wait" | "run" | "ok" | "cache" | "mark" | "fail";
export type Why = "fallback" | "refused" | "too-long" | "unchanged" | "empty";
