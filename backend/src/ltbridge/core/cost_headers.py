"""Cost headers of a ``/translate`` response, cost protocol 1: names, forms and builder (pure)

The cost headers are a family beside the statistics headers of protocol 1
(``stats_headers``). They come only in a statistics response: the request asked with
``X-Translate-Stats: 1`` and the statistics switch permits it. ``cost_headers`` builds the
headers of the family for one response, and ``valid_pair`` is the form check of one header
pair. The protocol text is ``docs/cost-headers.md``.

Pure and total: no I/O and no state, and no function raises for the inputs of its signature.
``valid_pair`` returns False for a name or a value that is not a ``str``.

**The twin.** Medusa holds a twin of ``valid_pair`` in ``medusa/manager/worker_cost.py``: the
same names and the same value forms. The two MUST change together. The shared examples file
``tests/fixtures/cost_headers_examples.json`` is pinned by ``COST_EXAMPLES_SHA256`` in each
project. The worker's Gate imports ``cost_headers``: its name and its arguments are part of the
contract.
"""

from __future__ import annotations

import re

COST_PROTOCOL_VERSION = "1"
#: The largest token sum that a token header of this family can carry (nine digits).
MAX_TOKENS = 999_999_999
#: The largest cost in nano-units that ``X-Translate-Cost`` can carry (fifteen digits).
MAX_COST = 999_999_999_999_999

H_COST_PROTOCOL = "X-Translate-Cost-Protocol"
H_TOKENS_IN_CACHED = "X-Translate-Tokens-In-Cached"
H_TOKENS_REASONING = "X-Translate-Tokens-Reasoning"
H_COST = "X-Translate-Cost"
H_COST_CURRENCY = "X-Translate-Cost-Currency"
H_COST_SOURCE = "X-Translate-Cost-Source"
H_COST_DATE = "X-Translate-Cost-Date"

#: The seven names of the family, in their standard case.
NAMES = (
    H_COST_PROTOCOL,
    H_TOKENS_IN_CACHED,
    H_TOKENS_REASONING,
    H_COST,
    H_COST_CURRENCY,
    H_COST_SOURCE,
    H_COST_DATE,
)
#: The four names of the cost group.
COST_GROUP = (H_COST, H_COST_CURRENCY, H_COST_SOURCE, H_COST_DATE)

SOURCE_CONFIG = "config"
SOURCE_ENGINE = "engine"
_SOURCES = frozenset({SOURCE_CONFIG, SOURCE_ENGINE})

#: The SHA-256 of the examples file (see the document, "The examples file").
COST_EXAMPLES_SHA256 = "dbe644a495d5be1fe88ca62511fe36abaca072599d018c8186ccdb529987d067"

_TOKENS = re.compile(r"[0-9]{1,9}")
_COST = re.compile(r"[0-9]{1,15}")
_CURRENCY = re.compile(r"[A-Z]{3}")
_DATE = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])")

_PROTOCOL_KEY = H_COST_PROTOCOL.lower()
_TOKEN_KEYS = frozenset({H_TOKENS_IN_CACHED.lower(), H_TOKENS_REASONING.lower()})
_COST_KEY = H_COST.lower()
_CURRENCY_KEY = H_COST_CURRENCY.lower()
_SOURCE_KEY = H_COST_SOURCE.lower()
_DATE_KEY = H_COST_DATE.lower()


def valid_currency(value: object) -> bool:
    """True for a currency code of three capital ASCII letters (the whole value)."""
    return isinstance(value, str) and _CURRENCY.fullmatch(value) is not None


def valid_date(value: object) -> bool:
    """True for a value of the date form ``YYYY-MM-DD`` (the form only: ``2026-02-30`` passes)."""
    return isinstance(value, str) and _DATE.fullmatch(value) is not None


def valid_pair(name: str, value: str) -> bool:
    """Return True when one header pair is a name of this family with a value of its form.

    The name matches without regard to case. A name or a value that is not a ``str`` is never
    valid. Each form matches the whole value. Keep this in step with Medusa's twin (see the
    module text).
    """
    if not isinstance(name, str) or not isinstance(value, str):
        return False
    key = name.lower()
    if key == _PROTOCOL_KEY:
        return value == COST_PROTOCOL_VERSION
    if key in _TOKEN_KEYS:
        return _TOKENS.fullmatch(value) is not None
    if key == _COST_KEY:
        return _COST.fullmatch(value) is not None
    if key == _CURRENCY_KEY:
        return valid_currency(value)
    if key == _SOURCE_KEY:
        return value in _SOURCES
    if key == _DATE_KEY:
        return valid_date(value)
    return False


def _whole(value: object, limit: int) -> str | None:
    """The header form of a whole number, or None (not an int, a bool, negative, too large)."""
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    if value < 0 or value > limit:
        return None
    return str(value)


def cost_headers(
    *,
    cost: int | None = None,
    currency: str | None = None,
    source: str | None = None,
    date: str | None = None,
    tokens_in_cached: int | None = None,
    tokens_reasoning: int | None = None,
) -> dict[str, str]:
    """Build the cost headers of one statistics response (cost protocol 1).

    The result always has ``X-Translate-Cost-Protocol: 1``: ``cost_headers()`` is the set of a
    run that raised. A token count that is None, not an int, a bool, negative or above
    :data:`MAX_TOKENS` is omitted; the caller gives a count only when rules 3 and 4 permit it.

    With ``source`` None, ``X-Translate-Cost`` is sent only for ``cost == 0`` and no other header
    of the cost group is sent (rule 6: ``cost_headers(cost=0)`` is the two hit headers of the
    Gate). With a ``source``, the cost group is sent only when ``cost``, ``currency`` and
    ``source`` each have a valid form; with ``source="config"`` a ``date`` of a valid form is also
    required. With ``source="engine"`` the date is ignored. Else the whole cost group is omitted.
    """
    out: dict[str, str] = {H_COST_PROTOCOL: COST_PROTOCOL_VERSION}
    cached = _whole(tokens_in_cached, MAX_TOKENS)
    if cached is not None:
        out[H_TOKENS_IN_CACHED] = cached
    reasoning = _whole(tokens_reasoning, MAX_TOKENS)
    if reasoning is not None:
        out[H_TOKENS_REASONING] = reasoning
    cost_text = _whole(cost, MAX_COST)
    if source is None:
        if cost_text == "0":
            out[H_COST] = cost_text
        return out
    if not isinstance(source, str) or source not in _SOURCES:
        return out
    if cost_text is None or not isinstance(currency, str) or not valid_currency(currency):
        return out
    group = {H_COST: cost_text, H_COST_CURRENCY: currency, H_COST_SOURCE: source}
    if source == SOURCE_CONFIG:
        if not isinstance(date, str) or not valid_date(date):
            return out
        group[H_COST_DATE] = date
    out.update(group)
    return out
