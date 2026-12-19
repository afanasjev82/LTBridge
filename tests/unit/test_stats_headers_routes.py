"""``/translate`` with request statistics in response headers (v0.4.0, protocol 1).

A client that sends ``X-Translate-Stats: 1`` gets one buffered response with the
``X-Translate-*`` headers of its request; the JSON body does not change. A request that does
not ask takes the code path of today. Every case drives ``create_router`` as raw ASGI
(``fake_engine.post_translate``), so the headers and chunks seen are those on the wire. A text
is cut only with ``FakeEngine(max_model_len=2048)``. Every text is synthetic.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any, cast

import httpx
import pytest
from litestar import Litestar
from ltbridge.config import Config
from ltbridge.llm_client import LLMClient
from ltbridge.pipeline import TranslateStats
from ltbridge.server import create_router, exception_handlers, routes, streaming

from tests.unit.fake_engine import (
    FakeEngine,
    Reply,
    fake_translate,
    post_app,
    post_translate,
    token_count,
    translate_app,
)

ASK = [(b"x-translate-stats", b"1")]
_DIGITS = re.compile(r"[0-9]{1,9}")
_SHORT: dict[str, Any] = {"q": "Short text to translate.", "source": "en", "target": "ru"}


def _config(**overrides: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **overrides)


def stats(h: dict[str, str]) -> dict[str, str]:
    """The subset of ``h`` whose names start with ``x-translate-``."""
    return {k: v for k, v in h.items() if k.startswith("x-translate-")}


def _long_text(paragraphs: int = 12, word: str = "Lorem") -> str:
    """Synthetic paragraphs of about 340 characters each, one blank line apart."""
    return "\n\n".join(
        " ".join(
            f"{word} ipsum dolor sit amet number {p * 5 + s} consectetur adipiscing elit."
            for s in range(5)
        )
        for p in range(paragraphs)
    )


def _cutting_engine(**kwargs: Any) -> FakeEngine:
    """An engine whose 2048-token limit makes ``_long_text()`` too long to send whole."""
    return FakeEngine(max_model_len=2048, **kwargs)


def _prompt_count(chat: dict[str, Any]) -> int:
    """The prompt count that the fake engine sends for ``chat``."""
    messages = chat["messages"]
    return token_count(messages[0]["content"] + messages[1]["content"])


class Recorder:
    def __init__(self) -> None:
        self.seen: list[TranslateStats] = []

    def on_translate(self, stats: TranslateStats) -> None:
        self.seen.append(stats)


def _drop_once() -> Any:
    """The first answer for a unit of two or more paragraphs drops its last paragraph; every
    other answer passes. Each answer reports 3 output tokens."""
    dropped: list[str] = []

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if not dropped and "\n\n" in unit:
            dropped.append(unit)
            return Reply(content=fake_translate(unit.rsplit("\n\n", 1)[0]), completion_tokens=3)
        return Reply(completion_tokens=3)

    return reply


def _body(chunks: list[bytes]) -> Any:
    return json.loads(b"".join(chunks))


async def test_asked_fast_text() -> None:
    def engine() -> FakeEngine:
        return FakeEngine(
            reply=lambda unit, payload: Reply(
                content="Короткий текст.", prompt_tokens=11, completion_tokens=7
            )
        )

    h: dict[str, str] = {}
    status, streamed, chunks = await post_translate(
        _config(), engine(), _SHORT, headers=ASK, response_headers=h
    )
    _status, _streamed, plain = await post_translate(_config(), engine(), _SHORT)
    assert status == 200 and not streamed
    got = stats(h)
    assert _DIGITS.fullmatch(got.pop("x-translate-time-ms"))
    assert got == {
        "x-translate-stats": "1",
        "x-translate-model": "m",
        "x-translate-calls": "1",
        "x-translate-units": "0",
        "x-translate-repairs": "0",
        "x-translate-tokens-in": "11",
        "x-translate-tokens-out": "7",
        # Cost protocol 1 (v0.6.0): the marker only, with no price and no detail counts.
        "x-translate-cost-protocol": "1",
    }
    assert b"".join(chunks) == b"".join(plain)


async def test_asked_slow_text_is_one_response(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(streaming, "GRACE_PERIOD_S", 0.05)

    def engine() -> FakeEngine:
        return FakeEngine(
            reply=lambda unit, payload: Reply(delay_s=0.3, prompt_tokens=11, completion_tokens=7)
        )

    h: dict[str, str] = {}
    status, streamed, chunks = await post_translate(
        _config(), engine(), _SHORT, headers=ASK, response_headers=h
    )
    _status, plain_streamed, plain = await post_translate(_config(), engine(), _SHORT)
    assert status == 200
    assert streamed is False
    assert plain_streamed is True
    assert not b"".join(chunks).startswith(b" ")
    assert _body(chunks) == _body(plain)
    got = stats(h)
    assert _DIGITS.fullmatch(got.pop("x-translate-time-ms"))
    assert got == {
        "x-translate-stats": "1",
        "x-translate-model": "m",
        "x-translate-calls": "1",
        "x-translate-units": "0",
        "x-translate-repairs": "0",
        "x-translate-tokens-in": "11",
        "x-translate-tokens-out": "7",
        # Cost protocol 1 (v0.6.0): the marker only, with no price and no detail counts.
        "x-translate-cost-protocol": "1",
    }


async def test_asked_cut_text_with_a_repair() -> None:
    engine = _cutting_engine(reply=_drop_once())
    observer = Recorder()
    h: dict[str, str] = {}
    payload = {"q": _long_text(), "source": "en", "target": "ru"}
    status, _streamed, chunks = await post_translate(
        _config(), engine, payload, observer=observer, headers=ASK, response_headers=h
    )
    assert status == 200
    assert list(_body(chunks)) == ["translatedText"]
    assert len(observer.seen) == 1
    got = stats(h)
    assert got["x-translate-calls"] == str(len(engine.chats))
    assert got["x-translate-repairs"] == "1"
    assert observer.seen[0].units_cut >= 2
    assert got["x-translate-units"] == str(observer.seen[0].units_cut)
    assert got["x-translate-tokens-in"] == str(sum(_prompt_count(c) for c in engine.chats))
    assert got["x-translate-tokens-out"] == str(3 * len(engine.chats))


async def test_asked_with_the_split_off() -> None:
    engine = FakeEngine(reply=lambda unit, payload: Reply(prompt_tokens=11, completion_tokens=7))
    h: dict[str, str] = {}
    status, _streamed, _chunks = await post_translate(
        _config(split_enabled=False), engine, _SHORT, headers=ASK, response_headers=h
    )
    assert status == 200
    got = stats(h)
    assert set(got) == {
        "x-translate-stats",
        "x-translate-time-ms",
        "x-translate-model",
        "x-translate-calls",
        "x-translate-tokens-in",
        "x-translate-tokens-out",
        "x-translate-cost-protocol",
    }
    assert got["x-translate-calls"] == "1"
    assert got["x-translate-tokens-in"] == "11"
    assert got["x-translate-tokens-out"] == "7"
    assert len(engine.chats) == 1


async def test_asked_same_source_and_target() -> None:
    engine = FakeEngine()
    h: dict[str, str] = {}
    payload = {"q": " orig ", "source": "en", "target": "en"}
    status, streamed, chunks = await post_translate(
        _config(), engine, payload, headers=ASK, response_headers=h
    )
    assert (status, streamed, chunks) == (200, False, [b'{"translatedText":"orig"}'])
    got = stats(h)
    assert _DIGITS.fullmatch(got.pop("x-translate-time-ms"))
    # Cost protocol 1, rule 6: no engine call, so the cost 0 and no other cost header.
    assert got == {
        "x-translate-stats": "1",
        "x-translate-calls": "0",
        "x-translate-cost-protocol": "1",
        "x-translate-cost": "0",
    }
    assert engine.chats == []


@pytest.mark.parametrize("split", [True, False], ids=["split_on", "split_off"])
async def test_asked_slow_failure_is_the_fallback_body(
    monkeypatch: pytest.MonkeyPatch, split: bool
) -> None:
    monkeypatch.setattr(streaming, "GRACE_PERIOD_S", 0.05)

    def engine() -> FakeEngine:
        return FakeEngine(reply=lambda unit, payload: Reply(delay_s=0.3, status=502))

    config = _config(split_enabled=split)
    h: dict[str, str] = {}
    status, streamed, chunks = await post_translate(
        config, engine(), _SHORT, headers=ASK, response_headers=h
    )
    plain_status, _plain_streamed, plain = await post_translate(config, engine(), _SHORT)
    assert status == 200 == plain_status
    assert streamed is False
    assert _body(chunks) == _body(plain)
    # Cost protocol 1, exact value 7: a run that raised has only the marker of the family.
    got = stats(h)
    assert set(got) == {"x-translate-stats", "x-translate-time-ms", "x-translate-cost-protocol"}
    assert got["x-translate-cost-protocol"] == "1"


async def test_asked_fast_failure_is_the_error_of_today() -> None:
    def engine() -> FakeEngine:
        return FakeEngine(reply=lambda unit, payload: Reply(status=502))

    config = _config(split_enabled=False)
    h: dict[str, str] = {}
    status, streamed, chunks = await post_translate(
        config, engine(), _SHORT, headers=ASK, response_headers=h
    )
    plain = await post_translate(config, engine(), _SHORT)
    assert (status, streamed, chunks) == plain
    assert status >= 500
    assert stats(h) == {}


async def test_not_asked_slow_text_is_the_stream_of_today(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MUTATION: give the statistics headers to the not-asked path (``if asked:`` ->
    ``if asked or True:`` before ``respond_with_stats``) -> observed red (this test,
    ``test_asked_slow_text_is_one_response``, ``test_asked_with_the_setting_off_is_not_asked``,
    the four ``test_only_the_exact_value_asks`` cases and
    ``test_a_request_that_did_not_ask_never_takes_the_asked_branch``).
    """
    monkeypatch.setattr(streaming, "GRACE_PERIOD_S", 0.05)
    monkeypatch.setattr(streaming, "HEARTBEAT_INTERVAL_S", 0.05)
    engine = FakeEngine(reply=lambda unit, payload: Reply(delay_s=0.3))
    h: dict[str, str] = {}
    status, streamed, chunks = await post_translate(_config(), engine, _SHORT, response_headers=h)
    assert status == 200
    assert streamed is True
    assert b"".join(chunks).startswith(b" ")
    assert stats(h) == {}


async def test_asked_with_the_setting_off_is_not_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """MUTATION: drop the ``config.stats_headers`` condition from ``asked`` -> observed red
    (this test and ``test_a_request_that_did_not_ask_never_takes_the_asked_branch``).
    """
    monkeypatch.setattr(streaming, "GRACE_PERIOD_S", 0.05)
    monkeypatch.setattr(streaming, "HEARTBEAT_INTERVAL_S", 0.05)
    engine = FakeEngine(reply=lambda unit, payload: Reply(delay_s=0.3))
    h: dict[str, str] = {}
    status, streamed, chunks = await post_translate(
        _config(stats_headers=False), engine, _SHORT, headers=ASK, response_headers=h
    )
    assert status == 200
    assert streamed is True
    assert b"".join(chunks).startswith(b" ")
    assert stats(h) == {}


@pytest.mark.parametrize("value", [b"true", b"2", b"1 ", b"yes"])
async def test_only_the_exact_value_asks(value: bytes) -> None:
    h: dict[str, str] = {}
    status, _streamed, _chunks = await post_translate(
        _config(), FakeEngine(), _SHORT, headers=[(b"x-translate-stats", value)], response_headers=h
    )
    assert status == 200
    assert stats(h) == {}


async def test_the_name_of_the_request_header_has_no_case() -> None:
    h: dict[str, str] = {}
    status, _streamed, _chunks = await post_translate(
        _config(), FakeEngine(), _SHORT, headers=[(b"X-TRANSLATE-STATS", b"1")], response_headers=h
    )
    assert status == 200
    assert stats(h)["x-translate-stats"] == "1"
    assert stats(h)["x-translate-calls"] == "1"


async def test_a_request_that_did_not_ask_never_takes_the_asked_branch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ruling 5: ``respond_with_stats`` is called only for an asked request (and so only
    after the body was read). The spy counts its calls; the last request asks, so the count
    is not vacuous.

    MUTATION: ``if asked:`` -> ``if asked or True:`` before the ``respond_with_stats`` call
    -> observed red (this test and the not-asked tests above).
    MUTATION: drop the ``config.stats_headers`` condition from ``asked`` -> observed red.
    """
    calls: list[int] = []
    real = routes.respond_with_stats

    async def spy(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return await real(*args, **kwargs)

    monkeypatch.setattr(routes, "respond_with_stats", spy)
    for config, headers in (
        (_config(), []),
        (_config(), [(b"x-translate-stats", b"0")]),
        (_config(stats_headers=False), ASK),
        (_config(split_enabled=False), []),
    ):
        status, _streamed, _chunks = await post_translate(
            config, FakeEngine(), _SHORT, headers=headers
        )
        assert status == 200
    assert calls == []
    await post_translate(_config(), FakeEngine(), _SHORT, headers=ASK)
    assert calls == [1]


@pytest.mark.parametrize("case", ["fast", "cut_with_repair", "same_language", "late_failure"])
async def test_each_statistics_name_is_on_the_wire_one_time(
    monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    """Global Constraint: each ``X-Translate-*`` name is in a response at most one time (Medusa
    reads two equal lines as ``1, 1`` and drops all worker statistics). ``header_lines`` holds
    each raw header line, so a name sent twice shows twice.

    MUTATION: add a second ``X-Translate-Stats`` line to the response of ``_stats_response``
    (``headers=[*built.items(), ("x-translate-stats", "1")]``) -> observed red (the
    ``fast``, ``cut_with_repair`` and ``late_failure`` cases).
    """
    monkeypatch.setattr(streaming, "GRACE_PERIOD_S", 0.05)
    payload: dict[str, Any] = _SHORT
    engine = FakeEngine()
    if case == "cut_with_repair":
        engine = _cutting_engine(reply=_drop_once())
        payload = {"q": _long_text(), "source": "en", "target": "ru"}
    elif case == "same_language":
        payload = {"q": "Short text.", "source": "en", "target": "en"}
    elif case == "late_failure":
        engine = FakeEngine(reply=lambda unit, p: Reply(delay_s=0.3, status=502))
    lines: list[tuple[str, str]] = []
    status, streamed, _chunks = await post_translate(
        _config(), engine, payload, headers=ASK, header_lines=lines
    )
    assert status == 200 and not streamed
    names = [name for name, _value in lines if name.startswith("x-translate-")]
    assert "x-translate-stats" in names and "x-translate-time-ms" in names
    assert len(names) == len(set(names)), names
    if case == "cut_with_repair":
        assert dict(lines)["x-translate-repairs"] == "1"


async def test_time_starts_at_the_first_statement_of_the_handler() -> None:
    """Design 13.7: ``X-Translate-Time-Ms`` counts from the first statement of the handler,
    so the time to read a body that arrives 0.3 s late is in it.

    MUTATION: start the clock after ``_parse_translate_payload`` (move ``started =
    time.monotonic()`` below the parse) -> observed red (this test only).
    """
    h: dict[str, str] = {}
    status, _streamed, _chunks = await post_translate(
        _config(), FakeEngine(), _SHORT, headers=ASK, response_headers=h, body_delay_s=0.3
    )
    assert status == 200
    assert int(stats(h)["x-translate-time-ms"]) >= 300


async def test_not_asked_with_the_split_off_calls_translate_as_v0_3_0() -> None:
    """B: with the split off, a request that did not ask calls ``llm_client.translate()``
    as v0.3.0 did; only an asked request calls ``complete()``. A subclass whose
    ``translate()`` adds a marker shows which method was called.

    MUTATION: call ``llm_client.complete()`` for both (the not-asked ``work()`` uses
    ``complete``) -> observed red (this test only).
    """

    class Marked(LLMClient):
        calls: list[int | None]  # set by app(), for each client

        async def translate(self, system: str, user: str, max_tokens: int | None = None) -> str:
            self.calls.append(max_tokens)
            return "MARKED " + await super().translate(system, user, max_tokens)

    config = _config(split_enabled=False)

    def app() -> tuple[Litestar, Marked]:
        llm = Marked(url="http://e", model="m", http_client=cast(httpx.AsyncClient, FakeEngine()))
        llm.calls = []
        return (
            Litestar(
                route_handlers=[create_router(config, llm)],
                exception_handlers=exception_handlers(),
                logging_config=None,
            ),
            llm,
        )

    plain_app, plain_llm = app()
    status, _streamed, chunks = await post_app(plain_app, _SHORT)
    assert status == 200
    assert _body(chunks)["translatedText"].startswith("MARKED ")
    assert len(plain_llm.calls) == 1

    asked_app, asked_llm = app()
    status, _streamed, chunks = await post_app(asked_app, _SHORT, headers=ASK)
    assert status == 200
    assert not _body(chunks)["translatedText"].startswith("MARKED")
    assert asked_llm.calls == []


async def test_no_token_count_gives_no_token_header() -> None:
    engine = FakeEngine(reply=lambda unit, payload: Reply(usage=False))
    h: dict[str, str] = {}
    status, _streamed, _chunks = await post_translate(
        _config(), engine, _SHORT, headers=ASK, response_headers=h
    )
    assert status == 200
    got = stats(h)
    assert "x-translate-tokens-in" not in got
    assert "x-translate-tokens-out" not in got
    assert set(got) == {
        "x-translate-stats",
        "x-translate-time-ms",
        "x-translate-model",
        "x-translate-calls",
        "x-translate-units",
        "x-translate-repairs",
        "x-translate-cost-protocol",
    }


@pytest.mark.parametrize(
    "model,expected", [("my model/ю", "my_model/_"), ("", None)], ids=["unsafe", "empty"]
)
async def test_model_name_is_made_safe(model: str, expected: str | None) -> None:
    h: dict[str, str] = {}
    status, _streamed, _chunks = await post_translate(
        _config(), FakeEngine(), _SHORT, headers=ASK, response_headers=h, model=model
    )
    assert status == 200
    got = stats(h)
    assert got.get("x-translate-model") == expected
    assert got["x-translate-calls"] == "1"


async def test_model_is_read_for_each_request() -> None:
    """An embedder fills the model name after ``create_router``.

    MUTATION: read ``llm_client.model`` once in ``create_router`` (``model_name =
    llm_client.model``, used by ``headers_for``) -> observed red (this test only).
    """
    app, llm = translate_app(_config(), FakeEngine(), model="first")
    h1: dict[str, str] = {}
    await post_app(app, _SHORT, headers=ASK, response_headers=h1)
    llm.model = "second"
    h2: dict[str, str] = {}
    await post_app(app, _SHORT, headers=ASK, response_headers=h2)
    assert h1["x-translate-model"] == "first"
    assert h2["x-translate-model"] == "second"


async def test_after_the_limit_no_statistics(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(streaming, "STATS_GRACE_PERIOD_S", 0.05)
    monkeypatch.setattr(streaming, "HEARTBEAT_INTERVAL_S", 0.05)
    engine = FakeEngine(reply=lambda unit, payload: Reply(content="Готово.", delay_s=0.4))
    h: dict[str, str] = {}
    status, streamed, chunks = await post_translate(
        _config(), engine, _SHORT, headers=ASK, response_headers=h
    )
    assert status == 200
    assert streamed is True
    assert stats(h) == {}
    assert _body(chunks) == {"translatedText": "Готово."}


async def test_disconnect_during_an_asked_wait_cancels_the_engine_call() -> None:
    engine = FakeEngine(reply=lambda unit, payload: Reply(delay_s=5.0))
    h: dict[str, str] = {}
    with pytest.raises(asyncio.CancelledError):
        await post_translate(
            _config(), engine, _SHORT, headers=ASK, response_headers=h, disconnect_after_s=0.1
        )
    assert engine.cancelled >= 1
    assert engine.in_flight == 0
    assert h == {}  # no http.response.start was sent


async def test_no_header_holds_request_text() -> None:
    """MUTATION: put a slice of ``q`` in the model value (``model=(llm_client.model or "") +
    q[:6]`` in the split-on branch of ``headers_for``) -> observed red (this test,
    ``test_asked_fast_text``, ``test_asked_slow_text_is_one_response``, both
    ``test_model_name_is_made_safe`` cases and ``test_model_is_read_for_each_request``).
    """
    token = "ZXQJVK"
    q = _long_text(word=token)
    assert q.count(token) >= 50
    engine = _cutting_engine(reply=_drop_once())
    h: dict[str, str] = {}
    status, _streamed, _chunks = await post_translate(
        _config(), engine, {"q": q, "source": "en", "target": "ru"}, headers=ASK, response_headers=h
    )
    assert status == 200
    assert stats(h)["x-translate-repairs"] == "1"
    assert all(token not in value for value in h.values())
    assert all(token.lower() not in name for name in h)
