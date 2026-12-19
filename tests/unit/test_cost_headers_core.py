"""Tests of ``ltbridge.core.cost_headers`` (cost headers, cost protocol 1).

The examples file ``tests/fixtures/cost_headers_examples.json`` is shared with Medusa (its twin
pins the same digest). It must be the JSON block of ``docs/cost-headers.md``, byte for byte. The
files of protocol 1 do not change (``test_protocol_1_files_are_unchanged``).
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest
from ltbridge.core import cost_headers as ch
from ltbridge.core.cost_headers import (
    COST_EXAMPLES_SHA256,
    MAX_COST,
    MAX_TOKENS,
    cost_headers,
    valid_pair,
)

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES_PATH = ROOT / "tests" / "fixtures" / "cost_headers_examples.json"
EXAMPLES: dict[str, Any] = json.loads(EXAMPLES_PATH.read_text(encoding="utf-8"))
DOCUMENT = ROOT / "docs" / "cost-headers.md"

#: Protocol 1 does not change: the digest of its examples file stays this value.
PROTOCOL_1_SHA256 = "dd51bcb4fae4e9fbc609a1c5f1c113a289f7216a176eb0d56b85fb03f5ee3e3d"


def examples_digest(data: object) -> str:
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def _document_block() -> str:
    text = DOCUMENT.read_text(encoding="utf-8")
    start = text.index("```json\n", text.index("The file content:")) + len("```json\n")
    return text[start : text.index("```\n", start)]


def test_examples_file_is_the_shared_one() -> None:
    """MUTATION: one character of COST_EXAMPLES_SHA256 changed -> observed red."""
    assert EXAMPLES["protocol"] == 1
    assert examples_digest(EXAMPLES) == COST_EXAMPLES_SHA256
    assert (
        COST_EXAMPLES_SHA256 == "dbe644a495d5be1fe88ca62511fe36abaca072599d018c8186ccdb529987d067"
    )


def test_examples_file_is_the_block_of_the_document() -> None:
    """MUTATION: one space added to the examples file -> observed red."""
    assert EXAMPLES_PATH.read_bytes() == _document_block().encode("utf-8")
    assert f'COST_EXAMPLES_SHA256 = "{COST_EXAMPLES_SHA256}"' in DOCUMENT.read_text("utf-8")


def test_protocol_1_files_are_unchanged() -> None:
    from tests.unit.test_stats_headers_core import EXAMPLES as P1
    from tests.unit.test_stats_headers_core import EXAMPLES_SHA256

    assert EXAMPLES_SHA256 == PROTOCOL_1_SHA256
    assert examples_digest(P1) == PROTOCOL_1_SHA256


@pytest.mark.parametrize("pair", EXAMPLES["pass"])
def test_each_pass_example_is_valid(pair: dict[str, str]) -> None:
    assert valid_pair(pair["name"], pair["value"]) is True


@pytest.mark.parametrize("pair", EXAMPLES["fail"])
def test_each_fail_example_is_not_valid(pair: dict[str, str]) -> None:
    """Each fail example of the shared file is refused.

    MUTATION: ``_COST.fullmatch`` -> ``_COST.match`` -> observed red: 5 cases (Cost
    "1000000000000000", "0.018", "1e9", "18,010,950", "12\\n").
    MUTATION: the currency check ``fullmatch`` -> ``match`` -> observed red ("USDT",
    "USD\\r\\nX-Evil: 1").
    """
    assert valid_pair(pair["name"], pair["value"]) is False


def test_valid_pair_refuses_values_that_are_not_strings() -> None:
    assert valid_pair("X-Translate-Cost", 5) is False  # type: ignore[arg-type]
    assert valid_pair(None, "1") is False  # type: ignore[arg-type]


def test_each_set_kept_part_has_only_valid_family_pairs() -> None:
    """The ``kept`` of each set holds names of this family with valid values (the twin's
    result); the Medusa check itself lives in Medusa."""
    for case in EXAMPLES["sets"]:
        for name, value in case["kept"].items():
            assert name in ch.NAMES, case["about"]
            assert valid_pair(name, value), case["about"]


def test_builder_with_no_argument_is_the_raised_run() -> None:
    assert cost_headers() == {"X-Translate-Cost-Protocol": "1"}


def test_builder_hit_headers_of_the_gate() -> None:
    """MUTATION: with no source, ``X-Translate-Cost`` sent for any cost -> observed red."""
    assert cost_headers(cost=0) == {"X-Translate-Cost-Protocol": "1", "X-Translate-Cost": "0"}
    assert cost_headers(cost=5) == {"X-Translate-Cost-Protocol": "1"}
    assert cost_headers(cost=0, currency="USD") == {
        "X-Translate-Cost-Protocol": "1",
        "X-Translate-Cost": "0",
    }


def test_builder_full_set_with_a_configured_price() -> None:
    expected = EXAMPLES["sets"][-2]["kept"]
    got = cost_headers(
        cost=18010950,
        currency="USD",
        source="config",
        date="2026-09-10",
        tokens_in_cached=0,
        tokens_reasoning=17113,
    )
    assert got == expected


def test_builder_full_set_with_the_price_of_the_engine() -> None:
    expected = EXAMPLES["sets"][-1]["kept"]
    got = cost_headers(
        cost=365778, currency="USD", source="engine", date="2026-09-10", tokens_in_cached=576
    )
    assert got == expected
    assert "X-Translate-Cost-Date" not in got


def test_builder_config_needs_a_date_of_a_valid_form() -> None:
    """MUTATION: the date check of ``source="config"`` removed -> observed red."""
    for date in (None, "", "2026-9-10", "2026-12-10T00:00Z"):
        assert cost_headers(cost=1, currency="USD", source="config", date=date) == {
            "X-Translate-Cost-Protocol": "1"
        }, date


@pytest.mark.parametrize(
    "kwargs",
    [
        {"cost": 1, "currency": "usd", "source": "engine"},
        {"cost": 1, "currency": None, "source": "engine"},
        {"cost": 1, "currency": "USD", "source": "provider"},
        {"cost": -1, "currency": "USD", "source": "engine"},
        {"cost": MAX_COST + 1, "currency": "USD", "source": "engine"},
        {"cost": True, "currency": "USD", "source": "engine"},
        {"cost": None, "currency": "USD", "source": "engine"},
        {"cost": 1.0, "currency": "USD", "source": "engine"},
    ],
)
def test_builder_omits_the_whole_group_for_one_bad_value(kwargs: dict[str, Any]) -> None:
    """MUTATION: the currency check removed from the builder -> observed red (first two)."""
    got = cost_headers(tokens_in_cached=3, **kwargs)
    assert got == {"X-Translate-Cost-Protocol": "1", "X-Translate-Tokens-In-Cached": "3"}


def test_builder_largest_cost_is_sent() -> None:
    got = cost_headers(cost=MAX_COST, currency="CNY", source="engine")
    assert got["X-Translate-Cost"] == "999999999999999"


@pytest.mark.parametrize("bad", [None, -1, MAX_TOKENS + 1, True, 1.5, "3"])
def test_builder_omits_a_bad_token_count(bad: Any) -> None:
    """MUTATION: the bool test removed from ``_whole`` -> observed red (``True``)."""
    got = cost_headers(tokens_in_cached=bad, tokens_reasoning=bad)
    assert got == {"X-Translate-Cost-Protocol": "1"}
    assert cost_headers(tokens_reasoning=MAX_TOKENS)["X-Translate-Tokens-Reasoning"] == str(
        MAX_TOKENS
    )


def test_each_built_pair_is_valid() -> None:
    """Every value that the builder makes passes ``valid_pair`` and has no CR or LF."""
    sets = [
        cost_headers(),
        cost_headers(cost=0),
        cost_headers(cost=7, currency="EUR", source="engine", tokens_in_cached=1),
        cost_headers(cost=7, currency="EUR", source="config", date="2026-12-31"),
    ]
    for headers in sets:
        for name, value in headers.items():
            assert valid_pair(name, value), (name, value)
            assert re.search(r"[\r\n]", value) is None
