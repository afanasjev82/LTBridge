"""Tests for scripts/check_graph.py (the check of graphify-out/graph.json)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import check_graph as cg
import pytest

CODE = ("backend/src/pkg/a.py", "frontend/web/src/ui/b.tsx")


def _git(root: Path, *args: str) -> str:
    cmd = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    return subprocess.run([*cmd, *args], check=True, capture_output=True, text=True).stdout.strip()


def _write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _commit(root: Path, *names: str) -> str:
    _git(root, "add", "--", *names)
    _git(root, "commit", "-q", "-m", "c")
    return _git(root, "rev-parse", "HEAD")


def _graph(root: Path, built: str, paths: tuple[str, ...] = CODE, **extra: object) -> None:
    graph = {"nodes": [{"id": p, "source_file": p} for p in paths], "links": []}
    _write(root, "graphify-out/graph.json", json.dumps(graph | {"built_at_commit": built} | extra))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    for name in CODE:
        _write(tmp_path, name, "x = 1\n")
    _write(tmp_path, "frontend/web/src/ui/tokens.css", "a {}\n")
    _write(tmp_path, "backend/src/pkg/empty.py", "")
    _commit(tmp_path, "backend", "frontend")
    return tmp_path


def _head(root: Path) -> str:
    return _git(root, "rev-parse", "HEAD")


def test_good_graph_full_and_short_id(repo: Path) -> None:
    for built in (_head(repo), _head(repo)[:7]):
        _graph(repo, built)
        assert cg.problems(repo) == []
    assert cg.main([str(repo)]) == 0


def test_graph_commits_on_top_are_passed_over(repo: Path) -> None:
    built = _head(repo)
    for text in ("1", "2"):
        _graph(repo, built, note=text)
        _commit(repo, "graphify-out")
    assert cg.problems(repo) == []


def test_old_graph_is_a_fault(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    built = _head(repo)
    _write(repo, CODE[0], "x = 2\n")
    _commit(repo, CODE[0])
    _graph(repo, built)
    _commit(repo, "graphify-out")
    assert cg.main([str(repo)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and built in out[0]


def test_commit_with_graph_and_code_is_not_passed_over(repo: Path) -> None:
    built = _head(repo)
    _write(repo, CODE[0], "x = 2\n")
    _graph(repo, built)
    _commit(repo, CODE[0], "graphify-out")
    assert len(cg.problems(repo)) == 1


@pytest.mark.parametrize("built", ["", "abc", None, 5])
def test_bad_built_at_commit(repo: Path, built: object) -> None:
    _graph(repo, "unused", built_at_commit=built)
    assert len(cg.problems(repo)) == 1


def test_short_id_of_fewer_than_seven_characters(repo: Path) -> None:
    _graph(repo, _head(repo)[:4])
    assert len(cg.problems(repo)) == 1


def test_each_missing_code_file_is_named(repo: Path) -> None:
    _graph(repo, _head(repo), paths=())
    found = cg.problems(repo)
    assert len(found) == 2
    for name, line in zip(CODE, found, strict=True):
        assert name in line


@pytest.mark.parametrize(
    "path", [".superpowers/x.md", "docs\\superpowers\\y.md", ".scratch2/z.py", "./.scratch/z.py"]
)
@pytest.mark.parametrize("kind", ["nodes", "links", "hyperedges"])
def test_ignored_folder_is_a_fault(repo: Path, path: str, kind: str) -> None:
    items = [{"source_file": p} for p in (*CODE, path, path)]
    _graph(repo, _head(repo), **{kind: items})
    found = cg.problems(repo)
    assert len(found) == 1 and "ignored folder" in found[0]


def test_hyperedges_inside_the_graph_key(repo: Path) -> None:
    _graph(repo, _head(repo), graph={"hyperedges": [{"source_file": ".superpowers/x.md"}]})
    assert len(cg.problems(repo)) == 1


def test_other_docs_folder_is_allowed(repo: Path) -> None:
    _graph(repo, _head(repo), paths=(*CODE, "docs/bridge-api.md"))
    assert cg.problems(repo) == []


@pytest.mark.parametrize("text", [None, "{", "[]", '{"nodes": 3}'])
def test_no_readable_graph(repo: Path, text: str | None) -> None:
    if text is not None:
        _write(repo, "graphify-out/graph.json", text)
    found = cg.problems(repo)
    assert len(found) == 1 and "graph.json" in found[0]
