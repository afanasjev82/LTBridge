"""Tests of ``ltbridge.core.prices``: the price table, the engine's price and the cost.

``docs/cost-headers.md`` is the contract. Each case of its table "Computation cases" has a test
here or in ``test_cost_headers_routes.py`` (named in the test text). Rates are per 1,000,000
tokens in the configuration and per token in an engine ``pricing`` object.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from ltbridge.core import prices
from ltbridge.core.prices import (
    CostTally,
    PriceTableError,
    call_cost,
    cost_arguments,
    engine_price,
    parse_price_table,
    plain,
    price_info,
    read_price_setting,
    round_cost,
)

UTC = dt.UTC

#: The DeepSeek example of the document, "Configuration".
DEEPSEEK: dict[str, Any] = {
    "id": "deepseek-flash",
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
        },
        {
            "days": [1, 2, 3, 4, 5],
            "startHour": 6,
            "endHour": 10,
            "input": "0.30",
            "cachedInput": "0.006",
            "output": "1.20",
        },
    ],
    "noBandDates": [],
}


def table(*models: dict[str, Any]) -> str:
    return json.dumps({"models": list(models)})


def price(**changes: Any) -> prices.Price:
    entry = {**DEEPSEEK, **changes}
    found = parse_price_table(table(entry)).get(entry["id"])
    assert found is not None
    return found


def flat(rate_in: str, rate_cached: str, rate_out: str) -> prices.Price:
    return price(input=rate_in, cachedInput=rate_cached, output=rate_out, bands=[])


def at(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text).replace(tzinfo=UTC)


SATURDAY = at("2027-01-02T02:00:00")
MONDAY = "2027-01-04"


def one_cost(p: prices.Price, start: dt.datetime, **counts: Any) -> int | None:
    tally = CostTally()
    tally.add(price=p, start=start, reasoning=None, **counts)
    cost = tally.cost
    return None if cost is None else cost.nano


# --- the configured table ----------------------------------------------------------------------


def test_the_example_of_the_document_is_valid() -> None:
    p = price()
    assert (p.source, p.currency, p.effective) == ("config", "USD", "2026-09-10")
    assert p.base == prices.Rates(Decimal(150), Decimal(3), Decimal(600))
    assert len(p.bands) == 2
    assert price_info(p) == {"source": "config", **{k: v for k, v in DEEPSEEK.items() if k != "id"}}


def test_an_empty_table_and_an_empty_setting() -> None:
    assert parse_price_table('{"models": []}').prices == {}
    for value in ("", "   "):
        got = read_price_setting(value)
        assert got.valid and got.prices == {}


@pytest.mark.parametrize(
    ("change", "place"),
    [
        ({"cached_input": "0.003"}, "models[0].cached_input"),
        ({"input": 0.15}, "models[0].input"),
        ({"input": "1e3"}, "models[0].input"),
        ({"input": ".5"}, "models[0].input"),
        ({"input": "0." + "1" * 31}, "models[0].input"),
        ({"output": "-1"}, "models[0].output"),
        ({"currency": "usd"}, "models[0].currency"),
        ({"currency": "USDT"}, "models[0].currency"),
        ({"effective": "2026-02-30"}, "models[0].effective"),
        ({"effective": "20260910"}, "models[0].effective"),
        ({"id": ""}, "models[0].id"),
        ({"id": 5}, "models[0].id"),
        ({"bands": {}}, "models[0].bands"),
        ({"noBandDates": ["2027-02-30"]}, "models[0].noBandDates[0]"),
        ({"noBandDates": ["2027-01-04", "2027-01-04"]}, "models[0].noBandDates[1]"),
        ({"noBandDates": "2027-01-04"}, "models[0].noBandDates"),
    ],
)
def test_a_bad_price_field_refuses_the_table(change: dict[str, Any], place: str) -> None:
    """MUTATION: ``fullmatch`` -> ``match`` in ``is_rate`` -> observed red (``1e3``, the
    32-character limit stays, so the other rate cases stay green).
    MUTATION: ``is_calendar_date`` tests the form only -> observed red (2026-02-30 cases)."""
    with pytest.raises(PriceTableError) as raised:
        parse_price_table(table({**DEEPSEEK, **change}))
    assert raised.value.place == place


@pytest.mark.parametrize("name", ["id", "currency", "effective", "input", "cachedInput", "output"])
def test_a_missing_price_field_refuses_the_table(name: str) -> None:
    entry = {k: v for k, v in DEEPSEEK.items() if k != name}
    with pytest.raises(PriceTableError) as raised:
        parse_price_table(table(entry))
    assert raised.value.place == f"models[0].{name}"


def _band(**changes: Any) -> dict[str, Any]:
    return {**DEEPSEEK["bands"][0], **changes}


@pytest.mark.parametrize(
    ("band", "place"),
    [
        (_band(days=[]), "models[0].bands[0].days"),
        (_band(days=[0]), "models[0].bands[0].days[0]"),
        (_band(days=[8]), "models[0].bands[0].days[0]"),
        (_band(days=[1, 1]), "models[0].bands[0].days[1]"),
        (_band(days=[True]), "models[0].bands[0].days[0]"),
        (_band(startHour=24), "models[0].bands[0].startHour"),
        (_band(startHour=1.0), "models[0].bands[0].startHour"),
        (_band(startHour=False), "models[0].bands[0].startHour"),
        (_band(endHour=25), "models[0].bands[0].endHour"),
        (_band(endHour=1), "models[0].bands[0].endHour"),
        (_band(endHour=True), "models[0].bands[0].endHour"),
        (_band(input=1), "models[0].bands[0].input"),
        (_band(extra=1), "models[0].bands[0].extra"),
        ({k: v for k, v in _band().items() if k != "output"}, "models[0].bands[0].output"),
    ],
)
def test_a_bad_band_refuses_the_table(band: dict[str, Any], place: str) -> None:
    """MUTATION: the bool test removed from ``_is_int`` -> observed red (2 cases:
    ``days=[True]`` and ``startHour=False``; ``endHour=True`` stays refused, because 1 is not
    above ``startHour`` 1)."""
    with pytest.raises(PriceTableError) as raised:
        parse_price_table(table({**DEEPSEEK, "bands": [band]}))
    assert raised.value.place == place


def test_bands_that_share_a_weekday_and_an_hour_refuse_the_table() -> None:
    """MUTATION: ``_overlap`` always False -> observed red."""
    first = _band(days=[1, 2], startHour=1, endHour=4)
    with pytest.raises(PriceTableError) as raised:
        parse_price_table(table({**DEEPSEEK, "bands": [first, _band(days=[2], startHour=3)]}))
    assert raised.value.place == "models[0].bands[1]"
    # A band that ends at the hour where the next one starts does not overlap it.
    touching = _band(days=[1, 2], startHour=4, endHour=6)
    parse_price_table(table({**DEEPSEEK, "bands": [first, touching]}))
    # The same hours on another weekday do not overlap.
    parse_price_table(table({**DEEPSEEK, "bands": [first, _band(days=[3], startHour=1)]}))


@pytest.mark.parametrize(
    ("text", "place"),
    [
        ("not json", "(not JSON)"),
        ("[]", "(top level)"),
        ("{}", "models"),
        ('{"models": {}}', "models"),
        ('{"models": [], "extra": 1}', "extra"),
        ('{"models": [5]}', "models[0]"),
    ],
)
def test_a_bad_top_level_refuses_the_table(text: str, place: str) -> None:
    with pytest.raises(PriceTableError) as raised:
        parse_price_table(text)
    assert raised.value.place == place


@pytest.mark.parametrize(
    ("old", "new", "place"),
    [
        ('{"models": [', '{"models": [], "models": [', "models (duplicate key)"),
        ('"id": ', '"id": "other", "id": ', "models[0].id (duplicate key)"),
        ('"output": "0.60"', '"output": "0.60", "output": "9"', "models[0].output (duplicate key)"),
        (
            '"endHour": 10',
            '"endHour": 10, "endHour": 10',
            "models[0].bands[1].endHour (duplicate key)",
        ),
    ],
)
def test_a_key_that_is_twice_in_an_object_refuses_the_table(old: str, new: str, place: str) -> None:
    """MUTATION: ``object_pairs_hook`` removed from ``json.loads`` -> observed red (4 cases)."""
    text = table(DEEPSEEK)
    assert text.count(old) == 1
    with pytest.raises(PriceTableError) as raised:
        parse_price_table(text.replace(old, new))
    assert raised.value.place == place


def test_two_prices_with_the_same_id_refuse_the_table() -> None:
    with pytest.raises(PriceTableError) as raised:
        parse_price_table(table(DEEPSEEK, DEEPSEEK))
    assert raised.value.place == "models[1].id"


def test_a_refused_value_logs_one_warning_with_the_place_and_no_value(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """MUTATION: the WARNING logs the value -> observed red."""
    secret_looking = "SYNTHETIC-VALUE-1234"
    value = table({**DEEPSEEK, "bands": [_band(endHour=25)], "id": secret_looking})
    with caplog.at_level(logging.WARNING, logger="ltbridge.prices"):
        got = read_price_setting(value)
    assert got.valid is False and got.get(secret_looking) is None
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert "--prices" in message and "LTBRIDGE_PRICES" in message
    assert "models[0].bands[0].endHour" in message
    assert secret_looking not in message


def test_an_at_value_reads_a_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "prices.json").write_text(table(DEEPSEEK), encoding="utf-8")
    assert read_price_setting(f"@{tmp_path / 'prices.json'}").get("deepseek-flash") is not None
    # A relative path is relative to the working directory.
    monkeypatch.chdir(tmp_path)
    assert read_price_setting("@prices.json").get("deepseek-flash") is not None


def test_an_at_file_that_cannot_be_read_refuses(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    missing = tmp_path / "nothing-here.json"
    with caplog.at_level(logging.WARNING, logger="ltbridge.prices"):
        got = read_price_setting(f"@{missing}")
    assert got.valid is False
    assert len(caplog.records) == 1
    assert str(missing) not in caplog.records[0].getMessage()
    (tmp_path / "bad.json").write_bytes(b"\xff\xfe")
    assert read_price_setting(f"@{tmp_path / 'bad.json'}").valid is False


# --- the engine's price ------------------------------------------------------------------------

VLLM_PRICING = {
    "prompt": "0.00000015",
    "completion": "0.0000006",
    "input_cache_read": "0.000000003",
    "currency": "USD",
}


def test_the_engine_object_of_the_document() -> None:
    p = engine_price(VLLM_PRICING)
    assert p is not None
    assert (p.source, p.currency, p.effective, p.bands) == ("engine", "USD", None, ())
    assert p.base == prices.Rates(Decimal(150), Decimal(3), Decimal(600))
    assert price_info(p) == {
        "source": "engine",
        "currency": "USD",
        "effective": None,
        "input": "0.15",
        "cachedInput": "0.003",
        "output": "0.6",
        "bands": [],
        "noBandDates": [],
    }


def test_an_engine_object_without_currency_is_usd() -> None:
    """MUTATION: ENGINE_DEFAULT_CURRENCY "EUR" -> observed red."""
    p = engine_price({k: v for k, v in VLLM_PRICING.items() if k != "currency"})
    assert p is not None and p.currency == "USD"


def test_other_members_with_zero_are_usable() -> None:
    p = engine_price({**VLLM_PRICING, "request": "0", "image": 0, "web_search": "0"})
    assert p is not None


@pytest.mark.parametrize(
    "pricing",
    [
        None,
        "x",
        [],
        {**VLLM_PRICING, "request": "0.01"},
        {**VLLM_PRICING, "request": 1},
        {**VLLM_PRICING, "request": False},
        {**VLLM_PRICING, "request": None},
        {**VLLM_PRICING, "currency": None},
        {**VLLM_PRICING, "currency": ""},
        {**VLLM_PRICING, "currency": "usd"},
        {**VLLM_PRICING, "prompt": 1.5e-7},
        {**VLLM_PRICING, "prompt": "1.5e-7"},
        {**VLLM_PRICING, "prompt": "0." + "1" * 31},
        {k: v for k, v in VLLM_PRICING.items() if k != "input_cache_read"},
        {k: v for k, v in VLLM_PRICING.items() if k != "completion"},
    ],
)
def test_an_engine_object_that_is_not_usable(pricing: Any) -> None:
    """MUTATION: ``_is_zero_member`` accepts any value -> observed red (the three ``request``
    charges and ``None``).
    MUTATION: a present ``currency`` of a bad form read as USD -> observed red (``None``, ``""``,
    ``usd``)."""
    assert engine_price(pricing) is None


def test_plain_has_no_exponent_and_no_trailing_zeros() -> None:
    assert plain(Decimal("0.6000")) == "0.6"
    assert plain(Decimal("1.5E+2")) == "150"
    assert plain(Decimal("0E-9")) == "0"
    assert plain(Decimal("0.0000006") * 1_000_000) == "0.6"


# --- the cost: the computation cases of the document --------------------------------------------


def test_case_half_up() -> None:
    """3.5 gives 4.

    MUTATION: ``ROUND_HALF_UP`` -> ``ROUND_HALF_EVEN`` in ``_ROUND`` -> observed red (this test
    gives 4 there too; ``test_half_up_two_point_five`` gives 2).
    """
    p = flat("0.15", "0.0035", "0.60")
    assert one_cost(p, SATURDAY, prompt=1, cached=1, completion=0) == 4


def test_half_up_two_point_five() -> None:
    p = flat("0.0025", "0.0025", "0")
    assert one_cost(p, SATURDAY, prompt=1, cached=None, completion=0) == 3
    assert round_cost(Decimal("1.5")) == 2


def test_case_round_one_time() -> None:
    """Three calls of 0.5 give 1.5, rounded one time: 2 (rounding each call would give 3).

    MUTATION: each call's cost rounded before the sum -> observed red.
    """
    p = flat("0.0005", "0.0005", "0")
    tally = CostTally()
    for _ in range(3):
        tally.add(price=p, start=SATURDAY, prompt=1, completion=0, cached=None, reasoning=None)
    assert tally.cost is not None and tally.cost.nano == 2


def test_case_cached_needed() -> None:
    """A cached rate that differs from the input rate needs the cached count.

    MUTATION: ``rates.cached != rates.input`` -> ``False`` -> observed red.
    """
    p = flat("0.15", "0.003", "0.60")
    assert one_cost(p, SATURDAY, prompt=10, cached=None, completion=5) is None
    tally = CostTally()
    tally.add(price=p, start=SATURDAY, prompt=10, completion=5, cached=None, reasoning=None)
    assert tally.cached_tokens is None


def test_case_cached_too_large_is_not_known() -> None:
    """Prompt 603, cached 700: the client reads the cached count as not known (see
    ``test_llm_client_cost.py``); then the cost is as in the case above."""
    p = flat("0.15", "0.003", "0.60")
    assert call_cost(p, SATURDAY, prompt=603, cached=700, completion=1) is None


def test_the_worked_examples_of_the_document() -> None:
    """The DeepSeek run on a Saturday, and the two vLLM requests with the engine's price."""
    assert one_cost(price(), SATURDAY, prompt=5985, cached=0, completion=28522) == 18010950
    monday_peak = at(f"{MONDAY}T02:00:00")
    assert one_cost(price(), monday_peak, prompt=5985, cached=0, completion=28522) == 36021900
    p = engine_price(VLLM_PRICING)
    assert p is not None
    assert one_cost(p, SATURDAY, prompt=603, cached=0, completion=600) == 450450
    assert one_cost(p, SATURDAY, prompt=603, cached=576, completion=600) == 365778
    # The check against a balance: 78 calls, 47,736 prompt tokens, 139,764 output tokens.
    assert one_cost(price(), SATURDAY, prompt=47736, cached=0, completion=139764) == 91018800


def test_case_band_start_and_band_end() -> None:
    """Monday 03:59:59 UTC is in the peak band; Monday 04:00:00 UTC is not.

    MUTATION: ``start.hour < self.end_hour`` -> ``<=`` -> observed red.
    """
    p = price()
    peak = one_cost(p, at(f"{MONDAY}T03:59:59"), prompt=1, cached=0, completion=1)
    base = one_cost(p, at(f"{MONDAY}T04:00:00"), prompt=1, cached=0, completion=1)
    assert peak == 300 + 1200
    assert base == 150 + 600
    assert one_cost(p, at(f"{MONDAY}T00:59:59"), prompt=1, cached=0, completion=1) == base
    assert one_cost(p, at(f"{MONDAY}T01:00:00"), prompt=1, cached=0, completion=1) == peak


def test_case_weekend_has_the_base_rates() -> None:
    """MUTATION: ``isoweekday`` -> ``weekday`` -> observed red (Saturday is 5 there)."""
    assert one_cost(price(), SATURDAY, prompt=1, cached=0, completion=1) == 750


def test_case_no_band_date() -> None:
    """MUTATION: the ``noBandDates`` test removed from ``rates_at`` -> observed red."""
    p = price(noBandDates=[MONDAY])
    assert one_cost(p, at(f"{MONDAY}T02:00:00"), prompt=1, cached=0, completion=1) == 750
    assert one_cost(p, at("2027-01-05T02:00:00"), prompt=1, cached=0, completion=1) == 1500


def test_the_band_reads_the_start_in_utc() -> None:
    """A start given in another time zone is read in UTC."""
    plus3 = dt.timezone(dt.timedelta(hours=3))
    start = dt.datetime(2027, 1, 4, 5, 30, tzinfo=plus3)  # 02:30 UTC, peak
    assert one_cost(price(), start, prompt=1, cached=0, completion=1) == 1500


def test_case_one_answer_without_usage() -> None:
    """MUTATION: ``prompt is None or completion is None`` -> ``prompt is None`` -> observed red."""
    tally = CostTally()
    p = flat("0.15", "0.15", "0.60")
    tally.add(price=p, start=SATURDAY, prompt=10, completion=5, cached=None, reasoning=None)
    tally.add(price=p, start=SATURDAY, prompt=None, completion=None, cached=None, reasoning=None)
    assert tally.cost is None
    # An answer with a prompt count and no output count is also without usage.
    tally = CostTally()
    tally.add(price=p, start=SATURDAY, prompt=10, completion=None, cached=None, reasoning=None)
    assert tally.cost is None


def test_case_no_price() -> None:
    tally = CostTally()
    tally.add(price=None, start=SATURDAY, prompt=10, completion=5, cached=4, reasoning=2)
    assert tally.cost is None
    assert (tally.cached_tokens, tally.reasoning_tokens) == (4, 2)


def test_case_two_currencies() -> None:
    """MUTATION: the key test of ``CostTally.add`` removed -> observed red."""
    usd = engine_price(VLLM_PRICING)
    eur = engine_price({**VLLM_PRICING, "currency": "EUR"})
    tally = CostTally()
    tally.add(price=usd, start=SATURDAY, prompt=10, completion=5, cached=0, reasoning=None)
    tally.add(price=eur, start=SATURDAY, prompt=10, completion=5, cached=0, reasoning=None)
    assert tally.cost is None
    assert tally.cached_tokens == 0


def test_two_sources_give_no_cost() -> None:
    config = flat("0.15", "0.003", "0.60")
    engine = engine_price(VLLM_PRICING)
    tally = CostTally()
    tally.add(price=config, start=SATURDAY, prompt=10, completion=5, cached=0, reasoning=None)
    tally.add(price=engine, start=SATURDAY, prompt=10, completion=5, cached=0, reasoning=None)
    assert tally.cost is None


def test_case_free_price() -> None:
    p = flat("0", "0", "0")
    tally = CostTally()
    tally.add(price=p, start=SATURDAY, prompt=10, completion=5, cached=None, reasoning=None)
    assert tally.cost == prices.Cost(0, "USD", "config", "2026-09-10")


def test_case_too_large() -> None:
    """A rounded sum of 10^15 gives no cost; 10^15 - 1 is sent.

    MUTATION: ``whole > MAX_COST`` -> ``whole > MAX_COST + 1`` -> observed red.
    """
    assert round_cost(Decimal(10**15)) is None
    assert round_cost(Decimal(10**15 - 1)) == 999_999_999_999_999
    p = flat("1000000", "1000000", "0")  # 10^9 nano-units per token
    assert one_cost(p, SATURDAY, prompt=1_000_000, cached=None, completion=0) is None
    assert one_cost(p, SATURDAY, prompt=999_999, cached=None, completion=0) == 999_999 * 10**9


def test_a_huge_count_is_not_exact_and_gives_no_cost() -> None:
    p = flat("0." + "1" * 30, "0." + "1" * 30, "0")
    # 30 digits of rate times 41 digits of count do not fit 60 digits: no cost, no rounding.
    assert call_cost(p, SATURDAY, prompt=10**40 + 1, cached=None, completion=0) is None


def test_no_float_reaches_the_cost() -> None:
    """0.1 + 0.2 in binary is not 0.3: a decimal string is exact."""
    p = flat("0.1", "0.1", "0.2")
    assert one_cost(p, SATURDAY, prompt=1, cached=None, completion=1) is not None
    assert call_cost(p, SATURDAY, prompt=1, cached=None, completion=1) == Decimal("300.0")


def test_cost_arguments_rule_6_and_the_token_pair() -> None:
    """MUTATION: ``if calls == 0`` removed -> observed red."""
    assert cost_arguments(
        calls=0, tokens_pair=True, cached_tokens=5, reasoning_tokens=5, cost=None
    ) == {"cost": 0}
    cost = prices.Cost(7, "USD", "engine", None)
    assert cost_arguments(
        calls=2, tokens_pair=False, cached_tokens=5, reasoning_tokens=5, cost=cost
    ) == {"cost": 7, "currency": "USD", "source": "engine", "date": None}
    assert cost_arguments(
        calls=2, tokens_pair=True, cached_tokens=5, reasoning_tokens=None, cost=None
    ) == {"tokens_in_cached": 5, "tokens_reasoning": None}
