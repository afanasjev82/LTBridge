"""Check the two release wheels, and write and check their checksums.

Standard library only. Commands:

    release_files.py check DIR
    release_files.py sums DIR

`check` makes sure that DIR holds the two wheels of the version in
backend/pyproject.toml and nothing else (SHA256SUMS is permitted), that
the METADATA of each wheel has that version, and that the page in the
frontend wheel is equal to the committed static folder, byte by byte.

`sums` writes SHA256SUMS in DIR, in the form that `sha256sum -c` reads,
and then checks it.

Exit 1 with the problems on stderr.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import zipfile
from pathlib import Path

import release_version as rv

ROOT = rv.ROOT
STATIC = ROOT / "frontend/src/ltbridge_frontend/static"
SUMS = "SHA256SUMS"

_PAGE_PREFIX = "ltbridge_frontend/static/"
_SUM_LINE = re.compile(r"([0-9a-f]{64}) [ *](.+)")


def package_version() -> str:
    """The version in backend/pyproject.toml."""
    return rv.pyproject_version(ROOT / rv.PYPROJECTS[0])


def wheel_names(version: str) -> tuple[str, str]:
    """The file names of the backend wheel and the frontend wheel."""
    return (
        f"ltbridge-{version}-py3-none-any.whl",
        f"ltbridge_frontend-{version}-py3-none-any.whl",
    )


def page_in_wheel(wheel: Path) -> dict[str, bytes]:
    """The files below ltbridge_frontend/static/, with names relative to it."""
    page: dict[str, bytes] = {}
    with zipfile.ZipFile(wheel) as zf:
        for info in zf.infolist():
            if info.is_dir() or not info.filename.startswith(_PAGE_PREFIX):
                continue
            page[info.filename[len(_PAGE_PREFIX) :]] = zf.read(info)
    return page


def _metadata_version(wheel: Path) -> str | None:
    with zipfile.ZipFile(wheel) as zf:
        names = [n for n in zf.namelist() if re.fullmatch(r"[^/]+\.dist-info/METADATA", n)]
        if len(names) != 1:
            return None
        text = zf.read(names[0]).decode("utf-8")
    for line in text.splitlines():
        if not line.strip():
            break
        if line.startswith("Version:"):
            return line[len("Version:") :].strip()
    return None


def _folder_files(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def _page_problems(wheel_name: str, page: dict[str, bytes], static: Path) -> list[str]:
    out: list[str] = []
    if "index.html" not in page:
        out.append(f"{wheel_name}: the page has no index.html")
    expected = _folder_files(static)
    for name in sorted(expected.keys() | page.keys()):
        if name not in page:
            if name != "index.html":
                out.append(f"{wheel_name}: {name} is in {static.name}/ but not in the wheel")
        elif name not in expected:
            out.append(f"{wheel_name}: {name} is in the wheel but not in {static.name}/")
        elif page[name] != expected[name]:
            out.append(f"{wheel_name}: {name} differs from the file in {static.name}/")
    return out


def wheel_problems(directory: Path, version: str, static: Path = STATIC) -> list[str]:
    """List the problems of the release folder. Empty if all is correct."""
    out: list[str] = []
    names = wheel_names(version)
    present = sorted(p.name for p in directory.iterdir())
    for name in present:
        if name not in names and name != SUMS:
            out.append(f"{name} must not be in {directory}")
    for name in names:
        if name not in present:
            out.append(f"{name} is missing in {directory}")
            continue
        wheel = directory / name
        try:
            found = _metadata_version(wheel)
            page = page_in_wheel(wheel) if name == names[1] else {}
        except (zipfile.BadZipFile, UnicodeDecodeError, OSError) as exc:
            out.append(f"{name} cannot be read: {exc}")
            continue
        if found != version:
            out.append(f"{name}: METADATA has version {found}, expected {version}")
        if name == names[1]:
            out.extend(_page_problems(name, page, static))
    return out


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _sum_targets(directory: Path) -> list[Path]:
    return sorted(
        (p for p in directory.iterdir() if p.is_file() and p.name != SUMS),
        key=lambda p: p.name,
    )


def write_sums(directory: Path) -> Path:
    """Write SHA256SUMS: one line `<sha256>  <name>` for each file, sorted by name."""
    lines = [f"{_sha256(p)}  {p.name}\n" for p in _sum_targets(directory)]
    path = directory / SUMS
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("".join(lines))
    return path


def sums_problems(directory: Path) -> list[str]:
    """List a file with another sum, a file with no line, and a line with no file."""
    path = directory / SUMS
    if not path.is_file():
        return [f"{SUMS} is missing in {directory}"]
    out: list[str] = []
    listed: dict[str, str] = {}
    with path.open("r", encoding="utf-8", newline="") as fh:
        text = fh.read()
    for number, line in enumerate(text.split("\n"), start=1):
        if not line:
            continue
        m = _SUM_LINE.fullmatch(line)
        if m is None:
            out.append(f"{SUMS} line {number} has a bad form")
            continue
        listed[m.group(2)] = m.group(1)
    files = {p.name: p for p in _sum_targets(directory)}
    for name in sorted(listed.keys() | files.keys()):
        if name not in files:
            out.append(f"{name} has a line in {SUMS}, but no file")
        elif name not in listed:
            out.append(f"{name} has no line in {SUMS}")
        elif _sha256(files[name]) != listed[name]:
            out.append(f"{name} has another sum than in {SUMS}")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("check", "sums"):
        sub.add_parser(cmd).add_argument("directory", type=Path)
    args = parser.parse_args(argv)

    directory: Path = args.directory
    if not directory.is_dir():
        print(f"{directory} is not a folder", file=sys.stderr)
        return 1
    if args.cmd == "check":
        found = wheel_problems(directory, package_version(), STATIC)
    else:
        write_sums(directory)
        found = sums_problems(directory)
    for line in found:
        print(line, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
