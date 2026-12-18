"""Build the page in a pinned container and compare it with the committed files.

Standard library only. Commands:

    build_page.py            build the page and replace the committed static folder
    build_page.py --check    build without the cache, change nothing, and name the
                             differences from the committed static folder

The image is frontend/web/release.Dockerfile. Docker BuildKit writes the
files of its last stage into a temporary folder. Windows and Linux get the
same bytes. Both commands stop when the built page has a problem (see
`page_problems`).

Exit 1 with the problems or the differences on stderr.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "frontend/web"
STATIC = ROOT / "frontend/src/ltbridge_frontend/static"

PAGE_TYPES = frozenset([".js", ".css", ".woff2", ".ico", ".svg", ".html"])
FORBIDDEN_NAMES = frozenset(["icon.svg", "manifest.json"])
TOP_FILES = ("index.html", "favicon.ico")

Runner = Callable[[list[str]], int]


def docker_command(out: Path, fresh: bool) -> list[str]:
    """The command that builds the page into the folder `out`.

    Without --provenance=false and --sbom=false, BuildKit can write its own
    JSON files beside the page.
    """
    return [
        "docker",
        "buildx",
        "build",
        *(["--no-cache"] if fresh else []),
        "--platform",
        "linux/amd64",
        "--provenance=false",
        "--sbom=false",
        "--file",
        str(WEB / "release.Dockerfile"),
        "--output",
        f"type=local,dest={out}",
        str(WEB),
    ]


def page_problems(names: Iterable[str]) -> list[str]:
    """The problems of a page, from the names of its files relative to its folder.

    Each wrong file gives one problem.
    """
    found: list[str] = []
    files = sorted(set(names))
    for top in TOP_FILES:
        if top not in files:
            found.append(f"no file {top}")
    ui = [PurePosixPath(n) for n in files if n.startswith("ui/")]
    for suffix in (".js", ".css"):
        if not any(p.suffix == suffix for p in ui):
            found.append(f"no {suffix} file in ui/")
    for name in files:
        if name in TOP_FILES:
            continue
        path = PurePosixPath(name)
        if path.name in FORBIDDEN_NAMES:
            found.append(f"a file that the page must not have: {name}")
        elif not name.startswith("ui/"):
            found.append(f"a file outside ui/: {name}")
        elif path.suffix not in PAGE_TYPES:
            found.append(f"a file type that the page must not have: {name}")
    return found


def _names(folder: Path) -> list[str]:
    if not folder.is_dir():
        return []
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def differences(built: Path, committed: Path) -> list[str]:
    """The byte differences between the built page and the committed page, sorted.

    `missing: X` is a built file that is not committed. `extra: X` is a
    committed file that the build did not make. `different: X` has other bytes.
    """
    have = set(_names(built))
    old = set(_names(committed))
    found = [f"missing: {n}" for n in have - old]
    found += [f"extra: {n}" for n in old - have]
    found += [
        f"different: {n}"
        for n in have & old
        if (built / n).read_bytes() != (committed / n).read_bytes()
    ]
    return sorted(found)


def replace(built: Path, target: Path) -> None:
    """Make `target` hold exactly the files of `built`."""
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(built, target)


def _run(args: list[str]) -> int:
    return subprocess.run(args, check=False).returncode


def _build(out: Path, fresh: bool, run: Runner) -> list[str]:
    """Build the page into `out`. Returns the problems."""
    try:
        code = run(docker_command(out, fresh))
    except OSError as exc:
        return [f"cannot start docker: {exc}"]
    if code != 0:
        return [f"the container build failed with exit code {code}"]
    return page_problems(_names(out))


def main(argv: list[str] | None = None, run: Runner = _run) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="build without the cache, change nothing, and name the differences",
    )
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="ltbridge-page-", ignore_cleanup_errors=True) as t:
        out = Path(t) / "page"
        found = _build(out, fresh=args.check, run=run)
        if not found and args.check:
            found = differences(out, STATIC)
            if found:
                found.append("the committed page is not the page of the container build")
        elif not found:
            replace(out, STATIC)
    for line in found:
        print(line, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
