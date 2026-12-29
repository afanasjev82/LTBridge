// The words for the states and the languages.
import { foundOf } from "../app/controller";
import { fmtNumber } from "../core/figures";
import type { HistoryEntry } from "../core/history";
import type { Piece } from "../core/runner";
import type { Detected, Language, PieceStatus } from "../core/types";

export const STATE: Record<PieceStatus, string> = {
  wait: "Waiting",
  run: "In progress",
  ok: "Translated",
  cache: "From cache",
  // A plate of several pieces. One piece has a closer name: stateNameOf.
  mark: "Not translated",
  fail: "No answer from the server",
};

/** After a new try of a piece that had a good translation already. */
export const NO_BETTER = "The new try gave no better result. The older translation stays.";

/** `Piece 7: Translated` or `Pieces 7 to 9: Translated`. The numbers start from 0 here. */
export function labelOf(from: number, to: number, status: PieceStatus): string {
  const pieces = from === to ? `Piece ${from + 1}` : `Pieces ${from + 1} to ${to + 1}`;
  return `${pieces}: ${STATE[status]}`;
}

const TOO_LONG = "Not translated, too long";
/** A marked piece with no answer: the result holds the source text. */
const KEPT = "Not translated, source text kept";
/** A marked piece with an answer: the result holds the text that the server returned. */
const POSSIBLY = "Possibly not translated";

/** The name of the state of a piece. The text of an error is not in it. */
export function stateNameOf({ why, status, out }: Piece): string {
  if (why === "too-long") return TOO_LONG;
  if (status === "mark") return out === null ? KEPT : POSSIBLY;
  return STATE[status];
}

/** `Piece 7: Possibly not translated`. */
export const labelOfPiece = (piece: Piece): string => `Piece ${piece.i + 1}: ${stateNameOf(piece)}`;

/** Why a piece is not translated. */
export function reasonOf(piece: Piece): string {
  return piece.why === "too-long" ? TOO_LONG : (piece.message ?? stateNameOf(piece));
}

/** `UTF-8` and `UTF-16LE` in capitals, the other names as the browser knows them. */
export const encodingName = (label: string): string =>
  /^utf-/i.test(label) ? label.toUpperCase() : label;

const browserNames = new Intl.DisplayNames("en", { type: "language" });

/** The name that the server gives. Before the server has answered: the name that the browser knows. */
export function languageName(languages: Language[], code: string): string {
  if (code === "auto") return "Detect language";
  const name = languages.find((language) => language.code === code)?.name;
  if (name !== undefined) return name;
  try {
    return browserNames.of(code) ?? code;
  } catch {
    return code;
  }
}

/**
 * The language that the server found: `English, 99 %`. `answered` is that of the answer, `ofPage` is
 * the valid one that the page has already, for example from the plan. The one of an opened entry has
 * no confidence.
 */
export function foundWords(
  languages: Language[],
  answered: Detected | undefined,
  ofPage: Detected | null,
): string {
  const found = foundOf(answered) ?? ofPage;
  if (found === null) return "not reported";
  const name = languageName(languages, found.language);
  return found.confidence > 0 ? `${name}, ${fmtNumber(found.confidence)} %` : name;
}

/** `English to Russian`. After "Detect language" the pieces know the language that was found. */
export function directionOf(languages: Language[], entry: HistoryEntry): string {
  const source = entry.run?.input.source ?? entry.source;
  const from = source === "auto" ? "Detected language" : languageName(languages, source);
  return `${from} to ${languageName(languages, entry.target)}`;
}
