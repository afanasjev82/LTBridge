"""Split settings: Config fields, env_flag, from_env, CLI defaults, env write-back."""

from __future__ import annotations

import dataclasses
import os
from collections.abc import Iterator

import pytest
from ltbridge.__main__ import _build_parser, _export_env
from ltbridge.config import Config, env_flag

SPLIT_FIELDS = [
    "split_enabled",
    "split_max_tokens",
    "split_expansion",
    "split_parallel",
    "split_max_calls",
    "split_deadline_s",
]


def test_split_fields_defaults_and_order() -> None:
    c = Config(llm_url="u")
    assert (
        c.split_enabled,
        c.split_max_tokens,
        c.split_expansion,
        c.split_parallel,
        c.split_max_calls,
        c.split_deadline_s,
    ) == (True, 0, 3.5, 4, 64, 300.0)
    names = [f.name for f in dataclasses.fields(Config)]
    assert names[names.index("mark_fallback") + 1 :] == SPLIT_FIELDS


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1", True),
        ("true", True),
        ("ON", True),
        ("yes", True),
        (" Yes ", True),
        ("0", False),
        ("false", False),
        ("off", False),
        ("no", False),
    ],
)
def test_env_flag_values(monkeypatch: pytest.MonkeyPatch, raw: str, expected: bool) -> None:
    monkeypatch.setenv("LTBRIDGE_SPLIT", raw)
    assert env_flag("LTBRIDGE_SPLIT", True) is expected


def test_env_flag_unset_uses_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LTBRIDGE_SPLIT", raising=False)
    assert env_flag("LTBRIDGE_SPLIT", True) is True
    assert env_flag("LTBRIDGE_SPLIT", False) is False


def test_from_env_reads_split_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in {
        "LTBRIDGE_LLM_URL": "u",
        "LTBRIDGE_SPLIT": "0",
        "LTBRIDGE_SPLIT_MAX_TOKENS": "8192",
        "LTBRIDGE_SPLIT_EXPANSION": "2.5",
        "LTBRIDGE_SPLIT_PARALLEL": "1",
        "LTBRIDGE_SPLIT_MAX_CALLS": "10",
        "LTBRIDGE_SPLIT_DEADLINE_S": "0",
    }.items():
        monkeypatch.setenv(k, v)
    c = Config.from_env()
    assert (
        c.split_enabled,
        c.split_max_tokens,
        c.split_expansion,
        c.split_parallel,
        c.split_max_calls,
        c.split_deadline_s,
    ) == (False, 8192, 2.5, 1, 10, 0.0)


def test_parser_defaults_read_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LTBRIDGE_SPLIT", "0")
    monkeypatch.setenv("LTBRIDGE_SPLIT_MAX_TOKENS", "8192")
    args = _build_parser().parse_args(["--llm-url", "u"])
    assert args.split is False and args.split_max_tokens == 8192
    args = _build_parser().parse_args(["--llm-url", "u", "--split", "--split-parallel", "2"])
    assert args.split is True and args.split_parallel == 2
    args = _build_parser().parse_args(["--llm-url", "u", "--no-split"])
    assert args.split is False


def test_parser_defaults_without_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in [
        "LTBRIDGE_SPLIT",
        "LTBRIDGE_SPLIT_MAX_TOKENS",
        "LTBRIDGE_SPLIT_EXPANSION",
        "LTBRIDGE_SPLIT_PARALLEL",
        "LTBRIDGE_SPLIT_MAX_CALLS",
        "LTBRIDGE_SPLIT_DEADLINE_S",
    ]:
        monkeypatch.delenv(k, raising=False)
    a = _build_parser().parse_args(["--llm-url", "u"])
    assert (
        a.split,
        a.split_max_tokens,
        a.split_expansion,
        a.split_parallel,
        a.split_max_calls,
        a.split_deadline_s,
    ) == (True, 0, 3.5, 4, 64, 300.0)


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
def test_export_env_round_trips_through_from_env() -> None:
    c = Config(
        llm_url="u",
        llm_model="m",
        split_enabled=False,
        split_max_tokens=8192,
        split_expansion=2.0,
        split_parallel=1,
        split_max_calls=9,
        split_deadline_s=12.5,
    )
    _export_env(c, None)
    assert Config.from_env() == c
    assert os.environ["LTBRIDGE_SPLIT"] == "0"


@pytest.mark.usefixtures("clean_ltbridge_env")
def test_export_env_resolved_model_fills_empty_model() -> None:
    _export_env(Config(llm_url="u"), "resolved")
    assert Config.from_env().llm_model == "resolved"
    assert os.environ["LTBRIDGE_SPLIT"] == "1"
