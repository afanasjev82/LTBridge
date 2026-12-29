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

/** The relative luminance of a colour (WCAG 2), from "#rgb" or "#rrggbb". */
function luminance(hex: string): number {
  const digits = hex.length === 4 ? hex.replace(/[^#]/g, "$&$&") : hex;
  const [r = 0, g = 0, b = 0] = [1, 3, 5].map((at) => {
    const part = Number.parseInt(digits.slice(at, at + 2), 16) / 255;
    return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

// The frame of the selected pane is the focus sign of the text box.
// MUTATION: --acc of the dark theme is #5a2a25 -> observed red
test.each(["light", "dark"])("the frame of the selected pane is seen in the %s theme", (theme) => {
  expect(blockAfter(".write .pane[data-selected]")).toContain("border-color: var(--acc)");
  const tokens = blockAfter(`:root[data-theme="${theme}"]`);
  const lightOf = (name: string) =>
    luminance(tokens.find((line) => line.startsWith(`${name}: `))?.split(": ")[1] ?? "");
  const [low = 0, high = 0] = [lightOf("--acc"), lightOf("--bg")].sort((a, b) => a - b);
  expect((high + 0.05) / (low + 0.05)).toBeGreaterThanOrEqual(3);
});

// In the light theme a mix with the page colour is too quiet (about 1.2:1).
// MUTATION: the light --edge is the 60 % mix with --bg -> observed red
// MUTATION: `.pane` has a mix of its own as its border -> observed red
test("the frame of a pane has the normal line colour in the light theme", () => {
  const light = blockAfter(':root[data-theme="light"]');
  expect(light).toContain("--edge: var(--line)");
  expect(light).toContain("--mid: color-mix(in srgb, var(--line) 75%, var(--soft))");
  expect(blockAfter("\n  .pane {")).toContain("border: 1px solid var(--edge)");
  expect(blockAfter("\n  .pane:first-child {")).toContain("border-right-color: var(--mid)");
  expect(blockAfter("\n  .pane:last-child {")).toContain("border-left-color: var(--mid)");
});

// MUTATION: --edge of one dark block is var(--line) -> observed red
test.each([':root[data-theme="dark"]', ":root:not([data-theme])"])(
  "the frame of a pane stays faded in the dark theme (%s)",
  (selector) => {
    const dark = blockAfter(selector);
    expect(dark).toContain("--edge: color-mix(in srgb, var(--line) 60%, var(--bg))");
    expect(dark).toContain("--mid: var(--line)");
  },
);
