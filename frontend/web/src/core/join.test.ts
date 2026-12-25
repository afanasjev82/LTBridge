import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { fakePlan, fakeTranslate } from "../../fake/fake";
import { detectEol, type Eol, joinResult, resultName, spaceBetween } from "./join";
import type { Piece } from "./runner";
import type { PlanPiece } from "./types";

const TEXT = "Aa bb.\n\nCc dd.\n\nEe.";
const PLAN: PlanPiece[] = [
  { o: 0, n: 6, t: true },
  { o: 6, n: 2, t: false },
  { o: 8, n: 6, t: true },
  { o: 14, n: 2, t: false },
  { o: 16, n: 3, t: true },
];

const piece = (i: number, o: number, n: number, out: string | null): Piece => ({
  i,
  o,
  n,
  chars: n,
  status: out === null ? "wait" : "ok",
  why: null,
  message: null,
  out,
  againAtMs: null,
  stats: null,
  ms: null,
  retryFailed: false,
});

const sent = (plan: PlanPiece[], text: string, outOf: (slice: string) => string | null): Piece[] =>
  plan
    .filter((each) => each.t)
    .map((each, i) => piece(i, each.o, each.n, outOf(text.slice(each.o, each.o + each.n))));

// The emoji text of fake/fake.test.ts: each emoji has two UTF-16 units.
const EMOJI = "\u{1F600} \u{1F600}\u{1F600} \u{1F468}\u200D\u{1F469}\n\n\u{1F680} end";

const SYNTHETIC = [
  TEXT,
  "One.\r\n\r\nTwo\r\nlines.\n\nThree.",
  "<p>Alpha</p>\n\n<p>Beta</p>\n\n<p>Gamma</p>",
  EMOJI,
];

function planOf(text: string): PlanPiece[] {
  const result: PlanPiece[] = [];
  let o = 0;
  for (const part of text.split(/(\r?\n\r?\n)/)) {
    if (part) result.push({ o, n: part.length, t: !/^\r?\n\r?\n$/.test(part) });
    o += part.length;
  }
  return result;
}

describe("joinResult", () => {
  it("all pieces untouched gives the source", () => {
    for (const q of SYNTHETIC) {
      const plan = planOf(q);
      expect(
        joinResult(
          q,
          plan,
          sent(plan, q, () => null),
        ),
      ).toBe(q);
    }
  });

  it("echo answers give the source exactly", () => {
    for (const q of SYNTHETIC) {
      const plan = planOf(q);
      expect(
        joinResult(
          q,
          plan,
          sent(plan, q, (slice) => slice),
        ),
      ).toBe(q);
    }
  });

  it("outputs go to their places and copied pieces stay", () => {
    const pieces = sent(PLAN, TEXT, fakeTranslate);
    expect(joinResult(TEXT, PLAN, pieces)).toBe("AA BB.\n\nCC DD.\n\nEE.");
  });

  it("a marked piece gives the returned text", () => {
    const pieces = sent(PLAN, TEXT, fakeTranslate);
    pieces[1] = { ...(pieces[1] as Piece), status: "mark", why: "fallback", out: "Cc dd!" };
    expect(joinResult(TEXT, PLAN, pieces)).toBe("AA BB.\n\nCc dd!\n\nEE.");
  });

  it("a failed piece gives its source", () => {
    const pieces = sent(PLAN, TEXT, fakeTranslate);
    pieces[1] = { ...(pieces[1] as Piece), status: "fail", out: null };
    expect(joinResult(TEXT, PLAN, pieces)).toBe("AA BB.\n\nCc dd.\n\nEE.");
  });

  it("no plan gives the one answer, or the source", () => {
    expect(joinResult("abc", null, [piece(0, 0, 3, "ABC")])).toBe("ABC");
    expect(joinResult("abc", null, [piece(0, 0, 3, null)])).toBe("abc");
  });

  // MUTATION: the line-end rule only with a plan -> observed red
  it("no plan: the one answer has the line ends of the file too", () => {
    const answer = [piece(0, 0, 4, "A\nB\r\nC")];
    expect(joinResult("a\r\nb", null, answer, "crlf")).toBe("A\r\nB\r\nC");
    expect(joinResult("a\nbc", null, answer, "lf")).toBe("A\nB\r\nC");
    expect(joinResult("a\nbc", null, answer, "mixed")).toBe("A\nB\r\nC");
  });

  // The real server removes the outer whitespace of the answer to a whole text.
  // MUTATION: with no plan the result is only the answer -> observed red
  it("no plan: the outer whitespace of the source stays around the answer", () => {
    expect(joinResult("  Hello world\r\n", null, [piece(0, 0, 15, "HALLO WELT")], "crlf")).toBe(
      "  HALLO WELT\r\n",
    );
    const q = "\r\n\r\n\tOne\r\ntwo.\r\n \r\n";
    const one = [piece(0, 0, q.length, "EINS\nZWEI.")];
    expect(joinResult(q, null, one, "crlf")).toBe("\r\n\r\n\tEINS\r\nZWEI.\r\n \r\n");
    // An answer that still has outer whitespace does not get it two times.
    const spaced = [piece(0, 0, q.length, "\n EINS\nZWEI.\n")];
    expect(joinResult(q, null, spaced, "crlf")).toBe("\r\n\r\n\tEINS\r\nZWEI.\r\n \r\n");
    expect(joinResult("\nabc\n", null, [piece(0, 0, 5, "ABC")], "lf")).toBe("\nABC\n");
  });

  it("no plan: the source stays as it is", () => {
    const q = "A\nB\r\nC";
    expect(joinResult(q, null, [piece(0, 0, q.length, null)], "crlf")).toBe(q);
    expect(joinResult(q, null, [], "crlf")).toBe(q);
  });

  it("emoji: each answer goes to its place", () => {
    const { pieces: plan } = fakePlan(EMOJI, 4, 131072);
    const pieces = sent(plan, EMOJI, (slice) => `[${slice}]`);
    expect(pieces.length).toBeGreaterThan(2);
    const result = joinResult(EMOJI, plan, pieces);
    expect(result.replace(/[[\]]/g, "")).toBe(EMOJI);
    expect(result).toContain("\n\n[\u{1F680}");
  });

  // MUTATION: an empty `out` is used -> observed red
  it.each(["", " ", "\r\n\t"])("an empty answer gives the source: %j", (out) => {
    const pieces = sent(PLAN, TEXT, fakeTranslate);
    pieces[1] = { ...(pieces[1] as Piece), out };
    expect(joinResult(TEXT, PLAN, pieces)).toBe("AA BB.\n\nCc dd.\n\nEE.");
    expect(joinResult("abc", null, [piece(0, 0, 3, out)])).toBe("abc");
  });

  // MUTATION: the place of a piece is only its `o` -> observed red
  it("an answer for another part of the text is not used", () => {
    const pieces = sent(PLAN, TEXT, fakeTranslate);
    pieces[1] = { ...(pieces[1] as Piece), n: 5 };
    pieces[2] = { ...(pieces[2] as Piece), o: 15 };
    expect(joinResult(TEXT, PLAN, pieces)).toBe("AA BB.\n\nCc dd.\n\nEe.");
    expect(joinResult("abcd", null, [piece(0, 0, 3, "ABC")])).toBe("abcd");
  });

  it("crlf is restored only in answers", () => {
    const q = "One.\r\n\r\nTwo\r\nlines.";
    const plan: PlanPiece[] = [
      { o: 0, n: 4, t: true },
      { o: 4, n: 4, t: false },
      { o: 8, n: 11, t: true },
    ];
    const pieces = [piece(0, 0, 4, "ONE."), piece(1, 8, 11, "TWO\nLINES.")];
    expect(joinResult(q, plan, pieces, "crlf")).toBe("ONE.\r\n\r\nTWO\r\nLINES.");
    expect(joinResult(q, plan, pieces, "lf")).toBe("ONE.\r\n\r\nTWO\nLINES.");
    expect(joinResult(q, plan, pieces, "mixed")).toBe("ONE.\r\n\r\nTWO\nLINES.");
  });

  // MUTATION: the line-end rule also applied to the source slices -> observed red
  it("a mixed copied piece stays", () => {
    const q = "A\nB\r\nC";
    const plan: PlanPiece[] = [{ o: 0, n: q.length, t: false }];
    expect(joinResult(q, plan, [], "crlf")).toBe(q);
    const copied: PlanPiece[] = [{ o: 0, n: q.length, t: true }];
    expect(joinResult(q, copied, [piece(0, 0, q.length, null)], "crlf")).toBe(q);
  });

  it("an already good line end in an answer is not doubled", () => {
    const pieces = [piece(0, 0, 1, "X\r\nY\nZ")];
    expect(joinResult("a", [{ o: 0, n: 1, t: true }], pieces, "crlf")).toBe("X\r\nY\r\nZ");
  });
});

type Example = {
  about: string;
  source_left: string;
  source_right: string;
  left: string;
  right: string;
  space: boolean;
};

// The server joins the parts of a text with the same rule (backend/src/ltbridge/core/join.py), and
// its tests read the same file.
const FIXTURE = join(import.meta.dirname, "../../../../tests/fixtures/join_space_examples.json");
const { examples } = JSON.parse(readFileSync(FIXTURE, "utf8")) as { examples: Example[] };

const HAN = "\u6C34";

describe("spaceBetween", () => {
  it("the shared file has examples of both results", () => {
    expect(examples.length).toBeGreaterThanOrEqual(25);
    expect(new Set(examples.map(({ space }) => space))).toEqual(new Set([true, false]));
  });

  it.each(examples)("the shared example: $about", (example) => {
    const { source_left, source_right, left, right, space } = example;
    expect(spaceBetween(source_left, source_right, left, right)).toBe(space);
  });

  // MUTATION: a script is not in the list -> observed red
  it.each([
    ["Han", HAN],
    ["Hiragana", "\u3042"],
    ["Katakana", "\u30A2"],
    ["Bopomofo", "\u3105"],
    ["Yi", "\uA000"],
    ["Thai", "\u0E01"],
    ["Lao", "\u0E81"],
    ["Khmer", "\u1780"],
    ["Myanmar", "\u1000"],
    ["Tibetan", "\u0F40"],
  ])("%s has no space between two words", (_script, letter) => {
    expect(spaceBetween(letter, "x", "a", "b")).toBe(true);
    expect(spaceBetween("x", letter, "a", "b")).toBe(true);
    expect(spaceBetween(HAN, HAN, letter, "b")).toBe(false);
    expect(spaceBetween(HAN, HAN, "a", letter)).toBe(false);
  });

  // The middle dot has Han and Latin in its Script_Extensions.
  // MUTATION: a mark that Latin shares with these scripts counts -> observed red
  it("a mark that Latin texts use too is not of a script without word spaces", () => {
    expect(spaceBetween("a\u00B7", "b", "a", "b")).toBe(false);
    expect(spaceBetween(HAN, HAN, "a\u00B7", "b")).toBe(true);
  });

  // MUTATION: the last character is one UTF-16 unit -> observed red
  // MUTATION: the first character is one UTF-16 unit -> observed red
  it("reads a character of two UTF-16 units whole", () => {
    const [han, letter, digit, emoji] = ["\u{20000}", "\u{1D400}", "\u{1D7CE}", "\u{1F600}"];
    expect(spaceBetween(han, "x", "a", "b")).toBe(true);
    expect(spaceBetween("x", han, "a", "b")).toBe(true);
    expect(spaceBetween(HAN, HAN, han, "b")).toBe(false);
    expect(spaceBetween(HAN, HAN, "a", han)).toBe(false);
    expect(spaceBetween(HAN, HAN, letter, letter)).toBe(true);
    expect(spaceBetween(HAN, HAN, digit, digit)).toBe(false);
    expect(spaceBetween(HAN, HAN, emoji, "b")).toBe(false);
    expect(spaceBetween(HAN, HAN, "a", emoji)).toBe(false);
  });

  it("a combining mark at the end belongs to the letter before it", () => {
    // The second mark has two units.
    expect(spaceBetween(HAN, HAN, "a\u0301\u{1D165}", "b")).toBe(true);
    expect(spaceBetween(HAN, HAN, "\u0301", "b")).toBe(false);
  });
});

/** One sent part of a text with its answer (null: none), or a copied part. */
type Part = { source: string; answer?: string | null; copied?: true };

/** The source text of the parts, and the result of the page for them. */
function joined(parts: Part[], eol?: Eol): { source: string; result: string } {
  let source = "";
  const plan: PlanPiece[] = [];
  const pieces: Piece[] = [];
  for (const { source: slice, answer = null, copied } of parts) {
    const [o, n] = [source.length, slice.length];
    plan.push({ o, n, t: !copied });
    if (!copied) pieces.push(piece(pieces.length, o, n, answer));
    source += slice;
  }
  return { source, result: joinResult(source, plan, pieces, eol) };
}

describe("joinResult puts a space between two answers", () => {
  const HELLO = { source: "\u4F60\u597D\u3002", answer: "Hello." };
  const BYE = { source: "\u518D\u89C1\u3002", answer: "Goodbye." };

  // MUTATION: the join adds no space -> observed red
  it("two pieces side by side", () => {
    expect(joined([HELLO, BYE]).result).toBe("Hello. Goodbye.");
    expect(joined([HELLO, BYE, HELLO, BYE]).result).toBe("Hello. Goodbye. Hello. Goodbye.");
    expect(joined([HELLO, BYE], "crlf").result).toBe("Hello. Goodbye.");
  });

  // MUTATION: the piece before a copied piece stays the left neighbour -> observed red
  it.each(["", "\n", "\r\n\r\n", "<br>", "\u3002"])("not beside a copied piece: %j", (source) => {
    const { result } = joined([HELLO, { source, copied: true }, BYE]);
    expect(result).toBe(`Hello.${source}Goodbye.`);
  });

  // The rule itself allows a space here: the source starts and ends with Latin letters.
  // MUTATION: a piece with no answer counts as an answer with its source text -> observed red
  it.each([null, "", " \n"])("not beside a piece with no answer: %j", (answer) => {
    const none = { source: `A${HAN}B`, answer };
    expect(spaceBetween(HELLO.source, none.source, "Hello.", none.source)).toBe(true);
    expect(joined([HELLO, none, BYE]).result).toBe(`Hello.A${HAN}BGoodbye.`);
  });

  const SAME = "\u4F60\r\n\u597D\uFF01";
  const OK = { source: `OK\uFF0C${HAN}\uFF01`, answer: `OK\uFF0C${HAN}\uFF01` };

  // MUTATION: the answers are compared before they get the line ends of the file -> observed red
  it("not between two answers that are the source text, also with other line ends", () => {
    for (const answer of [SAME, SAME.replace("\r", "")]) {
      const { source, result } = joined([{ source: SAME, answer }, OK], "crlf");
      expect(result).toBe(source);
    }
    // One answer with a new text is enough for the space.
    expect(joined([{ source: SAME, answer: "Hello!" }, OK]).result).toBe(`Hello! ${OK.source}`);
  });

  it("a text with characters of two units", () => {
    const { result } = joined([
      { source: "\u{20000}\u3002", answer: "One \u{1F600}." },
      { source: "\u{1F600}\u{20001}\u3002", answer: "\u{1D400}." },
      { source: "\u{20002}", answer: "\u{1F600}" },
    ]);
    expect(result).toBe("One \u{1F600}. \u{1D400}.\u{1F600}");
  });
});

describe("detectEol", () => {
  it("names the line end of a text", () => {
    expect(detectEol("a\r\nb")).toBe("crlf");
    expect(detectEol("a\nb")).toBe("lf");
    expect(detectEol("a\r\nb\nc")).toBe("mixed");
    expect(detectEol("ab")).toBe("lf");
  });
});

describe("resultName", () => {
  it("builds the name of the file", () => {
    expect(resultName("manual.html", "ru", "html", 24, 24)).toBe("manual.ru.html");
    expect(resultName("manual.html", "ru", "html", 21, 24)).toBe(
      "manual.ru.incomplete-21-of-24.html",
    );
    expect(resultName("a.b.TXT", "et", "text", 1, 1)).toBe("a.b.et.TXT");
    expect(resultName(null, "ru", "text", 1, 1)).toBe("translation.ru.txt");
    expect(resultName(null, "ru", "html", 0, 2)).toBe("translation.ru.incomplete-0-of-2.html");
  });

  it("a file with no extension takes the one of the format", () => {
    expect(resultName("notes", "ru", "text", 1, 1)).toBe("notes.ru.txt");
  });
});
