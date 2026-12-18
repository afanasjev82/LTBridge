"""Tests for scripts/build_page.py (the page build in a pinned container).

No test here starts Docker. A fake runner writes the files that the
container would write.
"""

from __future__ import annotations

import re
from pathlib import Path

import build_page as bp
import pytest

GOOD = [
    "index.html",
    "favicon.ico",
    "ui/index-abc.js",
    "ui/style-abc.css",
    "ui/font-abc.woff2",
]

PAGE = {
    "index.html": b"<!doctype html><title>t</title>\n",
    "favicon.ico": b"\x00\x00\x01\x00",
    "ui/index-2.js": b"console.log(2)\n",
    "ui/style-1.css": b"a{}\n",
}


def _write(folder: Path, files: dict[str, bytes]) -> Path:
    for name, data in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return folder


def _files(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


def test_docker_command() -> None:
    out = Path("/tmp/out")
    tail = [
        "--platform",
        "linux/amd64",
        "--provenance=false",
        "--sbom=false",
        "--file",
        str(bp.WEB / "release.Dockerfile"),
        "--output",
        f"type=local,dest={out}",
        str(bp.WEB),
    ]
    assert bp.docker_command(out, fresh=False) == ["docker", "buildx", "build", *tail]
    assert bp.docker_command(out, fresh=True) == [
        "docker",
        "buildx",
        "build",
        "--no-cache",
        *tail,
    ]


def test_paths() -> None:
    assert bp.WEB == bp.ROOT / "frontend/web"
    assert bp.STATIC == bp.ROOT / "frontend/src/ltbridge_frontend/static"


def test_page_problems_is_empty_for_a_good_page() -> None:
    assert bp.page_problems(GOOD) == []


@pytest.mark.parametrize(
    "names",
    [
        [n for n in GOOD if n != "index.html"],
        [n for n in GOOD if n != "favicon.ico"],
        [n for n in GOOD if not n.endswith(".js")],
        [n for n in GOOD if not n.endswith(".css")],
        [*GOOD, "assets/a.js"],
        [*GOOD, "ui/a.js.map"],
        [*GOOD, "ui/icon.svg"],
        [*GOOD, "manifest.json"],
        [*GOOD, "ui/sub/manifest.json"],
    ],
)
def test_page_problems_names_one_problem(names: list[str]) -> None:
    assert len(bp.page_problems(names)) == 1, bp.page_problems(names)


def test_page_problems_permits_an_svg_and_an_html_file_in_ui() -> None:
    assert bp.page_problems([*GOOD, "ui/logo-abc.svg", "ui/x.html", "ui/f.ico"]) == []


def test_differences_names_old_hashed_files(tmp_path: Path) -> None:
    built = _write(tmp_path / "built", {"ui/a-2.js": b"x\n", "index.html": b"a\nb\n"})
    committed = _write(tmp_path / "committed", {"ui/a-1.js": b"x\n", "index.html": b"a\r\nb\r\n"})
    assert bp.differences(built, committed) == [
        "different: index.html",
        "extra: ui/a-1.js",
        "missing: ui/a-2.js",
    ]


def test_differences_of_equal_folders_is_empty(tmp_path: Path) -> None:
    built = _write(tmp_path / "built", PAGE)
    committed = _write(tmp_path / "committed", PAGE)
    assert bp.differences(built, committed) == []


def test_differences_with_no_committed_folder(tmp_path: Path) -> None:
    built = _write(tmp_path / "built", {"index.html": b"a"})
    assert bp.differences(built, tmp_path / "none") == ["missing: index.html"]


def test_replace_removes_old_files(tmp_path: Path) -> None:
    built = _write(tmp_path / "built", PAGE)
    target = _write(
        tmp_path / "static",
        {"ui/index-1.js": b"old", "index.html": b"old", "ui/old/x.css": b"old"},
    )
    bp.replace(built, target)
    assert _files(target) == PAGE
    assert not (target / "ui/old").exists()
    assert _files(built) == PAGE


def test_replace_makes_a_missing_target(tmp_path: Path) -> None:
    built = _write(tmp_path / "built", PAGE)
    target = tmp_path / "a" / "static"
    bp.replace(built, target)
    assert _files(target) == PAGE


def test_the_image_is_pinned() -> None:
    lines = (bp.WEB / "release.Dockerfile").read_text(encoding="utf-8").splitlines()
    froms = [line for line in lines if line.startswith("FROM ")]
    pinned = re.compile(r"^FROM node:24\.\d+\.\d+-bookworm-slim@sha256:[0-9a-f]{64} AS build$")
    others = [line for line in froms if line != "FROM scratch"]
    assert others, "release.Dockerfile has no build stage"
    for line in others:
        assert pinned.match(line), line
    assert froms[-1] == "FROM scratch"


def test_dockerignore_names_the_local_build_folders() -> None:
    text = (bp.WEB / "release.Dockerfile.dockerignore").read_text(encoding="utf-8")
    lines = set(text.splitlines())
    for name in ("node_modules", ".e2e-dist", "test-results", "playwright-report"):
        assert name in lines


class _FakeDocker:
    """Writes `files` into the --output folder and returns `code`."""

    def __init__(self, files: dict[str, bytes], code: int = 0) -> None:
        self.files = files
        self.code = code
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> int:
        self.calls.append(args)
        output = args[args.index("--output") + 1]
        assert output.startswith("type=local,dest=")
        _write(Path(output.removeprefix("type=local,dest=")), self.files)
        return self.code


@pytest.fixture
def static(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = _write(tmp_path / "static", {"index.html": b"old", "ui/index-1.js": b"old"})
    monkeypatch.setattr(bp, "STATIC", folder)
    return folder


def test_main_builds_and_replaces_the_static_folder(static: Path) -> None:
    docker = _FakeDocker(PAGE)
    assert bp.main([], run=docker) == 0
    assert _files(static) == PAGE
    assert len(docker.calls) == 1
    assert "--no-cache" not in docker.calls[0]


def test_main_check_names_the_differences_and_changes_nothing(
    static: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _files(static)
    docker = _FakeDocker(PAGE)
    assert bp.main(["--check"], run=docker) == 1
    assert _files(static) == before
    assert "--no-cache" in docker.calls[0]
    err = capsys.readouterr().err
    assert "extra: ui/index-1.js" in err
    assert "missing: ui/index-2.js" in err
    assert "different: index.html" in err


def test_main_check_passes_for_equal_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bp, "STATIC", _write(tmp_path / "static", PAGE))

    def no_replace(built: Path, target: Path) -> None:
        raise AssertionError("--check must not write the static folder")

    monkeypatch.setattr(bp, "replace", no_replace)
    assert bp.main(["--check"], run=_FakeDocker(PAGE)) == 0


def test_main_stops_at_a_page_problem(static: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = _files(static)
    bad = {**PAGE, "ui/index-2.js.map": b"{}"}
    assert bp.main([], run=_FakeDocker(bad)) == 1
    assert _files(static) == before
    assert "ui/index-2.js.map" in capsys.readouterr().err


def test_main_stops_when_the_build_fails(static: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = _files(static)
    assert bp.main([], run=_FakeDocker(PAGE, code=3)) == 1
    assert _files(static) == before
    assert "build" in capsys.readouterr().err


def test_main_stops_when_docker_is_missing(
    static: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def missing(args: list[str]) -> int:
        raise FileNotFoundError("docker")

    before = _files(static)
    assert bp.main([], run=missing) == 1
    assert _files(static) == before
    assert "docker" in capsys.readouterr().err
