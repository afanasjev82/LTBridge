// Decode of a file the user drops, and the bytes of the download. A wrong decode changes each
// letter with no error, so the page never guesses: bytes that are not UTF-8 make it ask.
import type { Format } from "./types";

export type FileKind = "txt" | "html";

export const KNOWN_TYPES = [".txt", ".html", ".htm"];

export const ENCODINGS = [
  "windows-1251",
  "windows-1252",
  "windows-1257",
  "iso-8859-1",
  "windows-1250",
  "iso-8859-2",
  "iso-8859-15",
  "koi8-r",
  "koi8-u",
  "ibm866",
  "windows-1253",
  "windows-1254",
  "windows-1255",
  "windows-1256",
  "windows-1258",
  "gb18030",
  "big5",
  "shift_jis",
  "euc-jp",
  "euc-kr",
  "utf-16le",
  "utf-16be",
];

export type Sniffed =
  | { kind: "text"; text: string; encoding: string; hadBom: boolean }
  | { kind: "ask"; first: string; choices: string[] };

const DEFAULT_FIRST = "windows-1251";
const UTF8_MARK = [0xef, 0xbb, 0xbf];
const MARKS: [string, number[]][] = [
  ["utf-8", UTF8_MARK],
  ["utf-16le", [0xff, 0xfe]],
  ["utf-16be", [0xfe, 0xff]],
];
const HEAD_BYTES = 1024;
const PREVIEW_BYTES = 65536;
// The attributes of a meta tag up to its end, or up to the end of the bytes. A quoted value can hold
// a ">".
const META = /<meta(?=[\s/])((?:"[^"]*"|'[^']*'|[^>"'])*)/gi;
const ATTRIBUTE = /([^\s"'>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?/g;
const LABEL = /^\s*([a-z0-9._:-]+)/;
const LABEL_IN_CONTENT = /charset\s*=\s*["']?\s*([a-z0-9._:-]+)/;

export function kindOf(name: string): FileKind | null {
  const dot = name.lastIndexOf(".");
  if (dot < 0) return null;
  const ext = name.slice(dot).toLowerCase();
  if (ext === ".txt") return "txt";
  if (ext === ".html" || ext === ".htm") return "html";
  return null;
}

export function formatOf(kind: FileKind): Format {
  return kind === "html" ? "html" : "text";
}

/** The attributes of one tag, in lower case. The first of two with the same name counts. */
function attributesOf(tag: string): Map<string, string> {
  const found = new Map<string, string>();
  for (const [, name = "", double, single, bare] of tag.toLowerCase().matchAll(ATTRIBUTE)) {
    if (!found.has(name)) found.set(name, double ?? single ?? bare ?? "");
  }
  return found;
}

/** The encoding that a meta tag in the first 1024 bytes names, in lower case, or null. */
export function declaredEncoding(bytes: Uint8Array): string | null {
  let head = "";
  for (const byte of bytes.subarray(0, HEAD_BYTES)) {
    head += byte < 0x80 ? String.fromCharCode(byte) : "\uFFFD";
  }
  for (const { 0: whole, 1: inside = "", index } of head.matchAll(META)) {
    // Without an end, the last value is possibly only the first part of it.
    const cut = index + whole.length === head.length;
    const attributes = attributesOf(cut ? inside.replace(/[^\s"']*$/, "") : inside);
    const label = LABEL.exec(attributes.get("charset") ?? "")?.[1];
    if (label) return label;
    if (attributes.get("http-equiv")?.trim() !== "content-type") continue;
    const inContent = LABEL_IN_CONTENT.exec(attributes.get("content") ?? "")?.[1];
    if (inContent) return inContent;
  }
  return null;
}

function known(label: string): TextDecoder | null {
  try {
    return new TextDecoder(label);
  } catch {
    return null;
  }
}

function startsWith(bytes: Uint8Array, mark: number[]): boolean {
  return mark.every((byte, i) => bytes[i] === byte);
}

/** The question with `first` in front. Two names of the same encoding are one choice. */
function askFor(first: string, others: string[] = ENCODINGS): Sniffed {
  const choices = new Map<string, string>();
  for (const label of [first, ...others]) {
    const encoding = known(label)?.encoding;
    if (encoding && !choices.has(encoding)) choices.set(encoding, label);
  }
  return { kind: "ask", first, choices: [...choices.values()] };
}

/** What to offer first for bytes that are not UTF-8: the encoding that the html names, if known. */
function firstOf(bytes: Uint8Array, kind: FileKind): string {
  const declared = kind === "html" ? declaredEncoding(bytes) : null;
  const decoder = declared ? known(declared) : null;
  return declared && decoder && decoder.encoding !== "utf-8" ? declared : DEFAULT_FIRST;
}

/** In UTF-16 the high byte of a Latin letter is 0. Big endian has it at the even places. */
function utf16Order(bytes: Uint8Array): string {
  let atEven = 0;
  let atOdd = 0;
  for (const [i, byte] of bytes.entries()) {
    if (byte !== 0) continue;
    if (i % 2 === 0) atEven++;
    else atOdd++;
  }
  return atEven > atOdd ? "utf-16be" : "utf-16le";
}

/** The text of the bytes, with each U+FEFF in it, or null when they are not valid. */
function strictDecode(bytes: Uint8Array, encoding: string): string | null {
  try {
    return new TextDecoder(encoding, { fatal: true, ignoreBOM: true }).decode(bytes);
  } catch {
    return null;
  }
}

/** A byte order mark names the encoding, but the bytes after it must also be a text in it. */
export function sniff(bytes: Uint8Array, kind: FileKind): Sniffed {
  const found = MARKS.find(([, mark]) => startsWith(bytes, mark));
  const [encoding, mark] = found ?? ["utf-8", []];
  const text = strictDecode(bytes.subarray(mark.length), encoding);
  if (text === null) return askFor(encoding === "utf-8" ? firstOf(bytes, kind) : encoding);
  // No text has U+0000: the bytes are UTF-16 without a mark, UTF-32, or not a text.
  if (text.includes("\u0000")) {
    const others = encoding === "utf-8" ? ["utf-8", ...ENCODINGS] : ENCODINGS;
    return askFor(found ? encoding : utf16Order(bytes), others);
  }
  return { kind: "text", text, encoding, hadBom: found !== undefined };
}

/** The bytes without a UTF-8 mark. Only a UTF-8 decoder drops this mark by itself. */
function withoutMark(bytes: Uint8Array, decoder: TextDecoder): Uint8Array {
  const strange = decoder.encoding !== "utf-8" && startsWith(bytes, UTF8_MARK);
  return strange ? bytes.subarray(UTF8_MARK.length) : bytes;
}

export function decodeAs(bytes: Uint8Array, encoding: string): string {
  const decoder = new TextDecoder(encoding);
  return decoder.decode(withoutMark(bytes, decoder));
}

/** How many characters show that the chosen encoding is the wrong one. */
export function badCharacters(text: string): number {
  let count = 0;
  for (let i = 0; i < text.length; i++) {
    const code = text.charCodeAt(i);
    if (code === 0xfffd || (code >= 0x80 && code <= 0x9f)) count++;
  }
  return count;
}

export function previewLines(bytes: Uint8Array, encoding: string, lines = 5): string {
  const decoder = new TextDecoder(encoding);
  const all = withoutMark(bytes, decoder);
  // With `stream` the decoder keeps back a character that the cut divides.
  const stream = all.length > PREVIEW_BYTES;
  return decoder
    .decode(all.subarray(0, PREVIEW_BYTES), { stream })
    .split(/\r\n|\r|\n/)
    .slice(0, lines)
    .join("\n");
}

export function downloadBom(kind: FileKind, hadBom: boolean, declared: string | null): boolean {
  if (hadBom) return true;
  if (kind !== "html" || declared === null) return false;
  const decoder = known(declared);
  return decoder ? decoder.encoding !== "utf-8" : declared !== "utf-8";
}

export function encodeDownload(text: string, bom: boolean): Uint8Array {
  const body = new TextEncoder().encode(text);
  if (!bom) return body;
  const out = new Uint8Array(body.length + UTF8_MARK.length);
  out.set(UTF8_MARK);
  out.set(body, UTF8_MARK.length);
  return out;
}

export function typeRefusal(_name: string): string {
  return `This file type is not known. Known types: ${KNOWN_TYPES.join(", ")}`;
}
