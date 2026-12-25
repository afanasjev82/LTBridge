"""Tests for scripts/changelog.py (one section for each release)."""

from __future__ import annotations

import changelog as cl
import pytest
from release_version import ROOT


def test_render_groups_the_commits() -> None:
    out = cl.render(
        "0.5.0",
        "2026-12-20",
        ["feat(server): a", "fix: b", "perf(core): c", "docs: d", "feat!: e"],
    )
    assert out.splitlines()[0] == "## 0.5.0 - 2026-12-20"
    parts = [line for line in out.splitlines() if line.startswith("### ")]
    assert parts == ["### Breaking changes", "### Added", "### Fixed", "### Changed"]
    assert "- **server:** a" in out
    assert "- b" in out.splitlines()
    assert "- **core:** c" in out
    assert "- e" in out.splitlines()
    assert "d" not in [line.removeprefix("- ") for line in out.splitlines()]
    # The breaking commit is in the first part only.
    assert out.count("- e") == 1
    assert out.index("- e") < out.index("### Added")


def test_render_keeps_odd_subjects_as_text() -> None:
    subject = '"$(touch x)" <b>&amp; `y`'
    out = cl.render("0.5.0", "2026-12-20", [f"fix: {subject}"])
    assert f"- {subject}" in out.splitlines()


def test_render_without_visible_changes() -> None:
    out = cl.render("0.5.0", "2026-12-20", ["docs: a"])
    assert cl.show(out, "0.5.0") == "Internal changes only."


def test_add_puts_the_new_section_first() -> None:
    base = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    new = cl.add(base, cl.render("0.5.0", "2026-12-20", ["feat: a"]))
    assert new.index("## 0.5.0") < new.index("## 0.4.1")
    assert new.startswith("# Changelog")
    assert cl.show(new, "0.4.1") == cl.show(base, "0.4.1")


def test_add_replaces_the_same_version() -> None:
    base = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    once = cl.add(base, cl.render("0.5.0", "2026-12-20", ["feat: first"]))
    twice = cl.add(once, cl.render("0.5.0", "2026-12-21", ["feat: second"]))
    assert twice.count("## 0.5.0") == 1
    assert cl.show(twice, "0.5.0") == "### Added\n\n- second"
    assert cl.show(twice, "0.4.1") == cl.show(base, "0.4.1")


def test_show() -> None:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    body = cl.show(text, "0.4.1")
    assert body.startswith("### Fixed")
    assert "## 0.4.1" not in body
    with pytest.raises(KeyError):
        cl.show(text, "9.9.9")
    longer = text.replace("## 0.4.1 - 2026-12-11", "## 0.4.10 - 2026-12-11")
    with pytest.raises(KeyError):
        cl.show(longer, "0.4.1")


def test_show_empty_section_is_missing() -> None:
    with pytest.raises(KeyError):
        cl.show("# Changelog\n\n## 1.0.0 - 2026-01-01\n\n## 0.9.0 - 2025-01-01\n\nx\n", "1.0.0")
