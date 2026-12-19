"""The prices setting (``--prices``, ``LTBRIDGE_PRICES``): Config field, env read, CLI flag,
env write-back to the Granian worker. The table rules are in ``test_prices.py``."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator

import pytest
from ltbridge.__main__ import _build_parser, _export_env, main
from ltbridge.config import Config

TABLE = '{"models": []}'


@pytest.fixture
def clean_ltbridge_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Clear every LTBRIDGE_* key, and restore the original environment afterwards."""
    saved = {k: v for k, v in os.environ.items() if k.startswith("LTBRIDGE_")}
    for k in saved:
        monkeypatch.delenv(k)
    yield
    for k in [k for k in os.environ if k.startswith("LTBRIDGE_")]:
        del os.environ[k]
    os.environ.update(saved)


def test_default_is_empty() -> None:
    assert Config(llm_url="u").prices == ""


@pytest.mark.usefixtures("clean_ltbridge_env")
@pytest.mark.parametrize("raw", [None, "", TABLE, "@prices.json"])
def test_env_value(monkeypatch: pytest.MonkeyPatch, raw: str | None) -> None:
    """MUTATION: from_env does not read LTBRIDGE_PRICES -> observed red.
    MUTATION: the --prices default is "" in place of the variable -> observed red."""
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    if raw is not None:
        monkeypatch.setenv("LTBRIDGE_PRICES", raw)
    expected = raw or ""
    assert Config.from_env().prices == expected
    assert _build_parser().parse_args(["--llm-url", "u"]).prices == expected


@pytest.mark.usefixtures("clean_ltbridge_env")
def test_cli_flag_wins_over_the_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LTBRIDGE_PRICES", "@a.json")
    assert _build_parser().parse_args(["--llm-url", "u", "--prices", TABLE]).prices == TABLE


@pytest.mark.usefixtures("clean_ltbridge_env")
def test_export_round_trip() -> None:
    """MUTATION: _export_env does not write LTBRIDGE_PRICES -> observed red."""
    _export_env(Config(llm_url="u", prices=TABLE), None)
    assert Config.from_env().prices == TABLE


@pytest.mark.usefixtures("clean_ltbridge_env")
def test_main_passes_the_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """MUTATION: remove prices=args.prices in main() -> observed red."""

    class FakeGranian:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def serve(self) -> None:
            pass

    monkeypatch.setattr("granian.Granian", FakeGranian)
    monkeypatch.setattr(
        sys, "argv", ["ltbridge", "--llm-url", "u", "--llm-model", "m", "--prices", TABLE]
    )
    main()
    assert Config.from_env().prices == TABLE
