"""The engine's price in :class:`EngineInfo` (``docs/cost-headers.md``, "The engine's price").

The price comes from the ``GET /v1/models`` read of the limit, with its own age of 60 seconds:
a limit from ``/tokenize`` does not make the price younger (the ``_store_limit`` trap). A read
that fails keeps the last price; a read that succeeds with no usable price removes it.
"""

from __future__ import annotations

import asyncio
from typing import Any, cast

from ltbridge.llm_client import HelperCallError, LLMClient, ModelInfo, TokenCount
from ltbridge.pipeline import engine
from ltbridge.pipeline.engine import EngineInfo

PRICING = {"prompt": "0.00000015", "completion": "0.0000006", "input_cache_read": "0.000000003"}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class StubLLM:
    """``read_model_info`` plays ``infos`` in order (an exception is raised); then ``default``."""

    def __init__(self, infos: list[Any] | None = None, model: str = "m") -> None:
        self.model = model
        self.infos = list(infos or [])
        self.default: Any = ModelInfo(8192, PRICING, model)
        self.reads = 0

    async def read_model_info(self, *, timeout_s: float) -> ModelInfo:
        self.reads += 1
        step = self.infos.pop(0) if self.infos else self.default
        if isinstance(step, BaseException):
            raise step
        return cast(ModelInfo, step)

    async def read_model_limit(self, *, timeout_s: float) -> int | None:
        raise AssertionError("EngineInfo reads read_model_info when the client has it")

    async def tokenize(self, system: str, user: str, *, timeout_s: float) -> TokenCount:
        return TokenCount(10, 4096)


def make(stub: StubLLM, clock: Clock) -> EngineInfo:
    return EngineInfo(cast(LLMClient, stub), clock=clock)


async def settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def test_first_read_gives_the_price_and_the_limit() -> None:
    clock = Clock()
    stub = StubLLM()
    info = make(stub, clock)
    price = await info.price("m")
    assert price is not None and price.source == "engine" and price.currency == "USD"
    assert await info.model_limit() == 8192
    assert stub.reads == 1


async def test_a_limit_from_tokenize_does_not_make_the_price_younger() -> None:
    """The trap: ``count`` stores a limit with ``_store_limit``; the price keeps its own age.

    MUTATION: ``_price_stale`` reads ``_limit_at`` in place of ``_price_at`` -> observed red.
    """
    clock = Clock()
    stub = StubLLM(infos=[ModelInfo(8192, PRICING, "m"), ModelInfo(8192, None, "m")])
    info = make(stub, clock)
    assert await info.price("m") is not None
    clock.advance(61)
    assert await info.count("s", "u") == 10  # a fresh limit from /tokenize
    # The price is older than 60 s: the next call takes the held price and starts a read.
    assert info.engine_price("m") is not None
    await settle()
    assert stub.reads == 2
    assert info.engine_price("m") is None  # the read had no usable price: removed


async def test_a_fresh_price_is_not_read_again() -> None:
    clock = Clock()
    stub = StubLLM()
    info = make(stub, clock)
    await info.price("m")
    clock.advance(59)
    assert info.engine_price("m") is not None
    await settle()
    assert stub.reads == 1


async def test_a_failed_read_keeps_the_last_price_and_holds() -> None:
    """MUTATION: a failed read clears ``_price`` -> observed red."""
    clock = Clock()
    stub = StubLLM(infos=[ModelInfo(8192, PRICING, "m"), HelperCallError(503)])
    info = make(stub, clock)
    first = await info.price("m")
    clock.advance(61)
    assert info.engine_price("m") is first
    await settle()
    assert stub.reads == 2
    assert info.engine_price("m") is first
    await settle()
    assert stub.reads == 2  # the hold after a failed read
    clock.advance(engine.LIMIT_RETRY_HOLD_S + 0.1)
    info.engine_price("m")
    await settle()
    assert stub.reads == 3


async def test_a_price_of_another_model_id_is_never_used() -> None:
    clock = Clock()
    stub = StubLLM()
    info = make(stub, clock)
    assert await info.price("m") is not None
    assert info.engine_price("other") is None


async def test_a_read_with_no_limit_still_stores_the_price() -> None:
    clock = Clock()
    stub = StubLLM(infos=[ModelInfo(None, PRICING, "m")])
    info = make(stub, clock)
    assert await info.price("m") is not None
    assert await info.model_limit() is None


async def test_a_client_without_read_model_info_gives_no_price() -> None:
    class LimitOnly:
        model = "m"

        async def read_model_limit(self, *, timeout_s: float) -> int | None:
            return 4096

    info = EngineInfo(cast(LLMClient, LimitOnly()), clock=Clock())
    assert await info.model_limit() == 4096
    assert await info.price("m") is None
