import { describe, expect, it } from "vitest";
import type { Piece } from "../core/runner";
import { labelOfPiece, reasonOf, STATE, stateNameOf } from "./words";

const piece = (more: Partial<Piece>): Piece => ({
  i: 6,
  o: 0,
  n: 10,
  chars: 10,
  status: "mark",
  why: "fallback",
  message: null,
  out: null,
  againAtMs: null,
  stats: null,
  ms: null,
  retryFailed: false,
  ...more,
});

describe("the name of a marked piece", () => {
  // MUTATION: stateNameOf gives STATE.mark for each marked piece -> observed red
  it("says 'source text kept' only when the piece has no answer", () => {
    expect(stateNameOf(piece({ out: null }))).toBe("Not translated, source text kept");
    expect(stateNameOf(piece({ out: "Hallo" }))).toBe("Possibly not translated");
    expect(stateNameOf(piece({ why: "unchanged", out: "Hello" }))).toBe("Possibly not translated");
    expect(stateNameOf(piece({ why: "too-long", out: null }))).toBe("Not translated, too long");
    expect(stateNameOf(piece({ status: "ok", why: null, out: "Hallo" }))).toBe(STATE.ok);
  });

  it("the label and the reason use the same name", () => {
    expect(labelOfPiece(piece({ out: "Hallo" }))).toBe("Piece 7: Possibly not translated");
    expect(labelOfPiece(piece({ out: null }))).toBe("Piece 7: Not translated, source text kept");
    expect(reasonOf(piece({ out: "Hallo" }))).toBe("Possibly not translated");
    expect(reasonOf(piece({ why: "refused", message: "Bad", out: null }))).toBe("Bad");
  });

  it("a plate of several pieces says only 'Not translated'", () => {
    expect(STATE.mark).toBe("Not translated");
  });
});
