import { describe, expect, it } from "vitest";
import {
  declaredEncoding,
  decodeAs,
  downloadBom,
  ENCODINGS,
  encodeDownload,
  formatOf,
  kindOf,
  previewLines,
  sniff,
  typeRefusal,
} from "./files";

const SAMPLE = "Привет, мир";
const utf8 = (s: string): Uint8Array => new TextEncoder().encode(s);
const cat = (...parts: number[][]): Uint8Array => Uint8Array.from(parts.flat());
const ascii = (s: string): number[] => Array.from(s, (c) => c.charCodeAt(0));

function cp1251(s: string): Uint8Array {
  return Uint8Array.from(Array.from(s), (c) => {
    const code = c.charCodeAt(0);
    return code >= 0x410 && code <= 0x44f ? code - 0x410 + 0xc0 : code;
  });
}

function utf16(s: string, le: boolean, mark: boolean): Uint8Array {
  const out: number[] = mark ? (le ? [0xff, 0xfe] : [0xfe, 0xff]) : [];
  for (const unit of Array.from({ length: s.length }, (_, i) => s.charCodeAt(i))) {
    const lo = unit & 0xff;
    const hi = unit >> 8;
    out.push(...(le ? [lo, hi] : [hi, lo]));
  }
  return Uint8Array.from(out);
}

describe("sniff", () => {
  it("utf-8 without a mark", () => {
    const got = sniff(utf8(SAMPLE), "txt");
    expect(got).toEqual({ kind: "text", text: SAMPLE, encoding: "utf-8", hadBom: false });
  });

  it("utf-8 with a mark is decoded without it", () => {
    const got = sniff(cat([0xef, 0xbb, 0xbf], Array.from(utf8(SAMPLE))), "txt");
    expect(got).toEqual({ kind: "text", text: SAMPLE, encoding: "utf-8", hadBom: true });
  });

  it("utf-16 le and be with a mark", () => {
    const le = sniff(utf16(SAMPLE, true, true), "txt");
    expect(le).toEqual({ kind: "text", text: SAMPLE, encoding: "utf-16le", hadBom: true });
    const be = sniff(utf16(SAMPLE, false, true), "txt");
    expect(be).toEqual({ kind: "text", text: SAMPLE, encoding: "utf-16be", hadBom: true });
  });

  // MUTATION: a non-fatal TextDecoder in sniff -> observed red
  it("bytes that are not utf-8 are never guessed", () => {
    const bytes = cp1251(SAMPLE);
    const got = sniff(bytes, "txt");
    expect(got.kind).toBe("ask");
    if (got.kind !== "ask") return;
    expect(got.first).toBe("windows-1251");
    expect(got.choices[0]).toBe("windows-1251");
    expect(new Set(got.choices).size).toBe(got.choices.length);
    expect(decodeAs(bytes, "windows-1251")).toBe(SAMPLE);
  });

  // MUTATION: a non-fatal TextDecoder for the utf-8 mark in sniff -> observed red
  it("a utf-8 mark before bytes that are not utf-8 asks", () => {
    const wrong = sniff(cat([0xef, 0xbb, 0xbf], Array.from(cp1251(SAMPLE))), "txt");
    expect(wrong).toMatchObject({ kind: "ask", first: "windows-1251" });
    const cut = sniff(cat([0xef, 0xbb, 0xbf], ascii("ab"), [0xd0]), "txt");
    expect(cut.kind).toBe("ask");
  });

  // MUTATION: a non-fatal TextDecoder for the utf-16 marks in sniff -> observed red
  it("a utf-16 mark before bytes that are not utf-16 asks, with that encoding first", () => {
    const oddLe = sniff(cat([0xff, 0xfe], [0x41, 0x00, 0x42]), "txt");
    expect(oddLe).toMatchObject({ kind: "ask", first: "utf-16le" });
    const oddBe = sniff(cat([0xfe, 0xff], [0x00, 0x41, 0x00]), "txt");
    expect(oddBe).toMatchObject({ kind: "ask", first: "utf-16be" });
    const loneSurrogate = sniff(cat([0xff, 0xfe], [0x00, 0xd8, 0x41, 0x00]), "txt");
    expect(loneSurrogate).toMatchObject({ kind: "ask", first: "utf-16le" });
  });

  it("utf-16 without a mark asks", () => {
    const bytes = utf16("Hello", true, false);
    const got = sniff(bytes, "txt");
    expect(got.kind).toBe("ask");
    if (got.kind !== "ask") return;
    expect(got.first).toBe("utf-16le");
    expect(decodeAs(bytes, "utf-16le")).toBe("Hello");
  });

  it("an html file offers its declared encoding first", () => {
    const bytes = cat(ascii('<meta charset="windows-1257"><p>'), [0xe2], ascii(" x</p>"));
    const got = sniff(bytes, "html");
    expect(got.kind).toBe("ask");
    if (got.kind !== "ask") return;
    expect(got.first).toBe("windows-1257");
    expect(got.choices[0]).toBe("windows-1257");
    expect(got.choices.filter((c) => c === "windows-1257")).toHaveLength(1);
    expect(new Set(got.choices).size).toBe(got.choices.length);
  });

  it("a txt file does not use a declared encoding", () => {
    const bytes = cat(ascii('<meta charset="windows-1257">'), [0xe2], ascii(" x"));
    const got = sniff(bytes, "txt");
    expect(got.kind === "ask" && got.first).toBe("windows-1251");
  });

  it("crlf survives the decode", () => {
    expect(sniff(utf8("a\r\nb"), "txt")).toMatchObject({ text: "a\r\nb" });
  });
});

describe("declaredEncoding", () => {
  it("reads the two meta forms", () => {
    expect(declaredEncoding(utf8('<meta charset="UTF-8">'))).toBe("utf-8");
    expect(
      declaredEncoding(
        utf8('<meta http-equiv="Content-Type" content="text/html; charset=Windows-1251">'),
      ),
    ).toBe("windows-1251");
  });

  it("accepts upper-case attribute names", () => {
    expect(declaredEncoding(utf8('<META CHARSET="koi8-r">'))).toBe("koi8-r");
  });

  it("is null with no meta", () => {
    expect(declaredEncoding(utf8("<p>text</p>"))).toBeNull();
  });

  it("is null for a meta after byte 1024", () => {
    const bytes = utf8(`${" ".repeat(1100)}<meta charset="koi8-r">`);
    expect(declaredEncoding(bytes)).toBeNull();
  });
});

describe("download", () => {
  it("the mark of the download", () => {
    expect(downloadBom("txt", false, null)).toBe(false);
    expect(downloadBom("txt", true, null)).toBe(true);
    expect(downloadBom("html", false, "windows-1251")).toBe(true);
    expect(downloadBom("html", false, "utf-8")).toBe(false);
    expect(downloadBom("html", false, null)).toBe(false);
  });

  it("encodeDownload", () => {
    const marked = encodeDownload(SAMPLE, true);
    expect(Array.from(marked.slice(0, 3))).toEqual([0xef, 0xbb, 0xbf]);
    expect(Array.from(marked.slice(3))).toEqual(Array.from(utf8(SAMPLE)));
    expect(Array.from(encodeDownload(SAMPLE, false))).toEqual(Array.from(utf8(SAMPLE)));
  });
});

describe("names and types", () => {
  it("kindOf", () => {
    expect(kindOf("A.TXT")).toBe("txt");
    expect(kindOf("x.htm")).toBe("html");
    expect(kindOf("x.HTML")).toBe("html");
    expect(kindOf("x.md")).toBeNull();
    expect(kindOf("noext")).toBeNull();
  });

  it("formatOf and the refusal text", () => {
    expect(formatOf("txt")).toBe("text");
    expect(formatOf("html")).toBe("html");
    expect(typeRefusal("x.md")).toBe("This file type is not known. Known types: .txt, .html, .htm");
  });

  it("every listed encoding is known to TextDecoder", () => {
    for (const name of ENCODINGS) expect(() => new TextDecoder(name)).not.toThrow();
  });
});

describe("previewLines", () => {
  it("returns at most 5 lines", () => {
    const text = Array.from({ length: 12 }, (_, i) => `line ${i}`).join("\n");
    expect(previewLines(utf8(text), "utf-8").split("\n")).toHaveLength(5);
    expect(previewLines(utf8(text), "utf-8", 2)).toBe("line 0\nline 1");
  });
});
