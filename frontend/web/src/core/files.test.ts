import { describe, expect, it } from "vitest";
import {
  badCharacters,
  declaredEncoding,
  decodeAs,
  downloadBom,
  ENCODINGS,
  encodeDownload,
  formatOf,
  kindOf,
  previewLines,
  type Sniffed,
  sniff,
  typeRefusal,
} from "./files";

const BOM = [0xef, 0xbb, 0xbf];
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

  // MUTATION: the decoder after a mark drops a second U+FEFF -> observed red
  it("a second U+FEFF after the mark stays", () => {
    const text = `\uFEFF${SAMPLE}`;
    const inUtf8 = cat(BOM, Array.from(utf8(text)));
    expect(sniff(inUtf8, "txt")).toEqual({ kind: "text", text, encoding: "utf-8", hadBom: true });
    for (const le of [true, false]) {
      expect(sniff(utf16(text, le, true), "txt")).toMatchObject({ kind: "text", text });
    }
  });

  // MUTATION: U+0000 is only looked for without a mark -> observed red
  it("a mark before a text with U+0000 asks, with that encoding first", () => {
    const utf32 = cat([0xff, 0xfe, 0, 0], [0x41, 0, 0, 0], [0x42, 0, 0, 0]);
    expect(sniff(utf32, "txt")).toMatchObject({ kind: "ask", first: "utf-16le" });
    for (const le of [true, false]) {
      const first = le ? "utf-16le" : "utf-16be";
      expect(sniff(utf16("a\u0000b", le, true), "txt")).toMatchObject({ kind: "ask", first });
    }
    const inUtf8 = sniff(cat(BOM, ascii("a\u0000b")), "txt");
    expect(inUtf8).toMatchObject({ kind: "ask", first: "utf-8" });
  });

  // MUTATION: the zero bytes always give utf-16le -> observed red
  it("utf-16 without a mark: the places of the zero bytes give the order", () => {
    for (const le of [true, false]) {
      const bytes = utf16("Hello", le, false);
      const got = sniff(bytes, "txt");
      if (got.kind !== "ask") throw new Error("no question");
      expect(got.first).toBe(le ? "utf-16le" : "utf-16be");
      expect(decodeAs(bytes, got.first)).toBe("Hello");
    }
  });

  // MUTATION: the choices are compared by their names -> observed red
  it("the choices hold each encoding one time", () => {
    const declared = (label: string) =>
      sniff(cat(ascii(`<meta charset="${label}"><p>`), [0xe2], ascii(" x</p>")), "html");
    const questions: [Sniffed, string][] = [
      [sniff(cp1251(SAMPLE), "txt"), "windows-1251"],
      [sniff(utf8("a\u0000b"), "txt"), "utf-16le"],
      [declared("cp1251"), "cp1251"],
      [declared("iso-8859-1"), "iso-8859-1"],
      [declared("latin1"), "latin1"],
    ];
    for (const [got, first] of questions) {
      if (got.kind !== "ask") throw new Error("no question");
      expect(got.choices[0]).toBe(first);
      const encodings = got.choices.map((label) => new TextDecoder(label).encoding);
      expect(new Set(encodings).size).toBe(encodings.length);
      for (const name of ENCODINGS) expect(encodings).toContain(new TextDecoder(name).encoding);
    }
  });

  // MUTATION: utf-8 is never a choice -> observed red
  it("utf-8 is a choice only when the bytes are valid in it", () => {
    const choices = (got: Sniffed) => (got.kind === "ask" ? got.choices : []);
    const bytes = utf8(`${SAMPLE}\u0000.`);
    expect(choices(sniff(bytes, "txt"))).toContain("utf-8");
    expect(decodeAs(bytes, "utf-8")).toBe(`${SAMPLE}\u0000.`);
    expect(choices(sniff(cp1251(SAMPLE), "txt"))).not.toContain("utf-8");
    expect(choices(sniff(utf16("a\u0000b", true, true), "txt"))).not.toContain("utf-8");
  });

  it.each(["utf-8", "no-such-encoding"])("%j in the head of other bytes is not used", (label) => {
    const bytes = cat(ascii(`<meta charset="${label}"><p>`), Array.from(cp1251(SAMPLE)));
    const got = sniff(bytes, "html");
    expect(got).toMatchObject({ kind: "ask", first: "windows-1251" });
    expect(got.kind === "ask" && got.choices[0]).toBe("windows-1251");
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

  // MUTATION: the highest bit of each byte is dropped -> observed red
  it("a byte above 0x7F is never an ASCII character", () => {
    const high = (text: string) => ascii(text).map((byte) => byte | 0x80);
    const tag = (name: number[], value: number[]) =>
      cat(ascii("<"), name, ascii(' charset="'), value, ascii('">'));
    expect(declaredEncoding(tag(high("meta"), ascii("koi8-r")))).toBeNull();
    expect(declaredEncoding(tag(ascii("meta"), high("koi8-r")))).toBeNull();
    expect(declaredEncoding(tag(ascii("meta"), ascii("koi8-r")))).toBe("koi8-r");
  });

  it.each([
    ['<meta/charset="koi8-r">', "koi8-r"],
    ["<meta\ncharset = koi8-r >", "koi8-r"],
    ["<meta charset=' koi8-r '>", "koi8-r"],
    ['<meta content="text/html;charset=koi8-r" http-equiv=content-type>', "koi8-r"],
    ['<meta name="a" content="x > y"><meta charset="koi8-r">', "koi8-r"],
    ['<meta name="a" content="charset=ibm866"><meta charset="koi8-r">', "koi8-r"],
    ['<meta-x charset="koi8-r">', null],
    ['<metadata charset="koi8-r">', null],
    ['<meta name="description" content="how to write charset=koi8-r">', null],
    ['<meta data-charset="koi8-r">', null],
    ['<meta http-equiv="refresh" content="0; url=/?charset=koi8-r">', null],
    ['<meta http-equiv="Content-Type" content="text/html">', null],
  ])("%j", (head, label) => {
    expect(declaredEncoding(utf8(head))).toBe(label);
  });

  // MUTATION: a value at the end of the 1024 bytes is used -> observed red
  it("a value that the limit of 1024 bytes cuts is not used", () => {
    const forms = [
      ['<meta charset="', "windows-1251", '">'],
      ["<meta charset=", "windows-1251", ">"],
      ['<meta http-equiv="Content-Type" content="text/html; charset=', "windows-1251", '">'],
    ] as const;
    for (const [before, label, after] of forms) {
      // `kept` characters of the label are inside the limit.
      const at = (kept: number) =>
        declaredEncoding(
          utf8(" ".repeat(1024 - before.length - kept) + before + label + after + "x".repeat(99)),
        );
      for (const kept of [0, 1, 10, 11, 12]) expect(at(kept)).toBeNull();
      expect(at(14)).toBe(label);
    }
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

  it("each kind of line end ends a line", () => {
    expect(previewLines(utf8("a\rb\rc"), "utf-8", 2)).toBe("a\nb");
    expect(previewLines(utf8("a\r\nb\r\nc"), "utf-8", 2)).toBe("a\nb");
    expect(previewLines(utf8("a\r\n\r\nb"), "utf-8", 3)).toBe("a\n\nb");
  });

  // MUTATION: the cut end is decoded as the end of the text -> observed red
  it("the cut at 64 KB adds no U+FFFD", () => {
    const limit = 65536;
    expect(previewLines(utf8(`a${"\u0436".repeat(limit)}`), "utf-8")).toBe(
      `a${"\u0436".repeat(limit / 2 - 1)}`,
    );
    const pairs = utf16(`a${"\u{1F600}".repeat(limit / 2)}`, true, false);
    expect(previewLines(pairs, "utf-16le").endsWith("\u{1F600}")).toBe(true);
  });

  it("a U+FFFD of the file itself stays", () => {
    expect(previewLines(cat(ascii("ab"), [0xd0]), "utf-8")).toBe("ab\uFFFD");
    const long = cat(ascii("ab"), [0xff], ascii("c".repeat(70_000)));
    expect(previewLines(long, "utf-8").startsWith("ab\uFFFDc")).toBe(true);
  });
});

describe("a utf-8 mark before bytes of another encoding", () => {
  const bytes = cat(BOM, Array.from(cp1251(SAMPLE)));

  // MUTATION: the mark is decoded as text -> observed red
  it("is not a part of the text", () => {
    expect(decodeAs(bytes, "windows-1251")).toBe(SAMPLE);
    expect(previewLines(bytes, "windows-1251")).toBe(SAMPLE);
    expect(decodeAs(cat(BOM, Array.from(utf16("Hello", true, false))), "utf-16le")).toBe("Hello");
  });

  it("is dropped one time as utf-8, under each name", () => {
    const text = `\uFEFF${SAMPLE}`;
    for (const name of ["utf-8", "UTF8"]) {
      expect(decodeAs(cat(BOM, Array.from(utf8(text))), name)).toBe(text);
    }
  });
});

describe("badCharacters", () => {
  // MUTATION: only U+FFFD counts -> observed red
  it("counts U+FFFD and the control characters U+0080 to U+009F", () => {
    expect(badCharacters("")).toBe(0);
    expect(badCharacters(`${SAMPLE} \u{1F600}\r\n\t\u007F\u00A0\u00E9`)).toBe(0);
    expect(badCharacters("a\uFFFDb\u0080c\u0098\u009F")).toBe(4);
    expect(badCharacters(decodeAs(cp1251(SAMPLE), "utf-8"))).toBeGreaterThan(0);
    expect(badCharacters(decodeAs(cp1251(SAMPLE), "windows-1251"))).toBe(0);
  });
});
