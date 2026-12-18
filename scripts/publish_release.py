"""Make a draft GitHub release, check its files, then publish it.

Standard library only. Command:

    publish_release.py --tag TAG --dir DIR

DIR holds the two wheels of the version of TAG and SHA256SUMS. The script:

1. checks the local files (no call to GitHub before this check is good);
2. stops if a release for TAG exists, as a draft or published;
3. makes a draft release with the three files and the section of
   CHANGELOG.md as notes;
4. checks that the draft has exactly the three files, with the same size
   and the same SHA-256 digest;
5. publishes the draft. A `rehearsal-` tag stays a draft.

The script never overwrites a file of a release and never deletes a tag.
Exit 1 with the problem on stderr.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import changelog
import release_files as rf
import release_version as rv

CHANGELOG = changelog.CHANGELOG
REHEARSAL_PREFIX = "rehearsal-"

Gh = Callable[[list[str]], str]


class ReleaseError(Exception):
    """A problem that stops the release. The text tells what to do."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def local_files(directory: Path, version: str) -> list[Path]:
    """Check the local folder and return its three files in upload order."""
    names = [*rf.wheel_names(version), rf.SUMS]
    if not directory.is_dir():
        raise ReleaseError(f"{directory} is not a folder")
    present = sorted(p.name for p in directory.iterdir())
    if present != sorted(names):
        raise ReleaseError(
            f"{directory} must hold exactly {', '.join(names)}; it holds {', '.join(present)}"
        )
    for name in names:
        if not (directory / name).is_file():
            raise ReleaseError(f"{directory / name} is not a file")
    found = rf.sums_problems(directory)
    if found:
        raise ReleaseError("; ".join(found))
    return [directory / name for name in names]


def _json(text: str, what: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as exc:
        raise ReleaseError(f"gh gave no JSON for {what}: {exc}") from exc


def _stop_if_released(tag: str, gh: Gh) -> None:
    out = gh(["release", "list", "--limit", "200", "--json", "tagName,isDraft"])
    releases = _json(out, "the release list")
    if not isinstance(releases, list):
        raise ReleaseError("gh gave no list of releases")
    for item in releases:
        if not isinstance(item, dict) or item.get("tagName") != tag:
            continue
        if item.get("isDraft") is not False:
            raise ReleaseError(
                f"A draft release for {tag} exists. Do not change it. Delete it by hand with "
                f"`gh release delete {tag} --yes`, then run the job again."
            )
        raise ReleaseError(
            f"The release {tag} is already published. It is not changed. Make a new patch version."
        )


def _view(tag: str, gh: Gh) -> dict[str, Any]:
    view = _json(gh(["release", "view", tag, "--json", "isDraft,assets"]), f"release {tag}")
    if not isinstance(view, dict):
        raise ReleaseError(f"gh gave no object for release {tag}")
    return view


def _asset_problems(assets: Any, files: list[Path]) -> list[str]:
    if not isinstance(assets, list) or not all(isinstance(a, dict) for a in assets):
        return ["gh gave no list of assets"]
    out: list[str] = []
    local = {p.name: p for p in files}
    remote: dict[str, dict[str, Any]] = {}
    for asset in assets:
        name = asset.get("name")
        if not isinstance(name, str) or name in remote:
            out.append(f"the draft has a bad or a second asset {name!r}")
            continue
        remote[name] = asset
    for name in sorted(local.keys() | remote.keys()):
        if name not in remote:
            out.append(f"{name} is missing in the draft")
            continue
        if name not in local:
            out.append(f"{name} is in the draft, but not in the local folder")
            continue
        asset, path = remote[name], local[name]
        size = path.stat().st_size
        if asset.get("size") != size:
            out.append(f"{name} has size {asset.get('size')!r} in the draft, {size} locally")
        digest = asset.get("digest")
        expected = "sha256:" + _sha256(path)
        if not isinstance(digest, str) or not digest:
            out.append(f"{name} has no digest in the draft")
        elif digest != expected:
            out.append(f"{name} has digest {digest} in the draft, {expected} locally")
    return out


def publish(tag: str, directory: Path, notes: Path, gh: Gh) -> str:
    """Make, check and publish the release of TAG. Return "published" or "draft".

    `gh` gets the arguments after `gh` and returns stdout. A rehearsal tag
    stops with a complete draft.
    """
    try:
        version = rv.version_of_tag(tag)
    except ValueError as exc:
        raise ReleaseError(str(exc)) from exc
    files = local_files(directory, version)
    rehearsal = tag.startswith(REHEARSAL_PREFIX)

    _stop_if_released(tag, gh)

    title = f"Rehearsal {tag}, not a release" if rehearsal else tag
    gh(
        [
            "release",
            "create",
            tag,
            "--verify-tag",
            "--draft",
            "--title",
            title,
            "--notes-file",
            str(notes),
            *(str(p) for p in files),
        ]
    )

    view = _view(tag, gh)
    if view.get("isDraft") is not True:
        raise ReleaseError(f"The new release {tag} is not a draft. It is not changed.")
    found = _asset_problems(view.get("assets"), files)
    if found:
        raise ReleaseError(
            f"The draft {tag} is not complete, so it is not published: " + "; ".join(found)
        )

    if rehearsal:
        return "draft"

    gh(["release", "edit", tag, "--draft=false"])
    if _view(tag, gh).get("isDraft") is not False:
        raise ReleaseError(f"The release {tag} is still a draft after the publish call.")
    return "published"


def run_gh(args: list[str]) -> str:
    """Run the real `gh` with an argument list and return stdout."""
    try:
        result = subprocess.run(["gh", *args], capture_output=True, check=False)
    except OSError as exc:
        raise ReleaseError(f"gh cannot start: {exc}") from exc
    stdout = result.stdout.decode("utf-8", errors="replace")
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise ReleaseError(f"gh {' '.join(args[:2])} failed ({result.returncode}): {stderr}")
    return stdout


def _read(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return fh.read().replace("\r\n", "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--dir", required=True, type=Path, dest="directory")
    args = parser.parse_args(argv)

    try:
        try:
            body = changelog.show(_read(CHANGELOG), rv.version_of_tag(args.tag))
        except (KeyError, ValueError, OSError) as exc:
            raise ReleaseError(f"CHANGELOG.md has no text for {args.tag}") from exc
        with tempfile.TemporaryDirectory(prefix="ltbridge-notes-") as tmp:
            notes = Path(tmp) / "notes.md"
            with notes.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(body + "\n")
            result = publish(args.tag, args.directory, notes, run_gh)
    except ReleaseError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
