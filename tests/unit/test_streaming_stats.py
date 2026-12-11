"""Unit coverage for ``respond_with_stats``: the one-response path of a
request that asks for statistics (``X-Translate-Stats: 1``).

The function waits for the work or a client disconnect, for at most
``STATS_GRACE_PERIOD_S``. A result (or a slow failure) is one buffered
``Response`` with the statistics headers; after the limit it falls back to the
heartbeat stream of today, with no statistics header. A disconnect cancels the
work. Each test uses the direct style of ``test_streaming_cancel.py``: it calls
the function with a fake ASGI ``receive`` and checks the returned object.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
from litestar.response import Response, Stream
from litestar.serialization import default_serializer, encode_json
from ltbridge.core.errors import LlmError
from ltbridge.server import streaming
from ltbridge.server.streaming import _fallback_chunk, respond_with_stats

_STREAMING_LOGGER = "ltbridge.server.streaming"
_FALLBACK: dict[str, Any] = {"translatedText": "orig"}
_RESULT: dict[str, Any] = {"translatedText": "x"}


@pytest.fixture(autouse=True)
def _short_periods(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(streaming, "GRACE_PERIOD_S", 0.05)
    monkeypatch.setattr(streaming, "STATS_GRACE_PERIOD_S", 2.0)


class FakeReceive:
    """An ASGI ``receive`` that counts its pending calls.

    It first gives each message of ``messages``, one per call. Then it blocks
    until ``disconnect`` is set, and gives ``http.disconnect``.
    """

    def __init__(
        self,
        messages: list[dict[str, Any]] | None = None,
        *,
        disconnect_after: float | None = None,
        disconnect: asyncio.Event | None = None,
    ) -> None:
        self._messages = list(messages or [])
        self.disconnect = disconnect or asyncio.Event()
        self.pending = 0
        self.calls = 0
        if disconnect_after is not None:
            asyncio.get_running_loop().call_later(disconnect_after, self.disconnect.set)

    async def __call__(self) -> dict[str, Any]:
        self.calls += 1
        self.pending += 1
        try:
            if self._messages:
                await asyncio.sleep(0)
                return self._messages.pop(0)
            await self.disconnect.wait()
            return {"type": "http.disconnect"}
        finally:
            self.pending -= 1


class Builder:
    """A statistics header builder that records each ``failed`` argument."""

    def __init__(self, *, raises: Exception | None = None) -> None:
        self.calls: list[bool] = []
        self._raises = raises

    def __call__(self, failed: bool) -> dict[str, str]:
        self.calls.append(failed)
        if self._raises is not None:
            raise self._raises
        return {"X-Translate-Stats": "1"}


async def test_fast_result_is_one_response_with_headers() -> None:
    receive = FakeReceive()
    builder = Builder()

    async def work() -> dict[str, Any]:
        return dict(_RESULT)

    resp = await respond_with_stats(work(), _FALLBACK, headers=builder, receive=receive)
    assert isinstance(resp, Response) and not isinstance(resp, Stream)
    assert resp.status_code == 200
    assert resp.content == {"translatedText": "x"}
    assert resp.headers == {"X-Translate-Stats": "1"}
    assert builder.calls == [False]
    # A1: on a buffered path the watcher is cancelled, not awaited; its pending
    # `receive()` ends at the next loop step.
    await asyncio.sleep(0)
    assert receive.pending == 0


async def test_slow_result_is_still_one_response() -> None:
    """Past ``GRACE_PERIOD_S`` but inside ``STATS_GRACE_PERIOD_S``: no stream."""
    receive = FakeReceive()
    builder = Builder()

    async def work() -> dict[str, Any]:
        await asyncio.sleep(0.2)
        return dict(_RESULT)

    resp = await respond_with_stats(work(), _FALLBACK, headers=builder, receive=receive)
    assert isinstance(resp, Response) and not isinstance(resp, Stream)
    assert resp.content == _RESULT
    assert builder.calls == [False]


async def test_failure_inside_the_first_grace_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fast failure stays an exception, so the error handler sets the status.

    ``GRACE_PERIOD_S`` is 1.0 here (not 0.05): the work raises at once, and the
    wide margin keeps the test stable on a loaded machine.

    MUTATION: remove the ``GRACE_PERIOD_S`` branch (always the fallback body)
    -> observed red (this test only).
    """
    monkeypatch.setattr(streaming, "GRACE_PERIOD_S", 1.0)
    receive = FakeReceive()
    builder = Builder()

    async def work() -> dict[str, Any]:
        raise LlmError(502, "synthetic upstream failure")

    with pytest.raises(LlmError):
        await respond_with_stats(work(), _FALLBACK, headers=builder, receive=receive)
    assert builder.calls == []
    assert receive.pending == 0


async def test_failure_after_the_first_grace_is_the_fallback_body() -> None:
    receive = FakeReceive()
    builder = Builder()
    exc = RuntimeError("synthetic slow failure")

    def hook(_exc: Exception, _elapsed: float) -> dict[str, Any]:
        return {"fallback": "llm_error", "translatedText": "orig"}

    async def work() -> dict[str, Any]:
        await asyncio.sleep(0.2)
        raise exc

    resp = await respond_with_stats(
        work(), _FALLBACK, headers=builder, receive=receive, on_fallback=hook
    )
    assert isinstance(resp, Response) and not isinstance(resp, Stream)
    assert resp.status_code == 200
    assert resp.content == _fallback_chunk(exc, _FALLBACK, hook, 0.0)
    assert resp.content == b'{"fallback":"llm_error","translatedText":"orig"}'
    assert builder.calls == [True]


async def test_after_the_limit_the_stream_of_today_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MUTATION: do not cancel the watcher before the ``Stream`` return (stop
    it only when the work or the watcher is done) -> observed red (this test
    and ``test_cancel_of_the_handler_cancels_work_and_watcher``: 1 pending
    ``receive`` call).
    """
    monkeypatch.setattr(streaming, "STATS_GRACE_PERIOD_S", 0.05)
    monkeypatch.setattr(streaming, "HEARTBEAT_INTERVAL_S", 0.05)
    receive = FakeReceive()
    builder = Builder()

    async def work() -> dict[str, Any]:
        await asyncio.sleep(0.3)
        return dict(_RESULT)

    resp = await respond_with_stats(work(), _FALLBACK, headers=builder, receive=receive)
    pending_at_return = receive.pending
    assert isinstance(resp, Stream)
    assert resp.status_code == 200
    assert pending_at_return == 0
    chunks = [chunk async for chunk in resp.iterator]
    assert len(chunks) >= 2
    assert chunks[:-1] == [b" "] * (len(chunks) - 1)
    assert chunks[-1] == encode_json(_RESULT, default_serializer)
    assert builder.calls == []


async def test_disconnect_cancels_the_work() -> None:
    """MUTATION: do not cancel the work on a disconnect (``await _stop(task)`` -> ``pass``)
    -> observed red (this test,
    ``test_a_receive_that_raises_cancels_the_work_and_logs_a_warning`` and the route test
    ``test_disconnect_during_an_asked_wait_cancels_the_engine_call``).
    """
    receive = FakeReceive(disconnect_after=0.1)
    builder = Builder()
    cancelled = asyncio.Event()

    async def work() -> dict[str, Any]:
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return dict(_RESULT)

    with pytest.raises(asyncio.CancelledError):
        await respond_with_stats(work(), _FALLBACK, headers=builder, receive=receive)
    assert cancelled.is_set()
    assert builder.calls == []
    assert receive.pending == 0


async def test_a_receive_that_raises_cancels_the_work_and_logs_a_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Ruling 6: the watcher ends because ``receive()`` raised. The work is
    cancelled, ``CancelledError`` is raised, and one WARNING names the class.

    MUTATION: never call the ``logger.warning`` of the watcher branch
    (``if isinstance(failure, Exception):`` -> ``if False:``) -> observed red
    (this test only).
    """
    caplog.set_level(logging.DEBUG)
    builder = Builder()
    cancelled = asyncio.Event()

    async def receive() -> dict[str, Any]:
        await asyncio.sleep(0.05)
        raise OSError("synthetic receive failure")

    async def work() -> dict[str, Any]:
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return dict(_RESULT)

    with pytest.raises(asyncio.CancelledError):
        await respond_with_stats(work(), _FALLBACK, headers=builder, receive=receive)
    assert cancelled.is_set()
    assert builder.calls == []
    records = [
        r for r in caplog.records if r.name == _STREAMING_LOGGER and r.levelno == logging.WARNING
    ]
    assert len(records) == 1
    assert "OSError" in records[0].getMessage()
    assert "synthetic receive failure" not in records[0].getMessage()


async def test_a_message_that_is_not_a_disconnect_does_not_cancel() -> None:
    """Granian gives one more empty ``http.request`` after the body is read.

    MUTATION: let the watcher end on each message -> observed red (this test
    only: the work is cancelled and ``CancelledError`` is raised).
    """
    receive = FakeReceive([{"type": "http.request", "body": b"", "more_body": False}])
    builder = Builder()

    async def work() -> dict[str, Any]:
        await asyncio.sleep(0.1)
        return dict(_RESULT)

    resp = await respond_with_stats(work(), _FALLBACK, headers=builder, receive=receive)
    assert isinstance(resp, Response) and not isinstance(resp, Stream)
    assert resp.content == _RESULT
    assert receive.calls >= 2  # the watcher read past the first message
    await asyncio.sleep(0)  # A1: the cancelled watcher ends at the next loop step
    assert receive.pending == 0


async def test_result_and_disconnect_together_serve_the_result() -> None:
    """MUTATION: test the watcher before the work (``if task in done:`` -> ``if task in
    done and watcher not in done:``) -> observed red (this test only).
    """
    go = asyncio.Event()
    receive = FakeReceive(disconnect=go)
    builder = Builder()

    async def work() -> dict[str, Any]:
        await go.wait()
        return dict(_RESULT)

    asyncio.get_running_loop().call_later(0.1, go.set)
    resp = await respond_with_stats(work(), _FALLBACK, headers=builder, receive=receive)
    assert isinstance(resp, Response) and not isinstance(resp, Stream)
    assert resp.content == _RESULT
    assert builder.calls == [False]


async def test_cancel_of_the_handler_cancels_work_and_watcher() -> None:
    """MUTATION: stop the watcher only when the work or the watcher is done
    -> observed red (1 pending ``receive`` call after the cancel).
    """
    receive = FakeReceive()
    builder = Builder()
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def work() -> dict[str, Any]:
        started.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return dict(_RESULT)

    handler = asyncio.create_task(
        respond_with_stats(work(), _FALLBACK, headers=builder, receive=receive)
    )
    await asyncio.wait_for(started.wait(), timeout=2)
    await asyncio.sleep(0.05)
    handler.cancel()
    with pytest.raises(asyncio.CancelledError):
        await handler
    await asyncio.wait_for(cancelled.wait(), timeout=2)
    assert receive.pending == 0
    assert builder.calls == []


async def test_a_cancel_after_the_result_does_not_lose_the_response() -> None:
    """A1: the work is done and the handler is cancelled at the next loop step (a
    server shutdown, a wrapper's timeout). The handler still returns the
    ``Response``: on a buffered path the watcher is cancelled, not awaited.

    The fake ``receive`` cancels the handler at the moment the watcher is
    cancelled, which is one loop step after the result was taken.

    MUTATION: await the stop of the watcher on the result path too (the
    ``finally`` always calls ``await _stop(watcher)``) -> observed red (this
    test only: ``CancelledError`` in place of the ``Response``).
    """
    handler: asyncio.Task[Any] | None = None

    class CancelsTheHandler(FakeReceive):
        async def __call__(self) -> dict[str, Any]:
            try:
                return await super().__call__()
            except asyncio.CancelledError:
                assert handler is not None
                handler.cancel()
                raise

    receive = CancelsTheHandler()
    builder = Builder()

    async def work() -> dict[str, Any]:
        await asyncio.sleep(0.01)
        return dict(_RESULT)

    handler = asyncio.create_task(
        respond_with_stats(work(), _FALLBACK, headers=builder, receive=receive)
    )
    resp = await handler
    assert isinstance(resp, Response) and not isinstance(resp, Stream)
    assert resp.content == _RESULT
    assert builder.calls == [False]
    await asyncio.sleep(0)
    assert receive.pending == 0


async def test_a_receive_that_never_blocks_does_not_stop_the_loop() -> None:
    """A2: a ``receive`` that answers each call at once with an empty
    ``http.request`` (never a disconnect) must not starve the work.

    A hot loop never yields, so ``asyncio.wait_for`` alone cannot fire: the
    fake ``receive`` also raises after 3 s of wall time, which ends the
    watcher, so a regression fails and does not hang the suite.

    MUTATION: remove the ``await asyncio.sleep(0)`` after a message that is not
    a disconnect -> observed red (this test only: the guard fires after 3 s).
    """
    loop = asyncio.get_running_loop()
    limit = loop.time() + 3.0
    builder = Builder()

    async def hot() -> dict[str, Any]:
        if loop.time() > limit:
            raise RuntimeError("the event loop made no progress")
        return {"type": "http.request", "body": b"", "more_body": False}

    async def work() -> dict[str, Any]:
        await asyncio.sleep(0.2)
        return dict(_RESULT)

    try:
        resp = await asyncio.wait_for(
            respond_with_stats(work(), _FALLBACK, headers=builder, receive=hot), timeout=5
        )
    except asyncio.CancelledError:
        pytest.fail("the watcher starved the work: the event loop made no progress")
    assert isinstance(resp, Response) and not isinstance(resp, Stream)
    assert resp.content == _RESULT
    assert builder.calls == [False]


async def test_a_builder_that_raises_does_not_lose_the_answer(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """MUTATION: remove the try/except around the builder in ``_stats_response`` (``built =
    headers(failed)`` alone) -> observed red (this test only).
    """
    caplog.set_level(logging.DEBUG)
    receive = FakeReceive()
    builder = Builder(raises=RuntimeError("synthetic builder failure"))

    async def work() -> dict[str, Any]:
        return dict(_RESULT)

    resp = await respond_with_stats(work(), _FALLBACK, headers=builder, receive=receive)
    assert isinstance(resp, Response) and not isinstance(resp, Stream)
    assert resp.content == _RESULT
    assert resp.headers == {}
    records = [
        r for r in caplog.records if r.name == _STREAMING_LOGGER and r.levelno == logging.ERROR
    ]
    assert len(records) == 1
    assert "RuntimeError" in records[0].getMessage()


def test_a_watcher_started_after_the_body_read_keeps_the_body() -> None:
    """The order that Task 5 must use: read the body, then call the function.

    A Litestar route reads a body of 100,000 bytes with ``request.body()``,
    then gives ``request.receive`` to ``respond_with_stats``. The work sees the
    full body, the answer is served with the statistics header, and the
    watcher did read ``receive`` while it waited. (The ``all(...)`` over the
    watcher's messages was removed: no message reaches the watcher before the
    work ends, so it was true for an empty list.)
    """
    from litestar import Litestar, Request, post
    from litestar.testing import TestClient

    watcher_calls: list[int] = []
    payload = b"a" * 100_000

    @post("/t")
    async def route(request: Request[Any, Any, Any]) -> Response[Any] | Stream:
        body = await request.body()
        raw_receive = request.receive

        async def recording_receive() -> Any:
            watcher_calls.append(1)
            return await raw_receive()

        async def work() -> dict[str, Any]:
            await asyncio.sleep(0.05)
            return {"translatedText": str(len(body))}

        return await respond_with_stats(
            work(), _FALLBACK, headers=Builder(), receive=recording_receive
        )

    app = Litestar(route_handlers=[route])
    with TestClient(app=app) as client:
        resp = client.post("/t", content=payload)
    assert resp.status_code == 200
    assert resp.json() == {"translatedText": str(len(payload))}
    assert resp.headers["X-Translate-Stats"] == "1"
    assert len(watcher_calls) >= 1
