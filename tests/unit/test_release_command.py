"""Checks of the release command text (.claude/commands/release.md).

The command must run, before the tag is made, each check that the tag-only
step of `verify` runs on GitHub. A `v*` tag cannot be deleted, so a check that
fails only after the tag push uses up the version number.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
COMMAND = ROOT / ".claude" / "commands" / "release.md"
CHECKS = ROOT / ".github" / "workflows" / "checks.yml"
TAG = "vX.Y.Z"
MASTER_CHECK = "git merge-base --is-ancestor HEAD origin/master"


def _section(title_start: str) -> str:
    text = COMMAND.read_text(encoding="utf-8")
    parts = text.split("\n## ")
    found = [p for p in parts if p.startswith(title_start)]
    assert len(found) == 1, title_start
    return found[0]


def _tag_only_lines() -> list[str]:
    doc: dict[str, Any] = yaml.safe_load(CHECKS.read_text(encoding="utf-8"))
    lines: list[str] = []
    for job in doc["jobs"].values():
        for step in job.get("steps", []):
            if step.get("if") == "github.ref_type == 'tag'":
                lines += [ln.strip() for ln in step["run"].splitlines() if ln.strip()]
    assert lines, "checks.yml has no tag-only step"
    return lines


def _as_local(line: str) -> str:
    """Write a CI line as the command writes it: `python`, and the tag of the release."""
    line = line.replace('"$GITHUB_REF_NAME"', TAG)
    if line.startswith("python3 "):
        line = "python " + line[len("python3 ") :]
    return line


def test_each_tag_only_check_runs_before_the_tag() -> None:
    section = _section("5. ")
    tag_at = section.index(f"`git tag -a {TAG}")
    commit_at = section.index("`git commit ")
    for line in _tag_only_lines():
        if line == MASTER_CHECK:
            continue
        # A new tag-only check in CI must also get a place in the command.
        assert line.startswith("python3 scripts/"), line
        local = _as_local(line)
        assert f"`{local}`" in section, local
        assert section.index(f"`{local}`") < commit_at < tag_at, local


def test_master_is_pushed_before_the_tag() -> None:
    # The check "the commit of the tag is on master" can pass on GitHub only if
    # master is pushed first. It cannot run before the push, so the order proves it.
    assert MASTER_CHECK in _tag_only_lines()
    section = _section("6. ")
    assert section.index("`git push origin master`") < section.index(
        f"`git push origin refs/tags/{TAG}`"
    )


def test_changelog_show_comes_after_the_hand_edit() -> None:
    section = _section("5. ")
    edit_at = section.index("python scripts/changelog.py add X.Y.Z")
    show_at = section.index(f"`python scripts/changelog.py show --tag {TAG}`")
    assert edit_at < show_at


def test_the_command_names_the_form_of_a_section() -> None:
    section = _section("5. ")
    assert "`## X.Y.Z - YYYY-MM-DD`" in section
    assert "at least one line of text" in section
