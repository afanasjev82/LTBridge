// The words for the states and the languages.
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

/** Why a piece is not translated. */
export const reasonOf = (piece: Piece): string => piece.message ?? STATE[piece.status];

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
