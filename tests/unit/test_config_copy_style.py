"""The copy_source_style setting: Config field, env read, CLI flags, env write-back, banner."""

from __future__ import annotations

import dataclasses
import logging
import os
from collections.abc import Iterator

import pytest
from ltbridge.__main__ import _build_parser, _export_env, main
from ltbridge.config import Config
from ltbridge.server.banner import _runtime_rows

_VARIABLE = "LTBRIDGE_COPY_SOURCE_STYLE"


def test_the_default_is_off_and_the_field_is_the_last_one() -> None:
    """A positional ``Config(...)`` of an embedder keeps its meaning only with a last field.

    MUTATION: Config.copy_source_style default False -> True -> observed red."""
    assert Config(llm_url="u").copy_source_style is False
    assert dataclasses.fields(Config)[-1].name == "copy_source_style"


@pytest.mark.parametrize(
    ("raw", "expected", "warned"),
    [
        (None, False, False),
        ("", False, False),
        ("0", False, False),
        ("Off", False, False),
        ("1", True, False),
        (" TRUE ", True, False),
        ("on", True, False),
        ("yes", True, False),
        ("maybe-secret", False, True),
    ],
)
def test_the_variable_follows_the_rules_of_the_html_switches(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    raw: str | None,
    expected: bool,
    warned: bool,
) -> None:
    """An unknown value is off, and one WARNING names the variable, not its value.

    MUTATION: from_env does not read the variable -> observed red.
    MUTATION: the parser default is False, not html_flag(...) -> observed red.
    MUTATION: from_env reads it with split_flag (unknown = on) -> observed red."""
    monkeypatch.setenv("LTBRIDGE_LLM_URL", "u")
    if raw is None:
        monkeypatch.delenv(_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(_VARIABLE, raw)
    for read in (
        lambda: Config.from_env().copy_source_style,
        lambda: _build_parser().parse_args(["--llm-url", "u"]).copy_source_style,
    ):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            assert read() is expected
        warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warnings) == (1 if warned else 0)
        assert all(_VARIABLE in w and "maybe-secret" not in w for w in warnings)


def test_the_flags_override_the_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    """MUTATION: the flag uses action="store_true" (no --no-copy-source-style) -> observed red."""
    monkeypatch.setenv(_VARIABLE, "1")
    args = _build_parser().parse_args(["--llm-url", "u", "--no-copy-source-style"])
    assert args.copy_source_style is False
    monkeypatch.setenv(_VARIABLE, "0")
    args = _build_parser().parse_args(["--llm-url", "u", "--copy-source-style"])
    assert args.copy_source_style is True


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
    """The workers read the setting from the variable that the start writes.

    MUTATION: _export_env does not write the variable -> observed red."""
    config = Config(llm_url="u", llm_model="m", copy_source_style=value)
    _export_env(config, None)
    assert os.environ[_VARIABLE] == written
    assert Config.from_env() == config


@pytest.mark.usefixtures("clean_ltbridge_env")
@pytest.mark.parametrize(("flags", "value"), [([], False), (["--copy-source-style"], True)])
def test_the_start_gives_the_flag_to_the_server(
    monkeypatch: pytest.MonkeyPatch, flags: list[str], value: bool
) -> None:
    """MUTATION: ``main`` does not give args.copy_source_style to Config -> observed red."""
    served: list[bool] = []

    class _Server:
        def __init__(self, **kwargs: object) -> None:
            served.append(Config.from_env().copy_source_style)

        def serve(self) -> None:
            """Start nothing."""

    monkeypatch.setattr("granian.Granian", _Server)
    monkeypatch.setattr("sys.argv", ["ltbridge", "--llm-url", "u", "--llm-model", "m", *flags])
    main()
    assert served == [value]


@pytest.mark.parametrize(("value", "shown"), [(False, "off"), (True, "on")])
def test_the_banner_shows_the_setting(value: bool, shown: str) -> None:
    """MUTATION: the row removed -> observed red."""
    rows = _runtime_rows(Config(llm_url="u", copy_source_style=value), None, 1)
    assert ("copy source style", shown) in rows
