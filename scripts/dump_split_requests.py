"""Record the engine requests that the split runner sends for the HTML inputs of check 7.

Runs every document of ``tests/unit/split_request_corpus.py`` through the runner against the
faithful fake engine, one call at a time, and writes gzip JSON::

    {"meta": {"version": <package version>, "cases": N}, "chats": {case id: [request, ...]}}

``tests/unit/test_split_requests_golden.py`` replays the file. Run this only on the version
that the file names (v0.2.1 for ``split_requests_v021.json.gz``): a recording made by a
later version proves nothing about that version.

How ``split_requests_v021.json.gz`` was made: at commit ``9422609`` (the release commit of
v0.2.1, ``a328a9a``, plus this script, the corpus and the golden test; no file under
``backend/`` changed), with the command below and no ``--out``. It holds 30 cases and 313
requests. The gzip header has no time and no file name, so a second run on that commit gives
the same bytes (sha256 ``250499f3ce8fcf047c67e0dd75640238a1b482440b3f96776e140d8716b1f9bd``).
The script writes the installed package version into ``meta``, so a run on a later checkout
(for example v0.3.0) gives a file that ``test_the_fixture_is_from_v0_2_1`` refuses. To make
the file again, check out ``9422609`` and run ``uv sync --locked`` first.

Usage::

    uv run --no-sync python scripts/dump_split_requests.py [--out PATH]
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import importlib.metadata
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))
sys.path.insert(0, str(ROOT))

from tests.unit.split_request_corpus import CASES, recorded_chats

DEFAULT_OUT = ROOT / "tests" / "fixtures" / "split_requests_v021.json.gz"


async def record() -> dict[str, object]:
    chats = {case_id: await recorded_chats(q) for case_id, q in CASES}
    meta = {"version": importlib.metadata.version("ltbridge"), "cases": len(CASES)}
    return {"meta": meta, "chats": chats}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    payload = asyncio.run(record())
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
