"""Tests for scripts/release_version.py (one version for both packages)."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import release_version as rv

PYPROJECTS = ("backend/pyproject.toml", "frontend/pyproject.toml")


def test_next_version() -> None:
    assert rv.next_version("0.4.1", ["feat(server): a", "fix: b"])[0] == "0.5.0"  # type: ignore[index]
    assert rv.next_version("0.4.1", ["fix: a", "docs: b"])[0] == "0.4.2"  # type: ignore[index]
    assert rv.next_version("0.4.1", ["feat!: a"])[0] == "0.5.0"  # type: ignore[index]
    assert rv.next_version("0.4.1", ["fix: a\n\n- BREAKING CHANGE: b"])[0] == "0.5.0"  # type: ignore[index]
    assert rv.next_version("0.4.1", ["chore(release): v0.4.1"]) is None
    assert rv.next_version("0.4.1", ["merge: x"]) is None
    assert rv.next_version("1.2.3", ["feat!: a"])[0] == "2.0.0"  # type: ignore[index]
    assert rv.next_version("0.4.1", ["docs: a"], "minor")[0] == "0.5.0"  # type: ignore[index]


def test_parse_commit() -> None:
    c = rv.parse_commit("feat(server)!: add x\n\nbody")
    assert c == rv.Commit("feat", "server", "add x", True)
    assert rv.parse_commit("fix: y") == rv.Commit("fix", "", "y", False)
    assert rv.parse_commit("not conventional") is None
    assert rv.parse_commit("chore(release): v1.0.0") is None
    assert rv.parse_commit("fix: y\n\nBREAKING-CHANGE: z").breaking is True  # type: ignore[union-attr]


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


def test_last_tag_ignores_a_rehearsal_tag(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "feat: first")
    _git(tmp_path, "tag", "v0.4.1")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "fix: later õ ж")
    _git(tmp_path, "tag", "rehearsal-v0.4.1")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "docs: last")
    assert rv.last_tag(tmp_path) == "v0.4.1"
    msgs = rv.messages_since(tmp_path, "v0.4.1")
    assert len(msgs) == 2
    assert any("õ ж" in m for m in msgs)


def test_version_of_tag() -> None:
    assert rv.version_of_tag("v0.5.0") == "0.5.0"
    assert rv.version_of_tag("rehearsal-v0.5.0") == "0.5.0"
    for bad in ("0.5.0", "v0.5", "v0.5.0-rc.1", "v0.5.0\n", "xv0.5.0"):
        with pytest.raises(ValueError):
            rv.version_of_tag(bad)


def _copy_tree(tmp_path: Path) -> Path:
    for rel in (*PYPROJECTS, "uv.lock"):
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(rv.ROOT / rel, dst)
    return tmp_path


def test_set_version_changes_one_line_in_each_file(tmp_path: Path) -> None:
    root = _copy_tree(tmp_path)
    before = {r: (root / r).read_text(encoding="utf-8").splitlines() for r in PYPROJECTS}
    rv.set_version(root, "9.8.7")
    for r in PYPROJECTS:
        after = (root / r).read_text(encoding="utf-8").splitlines()
        assert len(after) == len(before[r])
        diff = [(a, b) for a, b in zip(before[r], after, strict=True) if a != b]
        assert len(diff) == 1
        assert diff[0][1] == 'version = "9.8.7"'
    snap = {r: (root / r).read_bytes() for r in PYPROJECTS}
    rv.set_version(root, "9.8.7")
    assert snap == {r: (root / r).read_bytes() for r in PYPROJECTS}
    with pytest.raises(ValueError):
        rv.set_version(root, "0.5")


def test_problems_names_each_difference(tmp_path: Path) -> None:
    root = _copy_tree(tmp_path)
    rv.set_version(root, "1.2.3")
    lock = (root / "uv.lock").read_text(encoding="utf-8")
    lock = re.sub(r'(name = "ltbridge(?:-frontend)?"\nversion = )"[^"]*"', r'\1"1.2.3"', lock)
    (root / "uv.lock").write_text(lock, encoding="utf-8", newline="\n")
    assert rv.problems(root) == []
    assert rv.problems(root, "v1.2.3") == []
    wrong_tag = rv.problems(root, "v1.2.4")
    assert len(wrong_tag) == 1 and "1.2.4" in wrong_tag[0]
    (root / "uv.lock").write_text(
        lock.replace(
            'name = "ltbridge-frontend"\nversion = "1.2.3"',
            'name = "ltbridge-frontend"\nversion = "0.0.1"',
        ),
        encoding="utf-8",
        newline="\n",
    )
    out = rv.problems(root)
    assert len(out) == 1 and "uv.lock" in out[0] and "0.0.1" in out[0]


def test_this_repository_has_one_version() -> None:
    assert rv.problems(rv.ROOT) == []
