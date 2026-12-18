// The notice file of the package names each runtime package of the lock file with its licence text.
// This test reads the lock file on its own, so it does not trust the walk of scripts/notices.mjs.
import { readFileSync } from "node:fs";
import { expect, test } from "vitest";

const LOCK = new URL("../pnpm-lock.yaml", import.meta.url);
const NOTICES = new URL(
  "../../src/ltbridge_frontend/licenses/THIRD-PARTY-NOTICES.txt",
  import.meta.url,
);

/** `react-dom@19.3.1(react@19.3.1)` -> `react-dom@19.3.1`. */
const withoutPeers = (key: string) => key.replace(/\(.*$/, "");
const unquote = (text: string) => text.trim().replace(/^'|'$/g, "");

/**
 * The packages that the page needs at run time: the `dependencies` of the project and, through the
 * `snapshots`, their own `dependencies`. Peer and optional packages are not followed.
 */
function runtimePackages(lock: string): string[] {
  // The first document of the file is that of pnpm itself.
  const project = lock.split(/^---$/m).at(-1) ?? "";
  const lines = project.split(/\r?\n/);
  const roots: string[] = [];
  const at = lines.indexOf("  .:");
  for (let i = lines.indexOf("    dependencies:", at) + 1; i < lines.length; i += 2) {
    const name = lines[i]?.match(/^ {6}(\S.*):$/)?.[1];
    const version = lines[i + 2]?.match(/^ {8}version: (.*)$/)?.[1];
    if (name === undefined || version === undefined) break;
    roots.push(`${unquote(name)}@${version}`);
    i++;
  }
  const deps = new Map<string, string[]>();
  let key: string | null = null;
  let inDeps = false;
  for (const line of lines.slice(lines.indexOf("snapshots:"))) {
    const top = line.match(/^ {2}(\S.*?):(?: \{\})?$/);
    if (top?.[1]) {
      key = unquote(top[1]);
      deps.set(key, []);
      inDeps = false;
    } else if (/^ {4}\S/.test(line)) {
      inDeps = line === "    dependencies:";
    } else if (inDeps && key !== null) {
      const dep = line.match(/^ {6}(\S.*?): (.*)$/);
      if (dep?.[1] && dep[2]) deps.get(key)?.push(`${unquote(dep[1])}@${dep[2]}`);
    }
  }
  const seen = new Set<string>();
  const walk = (each: string) => {
    if (seen.has(each)) return;
    seen.add(each);
    for (const next of deps.get(each) ?? []) walk(next);
  };
  for (const root of roots) walk(root);
  return [...new Set([...seen].map(withoutPeers))].sort();
}

const lock = readFileSync(LOCK, "utf8");
const notices = readFileSync(NOTICES, "utf8");
const all = runtimePackages(lock);

test("the walk of the lock file finds the runtime packages and no tool", () => {
  expect(all).toContain("react@19.3.1");
  expect(all).toContain("scheduler@0.28.0");
  expect(all).toContain("@base-ui/react@1.9.0");
  expect(all).toContain("@floating-ui/core@1.8.0");
  expect(all).not.toContain("vite@8.4.2");
  expect(all.some((each) => each.startsWith("@types/"))).toBe(false);
});

// MUTATION: the section of scheduler removed from THIRD-PARTY-NOTICES.txt -> observed red
test("each runtime package, and tailwindcss for the base styles, has a section", () => {
  const sections = notices.split(/^={20,}$/m);
  const tailwind = (lock.match(/^ {2}tailwindcss@(\S+):$/m) ?? [])[1];
  expect(tailwind).toBeDefined();
  for (const each of [...all, `tailwindcss@${tailwind}`]) {
    const at = each.lastIndexOf("@");
    const heading = `${each.slice(0, at)} ${each.slice(at + 1)}`;
    const section = sections.find((part) => part.trimStart().startsWith(`${heading}\n`));
    expect(section, heading).toBeDefined();
    expect(section, heading).toMatch(/Copyright/);
    expect(section, heading).toMatch(/Permission is hereby granted/);
  }
});
