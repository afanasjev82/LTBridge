"""What one translate request did: its counts, the observer seam and the request log line.

:class:`TranslateStats` carries sizes and counts only, never client text. :func:`publish`
writes one INFO line for a request that needed more than one engine call or filled a
unit, and one for a request with an answer that was accepted without the tags that it added,
then hands the stats to an optional :class:`TranslateObserver`;
:class:`PrometheusTranslateObserver` is the observer LTBridge's own ``/metrics`` uses.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from prometheus_client import CollectorRegistry, Counter

from ..core.prices import Cost

OUTCOME_OK = "ok"
OUTCOME_MARKED = "marked"
OUTCOME_RAISED = "raised"

_log = logging.getLogger("ltbridge.split")

_LOG_FORMAT = (
    "translate split (calls=%d tokenize=%d units=%d repairs=%d retries=%d filled=%d "
    "untranslated=%d checks=%s engine_failures=%d attr=%d/%d script=%d/%d kept_chars=%d "
    "q_chars=%d fmt=%s src=%s tgt=%s "
    "outcome=%s fallback=%s seconds=%.1f)"
)
_UNTAGGED_FORMAT = "translate added tags removed (answers=%d calls=%d q_chars=%d)"


@dataclass(frozen=True)
class TranslateStats:
    """Counts of one translate request.

    Attributes:
        fmt: request format (``text`` or ``html``).
        source: source language code.
        target: target language code.
        q_chars: length of ``q`` in characters.
        calls: engine translate calls, retries included.
        tokenize_calls: ``/tokenize`` calls.
        units_cut: send units made by the first cut and by count-rule halving; 0 when
            the whole text was sent.
        repairs: failed units cut into smaller units, HTML step 2 included.
        retries: same-unit resends (length retry, engine-failure retry, uncuttable resend).
        filled_units: units answered with their source text.
        untranslated_chars: characters of source text left in the answer.
        engine_failures: engine calls that failed.
        failed_checks: check name -> failed answers (``join`` for the join guard).
        outcome: ``ok``, ``marked`` or ``raised``.
        fallback: the marked fallback reason, or None.
        seconds: wall time of the request.
        attr_texts: unique text-attribute values of copied tags that qualify for a call.
        attr_kept: of ``attr_texts``, those whose result is their source text.
        script_texts: scripts that qualify for a call.
        script_kept: of ``script_texts``, those whose result is their source text.
        optional_kept_chars: characters of the kept attribute values and scripts.
        prompt_tokens: sum of the engine's prompt counts over every answer of the request
            (refused answers included); None when no call gave an answer or one answer had
            no prompt count or no output count.
        completion_tokens: the same sum of the output counts; None in the same cases.
        cached_tokens: the sum of the cached prompt counts over the same answers; None when no
            answer came or one answer had no cached count (v0.6.0, ``docs/cost-headers.md``).
        reasoning_tokens: the same sum of the reasoning counts; None in the same cases.
        cost: the cost of the counted calls; None when it is not known (rules 5 and 7). A
            request with no engine call has the cost 0 by rule 6, which the server sends from
            ``calls``.
        untagged_answers: answers that failed a check and were accepted after the removal of
            the formatting tags that they added to a text without markup
            (:func:`~ltbridge.core.added_tags.drop_added_tags`). They are not in
            ``failed_checks``.
    """

    fmt: str
    source: str
    target: str
    q_chars: int
    calls: int
    tokenize_calls: int
    units_cut: int
    repairs: int
    retries: int
    filled_units: int
    untranslated_chars: int
    engine_failures: int
    failed_checks: Mapping[str, int]
    outcome: str
    fallback: str | None
    seconds: float
    attr_texts: int = 0
    attr_kept: int = 0
    script_texts: int = 0
    script_kept: int = 0
    optional_kept_chars: int = 0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None
    cost: Cost | None = None
    untagged_answers: int = 0


class TranslateObserver(Protocol):
    """Receives the stats of every translate request."""

    def on_translate(self, stats: TranslateStats) -> None: ...


class PrometheusTranslateObserver:
    """Counts translate requests on a Prometheus registry.

    Args:
        registry: the registry the counters are declared on.
        prefix: metric name prefix (``{prefix}_translate_...``).
    """

    def __init__(self, registry: CollectorRegistry, prefix: str = "ltbridge") -> None:
        def counter(name: str, doc: str, labels: tuple[str, ...] = ()) -> Counter:
            return Counter(f"{prefix}_translate_{name}", doc, labels, registry=registry)

        self._requests = counter("requests", "Translate requests by outcome", ("outcome",))
        self._engine_calls = counter("engine_calls", "Engine translate calls, retries included")
        self._tokenize_calls = counter("tokenize_calls", "Engine /tokenize calls")
        self._units_cut = counter("units_cut", "Send units made by cutting")
        self._repairs = counter("repairs", "Failed units cut into smaller units")
        self._retries = counter("retries", "Same-unit resends")
        self._filled_units = counter("filled_units", "Units answered with their source text")
        self._untranslated_chars = counter(
            "untranslated_chars", "Source characters left untranslated in answers"
        )
        self._failed_checks = counter("failed_checks", "Failed answer checks", ("check",))
        self._marked = counter("marked", "Answers marked with a fallback reason", ("reason",))
        self._attr_texts = counter("attr_texts", "Text-attribute values that qualify for a call")
        self._attr_kept = counter("attr_kept", "Text-attribute values kept as source text")
        self._script_texts = counter("script_texts", "Scripts that qualify for a call")
        self._script_kept = counter("script_kept", "Scripts kept as source text")
        self._optional_kept_chars = counter(
            "optional_kept_chars", "Characters of attribute values and scripts kept as source"
        )
        self._untagged_answers = counter(
            "untagged_answers", "Answers accepted after the removal of tags that they added"
        )

    def on_translate(self, stats: TranslateStats) -> None:
        """Add one request's counts."""
        self._requests.labels(outcome=stats.outcome).inc()
        self._engine_calls.inc(stats.calls)
        self._tokenize_calls.inc(stats.tokenize_calls)
        self._units_cut.inc(stats.units_cut)
        self._repairs.inc(stats.repairs)
        self._retries.inc(stats.retries)
        self._filled_units.inc(stats.filled_units)
        self._untranslated_chars.inc(stats.untranslated_chars)
        for check, count in stats.failed_checks.items():
            self._failed_checks.labels(check=check).inc(count)
        if stats.fallback is not None:
            self._marked.labels(reason=stats.fallback).inc()
        self._attr_texts.inc(stats.attr_texts)
        self._attr_kept.inc(stats.attr_kept)
        self._script_texts.inc(stats.script_texts)
        self._script_kept.inc(stats.script_kept)
        self._optional_kept_chars.inc(stats.optional_kept_chars)
        self._untagged_answers.inc(stats.untagged_answers)


def _render_checks(failed_checks: Mapping[str, int]) -> str:
    if not failed_checks:
        return "-"
    return ",".join(f"{name}:{failed_checks[name]}" for name in sorted(failed_checks))


def publish(stats: TranslateStats, observer: TranslateObserver | None) -> None:
    """Log the request line when the request was not a single passing call, and the line of
    the removed tags when an answer was accepted without them, then notify.

    An observer that raises is logged at ERROR with its exception class name only and
    never fails the request.
    """
    if stats.calls > 1 or stats.filled_units > 0:
        _log.info(
            _LOG_FORMAT,
            stats.calls,
            stats.tokenize_calls,
            stats.units_cut,
            stats.repairs,
            stats.retries,
            stats.filled_units,
            stats.untranslated_chars,
            _render_checks(stats.failed_checks),
            stats.engine_failures,
            stats.attr_kept,
            stats.attr_texts,
            stats.script_kept,
            stats.script_texts,
            stats.optional_kept_chars,
            stats.q_chars,
            stats.fmt,
            stats.source,
            stats.target,
            stats.outcome,
            stats.fallback,
            stats.seconds,
        )
    if stats.untagged_answers > 0:
        _log.info(_UNTAGGED_FORMAT, stats.untagged_answers, stats.calls, stats.q_chars)
    if observer is None:
        return
    try:
        observer.on_translate(stats)
    except Exception as exc:  # noqa: BLE001 - an observer never fails a request
        _log.error("translate observer raised (error=%s)", type(exc).__name__)
