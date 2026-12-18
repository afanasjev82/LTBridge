"""Tests for scripts/release_files.py (check of the wheels and checksums)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import release_files as rf

PAGE = {
    "index.html": b"<!doctype html><title>t</title>\n",
    "favicon.ico": b"\x00\x00\x01\x00",
    "ui/a.js": b"console.log(1)\r\n",
    "ui/b.woff2": b"wOF2\x00\x01",
}


def _static(root: Path, page: dict[str, bytes]) -> Path:
    static = root / "static"
    for name, data in page.items():
        path = static / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return static


def _wheel(path: Path, dist: str, version: str, files: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
        meta = f"Metadata-Version: 2.4\nName: {dist}\nVersion: {version}\n\nlong text\n"
        zf.writestr(f"{dist}-{version}.dist-info/METADATA", meta)
    return path


def _wheels(
    directory: Path,
    version: str,
    page: dict[str, bytes] | None,
    meta_version: str | None = None,
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    back, front = rf.wheel_names(version)
    mv = meta_version or version
    _wheel(directory / back, "ltbridge", mv, {"ltbridge/__init__.py": b""})
    files = {"ltbridge_frontend/__init__.py": b""}
    for name, data in (page or {}).items():
        files[f"ltbridge_frontend/static/{name}"] = data
    _wheel(directory / front, "ltbridge_frontend", mv, files)


def test_wheel_names() -> None:
    assert rf.wheel_names("0.5.0") == (
        "ltbridge-0.5.0-py3-none-any.whl",
        "ltbridge_frontend-0.5.0-py3-none-any.whl",
    )


def test_page_in_wheel(tmp_path: Path) -> None:
    _wheels(tmp_path / "dist", "0.5.0", PAGE)
    front = tmp_path / "dist" / rf.wheel_names("0.5.0")[1]
    assert rf.page_in_wheel(front) == PAGE


def test_good_wheels_have_no_problem(tmp_path: Path) -> None:
    static = _static(tmp_path, PAGE)
    _wheels(tmp_path / "dist", "0.5.0", PAGE)
    assert rf.wheel_problems(tmp_path / "dist", "0.5.0", static) == []
    (tmp_path / "dist" / rf.SUMS).write_text("", encoding="utf-8")
    assert rf.wheel_problems(tmp_path / "dist", "0.5.0", static) == []


def test_a_wheel_without_the_page_is_a_problem(tmp_path: Path) -> None:
    static = _static(tmp_path, PAGE)
    _wheels(tmp_path / "dist", "0.5.0", None)
    found = rf.wheel_problems(tmp_path / "dist", "0.5.0", static)
    assert found
    assert any("index.html" in p for p in found)


def test_a_wheel_with_an_older_page_is_a_problem(tmp_path: Path) -> None:
    static = _static(tmp_path, PAGE)
    old = dict(PAGE)
    old["ui/a.js"] = b"console.log(2)\r\n"
    del old["ui/b.woff2"]
    old["ui/old-1234.js"] = b"old"
    _wheels(tmp_path / "dist", "0.5.0", old)
    found = rf.wheel_problems(tmp_path / "dist", "0.5.0", static)
    assert any("ui/a.js" in p for p in found)
    assert any("ui/b.woff2" in p for p in found)
    assert any("ui/old-1234.js" in p for p in found)
    assert len(found) == 3


def test_wrong_version_and_extra_file_are_problems(tmp_path: Path) -> None:
    static = _static(tmp_path, PAGE)
    _wheels(tmp_path / "dist", "0.5.0", PAGE, meta_version="0.4.1")
    (tmp_path / "dist" / "notes.txt").write_text("x", encoding="utf-8")
    found = rf.wheel_problems(tmp_path / "dist", "0.5.0", static)
    assert sum("0.4.1" in p for p in found) == 2
    assert any("notes.txt" in p for p in found)


def test_a_wheel_of_another_version_is_a_problem(tmp_path: Path) -> None:
    static = _static(tmp_path, PAGE)
    _wheels(tmp_path / "dist", "0.4.1", PAGE)
    found = rf.wheel_problems(tmp_path / "dist", "0.5.0", static)
    for name in rf.wheel_names("0.5.0") + rf.wheel_names("0.4.1"):
        assert any(name in p for p in found)


def test_sums_round_trip(tmp_path: Path) -> None:
    d = tmp_path / "dist"
    d.mkdir()
    (d / "b.whl").write_bytes(b"bbb")
    (d / "a.whl").write_bytes(b"aaa")
    (d / "c.whl").write_bytes(b"ccc")
    sums = rf.write_sums(d)
    assert sums == d / rf.SUMS
    text = sums.read_bytes().decode("utf-8")
    lines = text.split("\n")
    assert lines[-1] == ""
    assert [line.split("  ", 1)[1] for line in lines[:-1]] == ["a.whl", "b.whl", "c.whl"]
    assert all(len(line.split("  ", 1)[0]) == 64 for line in lines[:-1])
    assert "\r" not in text
    assert rf.sums_problems(d) == []

    (d / "a.whl").write_bytes(b"aaX")
    (d / "b.whl").unlink()
    (d / "d.whl").write_bytes(b"ddd")
    found = rf.sums_problems(d)
    assert len(found) == 3
    assert any("a.whl" in p for p in found)
    assert any("b.whl" in p for p in found)
    assert any("d.whl" in p for p in found)


def test_sums_problems_without_a_sums_file(tmp_path: Path) -> None:
    (tmp_path / "a.whl").write_bytes(b"a")
    found = rf.sums_problems(tmp_path)
    assert found and rf.SUMS in found[0]


def test_command_line_check_and_sums(tmp_path: Path, capsys, monkeypatch) -> None:
    static = _static(tmp_path, PAGE)
    monkeypatch.setattr(rf, "STATIC", static)
    version = rf.package_version()
    d = tmp_path / "dist"
    _wheels(d, version, PAGE)
    assert rf.main(["check", str(d)]) == 0
    assert rf.main(["sums", str(d)]) == 0
    assert rf.sums_problems(d) == []
    (d / "extra.txt").write_text("x", encoding="utf-8")
    assert rf.main(["check", str(d)]) == 1
    assert "extra.txt" in capsys.readouterr().err
