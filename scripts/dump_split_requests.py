"""Record the engine requests that the split runner sends for the HTML inputs of check 7.

Runs every document of ``tests/unit/split_request_corpus.py`` through the runner against the
faithful fake engine, one call at a time, and writes gzip JSON::

    {"meta": {"version": <package version>, "cases": N}, "chats": {case id: [request, ...]}}

``tests/unit/test_split_requests_golden.py`` replays the file and pins the sha256 of its
decompressed bytes. Run this only on v0.2.1: a recording made by a later version proves
nothing about v0.2.1.

Two guards (ruling 24, CT-4). Each one stops the script with exit code 2 and a message, before
it records anything:

- the output file exists and ``--force`` is not given;
- the installed package version (``importlib.metadata``) is not ``0.2.1``. The installed
  version changes only with ``uv sync``, so run ``uv sync --locked`` after each checkout.

How ``split_requests_v021.json.gz`` was made: from tag ``v0.2.1`` (commit ``a328a9a``) plus
three files that commit ``9422609`` added (this script, ``tests/unit/split_request_corpus.py``
and ``tests/unit/test_split_requests_golden.py``; no file under ``backend/`` changed), with the
command below. It holds 30 cases and 313 requests. The gzip header has no time and no file
name, so a second run gives the same bytes. The sha256 of the decompressed JSON is
``96f8bc97ee0f7837700e48a3655eedc68b5d2bfeede7e1318acc83aa6bc34720``. The digest of the
``.gz`` file depends on the zlib build; on the recording host it was
``250499f3ce8fcf047c67e0dd75640238a1b482440b3f96776e140d8716b1f9bd``.

Usage::

    uv run --no-sync python scripts/dump_split_requests.py [--out PATH] [--force]
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import importlib.metadata
import json
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))
sys.path.insert(0, str(ROOT))

from tests.unit.split_request_corpus import CASES, recorded_chats

DEFAULT_OUT = ROOT / "tests" / "fixtures" / "split_requests_v021.json.gz"
#: The only package version that this script records.
RECORD_VERSION = "0.2.1"
#: The exit code of a refused run.
EXIT_REFUSED = 2


def installed_version() -> str:
    """The version of the installed ``ltbridge`` package (not of the code in the tree)."""
    return importlib.metadata.version("ltbridge")


async def record(version: str) -> dict[str, object]:
    """The requests of each case of ``CASES``, with ``version`` in ``meta``."""
    chats = {case_id: await recorded_chats(q) for case_id, q in CASES}
    meta = {"version": version, "cases": len(CASES)}
    return {"meta": meta, "chats": chats}


def main(argv: Sequence[str] | None = None) -> int:
    """Record the requests and write the file. Return 2 with a message when a guard refuses."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--force", action="store_true", help="write over an existing file")
    args = ap.parse_args(argv)
    if args.out.exists() and not args.force:
        print(f"refused: {args.out} exists; give --force to write over it", file=sys.stderr)
        return EXIT_REFUSED
    version = installed_version()
    if version != RECORD_VERSION:
        print(
            f"refused: the installed version is {version}, not {RECORD_VERSION}; "
            "check out v0.2.1 and run uv sync --locked first",
            file=sys.stderr,
        )
        return EXIT_REFUSED
    payload = asyncio.run(record(version))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with (
        open(args.out, "wb") as fh,
        gzip.GzipFile(filename="", fileobj=fh, mode="wb", compresslevel=9, mtime=0) as gz,
    ):
        gz.write(raw)
    total = sum(len(v) for v in payload["chats"].values())  # type: ignore[attr-defined]
    print(f"recorded {len(CASES)} cases, {total} requests -> {args.out}")
    print(f"meta: {payload['meta']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
