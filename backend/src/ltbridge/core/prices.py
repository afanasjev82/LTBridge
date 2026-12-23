"""Prices and the cost of a request (cost protocol 1, ``docs/cost-headers.md``).

A :class:`Price` belongs to one model id. It comes from the configuration (``--prices``,
``LTBRIDGE_PRICES``: :func:`read_price_setting`) or from the ``pricing`` object of the engine's
``GET /v1/models`` row (:func:`engine_price`). :class:`CostTally` adds the cost of each counted
call of one request, at the rates that apply at the start of the call, and gives the values of
the cost headers.

Exact decimals: each rate is read from its decimal string into a :class:`~decimal.Decimal` and
kept in nano-units per token. Products and sums use a 60-digit context that traps an inexact
result, so a cost is exact or it is not given. The sum is rounded one time, half up.

Transport-free: no Litestar. The only I/O is the read of an ``@`` file in
:func:`read_price_setting` and its one WARNING.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import (
    ROUND_HALF_UP,
    Context,
    Decimal,
    DecimalException,
    DivisionByZero,
    Inexact,
    InvalidOperation,
    Overflow,
)
from pathlib import Path
from types import MappingProxyType
from typing import Any

from .cost_headers import MAX_COST, SOURCE_CONFIG, SOURCE_ENGINE, valid_currency

_log = logging.getLogger("ltbridge.prices")

#: The name of the setting in a WARNING (never its value).
SETTING_NAME = "--prices (LTBRIDGE_PRICES)"
#: The longest rate string, in characters.
MAX_RATE_CHARS = 32
#: The currency of an engine price without a ``currency`` member.
ENGINE_DEFAULT_CURRENCY = "USD"

_RATE = re.compile(r"[0-9]+(\.[0-9]+)?")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

#: Exact arithmetic: 60 digits, and an inexact result raises (it is never a cost).
_EXACT = Context(
    prec=60, rounding=ROUND_HALF_UP, traps=[InvalidOperation, DivisionByZero, Overflow, Inexact]
)
#: The one rounding of a sum: half up to a whole number of nano-units.
_ROUND = Context(
    prec=60, rounding=ROUND_HALF_UP, traps=[InvalidOperation, DivisionByZero, Overflow]
)
#: A configured rate is per 1,000,000 tokens: times 1,000 gives nano-units per token.
_NANO_PER_MILLION_RATE = Decimal(1000)
#: An engine rate is per token: times 1,000,000,000 gives nano-units per token.
_NANO_PER_TOKEN_RATE = Decimal(1_000_000_000)
_MILLION = Decimal(1_000_000)

_PRICE_FIELDS = frozenset(
    {"id", "currency", "effective", "input", "cachedInput", "output", "bands", "noBandDates"}
)
_PRICE_REQUIRED = ("id", "currency", "effective", "input", "cachedInput", "output")
_BAND_FIELDS = ("days", "startHour", "endHour", "input", "cachedInput", "output")
_RATE_FIELDS = ("input", "cachedInput", "output")
_ENGINE_RATES = {"prompt": "input", "input_cache_read": "cachedInput", "completion": "output"}


def utc_now() -> dt.datetime:
    """The system clock in UTC: the start of a call (tests replace it)."""
    return dt.datetime.now(dt.UTC)


@dataclass(frozen=True)
class Rates:
    """Three rates, in nano-units of the currency per token."""

    input: Decimal
    cached: Decimal
    output: Decimal


@dataclass(frozen=True)
class Band:
    """A time band: its own rates on ``days`` (ISO weekdays, UTC) from ``start_hour`` to
    ``end_hour`` (UTC, the end hour not included)."""

    days: frozenset[int]
    start_hour: int
    end_hour: int
    rates: Rates

    def holds(self, start: dt.datetime) -> bool:
        """True when a call that starts at ``start`` (UTC) starts inside this band."""
        return start.isoweekday() in self.days and self.start_hour <= start.hour < self.end_hour


@dataclass(frozen=True)
class Price:
    """The price of one model id.

    ``source`` is ``config`` or ``engine``; ``effective`` is the configured date (None for an
    engine price). ``info`` is the ``price`` object of ``GET /bridge/info``.
    """

    source: str
    currency: str
    effective: str | None
    base: Rates
    bands: tuple[Band, ...]
    no_band_dates: frozenset[str]
    info: Mapping[str, Any]

    def rates_at(self, start: dt.datetime) -> Rates:
        """The rates of a call that starts at ``start``: its band's, else the base rates."""
        start = start.astimezone(dt.UTC)
        if start.date().isoformat() in self.no_band_dates:
            return self.base
        for band in self.bands:
            if band.holds(start):
                return band.rates
        return self.base


@dataclass(frozen=True)
class PriceTable:
    """The configured prices by model id. ``valid`` False: the setting was refused, and no price
    of either source applies."""

    prices: Mapping[str, Price]
    valid: bool = True

    def get(self, model_id: str) -> Price | None:
        return self.prices.get(model_id) if self.valid else None


EMPTY_TABLE = PriceTable(MappingProxyType({}))
REFUSED_TABLE = PriceTable(MappingProxyType({}), valid=False)


class PriceTableError(ValueError):
    """The configured table is not valid. ``place`` names the first error, never a value."""

    def __init__(self, place: str) -> None:
        super().__init__(place)
        self.place = place


# --- rates and dates ---------------------------------------------------------------------------


def is_rate(value: object) -> bool:
    """True for a rate string: ``[0-9]+(\\.[0-9]+)?`` with at most 32 characters."""
    return (
        isinstance(value, str)
        and len(value) <= MAX_RATE_CHARS
        and _RATE.fullmatch(value) is not None
    )


def _nano(text: str, per_token_factor: Decimal) -> Decimal:
    """A rate string in nano-units per token (exact; raises a DecimalException if it is not)."""
    return _EXACT.multiply(Decimal(text), per_token_factor)


def is_calendar_date(value: object) -> bool:
    """True for ``YYYY-MM-DD`` that is a real calendar date."""
    if not isinstance(value, str) or _DATE.fullmatch(value) is None:
        return False
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def plain(value: Decimal) -> str:
    """A decimal with no exponent and no trailing zeros (``0.6000`` gives ``0.6``)."""
    text = format(value.normalize(_ROUND), "f")
    return "0" if Decimal(text) == 0 else text


def _is_int(value: object) -> bool:
    """A JSON integer: an int, never a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


# --- the configured table ----------------------------------------------------------------------


def _object(value: object, place: str, allowed: frozenset[str] | tuple[str, ...]) -> dict[str, Any]:
    """``value`` as a JSON object whose keys are all in ``allowed``."""
    if not isinstance(value, dict):
        raise PriceTableError(place or "(top level)")
    for key in value:
        if key not in allowed:
            raise PriceTableError(f"{place}.{key}" if place else key)
    return value


def _rates(raw: dict[str, Any], place: str) -> Rates:
    for name in _RATE_FIELDS:
        if not is_rate(raw.get(name)):
            raise PriceTableError(f"{place}.{name}")
    try:
        return Rates(
            input=_nano(raw["input"], _NANO_PER_MILLION_RATE),
            cached=_nano(raw["cachedInput"], _NANO_PER_MILLION_RATE),
            output=_nano(raw["output"], _NANO_PER_MILLION_RATE),
        )
    except DecimalException:
        raise PriceTableError(f"{place}.input") from None


def _band(raw: object, place: str) -> tuple[Band, dict[str, Any]]:
    band = _object(raw, place, _BAND_FIELDS)
    for name in _BAND_FIELDS:
        if name not in band:
            raise PriceTableError(f"{place}.{name}")
    days = band["days"]
    if not isinstance(days, list) or not days:
        raise PriceTableError(f"{place}.days")
    for i, day in enumerate(days):
        if not _is_int(day) or not 1 <= day <= 7 or day in days[:i]:
            raise PriceTableError(f"{place}.days[{i}]")
    start, end = band["startHour"], band["endHour"]
    if not _is_int(start) or not 0 <= start <= 23:
        raise PriceTableError(f"{place}.startHour")
    if not _is_int(end) or not 1 <= end <= 24 or end <= start:
        raise PriceTableError(f"{place}.endHour")
    rates = _rates(band, place)
    info = {
        "days": list(days),
        "startHour": start,
        "endHour": end,
        "input": band["input"],
        "cachedInput": band["cachedInput"],
        "output": band["output"],
    }
    return Band(frozenset(days), start, end, rates), info


def _overlap(a: Band, b: Band) -> bool:
    return bool(a.days & b.days) and max(a.start_hour, b.start_hour) < min(a.end_hour, b.end_hour)


def _price(raw: object, place: str) -> Price:
    entry = _object(raw, place, _PRICE_FIELDS)
    for name in _PRICE_REQUIRED:
        if name not in entry:
            raise PriceTableError(f"{place}.{name}")
    model_id = entry["id"]
    if not isinstance(model_id, str) or not model_id:
        raise PriceTableError(f"{place}.id")
    if not valid_currency(entry["currency"]):
        raise PriceTableError(f"{place}.currency")
    if not is_calendar_date(entry["effective"]):
        raise PriceTableError(f"{place}.effective")
    base = _rates(entry, place)
    raw_bands = entry.get("bands", [])
    if not isinstance(raw_bands, list):
        raise PriceTableError(f"{place}.bands")
    bands: list[Band] = []
    band_info: list[dict[str, Any]] = []
    for i, raw_band in enumerate(raw_bands):
        band_place = f"{place}.bands[{i}]"
        band, shown = _band(raw_band, band_place)
        if any(_overlap(band, other) for other in bands):
            raise PriceTableError(band_place)
        bands.append(band)
        band_info.append(shown)
    dates = entry.get("noBandDates", [])
    if not isinstance(dates, list):
        raise PriceTableError(f"{place}.noBandDates")
    for i, date in enumerate(dates):
        if not is_calendar_date(date) or date in dates[:i]:
            raise PriceTableError(f"{place}.noBandDates[{i}]")
    info: dict[str, Any] = {
        "source": SOURCE_CONFIG,
        "currency": entry["currency"],
        "effective": entry["effective"],
        "input": entry["input"],
        "cachedInput": entry["cachedInput"],
        "output": entry["output"],
        "bands": band_info,
        "noBandDates": list(dates),
    }
    return Price(
        source=SOURCE_CONFIG,
        currency=entry["currency"],
        effective=entry["effective"],
        base=base,
        bands=tuple(bands),
        no_band_dates=frozenset(dates),
        info=MappingProxyType(info),
    )


def _members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """The members of one JSON object of the setting.

    A key that is there twice gets a name that no object of the table permits, so
    :func:`_object` refuses it with its place (``json`` alone keeps the last value in silence).
    """
    members: dict[str, Any] = {}
    for key, value in pairs:
        members[f"{key} (duplicate key)" if key in members else key] = value
    return members


def parse_price_table(text: str) -> PriceTable:
    """Parse the JSON text of the setting into a table.

    Raises:
        PriceTableError: at the first error, with its place (for example
            ``models[0].bands[1].endHour``). The whole value is refused.
    """
    try:
        data = json.loads(text, object_pairs_hook=_members)
    except (ValueError, RecursionError):
        raise PriceTableError("(not JSON)") from None
    top = _object(data, "", ("models",))
    if "models" not in top:
        raise PriceTableError("models")
    models = top["models"]
    if not isinstance(models, list):
        raise PriceTableError("models")
    prices: dict[str, Price] = {}
    for i, raw in enumerate(models):
        place = f"models[{i}]"
        price = _price(raw, place)
        model_id = raw["id"]
        if model_id in prices:
            raise PriceTableError(f"{place}.id")
        prices[model_id] = price
    return PriceTable(MappingProxyType(prices))


def read_price_setting(value: str) -> PriceTable:
    """Read the value of ``--prices``: empty, JSON text, or ``@path`` of a UTF-8 file.

    An empty (or blank) value gives no configured price. A value that is refused gives
    :data:`REFUSED_TABLE` and one WARNING that names the setting and the place of the first
    error, never the value: no price of either source applies then, and the server still starts.
    """
    if not value.strip():
        return EMPTY_TABLE
    text = value
    if value.startswith("@"):
        try:
            text = Path(value[1:]).read_text(encoding="utf-8")
        except (OSError, UnicodeError, ValueError) as exc:
            _log.warning(
                "%s is not valid (the @ file cannot be read: %s): no price is used",
                SETTING_NAME,
                type(exc).__name__,
            )
            return REFUSED_TABLE
    try:
        return parse_price_table(text)
    except PriceTableError as exc:
        _log.warning("%s is not valid (at %s): no price is used", SETTING_NAME, exc.place)
        return REFUSED_TABLE


# --- the engine's price ------------------------------------------------------------------------


def _is_zero_member(value: object) -> bool:
    return value == "0" if isinstance(value, str) else _is_int(value) and value == 0


def engine_price(pricing: object) -> Price | None:
    """The price of an engine ``pricing`` object (rates per token), or None when not usable.

    Usable only when ``prompt``, ``completion`` and ``input_cache_read`` are rate strings,
    ``currency`` is absent (USD) or three capital letters, and each other member is ``"0"`` or
    ``0``.
    """
    if not isinstance(pricing, dict):
        return None
    currency = ENGINE_DEFAULT_CURRENCY
    texts: dict[str, str] = {}
    for key, value in pricing.items():
        if key in _ENGINE_RATES:
            if not is_rate(value):
                return None
            texts[_ENGINE_RATES[key]] = value
        elif key == "currency":
            if not valid_currency(value):
                return None
            currency = value
        elif not _is_zero_member(value):
            return None
    if len(texts) != len(_ENGINE_RATES):
        return None
    try:
        base = Rates(
            input=_nano(texts["input"], _NANO_PER_TOKEN_RATE),
            cached=_nano(texts["cachedInput"], _NANO_PER_TOKEN_RATE),
            output=_nano(texts["output"], _NANO_PER_TOKEN_RATE),
        )
        shown = {
            name: plain(_EXACT.multiply(Decimal(texts[name]), _MILLION)) for name in _RATE_FIELDS
        }
    except DecimalException:
        return None
    info: dict[str, Any] = {
        "source": SOURCE_ENGINE,
        "currency": currency,
        "effective": None,
        "input": shown["input"],
        "cachedInput": shown["cachedInput"],
        "output": shown["output"],
        "bands": [],
        "noBandDates": [],
    }
    return Price(
        source=SOURCE_ENGINE,
        currency=currency,
        effective=None,
        base=base,
        bands=(),
        no_band_dates=frozenset(),
        info=MappingProxyType(info),
    )


def price_info(price: Price | None) -> dict[str, Any] | None:
    """The ``price`` field of ``GET /bridge/info``: a fresh copy, or None."""
    if price is None:
        return None
    info = dict(price.info)
    info["bands"] = [dict(band, days=list(band["days"])) for band in info["bands"]]
    info["noBandDates"] = list(info["noBandDates"])
    return info


# --- the cost ----------------------------------------------------------------------------------


def call_cost(
    price: Price,
    start: dt.datetime,
    *,
    prompt: int | None,
    cached: int | None,
    completion: int | None,
) -> Decimal | None:
    """The exact cost of one call in nano-units, or None when it cannot be computed.

    None when a prompt or an output count is not known, when the cached count is not known and
    the cached rate of the call differs from its input rate, or when the result is not exact at
    60 digits.
    """
    if prompt is None or completion is None:
        return None
    rates = price.rates_at(start)
    try:
        if cached is None:
            if rates.cached != rates.input:
                return None
            return _EXACT.add(
                _EXACT.multiply(Decimal(prompt), rates.input),
                _EXACT.multiply(Decimal(completion), rates.output),
            )
        miss = prompt - cached
        if miss < 0:
            return None
        return _EXACT.add(
            _EXACT.add(
                _EXACT.multiply(Decimal(cached), rates.cached),
                _EXACT.multiply(Decimal(miss), rates.input),
            ),
            _EXACT.multiply(Decimal(completion), rates.output),
        )
    except DecimalException:
        return None


def round_cost(total: Decimal) -> int | None:
    """The sum rounded one time, half up, to whole nano-units; None above :data:`MAX_COST`."""
    try:
        whole = int(total.quantize(Decimal(1), context=_ROUND))
    except DecimalException:
        return None
    if whole < 0 or whole > MAX_COST:
        return None
    return whole


@dataclass(frozen=True)
class Cost:
    """The cost group of one response: whole nano-units, currency, source and date."""

    nano: int
    currency: str
    source: str
    date: str | None


class CostTally:
    """The token kinds and the cost of the counted calls of one request.

    :meth:`add` takes each answer of the engine (refused answers too), with the price held at
    the start of its call. A failed call is never added.
    """

    def __init__(self) -> None:
        self.answers = 0
        self._cached = 0
        self._cached_known = True
        self._reasoning = 0
        self._reasoning_known = True
        self._total = Decimal(0)
        self._cost_known = True
        self._key: tuple[str, str, str | None] | None = None

    def add(
        self,
        *,
        price: Price | None,
        start: dt.datetime,
        prompt: int | None,
        completion: int | None,
        cached: int | None,
        reasoning: int | None,
    ) -> None:
        """Add one answer."""
        self.answers += 1
        if cached is None:
            self._cached_known = False
        else:
            self._cached += cached
        if reasoning is None:
            self._reasoning_known = False
        else:
            self._reasoning += reasoning
        if not self._cost_known:
            return
        if price is None:
            self._cost_known = False
            return
        key = (price.currency, price.source, price.effective)
        if self._key is None:
            self._key = key
        elif key != self._key:
            self._cost_known = False
            return
        cost = call_cost(price, start, prompt=prompt, cached=cached, completion=completion)
        if cost is None:
            self._cost_known = False
            return
        try:
            self._total = _EXACT.add(self._total, cost)
        except DecimalException:
            self._cost_known = False

    @property
    def cached_tokens(self) -> int | None:
        """The sum of the cached counts; None when no answer came or one had no cached count."""
        return self._cached if self.answers and self._cached_known else None

    @property
    def reasoning_tokens(self) -> int | None:
        """The sum of the reasoning counts; None as :attr:`cached_tokens`."""
        return self._reasoning if self.answers and self._reasoning_known else None

    @property
    def cost(self) -> Cost | None:
        """The cost of the counted calls; None when no answer came or one call had no cost."""
        if not self.answers or not self._cost_known or self._key is None:
            return None
        nano = round_cost(self._total)
        if nano is None:
            return None
        currency, source, date = self._key
        return Cost(nano, currency, source, date)


def cost_arguments(
    *,
    calls: int,
    tokens_pair: bool,
    cached_tokens: int | None,
    reasoning_tokens: int | None,
    cost: Cost | None,
) -> dict[str, Any]:
    """The arguments of ``cost_headers`` for a run that returned a result.

    ``calls`` is the number of engine calls that started. ``tokens_pair`` is True when the
    response has the two token headers of protocol 1: the two token kinds come only with them.
    A run with no call has the cost 0 and nothing else (rule 6).
    """
    if calls == 0:
        return {"cost": 0}
    args: dict[str, Any] = {}
    if tokens_pair:
        args["tokens_in_cached"] = cached_tokens
        args["tokens_reasoning"] = reasoning_tokens
    if cost is not None:
        args.update(cost=cost.nano, currency=cost.currency, source=cost.source, date=cost.date)
    return args
