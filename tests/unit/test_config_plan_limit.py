"""The plan_char_limit setting: Config field, env read (fail-safe), CLI flag, env write-back."""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Iterator

import pytest
from ltbridge.__main__ import _build_parser, _export_env, main
from ltbridge.config import Config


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


def test_default() -> None:
    assert Config(llm_url="u").plan_char_limit == 5_000_000


@pytest.mark.usefixtures("clean_ltbridge_env")
@pytest.mark.parametrize(
    ("raw", "expected"), [(None, 5_000_000), ("", 5_000_000), ("0", 0), ("123", 123)]
)
def test_env_values(monkeypatch: pytest.MonkeyPatch, raw: str | None, expected: int) -> None:
    """MUTATION: from_env reads the constant 5_000_000, not the variable -> observed red.
    MUTATION: the parser default is the constant, not split_number(...) -> observed red."""
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    if raw is not None:
        monkeypatch.setenv("LTBRIDGE_PLAN_CHAR_LIMIT", raw)
    assert Config.from_env().plan_char_limit == expected
    assert _build_parser().parse_args(["--llm-url", "u"]).plan_char_limit == expected


@pytest.mark.usefixtures("clean_ltbridge_env")
def test_bad_env_value_gives_default_and_one_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    monkeypatch.setenv("LTBRIDGE_PLAN_CHAR_LIMIT", "abc")
    with caplog.at_level(logging.WARNING, logger="ltbridge.config"):
        assert Config.from_env().plan_char_limit == 5_000_000
    records = [r for r in caplog.records if r.name == "ltbridge.config"]
    assert len(records) == 1
    assert records[0].levelno == logging.WARNING
    text = records[0].getMessage()
    assert "LTBRIDGE_PLAN_CHAR_LIMIT" in text
    assert "abc" not in text


def test_negative_gives_default_and_one_warning(caplog: pytest.LogCaptureFixture) -> None:
    """MUTATION: __post_init__ lets a negative value stand -> observed red."""
    with caplog.at_level(logging.WARNING, logger="ltbridge.config"):
        assert Config(llm_url="u", plan_char_limit=-1).plan_char_limit == 5_000_000
    records = [r for r in caplog.records if r.name == "ltbridge.config"]
    assert len(records) == 1
    assert records[0].levelno == logging.WARNING


@pytest.mark.usefixtures("clean_ltbridge_env")
def test_cli_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LTBRIDGE_PLAN_CHAR_LIMIT", "9")
    args = _build_parser().parse_args(["--llm-url", "u", "--plan-char-limit", "7"])
    assert args.plan_char_limit == 7


@pytest.mark.usefixtures("clean_ltbridge_env")
def test_export_round_trip() -> None:
    """MUTATION: _export_env does not write the variable -> observed red."""
    _export_env(Config(llm_url="u", plan_char_limit=42), None)
    assert Config.from_env().plan_char_limit == 42


@pytest.mark.usefixtures("clean_ltbridge_env")
def test_main_passes_the_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """main() puts --plan-char-limit into the environment the worker reads. No server starts.

    MUTATION: remove plan_char_limit=args.plan_char_limit in main() -> observed red.
    """
    started: list[bool] = []

    class FakeGranian:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def serve(self) -> None:
            started.append(True)

    monkeypatch.setattr("granian.Granian", FakeGranian)
    monkeypatch.setattr(
        sys,
        "argv",
        ["ltbridge", "--llm-url", "u", "--llm-model", "m", "--plan-char-limit", "7"],
    )
    main()
    assert started == [True]
    assert Config.from_env().plan_char_limit == 7
