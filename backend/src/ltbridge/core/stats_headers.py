"""Statistics headers of a ``/translate`` response, protocol 1: names, forms and builder (pure)

A client that sends ``X-Translate-Stats: 1`` asks for the statistics of its request. The server
sends them as ``X-Translate-*`` response headers; the JSON body never changes. ``asked`` reads
the request header, ``whole_ms`` and ``model_value`` make the values, ``stats_headers`` builds
the set of one response, and ``valid_pair`` is the form check of one header pair. The protocol
text is ``docs/stats-headers.md``.

Pure and total: no I/O and no state, and no function raises for the inputs of its signature.
``valid_pair`` returns False for a name or a value that is not a ``str``. ``whole_ms`` tests the
milliseconds after the multiplication, so a finite ``1e306`` seconds does not raise
``OverflowError``; ``stats_headers`` omits each value that is out of range.

**The twin.** Medusa holds a twin of ``valid_pair`` in ``medusa/manager/worker_stats.py``: the
same names and the same value forms. The two MUST change together. The shared examples file
``tests/fixtures/stats_headers_examples.json`` is pinned by one SHA-256 value in each project.
"""

from __future__ import annotations

import math
import re

PROTOCOL_VERSION = "1"
#: The request header, in lower case (servers give request header names in lower case).
REQUEST_HEADER = "x-translate-stats"
#: The largest number that a numeric header can carry (nine digits). A larger number is omitted.
MAX_NUMBER = 999_999_999
MODEL_MAX_CHARS = 96

H_STATS = "X-Translate-Stats"
H_TIME_MS = "X-Translate-Time-Ms"
H_MODEL = "X-Translate-Model"
H_CALLS = "X-Translate-Calls"
H_UNITS = "X-Translate-Units"
H_REPAIRS = "X-Translate-Repairs"
H_TOKENS_IN = "X-Translate-Tokens-In"
H_TOKENS_OUT = "X-Translate-Tokens-Out"
H_CACHE = "X-Translate-Cache"

CACHE_HIT = "hit"
CACHE_MISS = "miss"
CACHE_BYPASS = "bypass"
_CACHE_WORDS = frozenset({CACHE_HIT, CACHE_MISS, CACHE_BYPASS})

_NUMBER = re.compile(r"[0-9]{1,9}")
_MODEL = re.compile(r"[A-Za-z0-9._:/@+-]{1,96}")
_MODEL_BAD_CHAR = re.compile(r"[^A-Za-z0-9._:/@+-]")

_NUMBER_KEYS = frozenset(
    name.lower() for name in (H_TIME_MS, H_CALLS, H_UNITS, H_REPAIRS, H_TOKENS_IN, H_TOKENS_OUT)
)
_STATS_KEY = H_STATS.lower()
_MODEL_KEY = H_MODEL.lower()
_CACHE_KEY = H_CACHE.lower()


def asked(value: str | None) -> bool:
    """Return True only when the request header value is exactly ``"1"``."""
    return value == PROTOCOL_VERSION


def whole_ms(seconds: float) -> int:
    """Return whole milliseconds, ``int(seconds * 1000)``; 0 for a negative finite input.

    For an input that is not finite (NaN, ``inf`` or ``-inf``) it returns ``MAX_NUMBER + 1``.
    It returns the same value for a finite time so large that its milliseconds overflow to an
    infinity: the test for a finite value comes after the multiplication. ``stats_headers``
    omits ``MAX_NUMBER + 1``, so such a time gives no ``X-Translate-Time-Ms`` header.
    """
    ms = seconds * 1000
    if not math.isfinite(ms):
        return MAX_NUMBER + 1
    return max(0, int(ms))


def model_value(name: str | None) -> str | None:
    """Return the model name in the header form, or None to omit the header.

    Each character outside ``A-Z a-z 0-9 . _ : / @ + -`` becomes ``_``; the result is cut to
    ``MODEL_MAX_CHARS`` characters. ``None`` and an empty name give None.
    """
    if not isinstance(name, str) or not name:
        return None
    return _MODEL_BAD_CHAR.sub("_", name)[:MODEL_MAX_CHARS]


def valid_pair(name: str, value: str) -> bool:
    """Return True when one header pair is a permitted name with a value of the right form.

    The name matches without regard to case. A name or a value that is not a ``str`` is never
    valid. Keep this in step with Medusa's twin (see the module text).
    """
    if not isinstance(name, str) or not isinstance(value, str):
        return False
    key = name.lower()
    if key == _STATS_KEY:
        return value == PROTOCOL_VERSION
    if key in _NUMBER_KEYS:
        return _NUMBER.fullmatch(value) is not None
    if key == _MODEL_KEY:
        return _MODEL.fullmatch(value) is not None
    if key == _CACHE_KEY:
        return value in _CACHE_WORDS
    return False


def _number(value: int | None) -> str | None:
    """The header form of a count, or None to omit it (None, not an int, negative, too large)."""
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    if value < 0 or value > MAX_NUMBER:
        return None
    return str(value)


def stats_headers(
    *,
    time_ms: int,
    model: str | None = None,
    calls: int | None = None,
    units: int | None = None,
    repairs: int | None = None,
    tokens_in: int | None = None,
    tokens_out: int | None = None,
    cache: str | None = None,
) -> dict[str, str]:
    """Build the statistics headers of one response (protocol 1).

    The result always has ``X-Translate-Stats: 1``. A value that is None, negative or above
    ``MAX_NUMBER`` is omitted (an absent header means "not known"). The two token headers are
    sent only as a pair. ``model`` passes through ``model_value``. ``cache`` is sent only if it
    is one of the three cache words.
    """
    out: dict[str, str] = {H_STATS: PROTOCOL_VERSION}
    for name, number in (
        (H_TIME_MS, time_ms),
        (H_CALLS, calls),
        (H_UNITS, units),
        (H_REPAIRS, repairs),
    ):
        text = _number(number)
        if text is not None:
            out[name] = text
    model_text = model_value(model)
    if model_text is not None:
        out[H_MODEL] = model_text
    tokens_in_text = _number(tokens_in)
    tokens_out_text = _number(tokens_out)
    if tokens_in_text is not None and tokens_out_text is not None:
        out[H_TOKENS_IN] = tokens_in_text
        out[H_TOKENS_OUT] = tokens_out_text
    if isinstance(cache, str) and cache in _CACHE_WORDS:
        out[H_CACHE] = cache
    return out
