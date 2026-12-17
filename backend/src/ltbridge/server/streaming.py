"""Grace-race + heartbeat streaming — port of main.rs's ``GRACE_PERIOD`` logic.

LTEngine's ``/translate`` handler does not simply await the LLM. It races the
upstream call against a one-second timer (``tokio::select!``):

* **resolved within the grace period** (the common case — an upstream error
  lands here almost immediately) → a normal BUFFERED response, so the real HTTP
  status survives (Task 6's error taxonomy, and any downstream failover that
  depends on it) and the body carries no leading whitespace;
* **still pending after the grace period** → Rust commits to a chunked ``200``
  and emits one ``b" "`` per ``HEARTBEAT_INTERVAL`` until the call resolves,
  then writes the JSON body as the final chunk. The heartbeats keep
  intermediaries (and the bundled web frontend) from timing the request out.

The second branch carries a deliberate **wart we must reproduce**: the ``200``
status line is already on the wire by the time a slow call fails, so Rust
cannot report the failure at all — ``res.unwrap_or_else(|_| q.clone())`` falls
back to the ORIGINAL text and the client receives a perfectly ordinary-looking
translation that was never translated. Fast failures keep their clean 5xx;
only >1 s failures degrade this way. See main.rs:364-411.

Dropping the stream (client disconnect) drops the future in Rust, which closes
the reqwest connection so vLLM can abort and free its KV slot. The Python
equivalent is cancelling the :class:`asyncio.Task`, which is what the
generator's ``finally`` does.

v0.1.5 (Python-only): :func:`respond_with_grace` takes an ``on_fallback`` hook,
which the ``/translate`` route uses to log every slow-failure fallback and,
behind the opt-in ``--mark-fallback``, to tag the body with a ``"fallback"``
reason. Without the hook, or with the flag off, the bytes are Rust's.

v0.4.0 (Python-only): the module has two entry points, and the ``/translate``
route uses exactly one of them for each request.

* :func:`respond_with_grace` is used for each request that does NOT ask for
  statistics. It is the path of today, described above.
* :func:`respond_with_stats` is used only for a request that asks for
  statistics (``X-Translate-Stats: 1``, with the ``stats_headers`` setting on).
  It waits up to ``STATS_GRACE_PERIOD_S`` for ONE buffered response that
  carries the statistics headers, watches ``receive`` for a client disconnect
  meanwhile, and falls back to the heartbeat stream of today after that limit.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncGenerator, Callable, Coroutine
from typing import Any, TypeVar

from litestar.response import Response, Stream
from litestar.serialization import default_serializer, encode_json
from litestar.status_codes import HTTP_200_OK
from litestar.types import Receive

#: ``ltbridge.server.streaming`` — the route's fallback WARNING is logged here
#: too, so one logger name covers every slow-failure event.
logger = logging.getLogger(__name__)

#: main.rs: ``const GRACE_PERIOD: Duration = Duration::from_secs(1)``.
GRACE_PERIOD_S = 1.0
#: main.rs: ``const HEARTBEAT_INTERVAL: Duration = Duration::from_secs(1)``.
HEARTBEAT_INTERVAL_S = 1.0
#: v0.4.0: how long a request that asks for statistics (``X-Translate-Stats: 1``)
#: waits for one buffered response before it falls back to the heartbeat stream.
#: Read at call time, so a test can set it on the module.
STATS_GRACE_PERIOD_S = 360.0

_T = TypeVar("_T")

_JSON_MEDIA_TYPE = "application/json"
_HEARTBEAT = b" "

#: A fully-assembled ``/translate`` response body (Rust's ``translate_response_json``).
ResultBody = dict[str, Any]

#: ``on_fallback(exc, elapsed_s) -> body``: builds the body served when a slow
#: ``work`` fails; ``elapsed_s`` is measured from when ``work`` was started.
FallbackHook = Callable[[Exception, float], ResultBody]

#: ``headers(failed) -> {name: value}``: builds the statistics headers of one
#: buffered response; ``failed`` is True when the work raised.
StatsHeaders = Callable[[bool], dict[str, str]]


def _encode(body: ResultBody) -> bytes:
    """Serialize a response body exactly as the BUFFERED path would.

    This must be byte-identical to what Litestar emits for the same dict, which
    is ``encode_json(content, default_serializer)`` — msgspec: compact
    separators, raw UTF-8, keys in insertion order (the caller inserts them in
    the alphabetical order serde_json's ``BTreeMap`` produces; see routes.py).
    ``json.dumps`` is NOT interchangeable here: its defaults
    (``ensure_ascii=True`` plus ``", "``/``": "`` separators) diverge from
    serde_json on any non-ASCII translation and on every body with >1 key.
    """
    return encode_json(body, default_serializer)


def _fallback_chunk(
    exc: Exception,
    fallback_body: ResultBody,
    on_fallback: FallbackHook | None,
    elapsed_s: float,
) -> bytes:
    """The final chunk for a slow failure: the hook's body, else ``fallback_body``.

    The ``200`` is already on the wire, so a hook that raises (or returns
    something unserializable) cannot be reported to the client either; it
    degrades to the plain ``fallback_body`` and is logged by exception CLASS
    only (a message can carry the request text).
    """
    if on_fallback is not None:
        try:
            return _encode(on_fallback(exc, elapsed_s))
        except Exception as hook_exc:  # noqa: BLE001 — the stream is committed; serve something
            logger.error(
                "fallback hook raised (error=%s); serving the unmarked fallback body",
                type(hook_exc).__name__,
            )
    return _encode(fallback_body)


async def _heartbeat_stream(
    task: asyncio.Task[ResultBody],
    fallback_body: ResultBody,
    on_fallback: FallbackHook | None,
    started: float,
) -> AsyncGenerator[bytes, None]:
    """Yield one space per heartbeat interval, then the final JSON body.

    Rust arms a ``tokio::time::interval`` here and consumes its immediate first
    tick, so the first space lands one full interval after the grace period —
    the ``await`` -then- ``yield`` order below reproduces that schedule.
    """
    try:
        while True:
            done, _pending = await asyncio.wait({task}, timeout=HEARTBEAT_INTERVAL_S)
            if done:
                break
            yield _HEARTBEAT

        try:
            body = task.result()
        except Exception as exc:  # noqa: BLE001 — Rust's `unwrap_or_else(|_| ...)` is equally blind
            # THE WART (main.rs: `res.unwrap_or_else(|_| q.clone())`). The 200
            # is already committed, so a slow failure degrades to the untranslated
            # original text instead of an error status. `asyncio.CancelledError`
            # is a BaseException and deliberately NOT caught: a cancelled task
            # means we are being torn down, not that the LLM failed.
            chunk = _fallback_chunk(exc, fallback_body, on_fallback, time.monotonic() - started)
        else:
            chunk = _encode(body)
        yield chunk
    finally:
        # Client disconnected mid-stream (Litestar cancels the streaming task
        # group, which throws into this generator at its current await point,
        # or the generator is closed outright) -> abort the upstream call the
        # way dropping the Rust future does.
        if not task.done():
            task.cancel()


async def respond_with_grace(
    work: Coroutine[Any, Any, ResultBody],
    fallback_body: ResultBody,
    *,
    on_fallback: FallbackHook | None = None,
) -> Response[Any] | Stream:
    """Race ``work`` against the grace period; buffer if fast, stream if slow.

    Args:
        work: Coroutine producing the finished response body. Its exceptions
            are meaningful: on the fast path they propagate (so the app-level
            ``LlmError`` handler can render the Rust error body and status); on
            the slow path they are swallowed in favour of ``fallback_body``.
        fallback_body: The body to emit if a slow ``work`` fails — Rust builds
            it with the same ``translate_response_json`` the success path uses,
            passing the ORIGINAL text as the translation.
        on_fallback: Optional ``(exc, elapsed_s) -> body`` hook, called only
            when a slow ``work`` fails; its body is served instead of
            ``fallback_body``. If the hook raises, ``fallback_body`` is served
            (the ``200`` is already committed, nothing else is possible). Never
            called on the fast path, where the exception still propagates.

    Returns:
        A buffered :class:`~litestar.response.Response` (fast) or a chunked
        :class:`~litestar.response.Stream` (slow). Both are HTTP 200; the
        explicit status matters because Litestar would otherwise default a
        ``POST`` handler's response to 201.
    """
    started = time.monotonic()
    task: asyncio.Task[ResultBody] = asyncio.create_task(work)
    # consume terminal state; never log "Task exception was never retrieved"
    task.add_done_callback(lambda t: t.cancelled() or t.exception())
    try:
        done, _pending = await asyncio.wait({task}, timeout=GRACE_PERIOD_S)
    except BaseException:
        # The handler itself was cancelled (client vanished inside the grace
        # window, before anything was committed). Rust's `select!` drops `fut`
        # here; don't orphan the upstream call.
        task.cancel()
        raise

    if done:
        # `task.result()` re-raises the work coroutine's exception — that is the
        # fast-failure path, and it must stay an exception so the registered
        # handler turns it into the correct 4xx/5xx.
        return Response(
            content=task.result(),
            status_code=HTTP_200_OK,
            media_type=_JSON_MEDIA_TYPE,
        )

    return Stream(
        _heartbeat_stream(task, fallback_body, on_fallback, started),
        status_code=HTTP_200_OK,
        media_type=_JSON_MEDIA_TYPE,
    )


def _consume(task: asyncio.Task[Any]) -> None:
    """Done callback: read the terminal state, so asyncio logs no
    "Task exception was never retrieved" line."""
    if not task.cancelled():
        task.exception()


async def _watch_disconnect(receive: Receive) -> None:
    """Return when the client disconnects.

    Each other message is ignored: after the body is read, Granian gives one
    more empty ``http.request`` before the ``http.disconnect`` of a client
    that goes away.
    """
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return
        # A `receive` that answers at once never yields: give the loop one step,
        # so the work (and every other task) still runs.
        await asyncio.sleep(0)


async def _stop(task: asyncio.Task[Any]) -> None:
    """Cancel ``task`` and wait until it is done. Never raises its result."""
    task.cancel()
    await asyncio.wait({task})


async def run_while_connected(work: Coroutine[Any, Any, _T], receive: Receive) -> _T | None:
    """The result of ``work``, or None when the client left first.

    For a request with no response on the wire yet. Only this function reads ``receive`` (the
    ASGI ``receive`` of the request) while it waits. When the client disconnects, or when
    ``receive()`` raises (one WARNING names the exception class), ``work`` is cancelled and
    has ended at the return. An exception of ``work`` is raised as it is.
    """
    task: asyncio.Task[_T] = asyncio.create_task(work)
    watcher: asyncio.Task[None] = asyncio.create_task(_watch_disconnect(receive))
    task.add_done_callback(_consume)
    watcher.add_done_callback(_consume)
    try:
        await asyncio.wait({task, watcher}, return_when=asyncio.FIRST_COMPLETED)
        if task.done():
            # A result wins also when the disconnect came in the same wake-up.
            return task.result()
        failure = None if watcher.cancelled() else watcher.exception()
        if failure is not None:
            logger.warning(
                "wait for the client: receive() raised (error=%s); cancelling the work",
                type(failure).__name__,
            )
        await _stop(task)
        return None
    finally:
        # Not awaited, so a cancel of this handler cannot lose a finished result.
        watcher.cancel()
        task.cancel()


def _stats_response(content: Any, headers: StatsHeaders, failed: bool) -> Response[Any]:
    """One buffered ``200`` with the statistics headers from ``headers(failed)``.

    A builder that raises must not lose the answer: the response is sent with
    no statistics header, and one ERROR line names the exception CLASS only.
    """
    built: dict[str, str] | None
    try:
        built = headers(failed)
    except Exception as exc:  # noqa: BLE001 — the statistics are optional; the answer is not
        logger.error(
            "statistics header builder raised (error=%s); serving the response "
            "with no statistics header",
            type(exc).__name__,
        )
        built = None
    return Response(
        content=content,
        status_code=HTTP_200_OK,
        media_type=_JSON_MEDIA_TYPE,
        headers=built,
    )


async def respond_with_stats(
    work: Coroutine[Any, Any, ResultBody],
    fallback_body: ResultBody,
    *,
    headers: StatsHeaders,
    receive: Receive,
    on_fallback: FallbackHook | None = None,
) -> Response[Any] | Stream:
    """Wait for ``work`` and send ONE buffered response with statistics headers.

    The path of a request that asks for statistics. Response headers go out
    before the body, so the statistics of a finished request can only ride a
    buffered response: this function waits up to ``STATS_GRACE_PERIOD_S``
    (not the 1 s ``GRACE_PERIOD_S`` of :func:`respond_with_grace`), and
    watches ``receive`` for a client disconnect in the meantime.

    Args:
        work: Coroutine producing the finished response body.
        fallback_body: The body to serve if a slow ``work`` fails.
        headers: ``headers(failed) -> {name: value}``, called once for a
            buffered response; never called for a stream or an exception.
        receive: The ASGI ``receive`` of the request. Only this function reads
            it while it waits. No reader is left when it raises or returns the
            stream; on a buffered return the reader is cancelled (not awaited,
            so a cancel of the handler cannot lose the response) and ends at
            the next loop step.
        on_fallback: Optional ``(exc, elapsed_s) -> body`` hook for a slow
            failure, as in :func:`respond_with_grace`.

    Returns:
        A buffered :class:`~litestar.response.Response` with the statistics
        headers: the result, or the fallback body of a failure that came
        after ``GRACE_PERIOD_S``. After ``STATS_GRACE_PERIOD_S`` it returns
        the heartbeat :class:`~litestar.response.Stream` of today, with no
        statistics header.

    Raises:
        Exception: The exception of ``work`` when it failed inside
            ``GRACE_PERIOD_S``, so the error handler sets the real status.
        asyncio.CancelledError: The client disconnected (the work is
            cancelled first); or ``receive()`` raised (one WARNING names the
            exception class, and the work is cancelled first); or this handler
            was cancelled.
    """
    started = time.monotonic()
    task: asyncio.Task[ResultBody] = asyncio.create_task(work)
    task.add_done_callback(_consume)
    watcher: asyncio.Task[None] = asyncio.create_task(_watch_disconnect(receive))
    # `_consume` reads the end state also of a watcher that is cancelled and not awaited.
    watcher.add_done_callback(_consume)
    # False on the two buffered paths: there the watcher is cancelled and NOT awaited,
    # so a cancel of this handler cannot replace a finished response.
    await_watcher = True
    try:
        try:
            done, _pending = await asyncio.wait(
                {task, watcher},
                timeout=STATS_GRACE_PERIOD_S,
                return_when=asyncio.FIRST_COMPLETED,
            )
        except BaseException:
            # This handler was cancelled during the wait: don't orphan the
            # upstream call (as in `respond_with_grace`).
            task.cancel()
            raise

        if task in done:
            # A result wins also when the disconnect came in the same wake-up.
            try:
                body = task.result()
            except Exception as exc:
                elapsed = time.monotonic() - started
                if elapsed < GRACE_PERIOD_S:
                    # A fast failure stays an exception (the error handler
                    # renders the real status), as in `respond_with_grace`.
                    raise
                await_watcher = False
                watcher.cancel()
                chunk = _fallback_chunk(exc, fallback_body, on_fallback, elapsed)
                return _stats_response(chunk, headers, True)
            await_watcher = False
            watcher.cancel()
            return _stats_response(body, headers, False)

        if watcher in done:
            # The client disconnected (or `receive()` raised): abort the upstream call.
            failure = None if watcher.cancelled() else watcher.exception()
            if isinstance(failure, Exception):
                logger.warning(
                    "statistics wait: receive() raised (error=%s); cancelling the work",
                    type(failure).__name__,
                )
            await _stop(task)
            raise asyncio.CancelledError

        return Stream(
            _heartbeat_stream(task, fallback_body, on_fallback, started),
            status_code=HTTP_200_OK,
            media_type=_JSON_MEDIA_TYPE,
        )
    finally:
        # No reader of `receive` is left: the Stream path has its own
        # disconnect listener in Litestar. On a buffered path the watcher was
        # cancelled above; its pending `receive()` ends at the next loop step.
        if await_watcher:
            await _stop(watcher)
