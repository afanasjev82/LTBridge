"""Propose, set and check the one version of the two LTBridge packages.

Standard library only. Commands:

    release_version.py next [--level major|minor|patch]
    release_version.py set X.Y.Z
    release_version.py check [--tag TAG]
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]

PYPROJECTS = ("backend/pyproject.toml", "frontend/pyproject.toml")
LOCK_PACKAGES = ("ltbridge", "ltbridge-frontend")

KNOWN_TYPES = frozenset(
    ["feat", "fix", "refactor", "docs", "test", "chore", "style", "perf", "build", "ci", "revert"]
)
_HEADER = re.compile(r"^([a-z]+)(?:\(([^)\n]*)\))?(!)?: (.+)$")
_BREAKING_LINE = re.compile(r"^\s*(?:[-*]\s*)?BREAKING[ -]CHANGE:")
_TAG = re.compile(r"(?:rehearsal-)?v([0-9]+\.[0-9]+\.[0-9]+)")
_SEMVER = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_VERSION_LINE = re.compile(r'^version\s*=\s*"([^"]*)"\s*$')


class Commit(NamedTuple):
    type: str
    scope: str
    subject: str
    breaking: bool


def parse_commit(message: str) -> Commit | None:
    """Read the header of a Conventional Commit; None for any other form."""
    lines = message.splitlines()
    if not lines:
        return None
    m = _HEADER.match(lines[0])
    if m is None:
        return None
    ctype, scope, bang, subject = m.group(1), m.group(2) or "", m.group(3), m.group(4)
    if ctype == "chore" and scope == "release":
        return None
    breaking = bool(bang) or any(_BREAKING_LINE.match(line) for line in lines[1:])
    return Commit(ctype, scope, subject, breaking)


def version_of_tag(tag: str) -> str:
    m = _TAG.fullmatch(tag)
    if m is None:
        raise ValueError(f"not a release tag: {tag!r}")
    return m.group(1)


def _git(root: Path, *args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True).stdout


def last_tag(root: Path) -> str:
    out = _git(root, "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*")
    return out.decode("utf-8").strip()


def messages_since(root: Path, tag: str) -> list[str]:
    out = _git(root, "log", "-z", "--format=%B", f"{tag}..HEAD").decode("utf-8")
    return [m.strip("\n") for m in out.split("\0") if m.strip()]


def next_version(
    base: str, messages: list[str], level: str | None = None
) -> tuple[str, str] | None:
    """Return (version, reason), or None if no commit counts."""
    major, minor, patch = (int(p) for p in base.split("."))
    found = ""
    commits = [c for c in (parse_commit(m) for m in messages) if c is not None]
    commits = [c for c in commits if c.type in KNOWN_TYPES]
    if level is None:
        if not commits:
            return None
        if any(c.breaking for c in commits):
            level = "major" if major >= 1 else "minor"
            found = "a breaking change"
        elif any(c.type == "feat" for c in commits):
            level, found = "minor", "a new feature"
        else:
            level, found = "patch", "fixes and other changes"
    else:
        found = f"level {level} given"
    if level == "major":
        return f"{major + 1}.0.0", found
    if level == "minor":
        return f"{major}.{minor + 1}.0", found
    if level == "patch":
        return f"{major}.{minor}.{patch + 1}", found
    raise ValueError(f"unknown level: {level!r}")


def _check_semver(version: str) -> None:
    if _SEMVER.fullmatch(version) is None:
        raise ValueError(f"not a version X.Y.Z: {version!r}")


def _project_version_index(lines: list[str]) -> int:
    in_project = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("["):
            in_project = stripped == "[project]"
            continue
        if in_project and _VERSION_LINE.match(line.rstrip("\r\n")):
            return i
    raise ValueError("no version line in [project]")


def _read_lines(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return fh.read().splitlines(keepends=True)


def pyproject_version(path: Path) -> str:
    lines = _read_lines(path)
    m = _VERSION_LINE.match(lines[_project_version_index(lines)].rstrip("\r\n"))
    assert m is not None
    return m.group(1)


def set_version(root: Path, version: str) -> None:
    _check_semver(version)
    for rel in PYPROJECTS:
        path = root / rel
        lines = _read_lines(path)
        i = _project_version_index(lines)
        ending = lines[i][len(lines[i].rstrip("\r\n")) :]
        new = f'version = "{version}"{ending}'
        if lines[i] != new:
            lines[i] = new
            with path.open("w", encoding="utf-8", newline="") as fh:
                fh.write("".join(lines))


def _lock_versions(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    out: dict[str, str] = {}
    for name in LOCK_PACKAGES:
        m = re.search(rf'^name = "{re.escape(name)}"\nversion = "([^"]*)"', text, re.MULTILINE)
        if m is not None:
            out[name] = m.group(1)
    return out


def problems(root: Path, tag: str | None = None) -> list[str]:
    """List every place where the version differs. Empty if all agree."""
    found: dict[str, str] = {}
    out: list[str] = []
    for rel in PYPROJECTS:
        found[rel] = pyproject_version(root / rel)
    lock = _lock_versions(root / "uv.lock")
    for name in LOCK_PACKAGES:
        if name not in lock:
            out.append(f"uv.lock has no entry for {name}")
        else:
            found[f"uv.lock ({name})"] = lock[name]
    if tag is not None:
        try:
            found[f"tag {tag}"] = version_of_tag(tag)
        except ValueError as exc:
            out.append(str(exc))
    reference = found[PYPROJECTS[0]]
    for where, version in found.items():
        if version != reference:
            out.append(f"{where} has {version}, but {PYPROJECTS[0]} has {reference}")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_next = sub.add_parser("next")
    p_next.add_argument("--level", choices=("major", "minor", "patch"))
    p_set = sub.add_parser("set")
    p_set.add_argument("version")
    p_check = sub.add_parser("check")
    p_check.add_argument("--tag")
    args = parser.parse_args(argv)

    if args.cmd == "next":
        tag = last_tag(ROOT)
        result = next_version(version_of_tag(tag), messages_since(ROOT, tag), args.level)
        if result is None:
            print(f"no commit since {tag} counts for a release", file=sys.stderr)
            return 1
        print(result[0])
        print(f"{result[1]} since {tag}", file=sys.stderr)
        return 0
    if args.cmd == "set":
        set_version(ROOT, args.version)
        return 0
    found = problems(ROOT, args.tag)
    for line in found:
        print(line, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
