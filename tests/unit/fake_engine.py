"""A per-unit fake vLLM engine for the split runner tests (duck-typed ``httpx.AsyncClient``).

:class:`FakeEngine` answers ``POST /v1/chat/completions`` per unit (the text inside LTBridge's
user template), ``POST /tokenize`` with :func:`token_count` of the prompt, and ``GET
/v1/models`` with its ``max_model_len``. Every helper is synthetic: no real engine, no text
other than what a test generates.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, cast

import httpx
from litestar import Litestar
from ltbridge.config import Config
from ltbridge.core.languages import detect_language
from ltbridge.llm_client import LLMClient
from ltbridge.pipeline import TranslateObserver
from ltbridge.pipeline.engine import EngineInfo
from ltbridge.pipeline.runner import RunResult, make_job, run_translation
from ltbridge.server import create_router, exception_handlers

_TAG = re.compile(r"(<[^>]*>)")
_HANG_S = 3600.0


@dataclass
class Reply:
    """One chat answer. ``content`` None means :func:`fake_translate` of the unit."""

    content: str | None = None
    finish_reason: str | None = "stop"
    status: int = 200
    delay_s: float = 0.0
    exc: Exception | None = None
    prompt_tokens: int | None = None
    #: Sent as ``usage.completion_tokens`` only when set.
    completion_tokens: int | None = None
    #: False: the answer has no ``usage`` object.
    usage: bool = True
    #: More members of ``usage`` (detail objects of cost protocol 1, for example).
    usage_extra: dict[str, Any] | None = None


def unit_text(payload: dict[str, Any]) -> str:
    """The text inside LTBridge's user template (``"Text: {t}\\n\\n"`` or
    ``"{source}: {t}\\n\\n"``)."""
    user = cast(str, payload["messages"][1]["content"])
    body = user.split("\n\n", 1)[1].rsplit("\n\n", 1)[0]
    return body.split(": ", 1)[1]


def token_count(text: str) -> int:
    """The fake tokenizer: a quarter token per character, one per CJK-range character."""
    return math.ceil(sum(1.0 if ord(ch) >= 0x2E80 else 0.25 for ch in text))


def fake_translate(text: str) -> str:
    """Outside ``<...>`` only: ``a`` -> ``ä``, ``e`` -> ``ë`` (passes every check)."""
    parts = _TAG.split(text)
    return "".join(
        p if i % 2 else p.replace("a", "ä").replace("e", "ë") for i, p in enumerate(parts)
    )


def _prompt_text(payload: dict[str, Any]) -> str:
    messages = payload["messages"]
    return cast(str, messages[0]["content"]) + cast(str, messages[1]["content"])


class FakeEngine:
    """Answers chat, tokenize and models calls; records what was asked.

    Args:
        reply: ``(unit, payload) -> Reply``; default :func:`fake_translate` of the unit.
        max_model_len: reported by ``/v1/models`` and ``/tokenize`` (None: not reported).
        tokenize: ``"ok"``, ``"404"``, ``"error"`` (500), ``"hang"`` or ``"garbage"`` (200 with
            a non-integer count).
        models: ``"ok"``, ``"hang"`` or ``"error"`` (500).
        timeout_early_s: None: the ``timeout`` argument of a chat call is only recorded.
            Else it is honoured: a call whose delay exceeds its read timeout raises
            ``httpx.ReadTimeout`` this many seconds before that timeout elapses.
        tokenize_delay_s: how long a ``/tokenize`` call takes (0: it answers without
            yielding to the event loop; above 0 concurrent counts overlap, as with real I/O).
        tokenize_hang_after: None, or the number of ``/tokenize`` calls that answer; every
            later one hangs.
        pricing: the ``pricing`` member of the model row of ``/v1/models`` (None: absent). A
            test can change it between reads.
        model_rows: more rows of ``/v1/models``, after the row of model ``m``.
    """

    def __init__(
        self,
        *,
        reply: Callable[[str, dict[str, Any]], Reply] | None = None,
        max_model_len: int | None = 8192,
        tokenize: str = "ok",
        models: str = "ok",
        timeout_early_s: float | None = None,
        tokenize_delay_s: float = 0.0,
        tokenize_hang_after: int | None = None,
        pricing: Any = None,
        model_rows: Sequence[dict[str, Any]] = (),
    ) -> None:
        self.pricing = pricing
        self.model_rows = list(model_rows)
        self.reply = reply
        self.max_model_len = max_model_len
        self.tokenize = tokenize
        self.models = models
        self.timeout_early_s = timeout_early_s
        self.tokenize_delay_s = tokenize_delay_s
        self.tokenize_hang_after = tokenize_hang_after
        self.tokenize_in_flight = 0
        self.max_tokenize_in_flight = 0
        self.chats: list[dict[str, Any]] = []
        self.units: list[str] = []
        self.tokenize_calls = 0
        self.models_calls = 0
        self.in_flight = 0
        self.max_in_flight = 0
        self.cancelled = 0
        self.timeouts: list[object] = []

    @staticmethod
    def _response(method: str, url: str, status: int, body: Any) -> httpx.Response:
        request = httpx.Request(method, url)
        if isinstance(body, str):
            return httpx.Response(status, text=body, request=request)
        return httpx.Response(status, json=body, request=request)

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:
        payload = cast(dict[str, Any], kwargs["json"])
        if url.endswith("/tokenize"):
            return await self._tokenize(url, payload)
        return await self._chat(url, payload, kwargs.get("timeout"))

    async def get(self, url: str, **kwargs: Any) -> httpx.Response:
        self.models_calls += 1
        if self.models == "hang":
            await asyncio.sleep(_HANG_S)
        if self.models == "error":
            return self._response("GET", url, 500, "error")
        row: dict[str, Any] = {"id": "m"}
        if self.max_model_len is not None:
            row["max_model_len"] = self.max_model_len
        if self.pricing is not None:
            row["pricing"] = self.pricing
        return self._response("GET", url, 200, {"data": [row, *self.model_rows]})

    async def _tokenize(self, url: str, payload: dict[str, Any]) -> httpx.Response:
        self.tokenize_calls += 1
        self.tokenize_in_flight += 1
        self.max_tokenize_in_flight = max(self.max_tokenize_in_flight, self.tokenize_in_flight)
        try:
            if self.tokenize_delay_s > 0:
                await asyncio.sleep(self.tokenize_delay_s)
            hang_after = self.tokenize_hang_after
            if self.tokenize == "hang" or (
                hang_after is not None and self.tokenize_calls > hang_after
            ):
                await asyncio.sleep(_HANG_S)
        finally:
            self.tokenize_in_flight -= 1
        if self.tokenize == "404":
            return self._response("POST", url, 404, "not found")
        if self.tokenize == "error":
            return self._response("POST", url, 500, "error")
        if self.tokenize == "garbage":
            return self._response("POST", url, 200, {"count": "x"})
        body: dict[str, Any] = {"count": token_count(_prompt_text(payload))}
        if self.max_model_len is not None:
            body["max_model_len"] = self.max_model_len
        return self._response("POST", url, 200, body)

    async def _chat(self, url: str, payload: dict[str, Any], timeout: object) -> httpx.Response:
        self.chats.append(payload)
        self.timeouts.append(timeout)
        unit = unit_text(payload)
        self.units.append(unit)
        reply = self.reply(unit, payload) if self.reply is not None else Reply()
        delay = reply.delay_s
        read = getattr(timeout, "read", None) if self.timeout_early_s is not None else None
        timed_out = read is not None and delay > read
        if timed_out:
            delay = max(0.0, cast(float, read) - cast(float, self.timeout_early_s))
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        finally:
            self.in_flight -= 1
        if timed_out:
            raise httpx.ReadTimeout("read timed out", request=httpx.Request("POST", url))
        if reply.exc is not None:
            raise reply.exc
        if reply.status != 200:
            return self._response("POST", url, reply.status, "engine error")
        content = fake_translate(unit) if reply.content is None else reply.content
        prompt_tokens = reply.prompt_tokens
        if prompt_tokens is None:
            prompt_tokens = token_count(_prompt_text(payload))
        body: dict[str, Any] = {
            "choices": [{"message": {"content": content}, "finish_reason": reply.finish_reason}],
        }
        if reply.usage:
            usage: dict[str, Any] = {"prompt_tokens": prompt_tokens}
            if reply.completion_tokens is not None:
                usage["completion_tokens"] = reply.completion_tokens
            usage.update(reply.usage_extra or {})
            body["usage"] = usage
        return self._response("POST", url, 200, body)


def make_info(engine: FakeEngine, *, clock: Callable[[], float] | None = None) -> EngineInfo:
    """An :class:`EngineInfo` over ``engine`` (own client, model ``m``)."""
    llm = LLMClient(url="http://e", model="m", http_client=cast(httpx.AsyncClient, engine))
    return EngineInfo(llm) if clock is None else EngineInfo(llm, clock=clock)


async def run(
    q: str,
    *,
    fmt: str = "text",
    source: str = "en",
    target: str = "ru",
    config: Config | None = None,
    engine: FakeEngine | None = None,
    info: EngineInfo | None = None,
    piece: bool = False,
) -> tuple[RunResult, FakeEngine]:
    """Run one translation of ``q`` against ``engine`` (a fresh :class:`FakeEngine` by default)."""
    engine = engine or FakeEngine()
    config = config or Config(llm_url="http://e", llm_model="m")
    llm = LLMClient(url="http://e", model="m", http_client=cast(httpx.AsyncClient, engine))
    info = info or EngineInfo(llm)
    detected = detect_language(q) if source == "auto" else None
    job = make_job(
        q=q,
        fmt=fmt,
        source_code=source,
        target_code=target,
        detected=detected,
        config=config,
        piece=piece,
    )
    result = await run_translation(job, config=config, llm=llm, engine=info)
    return result, engine


def translate_app(
    config: Config,
    engine: FakeEngine,
    *,
    observer: TranslateObserver | None = None,
    model: str = "m",
) -> tuple[Litestar, LLMClient]:
    """A Litestar app of ``create_router`` over ``engine``, and the ``LLMClient`` it holds."""
    llm = LLMClient(url=config.llm_url, model=model, http_client=cast(httpx.AsyncClient, engine))
    app = Litestar(
        route_handlers=[create_router(config, llm, observer=observer)],
        exception_handlers=exception_handlers(),
        logging_config=None,
    )
    return app, llm


async def post_translate(
    config: Config,
    engine: FakeEngine,
    payload: dict[str, Any],
    *,
    observer: TranslateObserver | None = None,
    disconnect_after_first_chunk: bool = False,
    headers: Sequence[tuple[bytes, bytes]] = (),
    response_headers: dict[str, str] | None = None,
    disconnect_after_s: float | None = None,
    model: str = "m",
    header_lines: list[tuple[str, str]] | None = None,
    body_delay_s: float = 0.0,
    path: str = "/translate",
    method: str = "POST",
    raw_body: bytes | None = None,
    content_type: bytes = b"application/json",
) -> tuple[int, bool, list[bytes]]:
    """POST ``/translate`` through ``create_router`` as raw ASGI, ``engine`` as the upstream.

    Returns ``(status, streamed, chunks)``: ``streamed`` is True when any body message
    announced ``more_body`` (the chunked path), ``chunks`` the non-empty body payloads in
    wire order. With ``disconnect_after_first_chunk`` the client reports a disconnect as soon
    as the first chunk of a streamed body is on the wire.

    ``headers`` are appended to the request scope. ``response_headers``, when given, is filled
    with the response's header names in lower case. With ``disconnect_after_s`` the client
    reports a disconnect after that many seconds. ``model`` is the model of the ``LLMClient``.
    ``header_lines``, when given, receives each raw response header line (name in lower case,
    value) in wire order, so a name sent twice shows twice. With ``body_delay_s`` the request
    body arrives that many seconds after the handler first reads it.

    ``path`` and ``method`` name another route. ``raw_body``, when given, is sent in place of
    the JSON of ``payload``, with ``content_type`` as its content type (a form, for example).
    """
    app, _llm = translate_app(config, engine, observer=observer, model=model)
    return await post_app(
        app,
        payload,
        disconnect_after_first_chunk=disconnect_after_first_chunk,
        headers=headers,
        response_headers=response_headers,
        disconnect_after_s=disconnect_after_s,
        header_lines=header_lines,
        body_delay_s=body_delay_s,
        path=path,
        method=method,
        raw_body=raw_body,
        content_type=content_type,
    )


async def post_app(
    app: Litestar,
    payload: dict[str, Any],
    *,
    disconnect_after_first_chunk: bool = False,
    headers: Sequence[tuple[bytes, bytes]] = (),
    response_headers: dict[str, str] | None = None,
    disconnect_after_s: float | None = None,
    header_lines: list[tuple[str, str]] | None = None,
    body_delay_s: float = 0.0,
    path: str = "/translate",
    method: str = "POST",
    raw_body: bytes | None = None,
    content_type: bytes = b"application/json",
) -> tuple[int, bool, list[bytes]]:
    """Send one request to ``app`` as raw ASGI; see :func:`post_translate`."""
    raw = json.dumps(payload).encode() if raw_body is None else raw_body
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [
            (b"content-type", content_type),
            (b"content-length", str(len(raw)).encode()),
            *headers,
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 5050),
    }
    gone = asyncio.Event()
    delivered = False
    messages: list[dict[str, Any]] = []
    timer: asyncio.TimerHandle | None = None
    if disconnect_after_s is not None:
        timer = asyncio.get_running_loop().call_later(disconnect_after_s, gone.set)

    async def receive() -> dict[str, Any]:
        nonlocal delivered
        if not delivered:
            delivered = True
            if body_delay_s > 0:
                await asyncio.sleep(body_delay_s)
            return {"type": "http.request", "body": raw, "more_body": False}
        # Litestar's Stream listens for a disconnect until the response is out; a real
        # server reports one only after the last body message, or when the client leaves.
        await gone.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        messages.append(message)
        if message["type"] == "http.response.start" and response_headers is not None:
            # Filled when the start goes out, so a caller whose request raises later still
            # sees whether a response was started.
            for name, value in message.get("headers", []):
                response_headers[bytes(name).decode("latin-1").lower()] = bytes(value).decode(
                    "latin-1"
                )
        if message["type"] == "http.response.start" and header_lines is not None:
            for name, value in message.get("headers", []):
                header_lines.append(
                    (bytes(name).decode("latin-1").lower(), bytes(value).decode("latin-1"))
                )
        if message["type"] != "http.response.body":
            return
        more = message.get("more_body", False)
        if not more or (disconnect_after_first_chunk and message.get("body")):
            gone.set()

    try:
        await app(scope, receive, send)  # type: ignore[arg-type]
    finally:
        if timer is not None:
            timer.cancel()
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    bodies = [m for m in messages if m["type"] == "http.response.body"]
    streamed = any(m.get("more_body", False) for m in bodies)
    return status, streamed, [m["body"] for m in bodies if m.get("body")]
