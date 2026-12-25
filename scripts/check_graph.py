"""Check that graphify-out/graph.json describes the present code. Standard library only.

    check_graph.py [ROOT]

Exit 0 when the graph is good. Exit 1 with one line for each fault. It changes nothing.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
GRAPH = "graphify-out/graph.json"
CODE_ROOTS = ("backend/src", "frontend/web/src")
# Other files (CSS, JSON, HTML) hold data, so the graph can have no node for them.
CODE_SUFFIXES = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs")
IGNORED = (".superpowers/", "docs/superpowers/", ".scratch")


def _git(root: Path, *args: str) -> str:
    cmd = ["git", "-C", str(root), *args]
    return subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8").stdout


def accepted_commits(root: Path) -> list[str]:
    """HEAD, and the commit under the last commits that changed only graphify-out/."""
    head = commit = _git(root, "rev-parse", "HEAD").strip()
    while True:
        parents = _git(root, "rev-list", "--parents", "-1", commit).split()[1:]
        if len(parents) != 1:
            break
        names = _git(root, "diff-tree", "-r", "-z", "--name-only", "--no-commit-id", commit)
        changed = [n for n in names.split("\0") if n]
        if not changed or not all(n.startswith("graphify-out/") for n in changed):
            break
        commit = parents[0]
    return [head, commit]


def _path(item: dict[str, Any]) -> str:
    return str(item.get("source_file") or "").replace("\\", "/").removeprefix("./")


def problems(root: Path) -> list[str]:
    """One line for each fault of the graph of the repository at `root`."""
    try:
        graph = json.loads((root / GRAPH).read_text(encoding="utf-8"))
        nodes = [_path(n) for n in graph["nodes"]]
        inner = graph.get("graph", {}).get("hyperedges", [])
        rest = [*graph.get("links", []), *graph.get("edges", []), *graph.get("hyperedges", [])]
        paths = nodes + [_path(i) for i in [*rest, *inner]]
        built = graph.get("built_at_commit")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return [f"{GRAPH} cannot be read: {type(exc).__name__}: {exc}"]

    found: list[str] = []
    commits = accepted_commits(root)
    long_enough = isinstance(built, str) and len(built) >= 7
    if not (long_enough and any(c.startswith(str(built)) for c in commits)):
        found.append(f"the graph is of commit {built!r}, not of {' or '.join(dict.fromkeys(commits))}")
    known = set(nodes)
    for name in _git(root, "ls-files", "-z", "--", *CODE_ROOTS).split("\0"):
        if not name.endswith(CODE_SUFFIXES) or name in known:
            continue
        file = root / name
        # An empty file has no symbols.
        if file.is_file() and file.stat().st_size:
            found.append(f"the graph has no node for {name}")
    for path in sorted({p for p in paths if p.startswith(IGNORED)}):
        found.append(f"the graph names a file of an ignored folder: {path}")
    return found


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    found = problems(Path(args[0]) if args else ROOT)
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
