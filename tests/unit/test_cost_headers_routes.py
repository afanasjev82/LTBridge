"""``/translate`` and ``/bridge/info`` with the cost headers (cost protocol 1, v0.6.0).

A request that asks (``X-Translate-Stats: 1``) gets the cost family after the headers of
protocol 1; a request that does not ask gets the response of today. Each case drives
``create_router`` as raw ASGI over the fake engine, so the headers seen are those on the wire.
The clock of a call start is ``ltbridge.core.prices.utc_now``, replaced here. Every text is
synthetic. The cases name the rows of "Computation cases" of ``docs/cost-headers.md``.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterator
from typing import Any, cast

import httpx
import pytest
from litestar.testing import TestClient
from ltbridge.config import Config
from ltbridge.core import prices
from ltbridge.llm_client import LLMClient
from ltbridge.pipeline.engine import EngineInfo
from ltbridge.pipeline.runner import make_job, run_translation
from ltbridge.server import streaming

from tests.unit.fake_engine import FakeEngine, Reply, post_translate, translate_app

ASK = [(b"x-translate-stats", b"1")]
_SHORT: dict[str, Any] = {"q": "Short text to translate.", "source": "en", "target": "ru"}
SATURDAY = dt.datetime(2027, 1, 2, 2, 0, tzinfo=dt.UTC)
MONDAY_PEAK = dt.datetime(2027, 1, 4, 3, 59, 59, tzinfo=dt.UTC)
MONDAY_BASE = dt.datetime(2027, 1, 4, 4, 0, 0, tzinfo=dt.UTC)

PRICE_M: dict[str, Any] = {
    "id": "m",
    "currency": "USD",
    "effective": "2026-09-10",
    "input": "0.15",
    "cachedInput": "0.003",
    "output": "0.60",
    "bands": [
        {
            "days": [1, 2, 3, 4, 5],
            "startHour": 1,
            "endHour": 4,
            "input": "0.30",
            "cachedInput": "0.006",
            "output": "1.20",
        }
    ],
}
VLLM_PRICING = {
    "prompt": "0.00000015",
    "completion": "0.0000006",
    "input_cache_read": "0.000000003",
    "currency": "USD",
}
#: The usage of the second vLLM request of the document: 603 prompt (576 cached), 600 output.
CACHED_REPLY = Reply(
    prompt_tokens=603,
    completion_tokens=600,
    usage_extra={"prompt_tokens_details": {"cached_tokens": 576}},
)


def _config(*models: dict[str, Any], prices_text: str | None = None, **overrides: Any) -> Config:
    text = json.dumps({"models": list(models)}) if prices_text is None else prices_text
    return Config(
        llm_url="http://e", llm_model="m", prices=text if models or prices_text else "", **overrides
    )


@pytest.fixture(autouse=True)
def _saturday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prices, "utc_now", lambda: SATURDAY)


def family(h: dict[str, str]) -> dict[str, str]:
    """The cost family of ``h`` (lower-case names)."""
    names = {
        name.lower()
        for name in (
            "X-Translate-Cost-Protocol",
            "X-Translate-Tokens-In-Cached",
            "X-Translate-Tokens-Reasoning",
            "X-Translate-Cost",
            "X-Translate-Cost-Currency",
            "X-Translate-Cost-Source",
            "X-Translate-Cost-Date",
        )
    }
    return {k: v for k, v in h.items() if k in names}


async def _ask(
    config: Config, engine: FakeEngine, payload: dict[str, Any] = _SHORT, **kwargs: Any
) -> dict[str, str]:
    h: dict[str, str] = {}
    status, _streamed, _chunks = await post_translate(
        config, engine, payload, headers=ASK, response_headers=h, **kwargs
    )
    assert status == 200
    return h


def _long_text(paragraphs: int = 12) -> str:
    return "\n\n".join(
        " ".join(
            f"Lorem ipsum dolor sit amet number {p * 5 + s} consectetur adipiscing elit."
            for s in range(5)
        )
        for p in range(paragraphs)
    )


# --- /translate ---------------------------------------------------------------------------------


@pytest.mark.parametrize("split", [True, False], ids=["split_on", "split_off"])
async def test_a_configured_price_gives_the_full_cost_group(split: bool) -> None:
    """The second vLLM request of the document, at the configured base rates (a Saturday).

    MUTATION: ``_with_cost`` returns ``p1`` alone -> observed red (both ids).
    """
    engine = FakeEngine(reply=lambda unit, payload: CACHED_REPLY)
    h = await _ask(_config(PRICE_M, split_enabled=split), engine)
    assert family(h) == {
        "x-translate-cost-protocol": "1",
        "x-translate-tokens-in-cached": "576",
        "x-translate-cost": "365778",
        "x-translate-cost-currency": "USD",
        "x-translate-cost-source": "config",
        "x-translate-cost-date": "2026-09-10",
    }
    assert h["x-translate-tokens-in"] == "603" and h["x-translate-tokens-out"] == "600"
    # The family follows the headers of protocol 1 in the response.
    names = list(h)
    assert names.index("x-translate-cost-protocol") > names.index("x-translate-stats")


async def test_the_price_of_the_engine() -> None:
    """The worked example "a vLLM engine with the price of the engine"."""
    engine = FakeEngine(reply=lambda unit, payload: CACHED_REPLY, pricing=VLLM_PRICING)
    h = await _ask(_config(), engine)
    assert family(h) == {
        "x-translate-cost-protocol": "1",
        "x-translate-tokens-in-cached": "576",
        "x-translate-cost": "365778",
        "x-translate-cost-currency": "USD",
        "x-translate-cost-source": "engine",
    }


async def test_a_configured_price_wins_over_the_engine_price_as_a_whole() -> None:
    """MUTATION: ``Pricing.price_for`` asks the engine first -> observed red."""
    engine = FakeEngine(reply=lambda unit, payload: CACHED_REPLY, pricing=VLLM_PRICING)
    h = await _ask(_config({**PRICE_M, "input": "0.30"}), engine)
    assert h["x-translate-cost-source"] == "config"
    assert h["x-translate-cost"] == str(576 * 3 + 27 * 300 + 600 * 600)


async def test_with_the_split_off_only_the_configuration_applies() -> None:
    """No model list is read for a request with the split off, so no engine price."""
    engine = FakeEngine(reply=lambda unit, payload: CACHED_REPLY, pricing=VLLM_PRICING)
    h = await _ask(_config(split_enabled=False), engine)
    assert family(h) == {"x-translate-cost-protocol": "1", "x-translate-tokens-in-cached": "576"}
    assert engine.models_calls == 0


async def test_case_no_price() -> None:
    """A model id with no price: the token kinds as rules 3 and 4, no cost group."""
    reply = Reply(
        prompt_tokens=603,
        completion_tokens=600,
        usage_extra={
            "prompt_tokens_details": {"cached_tokens": 576},
            "completion_tokens_details": {"reasoning_tokens": 85},
        },
    )
    engine = FakeEngine(reply=lambda unit, payload: reply)
    h = await _ask(_config({**PRICE_M, "id": "another-model"}), engine)
    assert family(h) == {
        "x-translate-cost-protocol": "1",
        "x-translate-tokens-in-cached": "576",
        "x-translate-tokens-reasoning": "85",
    }


async def test_the_token_kinds_come_only_with_the_token_pair() -> None:
    """No output count: protocol 1 sends no token pair, so no token kind and no cost.

    MUTATION: ``tokens_pair`` always True in ``_with_cost`` -> observed red.
    """
    reply = Reply(prompt_tokens=603, usage_extra={"prompt_tokens_details": {"cached_tokens": 5}})
    engine = FakeEngine(reply=lambda unit, payload: reply)
    h = await _ask(_config(PRICE_M), engine)
    assert "x-translate-tokens-in" not in h
    assert family(h) == {"x-translate-cost-protocol": "1"}


async def test_case_cached_needed() -> None:
    """Cached not known and a cached rate that is not the input rate: no cost, no cached."""
    engine = FakeEngine(reply=lambda unit, payload: Reply(prompt_tokens=10, completion_tokens=5))
    h = await _ask(_config(PRICE_M), engine)
    assert family(h) == {"x-translate-cost-protocol": "1"}


async def test_case_cached_too_large() -> None:
    reply = Reply(
        prompt_tokens=603,
        completion_tokens=600,
        usage_extra={"prompt_tokens_details": {"cached_tokens": 700}},
    )
    h = await _ask(_config(PRICE_M), FakeEngine(reply=lambda unit, payload: reply))
    assert family(h) == {"x-translate-cost-protocol": "1"}


@pytest.mark.parametrize("prices_text", [None, "not json"], ids=["no_price", "not_valid"])
async def test_case_no_call(prices_text: str | None) -> None:
    """Source equals target: the cost 0 and no other header of the family (rule 6), with or
    without a price, and with a table that is not valid ("no call", "no call, no price").

    MUTATION: the source-equals-target path passes ``calls=1`` -> observed red.
    """
    payload = {"q": "same", "source": "en", "target": "en"}
    config = _config(PRICE_M) if prices_text is None else _config(prices_text=prices_text)
    h = await _ask(config, FakeEngine(), payload)
    assert family(h) == {"x-translate-cost-protocol": "1", "x-translate-cost": "0"}
    assert h["x-translate-calls"] == "0"


async def test_a_table_that_is_not_valid_gives_no_price_of_either_source(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """MUTATION: ``Pricing.price_for`` without the ``valid`` test -> observed red."""
    engine = FakeEngine(reply=lambda unit, payload: CACHED_REPLY, pricing=VLLM_PRICING)
    bad = json.dumps({"models": [{**PRICE_M, "cached_input": "0.003"}]})
    h = await _ask(_config(prices_text=bad), engine)
    assert family(h) == {"x-translate-cost-protocol": "1", "x-translate-tokens-in-cached": "576"}
    assert any("models[0].cached_input" in r.getMessage() for r in caplog.records)


async def test_case_free_price() -> None:
    free = {**PRICE_M, "input": "0", "cachedInput": "0", "output": "0", "bands": []}
    engine = FakeEngine(reply=lambda unit, payload: CACHED_REPLY)
    h = await _ask(_config(free), engine)
    assert (h["x-translate-cost"], h["x-translate-cost-currency"]) == ("0", "USD")
    assert h["x-translate-cost-source"] == "config"


async def test_case_too_large() -> None:
    huge = {
        **PRICE_M,
        "input": "1000000",
        "cachedInput": "1000000",
        "output": "1000000",
        "bands": [],
    }
    reply = Reply(prompt_tokens=1_000_000, completion_tokens=0)
    h = await _ask(_config(huge), FakeEngine(reply=lambda unit, payload: reply))
    assert family(h) == {"x-translate-cost-protocol": "1"}
    reply = Reply(prompt_tokens=999_999, completion_tokens=0)
    h = await _ask(_config(huge), FakeEngine(reply=lambda unit, payload: reply))
    assert h["x-translate-cost"] == "999999000000000"


async def test_case_one_answer_without_usage() -> None:
    """Two or more answers of a cut text, one with no ``usage``: no token pair, no cost."""
    seen: list[str] = []

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        seen.append(unit)
        if len(seen) == 1:
            return Reply(usage=False)
        return Reply(completion_tokens=3)

    engine = FakeEngine(max_model_len=2048, reply=reply)
    free = {**PRICE_M, "input": "0.15", "cachedInput": "0.15", "bands": []}
    payload = {"q": _long_text(), "source": "en", "target": "ru"}
    h = await _ask(_config(free), engine, payload)
    assert len(engine.chats) >= 2
    assert "x-translate-tokens-in" not in h and "x-translate-tokens-out" not in h
    assert family(h) == {"x-translate-cost-protocol": "1"}


async def test_a_cut_text_adds_the_cost_of_each_call() -> None:
    """Cached rate equal to the input rate: the cost needs no cached count."""
    engine = FakeEngine(max_model_len=2048, reply=lambda unit, payload: Reply(completion_tokens=3))
    flat = {**PRICE_M, "input": "0.15", "cachedInput": "0.15", "bands": []}
    payload = {"q": _long_text(), "source": "en", "target": "ru"}
    h = await _ask(_config(flat), engine, payload)
    calls = len(engine.chats)
    assert calls >= 2 and h["x-translate-calls"] == str(calls)
    prompt = int(h["x-translate-tokens-in"])
    assert h["x-translate-cost"] == str(prompt * 150 + 3 * calls * 600)
    assert "x-translate-tokens-in-cached" not in h


async def test_a_raised_run_has_only_the_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exact value 7. MUTATION: the raised path sends ``cost_headers(cost=0)`` -> observed red."""
    monkeypatch.setattr(streaming, "GRACE_PERIOD_S", 0.05)
    engine = FakeEngine(reply=lambda unit, payload: Reply(delay_s=0.3, status=502))
    h = await _ask(_config(PRICE_M), engine)
    assert family(h) == {"x-translate-cost-protocol": "1"}


async def test_a_request_that_does_not_ask_gets_no_cost_header() -> None:
    engine = FakeEngine(reply=lambda unit, payload: CACHED_REPLY, pricing=VLLM_PRICING)
    h: dict[str, str] = {}
    status, _streamed, _chunks = await post_translate(
        _config(PRICE_M), engine, _SHORT, response_headers=h
    )
    assert status == 200
    assert not [name for name in h if name.startswith("x-translate-")]


async def test_the_statistics_switch_off_sends_no_cost_header() -> None:
    engine = FakeEngine(reply=lambda unit, payload: CACHED_REPLY)
    h = await _ask(_config(PRICE_M, stats_headers=False), engine)
    assert not [name for name in h if name.startswith("x-translate-")]


# --- the price at the start of each call (runner) -----------------------------------------------


class _PricingSeq:
    """A pricing stub: ``price_for`` gives the next price of ``seq`` (the last one again)."""

    def __init__(self, seq: list[prices.Price | None]) -> None:
        self.seq = seq
        self.asked: list[str] = []

    def price_for(self, model_id: str) -> prices.Price | None:
        self.asked.append(model_id)
        return self.seq.pop(0) if len(self.seq) > 1 else self.seq[0]


async def _run_cut(
    pricing: Any,
    starts: list[dt.datetime] | None = None,
    monkeypatch: pytest.MonkeyPatch | None = None,
) -> Any:
    engine = FakeEngine(
        max_model_len=2048,
        reply=lambda unit, payload: Reply(
            prompt_tokens=100,
            completion_tokens=10,
            usage_extra={"prompt_tokens_details": {"cached_tokens": 0}},
        ),
    )
    config = Config(llm_url="http://e", llm_model="m", split_parallel=1)
    llm = LLMClient(url="http://e", model="m", http_client=cast(httpx.AsyncClient, engine))
    if starts is not None and monkeypatch is not None:
        times: Iterator[dt.datetime] = iter(starts + [starts[-1]] * 100)
        monkeypatch.setattr(prices, "utc_now", lambda: next(times))
    job = make_job(
        q=_long_text(), fmt="text", source_code="en", target_code="ru", detected=None, config=config
    )
    result = await run_translation(
        job, config=config, llm=llm, engine=EngineInfo(llm), pricing=pricing
    )
    return result.stats, engine


async def test_case_two_currencies() -> None:
    """The engine's price is USD at the start of the first call and EUR at the second.

    MUTATION: the price read one time per request (not at each call start) -> observed red.
    """
    usd = prices.engine_price(VLLM_PRICING)
    eur = prices.engine_price({**VLLM_PRICING, "currency": "EUR"})
    pricing = _PricingSeq([usd, eur])
    stats, engine = await _run_cut(pricing)
    assert len(engine.chats) >= 2 and len(pricing.asked) == len(engine.chats)
    assert stats.cost is None
    assert stats.cached_tokens == 0


async def test_each_call_uses_the_band_at_its_start(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cases "band start" and "band end": the first call starts at 03:59:59 (peak), the others
    at 04:00:00 (base)."""
    price = prices.parse_price_table(json.dumps({"models": [PRICE_M]})).get("m")
    stats, engine = await _run_cut(_PricingSeq([price]), [MONDAY_PEAK, MONDAY_BASE], monkeypatch)
    calls = len(engine.chats)
    assert calls >= 2
    expected = (100 * 300 + 10 * 1200) + (calls - 1) * (100 * 150 + 10 * 600)
    assert stats.cost == prices.Cost(expected, "USD", "config", "2026-09-10")


async def test_a_run_without_pricing_has_no_cost() -> None:
    stats, _engine = await _run_cut(None)
    assert stats.cost is None and stats.cached_tokens == 0


# --- GET /bridge/info ---------------------------------------------------------------------------


def _info(config: Config, engine: FakeEngine, model: str = "m") -> Any:
    app, _llm = translate_app(config, engine, model=model)
    with TestClient(app=app) as client:
        return client.get("/bridge/info").json()["price"]


def test_info_price_of_the_configuration() -> None:
    """MUTATION: ``price_info`` drops ``bands`` -> observed red."""
    got = _info(_config(PRICE_M), FakeEngine(pricing=VLLM_PRICING))
    assert got == {
        "source": "config",
        "currency": "USD",
        "effective": "2026-09-10",
        "input": "0.15",
        "cachedInput": "0.003",
        "output": "0.60",
        "bands": PRICE_M["bands"],
        "noBandDates": [],
    }


def test_info_price_of_the_engine() -> None:
    got = _info(_config(), FakeEngine(pricing=VLLM_PRICING))
    assert got == {
        "source": "engine",
        "currency": "USD",
        "effective": None,
        "input": "0.15",
        "cachedInput": "0.003",
        "output": "0.6",
        "bands": [],
        "noBandDates": [],
    }


def test_info_price_is_null_without_a_price() -> None:
    assert _info(_config(), FakeEngine()) is None
    # Another row's price is never used for the model id.
    assert _info(_config(), FakeEngine(pricing=VLLM_PRICING), model="zz") is None
    assert _info(_config(prices_text="{"), FakeEngine(pricing=VLLM_PRICING)) is None
    assert _info(_config(split_enabled=False), FakeEngine(pricing=VLLM_PRICING)) is None
    assert _info(_config(PRICE_M, split_enabled=False), FakeEngine())["source"] == "config"


def test_info_engine_down_waits_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """The limit and the price share one read: a hanging engine costs one first-read wait."""
    import time

    app, _llm = translate_app(_config(), FakeEngine(models="hang"))
    with TestClient(app=app) as client:
        start = time.monotonic()
        body = client.get("/bridge/info").json()
        assert time.monotonic() - start < 0.9
    assert body["price"] is None and body["model"]["maxModelLen"] is None
