"""The stats_headers setting: Config field, env read (fail-safe), CLI flags, env write-back."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from ltbridge.__main__ import _build_parser, _export_env
from ltbridge.config import Config

_ON = [None, "", "1", "true", "yes", "maybe"]
_OFF = ["0", "false", "off", "no", "FALSE"]


def test_the_default_is_on() -> None:
    """MUTATION: Config.stats_headers default True -> False -> observed red."""
    assert Config(llm_url="http://e", llm_model="m").stats_headers is True


@pytest.mark.parametrize("raw", _ON)
def test_unset_empty_and_unknown_values_read_as_on(
    monkeypatch: pytest.MonkeyPatch, raw: str | None
) -> None:
    """MUTATION: from_env reads the flag with env_flag (empty = off) -> observed red.
    MUTATION: the parser default reads html_flag (unknown = off) -> observed red."""
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    if raw is None:
        monkeypatch.delenv("LTBRIDGE_STATS_HEADERS", raising=False)
    else:
        monkeypatch.setenv("LTBRIDGE_STATS_HEADERS", raw)
    assert Config.from_env().stats_headers is True
    assert _build_parser().parse_args(["--llm-url", "u"]).stats_headers is True


@pytest.mark.parametrize("raw", _OFF)
def test_the_off_words_read_as_off(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    """MUTATION: from_env sets stats_headers=True, not split_flag(...) -> observed red.
    MUTATION: the parser default is True, not split_flag(...) -> observed red."""
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    monkeypatch.setenv("LTBRIDGE_STATS_HEADERS", raw)
    assert Config.from_env().stats_headers is False
    assert _build_parser().parse_args(["--llm-url", "u"]).stats_headers is False


def test_the_flags_override_the_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    """The flags win over the variable in both directions."""
    monkeypatch.delenv("LTBRIDGE_STATS_HEADERS", raising=False)
    args = _build_parser().parse_args(["--llm-url", "u", "--no-stats-headers"])
    assert args.stats_headers is False
    monkeypatch.setenv("LTBRIDGE_STATS_HEADERS", "0")
    args = _build_parser().parse_args(["--llm-url", "u", "--stats-headers"])
    assert args.stats_headers is True


@pytest.fixture
def clean_ltbridge_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Clear every LTBRIDGE_* key, and restore the original environment afterwards
    (``_export_env`` writes os.environ directly, which monkeypatch does not track)."""
    saved = {k: v for k, v in os.environ.items() if k.startswith("LTBRIDGE_")}
    for k in saved:
        monkeypatch.delenv(k)
    yield
    for k in [k for k in os.environ if k.startswith("LTBRIDGE_")]:
        del os.environ[k]
    os.environ.update(saved)


@pytest.mark.usefixtures("clean_ltbridge_env")
@pytest.mark.parametrize(("value", "written"), [(False, "0"), (True, "1")])
def test_export_env_round_trips_through_from_env(value: bool, written: str) -> None:
    """MUTATION: _export_env writes "1" for both values -> observed red."""
    _export_env(Config(llm_url="u", llm_model="m", stats_headers=value), None)
    assert os.environ["LTBRIDGE_STATS_HEADERS"] == written
    assert Config.from_env().stats_headers is value
