"""A small Litestar app for ``test_streaming_stats_granian.py``.

Granian imports this module in a child process. Each route reads the body,
then calls the real ``respond_with_stats`` with a ``receive`` that records
each event as one line in the file named by ``LTB_STATS_EVENTS``. The texts
are synthetic.

Query parameters: ``tag`` (the prefix of each event line), ``sleep`` (the
time of the work, in seconds) and ``limit`` (``STATS_GRACE_PERIOD_S`` for
this request; default 360).
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

from litestar import Litestar, Request, post
from litestar.response import Response, Stream
from ltbridge.server import streaming
from ltbridge.server.streaming import respond_with_stats

_EVENTS = os.environ["LTB_STATS_EVENTS"]


def _event(tag: str, text: str) -> None:
    with open(_EVENTS, "a", encoding="utf-8") as handle:
        handle.write(f"{tag} {text}\n")


@post("/t")
async def route(request: Request[Any, Any, Any]) -> Response[Any] | Stream:
    body = await request.body()
    tag = request.query_params.get("tag", "?")
    sleep_s = float(request.query_params.get("sleep", "0.1"))
    # A module global, set for each request: safe only for serial requests. The tests send
    # their requests one after the other; two requests at the same time would share one limit.
    streaming.STATS_GRACE_PERIOD_S = float(request.query_params.get("limit", "360"))
    raw = request.receive
    _event(tag, "body-read")

    async def recording_receive() -> Any:
        try:
            message = await raw()
        except asyncio.CancelledError:
            _event(tag, "receive-cancelled")
            raise
        _event(tag, f"watcher-got:{message['type']}")
        return message

    async def work() -> dict[str, Any]:
        try:
            await asyncio.sleep(sleep_s)
        except asyncio.CancelledError:
            _event(tag, "work-cancelled")
            raise
        _event(tag, "work-done")
        return {"translatedText": str(len(body))}

    try:
        return await respond_with_stats(
            work(),
            {"translatedText": ""},
            headers=lambda failed: {"X-Translate-Stats": "1"},
            receive=recording_receive,
        )
    except asyncio.CancelledError:
        _event(tag, "raised-cancelled")
        raise


app = Litestar(route_handlers=[route])
