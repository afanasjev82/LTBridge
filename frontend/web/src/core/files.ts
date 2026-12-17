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
const UTF16_MARKS: [string, number[]][] = [
  ["utf-16le", [0xff, 0xfe]],
  ["utf-16be", [0xfe, 0xff]],
];
const HEAD_BYTES = 1024;
const PREVIEW_BYTES = 65536;
const META_CHARSET = /<meta\b[^>]*?charset\s*=\s*["']?\s*([A-Za-z0-9._:-]+)/i;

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

/** The charset of a meta tag in the first 1024 bytes, in lower case, or null. */
export function declaredEncoding(bytes: Uint8Array): string | null {
  let head = "";
  for (const byte of bytes.subarray(0, HEAD_BYTES)) head += String.fromCharCode(byte & 0x7f);
  const found = META_CHARSET.exec(head);
  return found?.[1] ? found[1].toLowerCase() : null;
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

function askFor(bytes: Uint8Array, kind: FileKind, forced?: string): Sniffed {
  let first = forced ?? DEFAULT_FIRST;
  if (!forced && kind === "html") {
    const declared = declaredEncoding(bytes);
    const decoder = declared ? known(declared) : null;
    if (declared && decoder && decoder.encoding !== "utf-8") first = declared;
  }
  return { kind: "ask", first, choices: [first, ...ENCODINGS.filter((name) => name !== first)] };
}

/** The text of the bytes, or null when they are not valid in this encoding. */
function strictDecode(bytes: Uint8Array, encoding: string): string | null {
  try {
    return new TextDecoder(encoding, { fatal: true }).decode(bytes);
  } catch {
    return null;
  }
}

/** A byte order mark names the encoding, but the bytes after it must also be valid in it. */
export function sniff(bytes: Uint8Array, kind: FileKind): Sniffed {
  if (startsWith(bytes, [0xef, 0xbb, 0xbf])) {
    const text = strictDecode(bytes.subarray(3), "utf-8");
    if (text === null) return askFor(bytes, kind);
    return { kind: "text", text, encoding: "utf-8", hadBom: true };
  }
  for (const [encoding, mark] of UTF16_MARKS) {
    if (!startsWith(bytes, mark)) continue;
    const text = strictDecode(bytes.subarray(2), encoding);
    if (text === null) return askFor(bytes, kind, encoding);
    return { kind: "text", text, encoding, hadBom: true };
  }
  const text = strictDecode(bytes, "utf-8");
  if (text === null) return askFor(bytes, kind);
  if (text.includes("\u0000")) return askFor(bytes, kind, "utf-16le");
  return { kind: "text", text, encoding: "utf-8", hadBom: false };
}

export function decodeAs(bytes: Uint8Array, encoding: string): string {
  return new TextDecoder(encoding).decode(bytes);
}

export function previewLines(bytes: Uint8Array, encoding: string, lines = 5): string {
  const text = decodeAs(bytes.subarray(0, PREVIEW_BYTES), encoding);
  return text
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
  const out = new Uint8Array(body.length + 3);
  out.set([0xef, 0xbb, 0xbf]);
  out.set(body, 3);
  return out;
}

export function typeRefusal(_name: string): string {
  return `This file type is not known. Known types: ${KNOWN_TYPES.join(", ")}`;
}
