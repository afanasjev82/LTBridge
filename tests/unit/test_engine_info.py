"""EngineInfo: the engine limit cache (shared, shielded first read) and /tokenize failure memory."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any, cast

import pytest
from ltbridge.llm_client import HelperCallError, LLMClient, TokenCount
from ltbridge.pipeline import engine
from ltbridge.pipeline.engine import EngineInfo


class Clock:
    """A fake monotonic clock: ``now[0]`` is the time."""

    def __init__(self) -> None:
        self.now = [1000.0]

    def __call__(self) -> float:
        return self.now[0]

    def advance(self, seconds: float) -> None:
        self.now[0] += seconds


Step = Callable[[], Any]


class StubLLM:
    """Duck-typed helper client: each call pops its next behaviour from a queue.

    A behaviour is a value (returned), an exception instance (raised), or an
    ``asyncio.Event`` (the call waits on it, then pops the next behaviour).
    An empty queue repeats ``default``.
    """

    def __init__(self, limits: list[Any] | None = None, counts: list[Any] | None = None) -> None:
        self.limits: list[Any] = list(limits or [])
        self.counts: list[Any] = list(counts or [])
        self.default_limit: Any = 8192
        self.default_count: Any = TokenCount(10, None)
        self.reads = 0
        self.tokenize_calls = 0
        self.timeouts: list[float] = []

    @staticmethod
    async def _play(queue: list[Any], default: Any) -> Any:
        while True:
            step = queue.pop(0) if queue else default
            if isinstance(step, asyncio.Event):
                await step.wait()
                continue
            if isinstance(step, BaseException):
                raise step
            return step

    async def read_model_limit(self, *, timeout_s: float) -> int | None:
        self.reads += 1
        self.timeouts.append(timeout_s)
        return cast("int | None", await self._play(self.limits, self.default_limit))

    async def tokenize(self, system: str, user: str, *, timeout_s: float) -> TokenCount:
        self.tokenize_calls += 1
        self.timeouts.append(timeout_s)
        return cast(TokenCount, await self._play(self.counts, self.default_count))


def make(stub: StubLLM, clock: Clock | None = None) -> EngineInfo:
    return EngineInfo(cast(LLMClient, stub), clock=clock or Clock())


async def settle() -> None:
    """Let background tasks run to completion (they never wait on the fake clock)."""
    for _ in range(5):
        await asyncio.sleep(0)


async def test_first_request_waits_for_limit_read() -> None:
    stub = StubLLM()
    info = make(stub)
    assert await info.model_limit() == 8192
    assert stub.reads == 1
    assert stub.timeouts == [engine.HELPER_TIMEOUT_S]
    assert info.small_budget_warned is False


async def test_concurrent_first_requests_share_one_read() -> None:
    gate = asyncio.Event()
    stub = StubLLM(limits=[gate, 8192])
    info = make(stub)
    tasks = [asyncio.create_task(info.model_limit()) for _ in range(5)]
    await settle()
    gate.set()
    assert await asyncio.gather(*tasks) == [8192] * 5
    assert stub.reads == 1


async def test_cancelled_waiter_does_not_cancel_shared_read() -> None:
    gate = asyncio.Event()
    stub = StubLLM(limits=[gate, 8192])
    info = make(stub)
    first = asyncio.create_task(info.model_limit())
    second = asyncio.create_task(info.model_limit())
    await settle()
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    gate.set()
    assert await second == 8192
    assert stub.reads == 1


async def test_fresh_limit_is_not_reread() -> None:
    clock = Clock()
    stub = StubLLM()
    info = make(stub, clock)
    assert await info.model_limit() == 8192
    clock.advance(59)
    assert await info.model_limit() == 8192
    await settle()
    assert stub.reads == 1


async def test_stale_limit_refreshed_in_background_without_waiting() -> None:
    clock = Clock()
    gate = asyncio.Event()
    stub = StubLLM(limits=[8192, gate, 4096])
    info = make(stub, clock)
    assert await info.model_limit() == 8192
    clock.advance(61)
    started = time.monotonic()
    assert await info.model_limit() == 8192
    assert time.monotonic() - started < 0.1
    await settle()
    assert stub.reads == 2
    # Still stale while the refresh hangs: no second refresh starts.
    assert await info.model_limit() == 8192
    await settle()
    assert stub.reads == 2
    gate.set()
    await settle()
    assert await info.model_limit() == 4096
    await settle()
    assert stub.reads == 2


async def test_failed_refresh_keeps_old_value() -> None:
    clock = Clock()
    stub = StubLLM(limits=[8192, HelperCallError(503)])
    info = make(stub, clock)
    assert await info.model_limit() == 8192
    clock.advance(61)
    assert await info.model_limit() == 8192
    await settle()
    assert stub.reads == 2
    assert await info.model_limit() == 8192


async def test_never_read_failure_holds_5s() -> None:
    clock = Clock()
    stub = StubLLM(limits=[HelperCallError(None)])
    info = make(stub, clock)
    assert await info.model_limit() is None
    assert stub.reads == 1
    clock.advance(4)
    assert await info.model_limit() is None
    assert stub.reads == 1
    clock.advance(1.1)
    assert await info.model_limit() == 8192
    assert stub.reads == 2


async def test_never_read_hanging_read_waits_at_most_helper_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(engine, "HELPER_TIMEOUT_S", 0.2)

    class Hanging(StubLLM):
        async def read_model_limit(self, *, timeout_s: float) -> int | None:
            self.reads += 1
            await asyncio.sleep(10)
            return 8192

    stub = Hanging()
    info = make(stub)
    started = time.monotonic()
    assert await info.model_limit() is None
    assert time.monotonic() - started < 0.7
    assert stub.reads == 1


async def test_tokenize_success_returns_count_and_updates_limit() -> None:
    stub = StubLLM(counts=[TokenCount(57, 4096)])
    info = make(stub)
    assert await info.count("system", "user") == 57
    assert stub.timeouts == [engine.HELPER_TIMEOUT_S]
    assert await info.model_limit() == 4096
    assert stub.reads == 0


async def test_tokenize_without_limit_leaves_limit_unread() -> None:
    stub = StubLLM(counts=[TokenCount(57, None)])
    info = make(stub)
    assert await info.count("system", "user") == 57
    assert await info.model_limit() == 8192
    assert stub.reads == 1


@pytest.mark.parametrize("status", [404, 405])
async def test_tokenize_404_and_405_held_60s(status: int) -> None:
    clock = Clock()
    stub = StubLLM(counts=[HelperCallError(status)])
    info = make(stub, clock)
    assert await info.count("s", "u") is None
    assert stub.tokenize_calls == 1
    clock.advance(59)
    assert await info.count("s", "u") is None
    assert stub.tokenize_calls == 1
    clock.advance(2)
    assert await info.count("s", "u") == 10
    assert stub.tokenize_calls == 2


@pytest.mark.parametrize(
    "failure", [HelperCallError(500), HelperCallError(None), TimeoutError()],
    ids=["500", "transport", "timeout"],
)
async def test_tokenize_other_failures_held_5s(failure: BaseException) -> None:
    clock = Clock()
    stub = StubLLM(counts=[failure])
    info = make(stub, clock)
    assert await info.count("s", "u") is None
    clock.advance(4.9)
    assert await info.count("s", "u") is None
    assert stub.tokenize_calls == 1
    clock.advance(0.2)
    assert await info.count("s", "u") == 10
    assert stub.tokenize_calls == 2


async def test_tokenize_hanging_call_held_5s(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine, "HELPER_TIMEOUT_S", 0.05)
    clock = Clock()
    stub = StubLLM(counts=[asyncio.Event()])
    info = make(stub, clock)
    assert await info.count("s", "u") is None
    clock.advance(4.9)
    assert await info.count("s", "u") is None
    assert stub.tokenize_calls == 1


async def test_tokenize_probe_after_hold_is_single() -> None:
    clock = Clock()
    gate = asyncio.Event()
    stub = StubLLM(counts=[HelperCallError(500), gate, TokenCount(7, None)])
    info = make(stub, clock)
    assert await info.count("s", "u") is None
    clock.advance(5.1)
    probe = asyncio.create_task(info.count("s", "u"))
    await settle()
    started = time.monotonic()
    assert await info.count("s", "u") is None
    assert time.monotonic() - started < 0.1
    assert stub.tokenize_calls == 1 + 1
    gate.set()
    assert await probe == 7
    # The probe succeeded: concurrent callers count normally again.
    assert await asyncio.gather(info.count("s", "u"), info.count("s", "u")) == [10, 10]
    assert stub.tokenize_calls == 4


async def test_concurrent_counts_without_failure_all_call() -> None:
    gate = asyncio.Event()
    stub = StubLLM(counts=[gate])
    info = make(stub)
    first = asyncio.create_task(info.count("s", "u"))
    await settle()
    assert await info.count("s", "u") == 10
    gate.set()
    assert await first == 10
    assert stub.tokenize_calls == 2


async def test_helper_exceptions_of_any_type_never_raise() -> None:
    clock = Clock()
    stub = StubLLM(limits=[AttributeError("no get")], counts=[AttributeError("no post")])
    info = make(stub, clock)
    assert await info.model_limit() is None
    assert await info.count("s", "u") is None


async def test_client_without_helper_methods_never_raises() -> None:
    info = EngineInfo(cast(LLMClient, object()), clock=Clock())
    assert await info.model_limit() is None
    assert await info.count("s", "u") is None
