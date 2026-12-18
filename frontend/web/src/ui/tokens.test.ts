import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "vitest";

const css = readFileSync(join(import.meta.dirname, "tokens.css"), "utf8");

/** The declarations of the first block after `selector`, in order. */
function blockAfter(selector: string): string[] {
  const at = css.indexOf(selector);
  expect(at, selector).toBeGreaterThanOrEqual(0);
  const open = css.indexOf("{", at);
  return css
    .slice(open + 1, css.indexOf("}", open))
    .split(";")
    .map((line) => line.trim())
    .filter(Boolean);
}

// MUTATION: --acc changed in the dark block only -> observed red
test("a dark system without the theme script gets the same tokens as the dark theme", () => {
  const dark = blockAfter(':root[data-theme="dark"]');
  expect(dark.length).toBeGreaterThan(10);
  expect(blockAfter(":root:not([data-theme])")).toEqual(dark);
});
