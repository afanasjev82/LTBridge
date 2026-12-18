import { afterEach, describe, expect, it } from "vitest";
import {
  boxPlace,
  countChars,
  endsOpen,
  hasLetters,
  outsideTags,
  utf8Bytes,
  wellFormed,
} from "./text";

describe("wellFormed", () => {
  it("keeps a good text", () => {
    expect(wellFormed("a\u{1F600}b")).toBe("a\u{1F600}b");
  });

  it("replaces each lone surrogate", () => {
    expect(wellFormed("a\uD83Db\uDE00")).toBe("a\uFFFDb\uFFFD");
  });

  describe("in a browser without String.prototype.toWellFormed", () => {
    const native = Object.getOwnPropertyDescriptor(String.prototype, "toWellFormed");

    afterEach(() => {
      if (native) Object.defineProperty(String.prototype, "toWellFormed", native);
    });

    // MUTATION: the fallback pattern without the flag "u" -> observed red (the good pair breaks)
    it("gives the same results", () => {
      Reflect.deleteProperty(String.prototype, "toWellFormed");
      expect("toWellFormed" in String.prototype).toBe(false);
      expect(wellFormed("a\uD83Db\uDE00")).toBe("a\uFFFDb\uFFFD");
      expect(wellFormed("\uDE00\uD83D\u{1F600}")).toBe("\uFFFD\uFFFD\u{1F600}");
      expect(wellFormed("a\u{1F600}b")).toBe("a\u{1F600}b");
    });
  });
});

describe("utf8Bytes", () => {
  it("counts bytes", () => {
    expect(utf8Bytes("a\u044E\u{1F600}")).toBe(7);
    expect(utf8Bytes("")).toBe(0);
  });
});

describe("countChars", () => {
  it("counts code points", () => {
    expect(countChars("a\u044E\u{1F600}")).toBe(3);
    expect(countChars("x".repeat(1_000_000))).toBe(1_000_000);
    expect(countChars("")).toBe(0);
  });

  it("counts a lone surrogate as one", () => {
    expect(countChars("\uD83Da\uDE00")).toBe(3);
  });
});

describe("boxPlace", () => {
  /** What a text box does with the value that it gets. */
  const inBox = (text: string) => text.replace(/\r\n?/g, "\n");

  // MUTATION: boxPlace gives `at` unchanged -> observed red
  it("a CRLF before the place is one unit shorter in the text box", () => {
    const text = "One.\r\nTwo.\r\n\r\nThree.";
    expect(boxPlace(text, 0)).toBe(0);
    expect(boxPlace(text, 4)).toBe(4);
    expect(boxPlace(text, text.indexOf("Two"))).toBe(inBox(text).indexOf("Two"));
    expect(boxPlace(text, text.indexOf("hree"))).toBe(inBox(text).indexOf("hree"));
    // Each place between two characters gives the same character in the text box.
    for (let at = 0; at <= text.length; at++) {
      if (text[at - 1] === "\r" && text[at] === "\n") continue;
      expect(boxPlace(text, at)).toBe(inBox(text.slice(0, at)).length);
    }
  });

  it("a lone CR and an LF stay one unit", () => {
    expect(boxPlace("a\rb\nc", 4)).toBe(4);
    expect(boxPlace("a\n\nb", 3)).toBe(3);
  });

  // MUTATION: a CRLF counts only when it ends before the place -> observed red
  it("a place inside a CRLF goes to the end of its line", () => {
    expect(boxPlace("ab\r\ncd", 3)).toBe(2);
  });

  // MUTATION: a place inside a surrogate pair stays where it is -> observed red
  it("a place inside a surrogate pair goes to the start of the pair", () => {
    const text = "a\u{1F600}b\r\n\u{1F600}";
    expect(boxPlace(text, 2)).toBe(1);
    expect(boxPlace(text, 3)).toBe(3);
    // After the CRLF: the pair starts at 6 in the text and at 5 in the text box.
    expect(boxPlace(text, 7)).toBe(5);
    expect(boxPlace(text, 8)).toBe(7);
  });

  // MUTATION: the place is not limited to the length of the text -> observed red
  it("the end of a piece, the end of the text and a place out of the text", () => {
    const pieces = "First piece.\r\n\r\nSecond piece.";
    const end = pieces.indexOf("\r\n");
    expect(boxPlace(pieces, end)).toBe(end);
    expect(boxPlace(pieces, pieces.length)).toBe(inBox(pieces).length);
    expect(boxPlace(pieces, pieces.length + 5)).toBe(inBox(pieces).length);
    expect(boxPlace(pieces, -3)).toBe(0);
    expect(boxPlace("", 0)).toBe(0);
  });
});

describe("hasLetters", () => {
  it("is true for a letter of any script", () => {
    expect(hasLetters("5 \u044E")).toBe(true);
  });

  it("is false without a letter", () => {
    expect(hasLetters("12, 5 %\n")).toBe(false);
    expect(hasLetters("")).toBe(false);
  });
});

// The table is the one of the server (tests/unit/test_piece_runner.py).
describe("endsOpen", () => {
  it.each([
    "5 <",
    "5 < \n",
    "a </",
    "a <b",
    'x <a href="u',
    "x <a href='u",
    "a <!-- b",
    "a <!-- b <i>c</i>",
    'x <a href="u <b>x</b>',
    "<p <5",
    "<b<5",
    "</b<5",
    "<p href<5",
    "<i <=",
    '<b <"',
    "<b < a",
    'a <b title="x>y" <5',
    "</ b",
    "</5",
    '</"',
    "a <? b",
    "a <!doctype b",
    "<script>if (a <b) c();</script> d <p <5",
  ])("is true: %j", (text) => {
    expect(endsOpen(text)).toBe(true);
  });

  it.each([
    "",
    "a < b",
    "5 <3",
    "<b>a</b>",
    "a &lt;",
    "<table><tr><td</td></tr></table> text",
    "<p>a <b</b> g</p>",
    "a <b <5> c",
    "a </ b> c",
    "a </> b",
    "a <!--> b",
    "a <!-- <b --> c",
    "a <? b> c",
    '<b title="x>y">a</b>',
    '<p "a>b',
    "<script>a = '<i d=' + b;</script> c",
  ])("is false: %j", (text) => {
    expect(endsOpen(text)).toBe(false);
  });

  it("is fast for a long broken text", () => {
    const start = performance.now();
    const n = 100_000;
    expect(endsOpen(`<${"a".repeat(n)}`)).toBe(true);
    expect(endsOpen(`<a ${'b="'.repeat(n)}`)).toBe(true);
    expect(performance.now() - start).toBeLessThan(1000);
  });
});

describe("outsideTags", () => {
  // MUTATION: the text after an open tag is also a part -> observed red
  // MUTATION: each tag gives a space -> observed red
  it.each([
    ["a < b", "a < b"],
    ['<p title="x>y">One</p><p>two</p>', " One  two "],
    ["<b>A</b><i>B</i><!-- x --><BR/>C<pre-x>D", "AB CD"],
    ["<style>p { a: b }</style>One<script>two()</script><!-- three -->", "One"],
    ["Fish&nbsp;&amp; chips", "Fish & chips"],
    ["&#72;&#x69;&#X21; &#38;lt; &#128512;", "Hi! &lt; \u{1F600}"],
    ["&#x110000; &#99999999999999999999;", "\uFFFD \uFFFD"],
    ["&copy;&reg;&trade;&euro; &eacute;", "&&&& &eacute;"],
    ["One <b two three", "One "],
    ["", ""],
  ])("gives what a reader sees: %j", (html, seen) => {
    expect([...outsideTags(html)].join("")).toBe(seen);
  });

  // MUTATION: BREAKS without "label" -> observed red
  it.each([
    "option",
    "optgroup",
    "select",
    "button",
    "label",
    "legend",
    "fieldset",
    "form",
    "title",
    "textarea",
  ])("<%s> ends a word", (tag) => {
    expect([...outsideTags(`One<${tag}>two</${tag}>three`)].join("")).toBe("One two three");
  });
});
