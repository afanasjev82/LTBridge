"""Translate stats, the observer protocol, the Prometheus observer and the request log line."""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest
from ltbridge.pipeline import (
    OUTCOME_MARKED,
    OUTCOME_OK,
    PrometheusTranslateObserver,
    TranslateStats,
    publish,
)
from prometheus_client import CollectorRegistry


def _stats(**overrides: object) -> TranslateStats:
    base = TranslateStats(
        fmt="text",
        source="en",
        target="de",
        q_chars=4000,
        calls=1,
        tokenize_calls=0,
        units_cut=0,
        repairs=0,
        retries=0,
        filled_units=0,
        untranslated_chars=0,
        engine_failures=0,
        failed_checks={},
        outcome=OUTCOME_OK,
        fallback=None,
        seconds=12.34,
    )
    return replace(base, **overrides)  # type: ignore[arg-type]


class RecordingObserver:
    def __init__(self) -> None:
        self.seen: list[TranslateStats] = []

    def on_translate(self, stats: TranslateStats) -> None:
        self.seen.append(stats)


class RaisingObserver:
    def on_translate(self, stats: TranslateStats) -> None:
        raise ValueError("SECRET")


def _split_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "ltbridge.split"]


def test_publish_logs_one_info_line_with_counts_only(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="ltbridge.split")
    stats = _stats(
        calls=3,
        tokenize_calls=1,
        units_cut=2,
        repairs=1,
        failed_checks={"tags": 2, "paragraphs": 1},
    )
    publish(stats, None)
    records = _split_records(caplog)
    assert len(records) == 1
    assert records[0].levelno == logging.INFO
    message = records[0].getMessage()
    assert "calls=3" in message
    assert "checks=paragraphs:1,tags:2" in message
    assert message == (
        "translate split (calls=3 tokenize=1 units=2 repairs=1 retries=0 filled=0"
        " untranslated=0 checks=paragraphs:1,tags:2 engine_failures=0"
        " attr=0/0 script=0/0 kept_chars=0 q_chars=4000"
        " fmt=text src=en tgt=de outcome=ok fallback=None seconds=12.3)"
    )


def test_the_log_line_shows_kept_over_all_optional_pieces_before_q_chars(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """MUTATION: publish passes attr_texts before attr_kept (all/kept) -> observed red."""
    caplog.set_level(logging.INFO, logger="ltbridge.split")
    stats = _stats(
        calls=4,
        attr_texts=7,
        attr_kept=2,
        script_texts=3,
        script_kept=1,
        optional_kept_chars=55,
    )
    publish(stats, None)
    records = _split_records(caplog)
    assert len(records) == 1
    assert records[0].getMessage() == (
        "translate split (calls=4 tokenize=0 units=0 repairs=0 retries=0 filled=0"
        " untranslated=0 checks=- engine_failures=0"
        " attr=2/7 script=1/3 kept_chars=55 q_chars=4000"
        " fmt=text src=en tgt=de outcome=ok fallback=None seconds=12.3)"
    )


def test_the_optional_piece_counts_default_to_zero() -> None:
    stats = _stats()
    assert (
        stats.attr_texts,
        stats.attr_kept,
        stats.script_texts,
        stats.script_kept,
        stats.optional_kept_chars,
    ) == (0, 0, 0, 0, 0)


def test_the_prometheus_observer_adds_the_optional_piece_counts() -> None:
    """MUTATION: on_translate does not add script_kept -> observed red.
    MUTATION: optional_kept_chars counter adds attr_texts -> observed red."""
    registry = CollectorRegistry()
    observer = PrometheusTranslateObserver(registry)
    observer.on_translate(
        _stats(attr_texts=7, attr_kept=2, script_texts=3, script_kept=1, optional_kept_chars=55)
    )
    observer.on_translate(
        _stats(attr_texts=1, attr_kept=1, script_texts=2, script_kept=0, optional_kept_chars=10)
    )

    def value(name: str) -> float | None:
        return registry.get_sample_value(name, {})

    assert value("ltbridge_translate_attr_texts_total") == 8.0
    assert value("ltbridge_translate_attr_kept_total") == 3.0
    assert value("ltbridge_translate_script_texts_total") == 5.0
    assert value("ltbridge_translate_script_kept_total") == 1.0
    assert value("ltbridge_translate_optional_kept_chars_total") == 65.0


def test_the_prometheus_observer_adds_the_untagged_answers() -> None:
    registry = CollectorRegistry()
    observer = PrometheusTranslateObserver(registry)
    name = "ltbridge_translate_untagged_answers_total"
    observer.on_translate(_stats())
    assert registry.get_sample_value(name, {}) == 0.0
    observer.on_translate(_stats(untagged_answers=2))
    observer.on_translate(_stats(untagged_answers=1))
    assert registry.get_sample_value(name, {}) == 3.0


def test_the_untagged_answers_have_their_own_log_line(caplog: pytest.LogCaptureFixture) -> None:
    """The request line keeps its format, and a single passing call still writes none."""
    caplog.set_level(logging.INFO, logger="ltbridge.split")
    publish(_stats(untagged_answers=1), None)
    line = "translate added tags removed (answers=1 calls=1 q_chars=4000)"
    assert [r.getMessage() for r in _split_records(caplog)] == [line]
    assert [r.levelno for r in _split_records(caplog)] == [logging.INFO]
    caplog.clear()
    publish(_stats(calls=2), None)
    plain = [r.getMessage() for r in _split_records(caplog)]
    caplog.clear()
    publish(_stats(calls=2, untagged_answers=1), None)
    assert [r.getMessage() for r in _split_records(caplog)] == [
        *plain,
        "translate added tags removed (answers=1 calls=2 q_chars=4000)",
    ]


def test_publish_logs_dash_for_no_failed_checks(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="ltbridge.split")
    publish(_stats(filled_units=1, untranslated_chars=300), None)
    records = _split_records(caplog)
    assert len(records) == 1
    assert "checks=- " in records[0].getMessage()
    assert "filled=1" in records[0].getMessage()


def test_publish_silent_for_single_passing_call(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="ltbridge.split")
    publish(_stats(calls=1, filled_units=0), None)
    assert _split_records(caplog) == []


def test_publish_calls_observer_once() -> None:
    observer = RecordingObserver()
    stats = _stats()
    publish(stats, observer)
    assert observer.seen == [stats]


def test_publish_swallows_observer_errors(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    publish(_stats(calls=2), RaisingObserver())
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].getMessage() == "translate observer raised (error=ValueError)"
    assert all("SECRET" not in r.getMessage() for r in caplog.records)
    assert all(r.exc_info is None for r in errors)


def test_prometheus_observer_counts() -> None:
    registry = CollectorRegistry()
    observer = PrometheusTranslateObserver(registry)
    observer.on_translate(
        _stats(
            calls=5,
            tokenize_calls=2,
            units_cut=3,
            repairs=1,
            retries=1,
            filled_units=1,
            untranslated_chars=120,
            failed_checks={"short": 1, "tags": 2},
            outcome=OUTCOME_MARKED,
            fallback="incomplete",
        )
    )
    observer.on_translate(_stats(calls=1, untranslated_chars=30, failed_checks={"tags": 1}))

    def value(name: str, labels: dict[str, str] | None = None) -> float | None:
        return registry.get_sample_value(name, labels or {})

    assert value("ltbridge_translate_requests_total", {"outcome": "marked"}) == 1.0
    assert value("ltbridge_translate_requests_total", {"outcome": "ok"}) == 1.0
    assert value("ltbridge_translate_engine_calls_total") == 6.0
    assert value("ltbridge_translate_tokenize_calls_total") == 2.0
    assert value("ltbridge_translate_units_cut_total") == 3.0
    assert value("ltbridge_translate_repairs_total") == 1.0
    assert value("ltbridge_translate_retries_total") == 1.0
    assert value("ltbridge_translate_filled_units_total") == 1.0
    assert value("ltbridge_translate_untranslated_chars_total") == 150.0
    assert value("ltbridge_translate_failed_checks_total", {"check": "tags"}) == 3.0
    assert value("ltbridge_translate_failed_checks_total", {"check": "short"}) == 1.0
    assert value("ltbridge_translate_marked_total", {"reason": "incomplete"}) == 1.0
    assert value("ltbridge_translate_marked_total", {"reason": "llm_error"}) is None


def test_prometheus_observer_prefix() -> None:
    registry = CollectorRegistry()
    observer = PrometheusTranslateObserver(registry, prefix="proxy")
    observer.on_translate(_stats(calls=2))
    assert registry.get_sample_value("proxy_translate_engine_calls_total", {}) == 2.0
    assert registry.get_sample_value("ltbridge_translate_engine_calls_total", {}) is None
