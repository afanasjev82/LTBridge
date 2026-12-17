// With the flag "u" a good pair is one character, so only a lone surrogate matches.
const LONE_SURROGATE = /[\uD800-\uDFFF]/gu;
const LETTER = /\p{L}/u;
const encoder = new TextEncoder();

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

/** True when the text has a letter of any script, so there is something to translate. */
export function hasLetters(s: string): boolean {
  return LETTER.test(s);
}
