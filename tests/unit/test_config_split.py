"""Split settings: Config fields, env_flag, from_env, CLI defaults, env write-back."""

from __future__ import annotations

import dataclasses
import logging
import math
import os
from collections.abc import Iterator

import pytest
from ltbridge.__main__ import _build_parser, _export_env
from ltbridge.config import Config, env_flag, html_flag, split_flag

SPLIT_FIELDS = [
    "split_enabled",
    "split_max_tokens",
    "split_expansion",
    "split_parallel",
    "split_max_calls",
    "split_deadline_s",
    "html_texts",
    "html_script_texts",
    "stats_headers",
    "plan_char_limit",
    "prices",
    "copy_source_style",
]


def test_split_fields_defaults_and_order() -> None:
    """MUTATION: Config.html_texts default True -> False -> observed red.
    MUTATION: Config.html_script_texts default False -> True -> observed red."""
    c = Config(llm_url="u")
    assert (
        c.split_enabled,
        c.split_max_tokens,
        c.split_expansion,
        c.split_parallel,
        c.split_max_calls,
        c.split_deadline_s,
        c.html_texts,
        c.html_script_texts,
    ) == (True, 0, 3.5, 4, 64, 300.0, True, False)
    names = [f.name for f in dataclasses.fields(Config)]
    assert names[names.index("mark_fallback") + 1 :] == SPLIT_FIELDS


def test_the_html_texts_variable_set_to_zero_turns_the_setting_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MUTATION: from_env reads html_texts from LTBRIDGE_SPLIT -> observed red.
    MUTATION: the --html-texts default is True, not html_flag(...) -> observed red."""
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    monkeypatch.setenv("LTBRIDGE_HTML_TEXTS", "0")
    assert Config.from_env().html_texts is False
    assert _build_parser().parse_args(["--llm-url", "u"]).html_texts is False


def test_an_unset_html_texts_variable_gives_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    monkeypatch.delenv("LTBRIDGE_HTML_TEXTS", raising=False)
    assert Config.from_env().html_texts is True
    assert _build_parser().parse_args(["--llm-url", "u"]).html_texts is True


@pytest.mark.parametrize("name", ["LTBRIDGE_HTML_TEXTS", "LTBRIDGE_HTML_SCRIPT_TEXTS"])
def test_an_unknown_html_switch_value_gives_off_with_one_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, name: str
) -> None:
    """LS-11, ruling 11: an unknown value of the two HTML switches reads as off, and the
    WARNING names the variable, not its value.

    MUTATION: from_env reads html_texts with split_flag (unknown = on) -> observed red.
    MUTATION: the --html-texts default reads split_flag(...) -> observed red.
    MUTATION: html_flag gives the default for an unknown value -> observed red (row
    LTBRIDGE_HTML_TEXTS)."""
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    monkeypatch.setenv(name, "maybe-secret")
    field = name.removeprefix("LTBRIDGE_").lower()
    for read in (
        lambda: getattr(Config.from_env(), field),
        lambda: getattr(_build_parser().parse_args(["--llm-url", "u"]), field),
    ):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            assert read() is False
        warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warnings) == 1
        assert name in warnings[0] and "maybe-secret" not in warnings[0]


@pytest.mark.parametrize(
    ("raw", "default", "expected"),
    [
        (None, True, True),
        (None, False, False),
        ("", True, True),
        ("  ", False, False),
        ("1", False, True),
        (" TRUE ", False, True),
        ("on", False, True),
        ("yes", False, True),
        ("0", True, False),
        ("false", True, False),
        ("Off", True, False),
        ("no", True, False),
        ("2", True, False),
    ],
)
def test_html_flag_reads_the_on_and_off_words_and_fails_to_off(
    monkeypatch: pytest.MonkeyPatch, raw: str | None, default: bool, expected: bool
) -> None:
    """MUTATION: an empty value reads as off -> observed red.
    MUTATION: an unknown value gives the default -> observed red."""
    if raw is None:
        monkeypatch.delenv("LTBRIDGE_HTML_SCRIPT_TEXTS", raising=False)
    else:
        monkeypatch.setenv("LTBRIDGE_HTML_SCRIPT_TEXTS", raw)
    assert html_flag("LTBRIDGE_HTML_SCRIPT_TEXTS", default) is expected


def test_the_html_script_texts_variable_and_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    """A4: ``LTBRIDGE_HTML_SCRIPT_TEXTS`` and ``--html-script-texts`` (default off).

    MUTATION: from_env does not read LTBRIDGE_HTML_SCRIPT_TEXTS -> observed red.
    MUTATION: --html-script-texts uses action="store_true" (no --no-html-script-texts) ->
    observed red."""
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    monkeypatch.delenv("LTBRIDGE_HTML_SCRIPT_TEXTS", raising=False)
    assert Config.from_env().html_script_texts is False
    assert _build_parser().parse_args(["--llm-url", "u"]).html_script_texts is False
    monkeypatch.setenv("LTBRIDGE_HTML_SCRIPT_TEXTS", "1")
    assert Config.from_env().html_script_texts is True
    assert _build_parser().parse_args(["--llm-url", "u"]).html_script_texts is True
    args = _build_parser().parse_args(["--llm-url", "u", "--no-html-script-texts"])
    assert args.html_script_texts is False
    monkeypatch.setenv("LTBRIDGE_HTML_SCRIPT_TEXTS", "0")
    args = _build_parser().parse_args(["--llm-url", "u", "--html-script-texts"])
    assert args.html_script_texts is True


def test_the_html_texts_flags_override_the_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    """MUTATION: --html-texts uses action="store_true" (no --no-html-texts) -> observed red."""
    monkeypatch.delenv("LTBRIDGE_HTML_TEXTS", raising=False)
    args = _build_parser().parse_args(["--llm-url", "u", "--no-html-texts"])
    assert args.html_texts is False
    monkeypatch.setenv("LTBRIDGE_HTML_TEXTS", "0")
    args = _build_parser().parse_args(["--llm-url", "u", "--html-texts"])
    assert args.html_texts is True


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
        "LTBRIDGE_HTML_TEXTS",
        "LTBRIDGE_HTML_SCRIPT_TEXTS",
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
        a.html_texts,
        a.html_script_texts,
    ) == (True, 0, 3.5, 4, 64, 300.0, True, False)


@pytest.mark.parametrize(
    "raw,expected,warned",
    [
        (None, True, False),
        ("", True, False),
        ("   ", True, False),
        ("1", True, False),
        ("true", True, False),
        (" On ", True, False),
        ("YES", True, False),
        ("0", False, False),
        ("false", False, False),
        (" OFF ", False, False),
        ("No", False, False),
        ("enabled", True, True),
        ("y", True, True),
        ("2", True, True),
    ],
)
def test_split_switch_fails_safe(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    raw: str | None,
    expected: bool,
    warned: bool,
) -> None:
    """MUTATION: from_env reads split_flag("LTBRIDGE_SPLIT") for html_texts -> observed red
    (the three rows of an unknown value, which expect one warning)."""
    if raw is None:
        monkeypatch.delenv("LTBRIDGE_SPLIT", raising=False)
    else:
        monkeypatch.setenv("LTBRIDGE_SPLIT", raw)
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    for read in (
        lambda: split_flag(),
        lambda: Config.from_env().split_enabled,
        lambda: _build_parser().parse_args(["--llm-url", "u"]).split,
    ):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            assert read() is expected
        warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warnings) == (1 if warned else 0)
        assert all("LTBRIDGE_SPLIT" in w for w in warnings)


def test_env_flag_keeps_its_behaviour_for_other_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LTBRIDGE_OTHER", "")
    assert env_flag("LTBRIDGE_OTHER", True) is False
    monkeypatch.setenv("LTBRIDGE_OTHER", "enabled")
    assert env_flag("LTBRIDGE_OTHER", True) is False


@pytest.mark.parametrize(
    "field,bad,good",
    [
        ("split_expansion", math.nan, 3.5),
        ("split_expansion", math.inf, 3.5),
        ("split_expansion", -1.0, 3.5),
        ("split_deadline_s", math.nan, 300.0),
        ("split_deadline_s", -math.inf, 300.0),
        ("split_deadline_s", -5.0, 300.0),
        ("split_max_tokens", -1, 0),
        ("split_parallel", 0, 1),
        ("split_parallel", -3, 1),
        ("split_max_calls", 0, 1),
        ("split_max_calls", -1, 1),
    ],
)
def test_bad_split_numbers_are_normalised(field: str, bad: float, good: float) -> None:
    c = Config(llm_url="u", **{field: bad})  # type: ignore[arg-type]
    assert getattr(c, field) == good


def test_good_split_numbers_and_other_fields_are_kept() -> None:
    c = Config(
        llm_url="u",
        split_expansion=0.0,
        split_deadline_s=0.0,
        split_max_tokens=0,
        split_parallel=1,
        split_max_calls=1,
        llm_max_tokens=-5,
        llm_timeout=-1.0,
        llm_chars_per_token=math.nan,
    )
    assert (c.split_expansion, c.split_deadline_s, c.split_max_tokens) == (0.0, 0.0, 0)
    assert (c.split_parallel, c.split_max_calls) == (1, 1)
    assert c.llm_max_tokens == -5 and c.llm_timeout == -1.0
    assert math.isnan(c.llm_chars_per_token)


def test_nan_expansion_from_env_does_not_break_sizing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    monkeypatch.setenv("LTBRIDGE_SPLIT_EXPANSION", "nan")
    c = Config.from_env()
    assert c.split_expansion == 3.5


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
    """MUTATION: _export_env does not write LTBRIDGE_HTML_TEXTS -> observed red.
    MUTATION: _export_env does not write LTBRIDGE_HTML_SCRIPT_TEXTS -> observed red."""
    c = Config(
        llm_url="u",
        llm_model="m",
        split_enabled=False,
        split_max_tokens=8192,
        split_expansion=2.0,
        split_parallel=1,
        split_max_calls=9,
        split_deadline_s=12.5,
        html_texts=False,
        html_script_texts=True,
    )
    _export_env(c, None)
    assert Config.from_env() == c
    assert os.environ["LTBRIDGE_SPLIT"] == "0"
    assert os.environ["LTBRIDGE_HTML_TEXTS"] == "0"
    assert os.environ["LTBRIDGE_HTML_SCRIPT_TEXTS"] == "1"


@pytest.mark.usefixtures("clean_ltbridge_env")
def test_export_env_resolved_model_fills_empty_model() -> None:
    """MUTATION: _export_env does not write LTBRIDGE_HTML_TEXTS -> observed red.
    MUTATION: Config.html_texts default True -> False -> observed red.
    MUTATION: _export_env does not write LTBRIDGE_HTML_SCRIPT_TEXTS -> observed red.
    MUTATION: Config.html_script_texts default False -> True -> observed red."""
    _export_env(Config(llm_url="u"), "resolved")
    assert Config.from_env().llm_model == "resolved"
    assert os.environ["LTBRIDGE_SPLIT"] == "1"
    assert os.environ["LTBRIDGE_HTML_TEXTS"] == "1"
    assert os.environ["LTBRIDGE_HTML_SCRIPT_TEXTS"] == "0"


# --- K7: a blank or unreadable split number does not stop the start ---------------------------

_SPLIT_NUMBERS = [
    ("LTBRIDGE_SPLIT_MAX_TOKENS", "split_max_tokens", 0),
    ("LTBRIDGE_SPLIT_EXPANSION", "split_expansion", 3.5),
    ("LTBRIDGE_SPLIT_PARALLEL", "split_parallel", 4),
    ("LTBRIDGE_SPLIT_MAX_CALLS", "split_max_calls", 64),
    ("LTBRIDGE_SPLIT_DEADLINE_S", "split_deadline_s", 300.0),
]


@pytest.mark.parametrize("var,field,default", _SPLIT_NUMBERS)
@pytest.mark.parametrize("raw,warned", [("", False), ("   ", False), ("abc", True)])
def test_blank_or_bad_split_number_gives_the_default(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    var: str,
    field: str,
    default: float,
    raw: str,
    warned: bool,
) -> None:
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    monkeypatch.setenv(var, raw)
    with caplog.at_level(logging.WARNING, logger="ltbridge.config"):
        config = Config.from_env()
    assert getattr(config, field) == default
    lines = [r.getMessage() for r in caplog.records if r.name == "ltbridge.config"]
    if warned:
        assert len(lines) == 1 and var in lines[0] and "abc" not in lines[0]
    else:
        assert lines == []
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="ltbridge.config"):
        args = _build_parser().parse_args(["--llm-url", "u"])
    assert getattr(args, field) == default
    lines = [r.getMessage() for r in caplog.records if r.name == "ltbridge.config"]
    assert len(lines) == (1 if warned else 0)
