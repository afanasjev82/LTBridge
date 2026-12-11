"""Tests of ``ltbridge.core.stats_headers`` (statistics headers, protocol 1).

The examples file ``tests/fixtures/stats_headers_examples.json`` is shared with Medusa
(``tests/test_worker_stats.py`` pins the same digest). A change of the file changes
``EXAMPLES_SHA256`` in both projects in the same release.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

import pytest
from ltbridge.core.stats_headers import (
    MAX_NUMBER,
    MODEL_MAX_CHARS,
    asked,
    model_value,
    stats_headers,
    valid_pair,
    whole_ms,
)

EXAMPLES_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "stats_headers_examples.json"
EXAMPLES: dict[str, Any] = json.loads(EXAMPLES_PATH.read_text(encoding="utf-8"))

EXAMPLES_SHA256 = "dd51bcb4fae4e9fbc609a1c5f1c113a289f7216a176eb0d56b85fb03f5ee3e3d"


def examples_digest(data: object) -> str:
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def test_examples_file_is_the_shared_one() -> None:
    assert EXAMPLES["protocol"] == 1
    assert examples_digest(EXAMPLES) == EXAMPLES_SHA256


@pytest.mark.parametrize("pair", EXAMPLES["pass"])
def test_each_pass_example_is_valid(pair: dict[str, str]) -> None:
    assert valid_pair(pair["name"], pair["value"]) is True


@pytest.mark.parametrize("pair", EXAMPLES["fail"])
def test_each_fail_example_is_not_valid(pair: dict[str, str]) -> None:
    """Each fail example of the shared file is refused.

    MUTATION: valid_pair numbers ``_NUMBER.fullmatch`` -> ``_NUMBER.match`` -> observed red:
    7 cases (pair3 "1234567890", pair5 "12.5", pair6 "1e3", pair8 "12, 13", pair10 Calls
    "12\\n", pair11 "0x10", pair14 "4 096"); each has a valid number as its prefix.
    """
    assert valid_pair(pair["name"], pair["value"]) is False


def test_asked_only_for_the_exact_one() -> None:
    assert asked("1") is True
    for value in (None, "", "true", "2", "1 ", " 1", "1, 1"):
        assert asked(value) is False, value


def test_whole_ms_floors_and_never_goes_negative() -> None:
    assert whole_ms(1.2349) == 1234
    assert whole_ms(0.0009) == 0
    assert whole_ms(-0.5) == 0


def test_model_value_replaces_cuts_and_omits() -> None:
    assert model_value("my model/ю") == "my_model/_"
    assert model_value("m\r\nX-Evil: 1") == "m__X-Evil:_1"
    long_value = model_value("a" * 200)
    assert long_value is not None and len(long_value) == MODEL_MAX_CHARS == 96
    assert model_value("") is None
    assert model_value(None) is None


def test_builder_minimum() -> None:
    assert stats_headers(time_ms=12) == {"X-Translate-Stats": "1", "X-Translate-Time-Ms": "12"}


def test_builder_full_set() -> None:
    expected = EXAMPLES["sets"][-1]["kept"]
    got = stats_headers(
        time_ms=2310,
        model="hy-mt3-7b",
        calls=5,
        units=4,
        repairs=1,
        tokens_in=5120,
        tokens_out=4096,
        cache="miss",
    )
    assert got == expected


def test_builder_sends_tokens_only_as_a_pair() -> None:
    """The two token headers are sent only as a pair.

    MUTATION: pair rule ``tokens_in_text is not None and tokens_out_text is not None`` ->
    ``... or ...`` -> observed red: this test and test_each_built_pair_is_valid.
    """
    for kwargs in ({"tokens_in": 5}, {"tokens_out": 5}):
        got = stats_headers(time_ms=1, **kwargs)
        assert "X-Translate-Tokens-In" not in got, kwargs
        assert "X-Translate-Tokens-Out" not in got, kwargs


def test_builder_omits_a_number_out_of_range() -> None:
    got = stats_headers(time_ms=1, calls=1_000_000_000, units=-1)
    assert "X-Translate-Calls" not in got
    assert "X-Translate-Units" not in got
    assert MAX_NUMBER == 999_999_999
    got = stats_headers(time_ms=1_000_000_000)
    assert "X-Translate-Time-Ms" not in got
    assert got == {"X-Translate-Stats": "1"}


def test_builder_omits_a_bool_count() -> None:
    """A ``bool`` is an ``int`` in Python; the builder never sends ``True`` as ``1``.

    MUTATION: remove the bool guard of ``_number`` (``or isinstance(value, bool)``) ->
    observed red (this test only).
    """
    got = stats_headers(time_ms=1, calls=True)
    assert "X-Translate-Calls" not in got
    assert got == {"X-Translate-Stats": "1", "X-Translate-Time-Ms": "1"}
    assert "X-Translate-Time-Ms" not in stats_headers(time_ms=True)


def test_builder_omits_a_cache_word_it_does_not_know() -> None:
    assert "X-Translate-Cache" not in stats_headers(time_ms=1, cache="HIT")


_MODEL_NAMES = (
    None,
    "",
    "hy-mt3-7b",
    "google/gemma-4-26b-it@nvfp4:v1.2+a_b",
    "my model/ю",
    "m\r\nX-Evil: 1",
    "name;drop",
    "модель",
    "a b",
    "a" * 200,
)
_CACHE_WORDS = (None, "hit", "miss", "bypass", "HIT", "stale", "")


def _number(rng: random.Random) -> int | None:
    return None if rng.random() < 0.15 else rng.randint(-5, 2_000_000_000)


def test_each_built_pair_is_valid() -> None:
    rng = random.Random(41)
    for _ in range(500):
        time_ms = rng.randint(-5, 2_000_000_000)
        got = stats_headers(
            time_ms=time_ms,
            model=rng.choice(_MODEL_NAMES),
            calls=_number(rng),
            units=_number(rng),
            repairs=_number(rng),
            tokens_in=_number(rng),
            tokens_out=_number(rng),
            cache=rng.choice(_CACHE_WORDS),
        )
        assert got["X-Translate-Stats"] == "1"
        for name, value in got.items():
            assert valid_pair(name, value), (name, value)


def test_valid_pair_is_total_for_a_value_that_is_not_a_str() -> None:
    assert valid_pair("X-Translate-Time-Ms", 12) is False  # type: ignore[arg-type]
    assert valid_pair(None, "1") is False  # type: ignore[arg-type]
    assert valid_pair(b"X-Translate-Stats", "1") is False  # type: ignore[arg-type]


def test_builder_omits_a_negative_time() -> None:
    assert "X-Translate-Time-Ms" not in stats_headers(time_ms=-1)


def test_whole_ms_of_a_huge_finite_time_does_not_raise() -> None:
    """A finite 1e306 seconds overflows to infinite milliseconds; it must not raise."""
    for seconds in (1e306, float("inf"), float("-inf"), float("nan")):
        value = whole_ms(seconds)
        assert value > MAX_NUMBER, seconds
        assert "X-Translate-Time-Ms" not in stats_headers(time_ms=value), seconds
