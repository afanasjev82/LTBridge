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

// The scripts that put no space between two words. The list is the one of the server
// (`scripts/gen_unicode_data.mjs`). Script_Extensions gives a shared mark, for example the
// ideographic full stop, to each script that uses it. A mark that Latin uses too does not count.
const ofScript = (name: string) => String.raw`\p{Script_Extensions=${name}}`;
const NO_SPACE_SCRIPTS = "Han Hiragana Katakana Bopomofo Yi Thai Lao Khmer Myanmar Tibetan";
const NO_SPACE = new RegExp(
  `(?!${ofScript("Latin")})[${NO_SPACE_SCRIPTS.split(" ").map(ofScript).join("")}]`,
  "u",
);
const SENTENCE_MARK = /\p{Sentence_Terminal}/u;
const COMBINING_MARK = /\p{M}/u;
const WHITE_SPACE = /\p{White_Space}/u;
const DIGIT = /\p{N}/u;
/** A space can stand after these: no opening bracket or quote, no dash and no low line. */
const BEFORE_SPACE = /[\p{L}\p{N}\p{Pe}\p{Pf}\p{Po}]/u;
/** A space can stand before these: a letter, a digit, an opening bracket or quote. */
const AFTER_SPACE = /[\p{L}\p{N}\p{Ps}\p{Pi}]/u;

/** The first character, also one of two UTF-16 units, or "". */
const firstChar = (text: string): string => Array.from(text.slice(0, 2))[0] ?? "";

/** The last character that is no combining mark (a mark belongs to its letter), or "". */
function lastChar(text: string): string {
  let end = text.length;
  while (end > 0) {
    const pair = (text.codePointAt(end - 2) ?? 0) > 0xffff;
    const start = end - (pair ? 2 : 1);
    const char = text.slice(start, end);
    if (!COMBINING_MARK.test(char)) return char;
    end = start;
  }
  return "";
}

/** The source can put no space beside this character, although a sentence or a word ends there. */
const standsWithoutSpace = (char: string): boolean =>
  NO_SPACE.test(char) || (char > "\x7F" && SENTENCE_MARK.test(char));

/**
 * One space goes between the answers `left` and `right` to two parts that stood together in the
 * source. The server has the same rule (`space_between` in `backend/src/ltbridge/core/join.py`),
 * and `tests/fixtures/join_space_examples.json` has the examples for both.
 *
 * - The border of the source has no white space, and one character there is of a script without
 *   word spaces or is a sentence mark outside ASCII.
 * - A space can stand after the end of `left` and before the start of `right`. They are not two
 *   digits, and none of them is of a script without word spaces.
 *
 * Two answers that both are the source text get no space: that text does not change.
 */
export function spaceBetween(
  sourceLeft: string,
  sourceRight: string,
  left: string,
  right: string,
): boolean {
  const [before, after] = [lastChar(sourceLeft), firstChar(sourceRight)];
  const [end, start] = [lastChar(left), firstChar(right)];
  if (!before || !after || WHITE_SPACE.test(before) || WHITE_SPACE.test(after)) return false;
  if (!standsWithoutSpace(before) && !standsWithoutSpace(after)) return false;
  if (left === sourceLeft && right === sourceRight) return false;
  if (!BEFORE_SPACE.test(end) || !AFTER_SPACE.test(start)) return false;
  if (DIGIT.test(end) && DIGIT.test(start)) return false;
  return !NO_SPACE.test(end) && !NO_SPACE.test(start);
}

/**
 * The text with each translated piece in its place. `plan: null` is one answer for the whole text.
 * A part with no answer for exactly this place, or with an empty one, keeps its source text.
 * With `eol: "crlf"` each answer gets the line ends of the file. A source slice is never changed.
 * Two answers side by side can get one space between them (`spaceBetween`).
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
  // The piece directly before this one, when it has an answer.
  let left: { source: string; answer: string } | null = null;
  for (const each of plan) {
    const source = text.slice(each.o, each.o + each.n);
    const out = each.t ? outOf.get(placeOf(each)) : null;
    if (!out?.trim()) {
      result += source;
      left = null;
      continue;
    }
    const answer = withEol(out);
    if (left && spaceBetween(left.source, source, left.answer, answer)) result += " ";
    result += answer;
    left = { source, answer };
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
