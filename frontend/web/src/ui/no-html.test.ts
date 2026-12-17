import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "vitest";

const SRC = join(import.meta.dirname, "..");
// This pattern does not match its own text, so this file is checked too.
const FORBIDDEN = /(?:inner|outer|insertadjacent)html/i;

// MUTATION: a ref in App.tsx that writes html into its element -> observed red
test("no file puts text into the page as html", () => {
  const files = readdirSync(SRC, { recursive: true, encoding: "utf8" }).filter((name) =>
    /\.(?:tsx?|js|css)$/.test(name),
  );
  expect(files.length).toBeGreaterThan(20);
  const bad = files.filter((name) => FORBIDDEN.test(readFileSync(join(SRC, name), "utf8")));
  expect(bad).toEqual([]);
});
