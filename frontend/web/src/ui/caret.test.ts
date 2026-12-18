import { describe, expect, it } from "vitest";
import { scrollForCaret } from "./caret";

// A box 300 px high with lines of 30 px.
const line = 30;
const at = (top: number) => ({ top, bottom: top + line, line });

describe("scrollForCaret", () => {
  // MUTATION: `least` without `+ line` (only the caret line in view) -> observed red
  it("shows one more line below a caret line at the bottom edge", () => {
    // The browser scrolled the caret line (top 570) just into view: 600 - 300 = 300.
    expect(scrollForCaret(at(570), 300, 300)).toBe(330);
    // The bottom padding of the box counts too.
    expect(scrollForCaret(at(570), 300, 300, 20)).toBe(350);
  });

  // MUTATION: always the least scroll (Math.max(scrollTop, least) -> least) -> observed red
  it("keeps the scroll when both lines are in view", () => {
    expect(scrollForCaret(at(400), 250, 300)).toBe(250);
    expect(scrollForCaret(at(400), 400, 300)).toBe(400);
  });

  // MUTATION: no upper limit (no Math.min with `most`) -> observed red
  it("scrolls up to a caret line above the view", () => {
    expect(scrollForCaret(at(100), 500, 300)).toBe(100);
  });

  // MUTATION: `least` wins over `most` (Math.max(Math.min(scrollTop, most), least)) -> observed red
  it("shows the caret line at the top of a box too low for two lines", () => {
    expect(scrollForCaret(at(200), 0, 50)).toBe(200);
  });

  it("is never below 0", () => {
    expect(scrollForCaret(at(0), 0, 300)).toBe(0);
    expect(scrollForCaret({ top: -5, bottom: 25, line }, 0, 20)).toBe(0);
  });
});
