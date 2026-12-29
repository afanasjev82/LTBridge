// How a text goes to the server: the way, the source language, and the check of a plan.
import type { BridgeInfo, Detected, Plan, ServerCaps } from "./types";

/** Up to this size a text goes in one request, without a plan. */
export const SHORT_BYTES = 4000;

const LEGACY_CHAR_LIMIT = 5000;
const HTTP1_PARALLEL = 5; // A browser opens only 6 connections to one server.

/** `short`, `whole` and `legacy` are one request with the whole text. */
export type Way = "short" | "whole" | "pieces" | "legacy";

/** A negative `charLimit` is no limit. */
export function capsFrom(info: BridgeInfo | null, charLimit: number | null): ServerCaps {
  if (info?.features.plan && info.features.piece) return { kind: "bridge", info };
  const limit = charLimit === null ? LEGACY_CHAR_LIMIT : charLimit;
  return { kind: "legacy", charLimit: limit < 0 ? Number.POSITIVE_INFINITY : limit, info };
}

/** True when the pieces cover the text exactly. `textLength` is in UTF-16 units. */
export function validatePlan(plan: Plan, textLength: number): boolean {
  if (plan.offsetUnit !== "utf16" || plan.pieces.length === 0) return false;
  let end = 0;
  for (const piece of plan.pieces) {
    if (piece.o !== end || !(piece.n > 0)) return false;
    end += piece.n;
  }
  return end === textLength;
}

/** A text that is not `short` needs its plan here. */
export function chooseWay(bytes: number, caps: ServerCaps, plan: Plan | null): Way {
  if (caps.kind === "legacy") return "legacy";
  const fits = bytes <= caps.info.limits.requestBytes;
  if (fits && bytes <= SHORT_BYTES) return "short";
  const sent = plan?.pieces.filter((piece) => piece.t).length ?? 0;
  return fits && sent <= 1 ? "whole" : "pieces";
}

/** The server gives English with confidence 0 when it finds no language. That is no language. */
export const foundOf = (found: Detected | null | undefined): Detected | null =>
  found && found.confidence > 0 ? found : null;

/** The `source` of the requests. All pieces of a text get the same language. */
export function sourceFor(way: Way, chosen: string, plan: Plan | null, target: string): string {
  if (chosen !== "auto" || way !== "pieces") return chosen;
  const detected = foundOf(plan?.detectedLanguage);
  // With the same code for both, the server returns the text unchanged.
  if (detected === null || detected.language === target) return "auto";
  return detected.language;
}

/** How many requests can be open at one time. `nextHopProtocol` is the one of the page itself. */
export function effectiveParallel(parallel: number, nextHopProtocol: string | undefined): number {
  const many = /^h[23]/.test(nextHopProtocol ?? "");
  return Math.max(1, many ? parallel : Math.min(parallel, HTTP1_PARALLEL));
}

/** The message for a text that is too large for this server, or null. */
export function sizeRefusal(bytes: number, caps: ServerCaps): string | null {
  // `planBytes: 0` is no limit.
  const limit =
    caps.kind === "legacy"
      ? caps.charLimit
      : caps.info.limits.planBytes || Number.POSITIVE_INFINITY;
  if (bytes <= limit) return null;
  const show = (count: number) => count.toLocaleString("en-US");
  return `This text has ${show(bytes)} bytes. This server takes at most ${show(limit)} bytes.`;
}
