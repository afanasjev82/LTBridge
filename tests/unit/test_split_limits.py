"""The split runner's limits: parallel cap, call limit, engine-failure stop, deadline, cancel.

Every test runs :func:`ltbridge.pipeline.runner.run_translation` against the per-unit
:class:`~tests.unit.fake_engine.FakeEngine` (``max_model_len`` 8192, so ``T_max`` is 1820).
Texts are generated here; none is client text.
"""

from __future__ import annotations

import asyncio
import random
import time
from typing import Any

import httpx
import pytest
from ltbridge.config import Config
from ltbridge.core.checks import count_paragraphs
from ltbridge.core.errors import LlmError
from ltbridge.llm_client import LLMClient
from ltbridge.pipeline import runner
from ltbridge.pipeline.observer import TranslateStats
from ltbridge.pipeline.runner import RunResult, make_job, run_translation

from tests.unit.fake_engine import FakeEngine, Reply, fake_translate, make_info, run

_WORDS = [
    *("alpha", "beta", "gamma", "delta", "epsilon", "zeta", "theta", "kappa", "lambda"),
    *("sigma", "omega", "tempus", "lorem", "ipsum", "dolor", "amet", "harbor", "river"),
]
_HANG_S = 5.0


def config(**overrides: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **overrides)


def paragraph(seed: int, sentences: int = 4) -> str:
    rng = random.Random(seed)
    text = " ".join(
        " ".join(rng.choice(_WORDS) for _ in range(12)).capitalize() + "." for _ in range(sentences)
    )
    return f"P{seed}x {text}"


def long_text(chars: int) -> str:
    """Paragraphs totalling at least ``chars`` characters."""
    paras: list[str] = []
    while sum(len(p) + 2 for p in paras) < chars:
        paras.append(paragraph(len(paras)))
    return "\n\n".join(paras)


class Recorder:
    def __init__(self) -> None:
        self.stats: list[TranslateStats] = []

    def on_translate(self, stats: TranslateStats) -> None:
        self.stats.append(stats)


async def run_with(
    q: str,
    fake: FakeEngine,
    cfg: Config,
    *,
    observer: Recorder | None = None,
    started: float | None = None,
) -> RunResult:
    llm = LLMClient(url="http://e", model="m", http_client=fake)  # type: ignore[arg-type]
    job = make_job(q=q, fmt="text", source_code="en", target_code="ru", detected=None, config=cfg)
    return await run_translation(
        job, config=cfg, llm=llm, engine=make_info(fake), observer=observer, started=started
    )


def hang_unless(marker: str) -> Any:
    """Units holding ``marker`` pass at once; every other unit hangs for 5 s."""

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply() if marker in unit else Reply(delay_s=_HANG_S)

    return reply


# --- parallel cap ---------------------------------------------------------------------------


async def test_parallel_cap_four() -> None:
    fake = FakeEngine(reply=lambda unit, payload: Reply(delay_s=0.05))
    res, fake = await run(long_text(80000), engine=fake)
    assert len(fake.chats) >= 12
    assert fake.max_in_flight == 4
    assert res.fallback is None


async def test_parallel_one_is_sequential() -> None:
    fake = FakeEngine(reply=lambda unit, payload: Reply(delay_s=0.01))
    res, fake = await run(long_text(30000), config=config(split_parallel=1), engine=fake)
    assert len(fake.chats) >= 4
    assert fake.max_in_flight == 1
    assert res.fallback is None


# --- call limit and engine-failure stop -----------------------------------------------------


async def test_call_limit_stops_new_calls_and_64th_finishes() -> None:
    q = long_text(30000)
    fake = FakeEngine()

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        # Every unit of two or more paragraphs drops its last one (forced repair), except
        # the 64th call, which passes.
        if len(fake.chats) == 64 or count_paragraphs(unit) < 2:
            return Reply(delay_s=0.001)
        return Reply(content=fake_translate(unit.rsplit("\n\n", 1)[0]), delay_s=0.001)

    fake.reply = reply
    res, fake = await run(q, engine=fake)
    assert len(fake.chats) == 64
    assert res.stats.calls == 64
    assert fake_translate(fake.units[63]) in res.translated
    assert res.stats.filled_units > 0
    assert res.fallback == "incomplete"
    assert 0 < res.untranslated_chars < len(q)


async def test_three_engine_failures_stop_new_calls_rest_filled_llm_error() -> None:
    q = long_text(20000)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply() if "P0x " in unit else Reply(status=503)

    fake = FakeEngine(reply=reply)
    # One call at a time: no call is running when the third failure lands.
    res, fake = await run(q, config=config(split_parallel=1), engine=fake)
    assert len(set(fake.units)) >= 4
    assert len(fake.chats) == 1 + runner.MAX_ENGINE_FAILURES
    assert res.stats.engine_failures == runner.MAX_ENGINE_FAILURES
    assert res.fallback == "llm_error"
    passed = next(u for u in fake.units if "P0x " in u)
    assert fake_translate(passed) in res.translated
    assert res.untranslated_chars == sum(len(u) for u in set(fake.units) if "P0x " not in u)


# --- deadline -------------------------------------------------------------------------------


async def test_deadline_cancels_running_calls_and_fills() -> None:
    q = long_text(20000)
    fake = FakeEngine(reply=hang_unless("P0x "))
    t0 = time.monotonic()
    res, fake = await run(q, config=config(split_deadline_s=0.5), engine=fake)
    assert time.monotonic() - t0 < 2.0
    assert fake.cancelled >= 1
    assert res.fallback == "incomplete"
    passed = next(u for u in fake.units if "P0x " in u)
    assert fake_translate(passed) in res.translated
    assert res.untranslated_chars > 0


async def test_deadline_with_nothing_passed_is_llm_timeout() -> None:
    q = long_text(20000)
    fake = FakeEngine(reply=lambda unit, payload: Reply(delay_s=_HANG_S))
    t0 = time.monotonic()
    res, fake = await run(q, config=config(split_deadline_s=0.5), engine=fake)
    assert time.monotonic() - t0 < 2.0
    assert fake.cancelled >= 1
    assert res.translated == q
    assert res.fallback == "llm_timeout"
    assert res.untranslated_chars == len(q)


async def test_engine_failure_beats_deadline_when_nothing_passed() -> None:
    q = long_text(10000)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(status=503) if "P0x " in unit else Reply(delay_s=_HANG_S)

    fake = FakeEngine(reply=reply)
    with pytest.raises(LlmError) as info:
        await run(q, config=config(split_deadline_s=0.5), engine=fake)
    assert len(set(fake.units)) == 2
    assert sum("P0x " in u for u in fake.units) == 2
    assert fake.cancelled == 1
    assert info.value.upstream_status == 503


async def test_deadline_does_not_cancel_whole_first_attempt() -> None:
    q = paragraph(1)
    fake = FakeEngine(reply=lambda unit, payload: Reply(delay_s=0.3))
    res, fake = await run(q, config=config(split_deadline_s=0.1), engine=fake)
    assert len(fake.chats) == 1
    assert fake.timeouts == [None]
    assert fake.cancelled == 0
    assert res.fallback is None
    assert res.translated == fake_translate(q)


async def test_later_calls_timeout_bounded_by_time_left() -> None:
    deadline_s = 30.0
    cfg = config(split_deadline_s=deadline_s)

    # Cut units: every call is bounded by the time left from ``started``.
    sent: list[float] = []

    def stamp(unit: str, payload: dict[str, Any]) -> Reply:
        sent.append(time.monotonic())
        return Reply()

    started = time.monotonic() - 10.0
    fake = FakeEngine(reply=stamp)
    res = await run_with(long_text(20000), fake, cfg, started=started)
    assert res.fallback is None
    assert len(fake.chats) > 1
    for timeout, at in zip(fake.timeouts, sent, strict=True):
        read = getattr(timeout, "read", None)
        assert read is not None
        assert 0 < read <= deadline_s - (at - started) + 0.01
        assert read <= deadline_s - 10.0

    # A fitting text whose first answer fails: the first call is unbounded, the rest bounded.
    q = "\n\n".join(paragraph(i, 2) for i in range(6))

    def drop_last(unit: str, payload: dict[str, Any]) -> Reply:
        sent.append(time.monotonic())
        if unit == q:
            return Reply(content=fake_translate(q.rsplit("\n\n", 1)[0]))
        return Reply()

    sent.clear()
    started = time.monotonic() - 10.0
    fake = FakeEngine(reply=drop_last)
    res = await run_with(q, fake, cfg, started=started)
    assert res.fallback is None
    assert len(fake.chats) > 1
    assert fake.timeouts[0] is None
    for timeout, at in zip(fake.timeouts[1:], sent[1:], strict=True):
        read = getattr(timeout, "read", None)
        assert read is not None
        assert 0 < read <= deadline_s - (at - started) + 0.01


async def test_deadline_zero_means_no_limit() -> None:
    res, fake = await run(long_text(20000), config=config(split_deadline_s=0))
    assert len(fake.chats) > 1
    assert fake.timeouts == [None] * len(fake.chats)
    assert res.fallback is None


async def test_call_timeout_at_deadline_is_the_deadline_not_an_engine_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The engine honours the call's timeout: the bounded read timeout fires just before the
    # runner's own cancellation. That is the deadline, not an engine failure: no resend.
    # The margins are widened for a loaded host: the timeout fires 0.1 s early, inside a
    # 0.25 s tolerance, and 0.4 s before a 0.5 s deadline would cancel it.
    monkeypatch.setattr(runner, "_DEADLINE_TOLERANCE_S", 0.25)
    q = long_text(10000)
    fake = FakeEngine(reply=hang_unless("P0x "), timeout_early_s=0.1)
    res, fake = await run(q, config=config(split_deadline_s=0.5), engine=fake)
    hanging = [u for u in fake.units if "P0x " not in u]
    assert len(hanging) == 1
    assert fake.cancelled == 0
    assert res.stats.engine_failures == 0
    assert res.fallback == "incomplete"
    assert res.untranslated_chars == len(hanging[0])

    fake = FakeEngine(reply=lambda unit, payload: Reply(delay_s=_HANG_S), timeout_early_s=0.1)
    res, fake = await run(q, config=config(split_deadline_s=0.5), engine=fake)
    assert len(fake.chats) == len(set(fake.units)) == 2
    assert fake.cancelled == 0
    assert res.stats.engine_failures == 0
    assert res.translated == q
    assert res.fallback == "llm_timeout"
    assert res.untranslated_chars == len(q)


async def test_call_timeout_well_before_deadline_is_an_engine_failure() -> None:
    # The engine's own timeout, long before the 300 s deadline, stays an engine failure.
    q = long_text(10000)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply() if "P0x " in unit else Reply(exc=httpx.ReadTimeout("read timed out"))

    res, fake = await run(q, engine=FakeEngine(reply=reply))
    failing = [u for u in fake.units if "P0x " not in u]
    assert len(failing) == 2 and failing[0] == failing[1]
    assert res.stats.engine_failures == 2
    assert res.fallback == "llm_error"


# --- cancellation and count cap -------------------------------------------------------------


async def test_cancelling_the_run_cancels_every_call() -> None:
    fake = FakeEngine(reply=lambda unit, payload: Reply(delay_s=_HANG_S))
    recorder = Recorder()
    task = asyncio.create_task(run_with(long_text(80000), fake, config(), observer=recorder))
    async with asyncio.timeout(5):
        while fake.in_flight < 4:
            await asyncio.sleep(0.005)
    chats = len(fake.chats)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert fake.cancelled == 4
    await asyncio.sleep(0.05)
    assert len(fake.chats) == chats
    assert fake.in_flight == 0
    assert recorder.stats == []


async def test_count_calls_capped_per_request() -> None:
    # Counts overlap as with a real engine: every first-cut unit is counted before any call
    # starts, and every unit above the byte bound is halved again and again.
    cfg = config(split_max_calls=2)
    fake = FakeEngine(tokenize_delay_s=0.001)
    res, fake = await run(long_text(100000), config=cfg, engine=fake)
    assert fake.tokenize_calls <= runner.MAX_COUNTS_PER_REQUEST_FACTOR * cfg.split_max_calls
    assert len(fake.chats) == 2
    assert res.stats.units_cut > 8
    assert res.fallback == "incomplete"
