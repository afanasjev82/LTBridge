"""Checks of the release command text (.claude/commands/release.md).

The command must run, before the tag is made, each check that the tag-only
step of `verify` runs on GitHub. A `v*` tag cannot be deleted, so a check that
fails only after the tag push uses up the version number.
"""

from __future__ import annotations

import re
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
    section = _section("6. ")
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
    section = _section("7. ")
    assert section.index("`git push origin master`") < section.index(
        f"`git push origin refs/tags/{TAG}`"
    )


def test_changelog_show_comes_after_the_hand_edit() -> None:
    section = _section("6. ")
    edit_at = section.index("python scripts/changelog.py add X.Y.Z")
    show_at = section.index(f"`python scripts/changelog.py show --tag {TAG}`")
    assert edit_at < show_at


def test_the_command_names_the_form_of_a_section() -> None:
    section = _section("6. ")
    assert "`## X.Y.Z - YYYY-MM-DD`" in section
    assert "at least one line of text" in section


WEB = ROOT / "frontend" / "web"
E2E = WEB / "e2e"
# Each kind of skip in the browser tests, and the words of section 2 that name it.
# A new kind of skip must get a line in the command, or the command calls it a fault.
SKIP_KINDS = {
    "isPhone(page)": "phone size or the desktop size only",
    "!isPhone(page)": "phone size or the desktop size only",
    "gap >= JUST_ENDED_MS": "A skip in `long.spec.ts`",
    # Only in CI: `/release` runs it on the development machine, where it does not skip.
    "!!process.env.CI": None,
}


def test_pnpm_e2e_does_not_run_e2e_real() -> None:
    config = (WEB / "playwright.config.ts").read_text(encoding="utf-8")
    assert 'testIgnore: [PERF, "real/**"]' in config
    assert "testMatch: PERF," in config
    package = (WEB / "package.json").read_text(encoding="utf-8")
    assert '"e2e": "playwright test"' in package
    assert '"e2e:real": "playwright test -c playwright.real.config.ts"' in package
    section = _section("2. ")
    assert "`pnpm e2e` does not run `e2e/real`" in section
    # `pnpm e2e` shows no test of e2e/real, so no skip of it either.
    assert "real.spec.ts" not in section


def test_each_kind_of_e2e_skip_is_named_in_the_command() -> None:
    section = _section("2. ")
    found: list[str] = []
    for spec in sorted(E2E.glob("*.ts")):
        text = spec.read_text(encoding="utf-8")
        assert "fixme" not in text, spec.name
        assert ".skip(" not in text.replace("test.skip(", ""), spec.name
        for part in text.split("test.skip(")[1:]:
            condition = part.split(",", 1)[0].strip()
            assert condition in SKIP_KINDS, f"{spec.name}: {condition}"
            found.append(condition)
    assert found, "no skip found: the search is wrong"
    for words in SKIP_KINDS.values():
        if words is not None:
            assert words in section, words


def test_the_steps_are_numbered_in_order() -> None:
    text = COMMAND.read_text(encoding="utf-8")
    numbers = [int(n) for n in re.findall(r"^## (\d+)\. ", text, re.MULTILINE)]
    assert numbers == list(range(1, 10))
    for mention in re.findall(r"\b[Ss](?:tep|ection) (\d+)", text):
        assert int(mention) in numbers, mention


def test_the_graph_step_is_between_the_version_and_the_release_commit() -> None:
    # The graph commit comes after the owner's yes. A stop at the version question
    # must not leave a commit on master, because the next start fails its first guard.
    text = COMMAND.read_text(encoding="utf-8")
    titles = [
        "## 4. The version",
        "## 5. The graph",
        "## 6. The release commit and the tag",
    ]
    places = [text.index(f"\n{title}\n") for title in titles]
    assert places == sorted(places)
    assert "Wait for the answer." in _section("4. ")
    section = _section("5. ")
    assert "only after the yes of step 4" in section
    update_at = section.index("`PYTHONHASHSEED=0 graphify update . --force`")
    check_at = section.index("`python scripts/check_graph.py`")
    commit_at = section.index('`git commit -m "chore(graphify): ')
    assert update_at < check_at < commit_at
    assert "shows only files of `graphify-out/`" in section
    assert "never stops a release" in section
    # The step that follows a fault is the release commit.
    assert "go on with step 6" in section
    assert (ROOT / "scripts" / "check_graph.py").is_file()
    assert "Bash(PYTHONHASHSEED=0 graphify update:*)" in text.split("\n---", 1)[0]
