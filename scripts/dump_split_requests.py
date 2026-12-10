"""Record the engine requests that the split runner sends for the HTML inputs of check 7.

Runs every document of ``tests/unit/split_request_corpus.py`` through the runner against the
faithful fake engine, one call at a time, and writes gzip JSON::

    {"meta": {"version": <package version>, "cases": N}, "chats": {case id: [request, ...]}}

``tests/unit/test_split_requests_golden.py`` replays the file. Run this only on the version
that the file names (v0.2.1 for ``split_requests_v021.json.gz``): a recording made by a
later version proves nothing about that version.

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
