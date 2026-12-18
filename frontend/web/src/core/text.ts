// With the flag "u" a good pair is one character, so only a lone surrogate matches.
const LONE_SURROGATE = /[\uD800-\uDFFF]/gu;
const LETTER = /\p{L}/u;
const encoder = new TextEncoder();

// How a browser reads a "<". A match of "<" alone is one that nothing closes. The end of a tag name
// and "=" each match in one way only, so a long tag that nothing closes costs no extra time.
const SPACE = String.raw`[ \t\n\f\r]`;
const NAME_END = String.raw`(?=[ \t\n\f\r/>])`;
const VALUE = `=${SPACE}*(?:"[^"]*"|'[^']*'|(?!${SPACE}|["']))`;
const TAG_REST = `${NAME_END}(?:${VALUE}|[^>=])*>`;
const MARKUP = new RegExp(
  [
    "<!--(?:-?>|[^]*?--!?>)", // a comment
    "<(?:!(?!--)|[?]|/(?![a-z]))[^>]*>", // a browser reads this as a comment up to the next ">"
    String.raw`<(script|style)${TAG_REST}(?:[^]*?(?=</\1${NAME_END}))?`, // its body is no markup
    String.raw`</?[a-z][^ \t\n\f\r/>]*${TAG_REST}`, // a tag; a quoted value can hold ">"
    "<(?=[a-z/!?]|$)",
  ].join("|"),
  "gi",
);
const TAG_NAME = /^<\/?([a-z][^ \t\n\f\r/>]*)/i;

/**
 * The tags that end a word. The blocks are the ones of the server (`BLOCK_TAGS`). The parts of a
 * form and the title also end a word for a reader.
 */
const BREAKS = new Set(
  (
    "p div ul ol table h1 h2 h3 h4 h5 h6 blockquote section article pre tr td th li dt dd thead " +
    "tbody tfoot dl caption figure figcaption header footer nav aside main address details " +
    "summary br hr option optgroup select button label legend fieldset form title textarea"
  ).split(" "),
);

/** A number, or one of the names that the page knows. */
const REFERENCE =
  /&(?:#[xX]([0-9a-fA-F]+)|#([0-9]+)|(nbsp)|(?:amp|lt|gt|quot|copy|reg|trade|euro));/g;
const LAST_CODE_POINT = 0x10ffff;

/** The text with U+FFFD in the place of each lone surrogate. The length in UTF-16 units stays. */
export function wellFormed(s: string): string {
  // An older browser does not have the method.
  if (typeof s.toWellFormed === "function") return s.toWellFormed();
  return s.replace(LONE_SURROGATE, "\uFFFD");
}

/** The length in UTF-8 bytes, as the limits of the server count. */
export function utf8Bytes(s: string): number {
  return encoder.encode(s).length;
}

/** The number of code points. One loop and no array, because a text can have millions of them. */
export function countChars(s: string): number {
  let count = 0;
  for (const _ of s) count++;
  return count;
}

const isHigh = (unit: number) => unit >= 0xd800 && unit <= 0xdbff;
const isLow = (unit: number) => unit >= 0xdc00 && unit <= 0xdfff;

/**
 * The place in a text box of the place `at` of `text`, both in UTF-16 units. A text box has only
 * "\n" as a line end, so each "\r\n" before the place is one unit shorter there. A place inside a
 * line end "\r\n" or inside a surrogate pair goes to the start of it.
 */
export function boxPlace(text: string, at: number): number {
  let place = Math.max(0, Math.min(Math.floor(at), text.length));
  if (isHigh(text.charCodeAt(place - 1)) && isLow(text.charCodeAt(place))) place -= 1;
  // A pair that starts before the place counts, also when the place is between its two units.
  let pairs = 0;
  for (let i = text.indexOf("\r\n"); i !== -1 && i < place; i = text.indexOf("\r\n", i + 2)) {
    pairs++;
  }
  return place - pairs;
}

/** True when the text has a letter of any script, so there is something to translate. */
export function hasLetters(s: string): boolean {
  return LETTER.test(s);
}

/**
 * True when html ends inside an open tag or comment. The text after it would then become a part of
 * the tag, and a browser would hide it. The server has the same rule (`ends_open`).
 */
export function endsOpen(html: string): boolean {
  for (const [markup] of html.trimEnd().matchAll(MARKUP)) if (markup === "<") return true;
  return false;
}

/**
 * The parts of html that a browser shows as text: no tag, no attribute, no comment, no script and
 * no style. What follows an open tag is hidden, so it is not a part. A block tag or a line break
 * gives a space, and each other tag gives nothing: a word can go on in the next part. Gives one
 * part at a time, because a caller can often stop early.
 */
export function* outsideTags(html: string): Generator<string> {
  let end = 0;
  for (const { 0: markup, index } of html.matchAll(MARKUP)) {
    yield withoutReferences(html.slice(end, index));
    if (markup === "<") return;
    const name = TAG_NAME.exec(markup)?.[1];
    if (name !== undefined && BREAKS.has(name.toLowerCase())) yield " ";
    end = index + markup.length;
  }
  yield withoutReferences(html.slice(end));
}

/**
 * Html with the character in the place of each numeric reference. The name in "&nbsp;" or "&copy;"
 * is not a word of the text: the first gives a space, each other known name a sign.
 */
export function withoutReferences(html: string): string {
  return html.replace(REFERENCE, (_, hex?: string, decimal?: string, nbsp?: string) => {
    if (hex === undefined && decimal === undefined) return nbsp ? " " : "&";
    const code = hex === undefined ? Number(decimal) : Number.parseInt(hex, 16);
    return code > LAST_CODE_POINT ? "\uFFFD" : String.fromCodePoint(code);
  });
}
