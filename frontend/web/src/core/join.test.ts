import { describe, expect, it } from "vitest";
import { fakePlan, fakeTranslate } from "../../fake/fake";
import { detectEol, joinResult, resultName } from "./join";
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
