// Generate backend/src/ltbridge/core/_unicode_data.py from the Unicode data of Node.js.
//
// The Python standard library knows the category of a character, but not its script and not the
// property Sentence_Terminal. The regular expressions of Node.js know both. This script needs no
// package. The table holds code points only, and it names its Unicode version, so a new version
// of Python or of Node.js cannot change the behaviour of the server in silence.
//
// Usage:
//
//     node scripts/gen_unicode_data.mjs
//
// Then run tests/unit/test_text_scripts.py.

import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const OUT_PATH = fileURLToPath(
  new URL("../backend/src/ltbridge/core/_unicode_data.py", import.meta.url),
);

// The scripts that put no space between two words.
const NO_SPACE_SCRIPTS = [
  "Han",
  "Hiragana",
  "Katakana",
  "Bopomofo",
  "Yi",
  "Thai",
  "Lao",
  "Khmer",
  "Myanmar",
  "Tibetan",
];

/** Each code point that the regular expression matches, in order. */
function codePoints(regex) {
  const codes = [];
  for (let code = 0; code <= 0x10ffff; code += 1) {
    if (regex.test(String.fromCodePoint(code))) codes.push(code);
  }
  if (codes.length === 0) throw new Error(`no character matches ${regex}`);
  return codes;
}

/** Join neighbour code points to ranges [first, last]. */
function toRanges(codes) {
  const ranges = [];
  for (const code of codes) {
    const range = ranges.at(-1);
    if (range !== undefined && code === range[1] + 1) range[1] = code;
    else ranges.push([code, code]);
  }
  return ranges;
}

const hex = (code) => `0x${code.toString(16).toUpperCase().padStart(4, "0")}`;

const formatRanges = (codes) =>
  toRanges(codes)
    .map(([first, last]) => `    (${hex(first)}, ${hex(last)}),\n`)
    .join("");

const formatCodes = (codes) => codes.map((code) => `    ${hex(code)},\n`).join("");

const noSpace = NO_SPACE_SCRIPTS.map((name) => `\\p{Script=${name}}`).join("");
const counted = "[\\p{L}\\p{N}\\p{M}]";

const terminals = codePoints(/^\p{Sentence_Terminal}$/u);
const noSpaceCodes = codePoints(new RegExp(`^[${noSpace}]$`, "u"));
const han = codePoints(new RegExp(`^(?=\\p{Script=Han})${counted}$`, "u"));
const kana = codePoints(
  new RegExp(`^(?=[\\p{Script=Hiragana}\\p{Script=Katakana}])${counted}$`, "u"),
);

const text = `"""Character tables generated from the Unicode data of Node.js. DO NOT EDIT.

Unicode   : ${process.versions.unicode}
Generator : scripts/gen_unicode_data.mjs

Each number is a code point. Each pair is the first and the last code point of a range.
Regenerate with \`node scripts/gen_unicode_data.mjs\`, then run
\`tests/unit/test_text_scripts.py\`.
"""

from __future__ import annotations

UNICODE_VERSION = "${process.versions.unicode}"

# --- Each character with the property Sentence_Terminal ---
SENTENCE_TERMINALS: tuple[int, ...] = (
${formatCodes(terminals)})

# --- The scripts that put no space between two words (property Script) ---
# ${NO_SPACE_SCRIPTS.join(", ")}
NO_SPACE_SCRIPTS: tuple[tuple[int, int], ...] = (
${formatRanges(noSpaceCodes)})

# --- Letters, numbers and marks (categories L, N, M) of the script Han ---
HAN_COUNTED: tuple[tuple[int, int], ...] = (
${formatRanges(han)})

# --- Letters, numbers and marks (categories L, N, M) of Hiragana and Katakana ---
KANA_COUNTED: tuple[tuple[int, int], ...] = (
${formatRanges(kana)})
`;

writeFileSync(OUT_PATH, text, "utf8");
console.log(`wrote ${OUT_PATH} (Unicode ${process.versions.unicode})`);
console.log(
  `  sentence terminals=${terminals.length} no-space=${noSpaceCodes.length}` +
    ` han=${han.length} kana=${kana.length}`,
);
