import { afterEach, describe, expect, it } from "vitest";
import { countChars, hasLetters, utf8Bytes, wellFormed } from "./text";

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

describe("hasLetters", () => {
  it("is true for a letter of any script", () => {
    expect(hasLetters("5 \u044E")).toBe(true);
  });

  it("is false without a letter", () => {
    expect(hasLetters("12, 5 %\n")).toBe(false);
    expect(hasLetters("")).toBe(false);
  });
});
