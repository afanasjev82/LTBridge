// Joins the pieces into the text that the user copies and downloads, and names the result file.
import type { Piece } from "./runner";
import type { Format, PlanPiece } from "./types";

export type Eol = "crlf" | "lf" | "mixed";

/** "crlf": each "\n" follows "\r", and one exists. */
export function detectEol(text: string): Eol {
  const all = (text.match(/\n/g) ?? []).length;
  if (all === 0) return "lf";
  const crlf = (text.match(/\r\n/g) ?? []).length;
  if (crlf === all) return "crlf";
  return crlf === 0 ? "lf" : "mixed";
}

const withCrlf = (out: string): string => out.replace(/(?<!\r)\n/g, "\r\n");

const placeOf = ({ o, n }: { o: number; n: number }) => `${o} ${n}`;

/**
 * The text with each translated piece in its place. `plan: null` is one answer for the whole text.
 * A part with no answer for exactly this place, or with an empty one, keeps its source text.
 * With `eol: "crlf"` each answer gets the line ends of the file. A source slice is never changed.
 * The server removes the outer whitespace of the one answer, so with `plan: null` the outer
 * whitespace of the source goes around it.
 */
export function joinResult(
  text: string,
  plan: PlanPiece[] | null,
  pieces: Piece[],
  eol: Eol = "lf",
): string {
  const withEol = (out: string) => (eol === "crlf" ? withCrlf(out) : out);
  const outOf = new Map(pieces.map((piece) => [placeOf(piece), piece.out]));
  if (plan === null) {
    const out = outOf.get(placeOf({ o: 0, n: text.length }))?.trim();
    if (!out) return text;
    const lead = text.length - text.trimStart().length;
    const tail = text.trimEnd().length;
    return text.slice(0, lead) + withEol(out) + text.slice(Math.max(lead, tail));
  }
  let result = "";
  for (const each of plan) {
    const out = each.t ? outOf.get(placeOf(each)) : null;
    if (out?.trim()) result += withEol(out);
    else result += text.slice(each.o, each.o + each.n);
  }
  return result;
}

/** `<stem>.<target>.<ext>`, with `.incomplete-<translated>-of-<total>` before the extension. */
export function resultName(
  fileName: string | null,
  target: string,
  format: Format,
  translated: number,
  total: number,
): string {
  const dot = fileName ? fileName.lastIndexOf(".") : -1;
  const stem = fileName ? (dot > 0 ? fileName.slice(0, dot) : fileName) : "translation";
  const ext = fileName && dot > 0 ? fileName.slice(dot + 1) : format === "html" ? "html" : "txt";
  const mark = translated === total ? "" : `.incomplete-${translated}-of-${total}`;
  return `${stem}.${target}${mark}.${ext}`;
}
