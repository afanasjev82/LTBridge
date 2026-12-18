"""Write and read CHANGELOG.md, with one section for each release.

Standard library only. Commands:

    changelog.py add X.Y.Z [--date YYYY-MM-DD]
    changelog.py show --tag TAG

Commit subjects are text. They are never run or interpreted.
"""

from __future__ import annotations

import argparse
import datetime
import re
import sys
from pathlib import Path

import release_version as rv

CHANGELOG = rv.ROOT / "CHANGELOG.md"

_SECTION = re.compile(r"^## (\S+) - ")
_PARTS = (
    ("Breaking changes", None),
    ("Added", ("feat",)),
    ("Fixed", ("fix",)),
    ("Changed", ("perf", "revert")),
)
_EMPTY_BODY = "Internal changes only."


def _line(commit: rv.Commit) -> str:
    if commit.scope:
        return f"- **{commit.scope}:** {commit.subject}"
    return f"- {commit.subject}"


def render(version: str, day: str, messages: list[str]) -> str:
    """Return one section: the `##` line and the parts that have lines."""
    commits = [c for c in (rv.parse_commit(m) for m in messages) if c is not None]
    commits = [c for c in commits if c.type in rv.KNOWN_TYPES]
    blocks: list[str] = []
    for title, types in _PARTS:
        if types is None:
            chosen = [c for c in commits if c.breaking]
        else:
            chosen = [c for c in commits if not c.breaking and c.type in types]
        if chosen:
            blocks.append(f"### {title}\n\n" + "\n".join(_line(c) for c in chosen))
    body = "\n\n".join(blocks) if blocks else _EMPTY_BODY
    return f"## {version} - {day}\n\n{body}\n"


def _split(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Split into the head (before the first section) and (version, section) pairs."""
    head: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        m = _SECTION.match(line)
        if m is not None:
            sections.append((m.group(1), [line]))
        elif sections:
            sections[-1][1].append(line)
        else:
            head.append(line)
    return "\n".join(head), [(v, "\n".join(lines)) for v, lines in sections]


def _join(head: str, sections: list[tuple[str, str]]) -> str:
    parts = [head.rstrip("\n")] + [s.strip("\n") for _, s in sections]
    return "\n\n".join(p for p in parts if p) + "\n"


def add(text: str, section: str) -> str:
    """Put the section above the newest one. A section of the same version is replaced."""
    first = section.strip("\n").splitlines()[0] if section.strip() else ""
    m = _SECTION.match(first)
    if m is None:
        raise ValueError(f"not a section: {first!r}")
    head, sections = _split(text)
    kept = [(v, s) for v, s in sections if v != m.group(1)]
    return _join(head, [(m.group(1), section), *kept])


def show(text: str, version: str) -> str:
    """Return the body of one section, without its `##` line."""
    _, sections = _split(text)
    for v, s in sections:
        if v == version:
            body = "\n".join(s.splitlines()[1:]).strip("\n")
            if body.strip():
                return body
            break
    raise KeyError(version)


def _read(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return fh.read().replace("\r\n", "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_add = sub.add_parser("add", help="add the section of a release")
    p_add.add_argument("version")
    p_add.add_argument("--date", default=None)
    p_show = sub.add_parser("show", help="print the body of a section")
    p_show.add_argument("--tag", required=True)
    args = parser.parse_args(argv)

    if args.cmd == "add":
        day = args.date or datetime.datetime.now().astimezone().date().isoformat()
        tag = rv.last_tag(rv.ROOT)
        section = render(args.version, day, rv.messages_since(rv.ROOT, tag))
        text = add(_read(CHANGELOG), section)
        with CHANGELOG.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        print(f"added {args.version} with the commits since {tag}", file=sys.stderr)
        return 0

    try:
        version = rv.version_of_tag(args.tag)
        body = show(_read(CHANGELOG), version)
    except (KeyError, ValueError):
        print(f"CHANGELOG.md has no text for {args.tag}", file=sys.stderr)
        return 1
    sys.stdout.buffer.write((body + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
