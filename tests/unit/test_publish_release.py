"""Tests for scripts/publish_release.py (draft, file check, publish)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import publish_release as pr
import pytest
import release_files as rf

VERSION = "0.5.0"
TAG = f"v{VERSION}"
REHEARSAL = f"rehearsal-v{VERSION}"


def _release_dir(root: Path) -> Path:
    directory = root / "dist"
    directory.mkdir()
    back, front = rf.wheel_names(VERSION)
    (directory / back).write_bytes(b"backend wheel bytes")
    (directory / front).write_bytes(b"frontend wheel bytes, a little longer")
    rf.write_sums(directory)
    return directory


def _files(directory: Path) -> list[Path]:
    back, front = rf.wheel_names(VERSION)
    return [directory / back, directory / front, directory / rf.SUMS]


def _asset(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    return {
        "name": path.name,
        "size": len(data),
        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
        "state": "uploaded",
    }


class FakeGh:
    """Record the calls and answer like `gh` would."""

    def __init__(
        self,
        directory: Path,
        existing: list[dict[str, Any]] | None = None,
        assets: list[dict[str, Any]] | None = None,
        edit_publishes: bool = True,
    ) -> None:
        self.calls: list[list[str]] = []
        self.existing = existing or []
        self.assets = assets if assets is not None else [_asset(p) for p in _files(directory)]
        self.draft = True
        self.edit_publishes = edit_publishes

    def __call__(self, args: list[str]) -> str:
        self.calls.append(list(args))
        sub = args[:2]
        if sub == ["release", "list"]:
            return json.dumps(self.existing)
        if sub == ["release", "create"]:
            return "https://example.invalid/release\n"
        if sub == ["release", "view"]:
            return json.dumps({"isDraft": self.draft, "assets": self.assets})
        if sub == ["release", "edit"]:
            if self.edit_publishes:
                self.draft = False
            return ""
        raise AssertionError(f"unexpected call {args}")

    def starts_with(self, *prefix: str) -> list[list[str]]:
        return [c for c in self.calls if c[: len(prefix)] == list(prefix)]


def test_publish_makes_a_draft_checks_it_and_publishes(tmp_path: Path) -> None:
    directory = _release_dir(tmp_path)
    notes = tmp_path / "notes.md"
    notes.write_text("text\n", encoding="utf-8")
    gh = FakeGh(directory)

    assert pr.publish(TAG, directory, notes, gh) == "published"

    view = ["release", "view", TAG, "--json", "isDraft,assets"]
    assert gh.calls == [
        ["release", "list", "--limit", "200", "--json", "tagName,isDraft"],
        [
            "release",
            "create",
            TAG,
            "--verify-tag",
            "--draft",
            "--title",
            TAG,
            "--notes-file",
            str(notes),
            *(str(p) for p in _files(directory)),
        ],
        view,
        ["release", "edit", TAG, "--draft=false"],
        view,
    ]
    for call in gh.calls:
        assert "--clobber" not in call
        assert "--cleanup-tag" not in call


def test_a_rehearsal_stays_a_draft(tmp_path: Path) -> None:
    directory = _release_dir(tmp_path)
    notes = tmp_path / "notes.md"
    notes.write_text("text\n", encoding="utf-8")
    gh = FakeGh(directory)

    assert pr.publish(REHEARSAL, directory, notes, gh) == "draft"

    assert gh.starts_with("release", "edit") == []
    (create,) = gh.starts_with("release", "create")
    title = create[create.index("--title") + 1]
    assert title == f"Rehearsal {REHEARSAL}, not a release"
    assert "--draft" in create and "--verify-tag" in create


def _bad_assets(directory: Path) -> dict[str, list[dict[str, Any]]]:
    good = [_asset(p) for p in _files(directory)]
    other_size = [dict(a) for a in good]
    other_size[0]["size"] += 1
    other_digest = [dict(a) for a in good]
    other_digest[1]["digest"] = "sha256:" + "0" * 64
    no_digest = [dict(a) for a in good]
    del no_digest[2]["digest"]
    null_digest = [dict(a) for a in good]
    null_digest[2]["digest"] = None
    extra = [*good, {"name": "extra.txt", "size": 1, "digest": "sha256:" + "1" * 64}]
    return {
        "missing": good[:2],
        "too many": extra,
        "other size": other_size,
        "other digest": other_digest,
        "no digest": no_digest,
        "null digest": null_digest,
    }


@pytest.mark.parametrize(
    "case",
    ["missing", "too many", "other size", "other digest", "no digest", "null digest"],
)
def test_an_incomplete_draft_is_not_published(tmp_path: Path, case: str) -> None:
    directory = _release_dir(tmp_path)
    notes = tmp_path / "notes.md"
    notes.write_text("text\n", encoding="utf-8")
    gh = FakeGh(directory, assets=_bad_assets(directory)[case])

    with pytest.raises(pr.ReleaseError):
        pr.publish(TAG, directory, notes, gh)

    assert gh.starts_with("release", "create")
    assert gh.starts_with("release", "edit") == []


def test_a_release_that_is_not_a_draft_after_create_is_not_edited(tmp_path: Path) -> None:
    directory = _release_dir(tmp_path)
    notes = tmp_path / "notes.md"
    notes.write_text("text\n", encoding="utf-8")
    gh = FakeGh(directory)
    gh.draft = False

    with pytest.raises(pr.ReleaseError, match="draft"):
        pr.publish(TAG, directory, notes, gh)

    assert gh.starts_with("release", "edit") == []


def test_a_release_that_is_still_a_draft_after_the_edit_is_an_error(tmp_path: Path) -> None:
    directory = _release_dir(tmp_path)
    notes = tmp_path / "notes.md"
    notes.write_text("text\n", encoding="utf-8")
    gh = FakeGh(directory, edit_publishes=False)

    with pytest.raises(pr.ReleaseError, match="still a draft"):
        pr.publish(TAG, directory, notes, gh)

    assert [call[:2] for call in gh.calls] == [
        ["release", "list"],
        ["release", "create"],
        ["release", "view"],
        ["release", "edit"],
        ["release", "view"],
    ]


@pytest.mark.parametrize(
    ("is_draft", "words"),
    [(True, "gh release delete " + TAG + " --yes"), (False, "new patch version")],
)
def test_an_existing_release_is_not_touched(tmp_path: Path, is_draft: bool, words: str) -> None:
    directory = _release_dir(tmp_path)
    notes = tmp_path / "notes.md"
    notes.write_text("text\n", encoding="utf-8")
    existing = [
        {"tagName": "v0.4.1", "isDraft": False},
        {"tagName": TAG, "isDraft": is_draft},
    ]
    gh = FakeGh(directory, existing=existing)

    with pytest.raises(pr.ReleaseError) as info:
        pr.publish(TAG, directory, notes, gh)

    assert words in str(info.value)
    assert gh.calls == [["release", "list", "--limit", "200", "--json", "tagName,isDraft"]]


def test_an_older_release_does_not_stop_a_new_one(tmp_path: Path) -> None:
    directory = _release_dir(tmp_path)
    notes = tmp_path / "notes.md"
    notes.write_text("text\n", encoding="utf-8")
    existing = [{"tagName": "v0.4.1", "isDraft": False}, {"tagName": REHEARSAL, "isDraft": True}]
    gh = FakeGh(directory, existing=existing)

    assert pr.publish(TAG, directory, notes, gh) == "published"


def test_a_wrong_local_file_stops_before_github(tmp_path: Path) -> None:
    directory = _release_dir(tmp_path)
    notes = tmp_path / "notes.md"
    notes.write_text("text\n", encoding="utf-8")
    back, _ = rf.wheel_names(VERSION)
    (directory / back).write_bytes(b"changed wheel bytes")
    gh = FakeGh(directory)

    with pytest.raises(pr.ReleaseError):
        pr.publish(TAG, directory, notes, gh)

    assert gh.calls == []


@pytest.mark.parametrize("case", ["extra file", "missing wheel", "wheel of another version"])
def test_a_wrong_set_of_local_files_stops_before_github(tmp_path: Path, case: str) -> None:
    directory = _release_dir(tmp_path)
    notes = tmp_path / "notes.md"
    notes.write_text("text\n", encoding="utf-8")
    back, _ = rf.wheel_names(VERSION)
    gh = FakeGh(directory)
    if case == "extra file":
        (directory / "extra.txt").write_bytes(b"x")
    elif case == "missing wheel":
        (directory / back).unlink()
    else:
        (directory / back).rename(directory / rf.wheel_names("0.4.9")[0])
    rf.write_sums(directory)

    with pytest.raises(pr.ReleaseError):
        pr.publish(TAG, directory, notes, gh)

    assert gh.calls == []


@pytest.mark.parametrize("tag", ["v0.5", "release-v0.5.0", "v0.5.0-rc1"])
def test_a_tag_that_is_not_a_release_tag_stops_before_github(tmp_path: Path, tag: str) -> None:
    directory = _release_dir(tmp_path)
    notes = tmp_path / "notes.md"
    notes.write_text("text\n", encoding="utf-8")
    gh = FakeGh(directory)

    with pytest.raises(pr.ReleaseError, match="not a release tag"):
        pr.publish(tag, directory, notes, gh)

    assert gh.calls == []


def test_command_line_gives_the_changelog_section_as_notes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    directory = _release_dir(tmp_path)
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_bytes(
        b"# Changelog\n\n## 0.5.0 - 2026-12-18\n\n### Added\n\n- a `$(x)` <b>page</b>\n"
        b"\n## 0.4.1 - 2026-12-11\n\n### Fixed\n\n- old\n"
    )
    monkeypatch.setattr(pr, "CHANGELOG", changelog)
    gh = FakeGh(directory)
    notes_text: list[bytes] = []

    def fake_run_gh(args: list[str]) -> str:
        if args[:2] == ["release", "create"]:
            notes_text.append(Path(args[args.index("--notes-file") + 1]).read_bytes())
        return gh(args)

    monkeypatch.setattr(pr, "run_gh", fake_run_gh)

    assert pr.main(["--tag", TAG, "--dir", str(directory)]) == 0

    assert notes_text == [b"### Added\n\n- a `$(x)` <b>page</b>\n"]
    assert capsys.readouterr().out.strip() == "published"


def test_command_line_without_a_changelog_section_stops_before_github(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    directory = _release_dir(tmp_path)
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_bytes(b"# Changelog\n\n## 0.4.1 - 2026-12-11\n\n### Fixed\n\n- old\n")
    monkeypatch.setattr(pr, "CHANGELOG", changelog)
    gh = FakeGh(directory)
    monkeypatch.setattr(pr, "run_gh", gh)

    assert pr.main(["--tag", TAG, "--dir", str(directory)]) == 1

    assert gh.calls == []
    assert "CHANGELOG.md" in capsys.readouterr().err
