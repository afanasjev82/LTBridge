"""``/translate`` with the split switch: marked bodies, whole-text fallbacks, the observer,
the disconnect cancel and the ``/metrics`` registration (design 5.6, 5.7).

Every route-level case drives ``create_router`` as raw ASGI (``fake_engine.post_translate``),
so the chunks seen are the bytes on the wire. A text is cut only when it does not fit, which
needs ``FakeEngine(max_model_len=2048)`` (``T_max`` 455): with the default 8192 no text under
the default ``char_limit`` is cut. Every text is synthetic.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
from litestar.testing import TestClient
from ltbridge.config import Config
from ltbridge.core import errors
from ltbridge.pipeline import OUTCOME_OK, TranslateStats
from ltbridge.server import streaming
from ltbridge.server.app import create_app

from tests.unit.fake_engine import FakeEngine, Reply, post_translate

#: Past the grace (the 200 is committed) and inside the first heartbeat's own window.
_SLOW_S = 1.5
_ORIG: dict[str, Any] = {"q": "orig", "source": "en", "target": "ru"}


def _config(**overrides: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **overrides)


def _long_text(paragraphs: int = 12) -> str:
    """Synthetic paragraphs of about 340 characters each, one blank line apart."""
    return "\n\n".join(
        " ".join(
            f"Lorem ipsum dolor sit amet number {p * 5 + s} consectetur adipiscing elit."
            for s in range(5)
        )
        for p in range(paragraphs)
    )


def _cutting_engine(**kwargs: Any) -> FakeEngine:
    """An engine whose 2048-token limit makes ``_long_text()`` too long to send whole."""
    return FakeEngine(max_model_len=2048, **kwargs)


def _status_400(unit: str, payload: dict[str, Any]) -> Reply:
    return Reply(status=400)


def _slow(**reply: Any) -> FakeEngine:
    return FakeEngine(reply=lambda unit, payload: Reply(delay_s=_SLOW_S, **reply))


async def test_marked_body_key_order_and_bytes() -> None:
    """Every cut unit answers 400 (the request's fault): each is filled at once, the body
    is ``q`` marked ``incomplete`` with the filled characters, keys in alphabetical order.
    """
    q = _long_text()
    engine = _cutting_engine(reply=_status_400)
    status, _streamed, chunks = await post_translate(
        _config(), engine, {"q": q, "source": "en", "target": "ru"}
    )
    assert status == 200
    assert len(engine.units) >= 2
    filled = sum(len(unit) for unit in engine.units)
    assert 0 < filled < len(q)
    expected = (
        b'{"fallback":"incomplete","translatedText":'
        + json.dumps(q.strip()).encode()
        + b',"untranslatedChars":%d}' % filled
    )
    assert chunks[-1] == expected


async def test_deadline_with_no_unit_passed_serves_q_marked_llm_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every cut unit hangs; the deadline (inside the grace) ends them all: the body is ``q``
    itself, marked ``llm_timeout`` with every character counted. The grace is raised to 3 s,
    so a slow host cannot push the deadline's end past it."""
    monkeypatch.setattr(streaming, "GRACE_PERIOD_S", 3.0)
    q = _long_text()
    assert q == q.strip()
    engine = _cutting_engine(reply=lambda unit, payload: Reply(delay_s=30.0))
    status, streamed, chunks = await post_translate(
        _config(split_deadline_s=0.5), engine, {"q": q, "source": "en", "target": "ru"}
    )
    assert status == 200 and not streamed
    assert len(engine.units) >= 2
    assert chunks == [
        b'{"fallback":"llm_timeout","translatedText":'
        + json.dumps(q).encode()
        + b',"untranslatedChars":%d}' % len(q)
    ]


async def test_marked_body_with_alternatives_and_detection() -> None:
    q = _long_text()
    payload = {"q": q, "source": "auto", "target": "ru", "alternatives": 2}
    _status, _streamed, chunks = await post_translate(
        _config(), _cutting_engine(reply=_status_400), payload
    )
    body = json.loads(chunks[-1])
    assert list(body) == [
        "alternatives",
        "detectedLanguage",
        "fallback",
        "translatedText",
        "untranslatedChars",
    ]
    assert body["fallback"] == "incomplete"
    assert body["alternatives"] == []


async def test_whole_text_fallback_marked_when_on_even_with_mark_fallback_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A text that fits fails after the grace: the echo is marked whatever ``mark_fallback``
    says. The heartbeat interval is kept long, so the final body is the only chunk.
    """
    monkeypatch.setattr(streaming, "HEARTBEAT_INTERVAL_S", 10.0)
    status, streamed, chunks = await post_translate(
        _config(mark_fallback=False), _slow(status=502), _ORIG
    )
    assert status == 200 and streamed
    assert chunks == [b'{"fallback":"llm_error","translatedText":"orig","untranslatedChars":4}']


async def test_whole_text_timeout_fallback_marked_llm_timeout() -> None:
    engine = _slow(exc=httpx.ReadTimeout("t"))
    status, streamed, chunks = await post_translate(_config(), engine, _ORIG)
    assert status == 200 and streamed
    assert chunks[-1] == (
        b'{"fallback":"llm_timeout","translatedText":"orig","untranslatedChars":4}'
    )


async def test_fallback_hook_raising_serves_marked_body(monkeypatch: pytest.MonkeyPatch) -> None:
    """The hook raises (its ``fallback_reason`` call): the served body is still marked.

    The runner imported its own ``fallback_reason``; only the route's lookup is broken.
    """

    def broken(exc: BaseException) -> str:
        raise RuntimeError("hook bug")

    monkeypatch.setattr(errors, "fallback_reason", broken)
    status, streamed, chunks = await post_translate(_config(), _slow(status=502), _ORIG)
    assert status == 200 and streamed
    assert chunks[-1] == (b'{"fallback":"llm_error","translatedText":"orig","untranslatedChars":4}')


@pytest.mark.parametrize(
    "mark,expected",
    [
        (False, b'{"translatedText":"orig"}'),
        (True, b'{"fallback":"llm_error","translatedText":"orig"}'),
    ],
    ids=["mark_off", "mark_on"],
)
async def test_feature_off_fallback_follows_mark_fallback(mark: bool, expected: bytes) -> None:
    config = _config(split_enabled=False, mark_fallback=mark)
    status, streamed, chunks = await post_translate(config, _slow(status=502), _ORIG)
    assert status == 200 and streamed
    assert chunks[-1] == expected


async def test_fast_failure_still_5xx_when_on() -> None:
    engine = FakeEngine(reply=lambda unit, payload: Reply(status=502))
    status, streamed, chunks = await post_translate(_config(), engine, _ORIG)
    assert status == 503 and not streamed
    assert list(json.loads(chunks[-1])) == ["error"]
    assert len(engine.chats) == 1


async def test_identity_path_unchanged_when_on() -> None:
    engine = FakeEngine()
    payload = {"q": " orig ", "source": "en", "target": "en"}
    status, streamed, chunks = await post_translate(_config(), engine, payload)
    assert (status, streamed, chunks) == (200, False, [b'{"translatedText":"orig"}'])
    assert len(engine.chats) == 0
    assert engine.models_calls == 0
    assert engine.tokenize_calls == 0


async def test_feature_off_makes_no_helper_calls() -> None:
    seen: list[TranslateStats] = []

    class Recorder:
        def on_translate(self, stats: TranslateStats) -> None:
            seen.append(stats)

    engine = _cutting_engine()
    payload = {"q": _long_text(), "source": "en", "target": "ru"}
    status, _streamed, chunks = await post_translate(
        _config(split_enabled=False), engine, payload, observer=Recorder()
    )
    assert status == 200
    assert list(json.loads(chunks[-1])) == ["translatedText"]
    assert len(engine.chats) == 1
    assert engine.models_calls == 0
    assert engine.tokenize_calls == 0
    assert seen == []


async def test_disconnect_after_commit_cancels_every_engine_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A client that leaves after the first heartbeat cancels every running unit call, and
    no unit still waiting for a slot starts one.
    """
    monkeypatch.setattr(streaming, "GRACE_PERIOD_S", 0.05)
    monkeypatch.setattr(streaming, "HEARTBEAT_INTERVAL_S", 0.05)
    config = _config(split_parallel=3)
    payload = {"q": _long_text(), "source": "en", "target": "ru"}
    # The same text, answered at once, shows how many units it is cut into.
    probe = _cutting_engine()
    await post_translate(config, probe, payload)
    assert len(probe.chats) > config.split_parallel
    engine = _cutting_engine(reply=lambda unit, payload: Reply(delay_s=30.0))
    status, streamed, chunks = await post_translate(
        config, engine, payload, disconnect_after_first_chunk=True
    )
    assert status == 200 and streamed
    assert chunks == [b" "]
    await asyncio.sleep(0.2)  # the cancellation reaches every engine call
    started = len(engine.chats)
    assert started == config.split_parallel  # more units than slots: the rest waited
    assert engine.cancelled == started
    assert engine.in_flight == 0
    await asyncio.sleep(0.2)
    assert len(engine.chats) == started  # nothing started after the disconnect


async def test_observer_passed_to_create_router_receives_stats() -> None:
    seen: list[TranslateStats] = []

    class Recorder:
        def on_translate(self, stats: TranslateStats) -> None:
            seen.append(stats)

    engine = _cutting_engine()
    payload = {"q": _long_text(), "source": "en", "target": "ru"}
    status, _streamed, chunks = await post_translate(
        _config(), engine, payload, observer=Recorder()
    )
    assert status == 200
    assert list(json.loads(chunks[-1])) == ["translatedText"]
    assert len(seen) == 1
    stats = seen[0]
    assert stats.outcome == OUTCOME_OK
    assert stats.calls == len(engine.chats) >= 2
    assert stats.units_cut >= 2
    assert stats.q_chars == len(payload["q"])


@pytest.mark.parametrize("split", [True, False], ids=["split_on", "split_off"])
def test_create_app_registers_translate_metrics_only_when_on(split: bool) -> None:
    app = create_app(Config(llm_url="http://127.0.0.1:1", llm_model="m", split_enabled=split))
    with TestClient(app=app) as client:
        text = client.get("/metrics").text
    assert ("ltbridge_translate_requests_total" in text) is split
