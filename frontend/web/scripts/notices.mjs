// Writes the notice file for the packages in the built script and style sheet. The MIT licence wants
// its copyright and permission notice in each copy, and the build removes the comments.
// Usage, in frontend/web after an install: node scripts/notices.mjs
import { existsSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const WEB = dirname(dirname(fileURLToPath(import.meta.url)));
const OUT = join(WEB, "../src/ltbridge_frontend/licenses/THIRD-PARTY-NOTICES.txt");
/** The runtime packages of package.json, and tailwindcss for the base styles in the style sheet. */
const ROOTS = [...Object.keys(readJson(join(WEB, "package.json")).dependencies), "tailwindcss"];
const LICENCE_FILES = ["LICENSE", "LICENSE.md", "LICENSE.txt", "license", "LICENCE"];
const RULE = "=".repeat(78);

function readJson(path) {
  return JSON.parse(readFileSync(path, "utf8"));
}

/** The folder of the package `name` as Node finds it from `from`: the nearest node_modules. */
function folderOf(name, from) {
  for (let dir = from; ; dir = dirname(dir)) {
    const candidates = [join(dir, "node_modules", name)];
    if (dir.endsWith("node_modules")) candidates.push(join(dir, name));
    for (const candidate of candidates) {
      if (existsSync(join(candidate, "package.json"))) return realpathSync(candidate);
    }
    if (dirname(dir) === dir) throw new Error(`${name} is not installed: run the install first`);
  }
}

/** Each package once, with its own runtime dependencies. Peer and optional ones are not followed. */
function walk() {
  const found = new Map();
  const visit = (name, from) => {
    const folder = folderOf(name, from);
    const pkg = readJson(join(folder, "package.json"));
    const key = `${pkg.name} ${pkg.version}`;
    if (found.has(key)) return;
    found.set(key, { pkg, folder });
    for (const dep of Object.keys(pkg.dependencies ?? {})) visit(dep, folder);
  };
  for (const root of ROOTS) visit(root, WEB);
  return [...found.entries()].sort(([a], [b]) => (a < b ? -1 : 1));
}

function licenceOf(folder, key) {
  const file = LICENCE_FILES.map((name) => join(folder, name)).find((path) => existsSync(path));
  if (file === undefined) throw new Error(`${key} has no licence file`);
  return readFileSync(file, "utf8")
    .replaceAll("\r\n", "\n")
    .split("\n")
    .map((line) => line.trimEnd())
    .join("\n")
    .trim();
}

const sections = walk().map(([key, { pkg, folder }]) =>
  [RULE, key, `License: ${pkg.license}`, "", licenceOf(folder, key), ""].join("\n"),
);
const head = [
  "Third-party notices of the LTBridge web page",
  "",
  "The script and the style sheet in static/ui/ hold code of the packages below. Each package",
  "is given with its version and its licence text. The licences of the fonts are in",
  "Literata-OFL.txt and GolosText-OFL.txt in this folder.",
  "",
  "This file is written by frontend/web/scripts/notices.mjs.",
  "",
  "",
].join("\n");
writeFileSync(OUT, `${head}${sections.join("\n")}`);
console.log(`wrote ${sections.length} packages to ${OUT}`);
