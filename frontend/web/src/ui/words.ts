// The words for the states and the languages.
import type { HistoryEntry } from "../core/history";
import type { Piece } from "../core/runner";
import type { Language, PieceStatus } from "../core/types";

export const STATE: Record<PieceStatus, string> = {
  wait: "Waiting",
  run: "In progress",
  ok: "Translated",
  cache: "From cache",
  mark: "Not translated, source text kept",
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

/** Why a piece is not translated. */
export function reasonOf({ why, message, status }: Piece): string {
  return why === "too-long" ? TOO_LONG : (message ?? STATE[status]);
}

/** The name of the state of a piece. The text of an error is not in it. */
export const stateNameOf = ({ why, status }: Piece): string =>
  why === "too-long" ? TOO_LONG : STATE[status];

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

/** `English to Russian`. After "Detect language" the pieces know the language that was found. */
export function directionOf(languages: Language[], entry: HistoryEntry): string {
  const source = entry.run?.input.source ?? entry.source;
  const from = source === "auto" ? "Detected language" : languageName(languages, source);
  return `${from} to ${languageName(languages, entry.target)}`;
}
