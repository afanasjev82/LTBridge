"""One translate request: fit, first attempt, units, checks, repair, fill and join.

:func:`run_translation` decides whether ``q`` fits the engine's budget (design 5.2), sends it
whole or cut into units (5.3), checks every answer (5.4), repairs or fills a failed unit, and
joins the parts in the order of ``q`` (5.6), within the request's limits (5.5: parallel
calls, call limit, engine-failure stop, deadline). It never imports Litestar:
``ltbridge.server`` calls it from the ``/translate`` handler.

The optional phase (``html_texts``, design 10.23) runs for an ``html`` request that is cut. It
starts after all visible text, only when no visible unit was filled and the join of the
visible text passes. It sends the text attributes of the copied tags (and, with
``html_script_texts``, the copied scripts that hold a string that can be taken) as plain-text
requests, for at most :data:`OPTIONAL_PHASE_S` seconds and never past the request deadline.
An optional piece never fails the request and never writes a failure counter: after a refused
answer, an engine failure, the call limit, the time limit or an exception, it keeps its source
text. When the join check fails with the optional answers in place, the source text goes back
into each optional piece (the take-back, design 10.24).

A job with ``piece`` is one piece of a longer text that the client cut and joins itself. It
runs as one unit of a cut text, and an ``html`` answer that ends inside an open ``<`` is never
accepted, because no check follows the client's join.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import html
import logging
import time
from builtins import BaseExceptionGroup  # 3.11+; named so ruff's default target sees it
from collections import Counter
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, replace

import httpx

from ..config import Config
from ..core import prices, sizing
from ..core.added_tags import drop_added_tags
from ..core.checks import (
    CHECK_CUT,
    CHECK_HIDDEN,
    CHECK_JOIN,
    CHECK_TAGS,
    CheckRules,
    check_answer,
    check_structure,
    count_lines,
    hidden_at_join,
)
from ..core.errors import (
    FALLBACK_INCOMPLETE,
    FALLBACK_LLM_ERROR,
    FALLBACK_LLM_TIMEOUT,
    fallback_reason,
    is_request_fault,
)
from ..core.formatting import finish
from ..core.html_cut import halve_html, html_text_runs, repair_html
from ..core.html_tree import ends_open
from ..core.join import Part, with_spaces
from ..core.languages import DetectionResult, Language, get_language_by_code
from ..core.prompt import Prompt, PromptBuilder
from ..core.script_text import fix_scripts, merge_script
from ..core.segments import (
    KIND_HTML,
    KIND_RUN,
    KIND_TEXT,
    Segment,
    render_answer,
    sent_text,
)
from ..core.text_cut import halve_text, is_one_sentence, repair_text
from ..core.token_budget import output_cap
from ..llm_client import Completion, LLMClient
from .cut import Cutter, by_stretch, first_cut, structure_applies
from .engine import EngineInfo
from .observer import (
    OUTCOME_MARKED,
    OUTCOME_OK,
    OUTCOME_RAISED,
    TranslateObserver,
    TranslateStats,
    publish,
)
from .optional import (
    Deferred,
    ScriptSlot,
    answer_lines,
    as_source,
    batch_text,
    batches,
    defer,
    rendered,
)
from .pricing import Pricing

#: After this many engine failures in one request (retries count), no new call starts.
MAX_ENGINE_FAILURES = 3

#: The optional phase ends this many seconds after it starts, or at the request deadline when
#: that is earlier (ruling 21). Calls that still run are cancelled; their pieces keep the source.
OPTIONAL_PHASE_S = 60.0

#: The answer cap of a script piece is this many times its count, not ``split_expansion``:
#: the merged body must be about as long as the source (ruling 21).
SCRIPT_EXPANSION = 1.5

#: Only the paragraph and line counts, for the text of an html piece without a tag.
_LINE_RULES = CheckRules(structure=True, markup=False, cut=False)

#: A request makes at most this many times ``split_max_calls`` ``/tokenize`` counts; later
#: units are sized by their UTF-8 bytes (bytes are never fewer than tokens).
MAX_COUNTS_PER_REQUEST_FACTOR = 4

#: A timeout of a deadline-bounded call that lands this close to the deadline (or after it)
#: is the deadline's doing, not an engine failure: the call's own read timeout was the time
#: left, so it fires together with the runner's cancellation.
_DEADLINE_TOLERANCE_S = 0.05

#: The tag that closes a reasoning block. The client drops everything before it when the
#: reply has no opening tag, so a unit whose own text holds it cannot be checked.
_THINK_CLOSE = "</think>"


def _holds_think_close(text: str) -> bool:
    """True when ``text`` holds :data:`_THINK_CLOSE` (any case) as it is, or written as
    character references once or twice (``&lt;/think&gt;``, ``&amp;lt;/think&amp;gt;``): an
    engine that answers with the references decoded writes the tag itself."""
    once = html.unescape(text)
    return any(_THINK_CLOSE in t.lower() for t in (text, once, html.unescape(once)))


_log = logging.getLogger("ltbridge.split")


@dataclass(frozen=True)
class TranslateJob:
    """What one ``/translate`` request asks for, resolved once.

    ``source_name`` is ``"auto"`` for an auto source; ``unit_source_name`` is the name units
    made by a cut use (the detected language when the detection is confident and differs from
    the target). ``first_cap`` is the ``output_cap`` value of the whole text (None: no
    ``max_tokens``). ``piece``: ``q`` is one piece of a longer text that the client cut; it runs
    as one unit of a cut text.
    """

    q: str
    fmt: str
    source_code: str
    target_code: str
    source_name: str
    target_name: str
    unit_source_name: str
    first_cap: int | None
    piece: bool = False


@dataclass(frozen=True)
class RunResult:
    """The outcome of :func:`run_translation`.

    ``translated`` is the raw joined text (:func:`~ltbridge.core.formatting.finish` is applied
    by the caller, not to the answer of a piece); ``fallback`` is the marked reason or None;
    ``untranslated_chars`` counts source characters left in ``translated``.
    """

    translated: str
    fallback: str | None
    untranslated_chars: int
    stats: TranslateStats


def _language(code: str) -> Language:
    language = get_language_by_code(code)
    if language is None:
        raise ValueError(f"{code} is not supported")
    return language


def make_job(
    *,
    q: str,
    fmt: str,
    source_code: str,
    target_code: str,
    detected: DetectionResult | None,
    config: Config,
    piece: bool = False,
) -> TranslateJob:
    """Resolve the language names and the first call's output cap."""
    target = _language(target_code)
    if source_code == "auto":
        source_name = "auto"
        unit_source_name = source_name
        if (
            detected is not None
            and detected.confidence > 0
            and detected.language.code != target.code
        ):
            unit_source_name = detected.language.name
    else:
        source_name = unit_source_name = _language(source_code).name
    return TranslateJob(
        q=q,
        fmt=fmt,
        source_code=source_code,
        target_code=target_code,
        source_name=source_name,
        target_name=target.name,
        unit_source_name=unit_source_name,
        first_cap=output_cap(
            len(q),
            config.llm_max_tokens,
            config.llm_chars_per_token,
            config.llm_max_tokens_mult,
            config.llm_max_tokens_floor,
        ),
        piece=piece,
    )


def _output(segment: Segment, text: str) -> str | Part:
    """``text``, the result of the unit ``segment``. The result of a text run is a plain text:
    a run can be one part of a word, so no space goes beside it."""
    return text if segment.kind == KIND_RUN else Part(segment.text, text)


def join_segments(parts: Sequence[str]) -> str:
    """Join the output parts in the order of ``q``."""
    return "".join(parts)


def _is_engine_failure(exc: BaseException) -> bool:
    """True when a failed engine call is the engine's fault (retried once), not the request's.

    The one place that classifies a failed call: timeouts, transport errors, 5xx, 408, 429 and
    bad bodies are engine failures; any other 4xx is a request fault.
    """
    return not is_request_fault(exc)


class _NoCall(Exception):
    """No engine call may start, or the deadline ended a running one: the unit is filled.

    ``by_engine`` is True when the stop came from the engine-failure limit (the fill then
    counts as an engine failure's, design 5.6).
    """

    def __init__(self, *, by_engine: bool) -> None:
        super().__init__()
        self.by_engine = by_engine


def _first_error(grouped: BaseExceptionGroup) -> BaseException:
    """The first exception of ``grouped`` (nested groups opened) that is not a cancellation;
    ``grouped`` itself when there is none."""
    for exc in grouped.exceptions:
        if isinstance(exc, BaseExceptionGroup):
            inner = _first_error(exc)
            if inner is not exc:
                return inner
        elif not isinstance(exc, asyncio.CancelledError):
            return exc
    return grouped


def _shrinks(segment: Segment, parts: list[Segment] | None) -> list[Segment] | None:
    """``parts`` when every send part makes progress, else None.

    A send part makes progress when it is strictly shorter than ``segment``, or not longer
    and of another kind (a tagless :data:`KIND_HTML` unit becoming one :data:`KIND_RUN`; a
    run never turns back into html, so this cannot loop).
    """
    if parts is None:
        return None
    n = len(segment.text)
    for s in parts:
        if s.send and not (len(s.text) < n or (len(s.text) == n and s.kind != segment.kind)):
            return None
    return parts


def _repair_lines(text: str, kind: str) -> list[Segment] | None:
    """:func:`~ltbridge.core.text_cut.repair_text` for an html text without a tag. When only the
    lines without letters are taken off, the one sentence that is left goes on as a text run
    (repair step 2): it cannot be cut, and one more html request for each such sentence brings a
    long list to the call limit."""
    parts = repair_text(text, kind)
    if parts is None or sum(s.send for s in parts) > 1:
        return parts
    return [replace(s, kind=KIND_RUN) if s.send else s for s in parts]


class _Run:
    """The state of one request: budget, counters and the units' shared limits."""

    def __init__(
        self,
        job: TranslateJob,
        config: Config,
        llm: LLMClient,
        engine: EngineInfo,
        started: float,
        pricing: Pricing | None = None,
    ):
        self.job = job
        self.config = config
        self.llm = llm
        self.engine = engine
        self.pricing = pricing
        self.semaphore = asyncio.Semaphore(max(1, config.split_parallel))
        self.max_calls = max(1, config.split_max_calls)
        self.max_counts = MAX_COUNTS_PER_REQUEST_FACTOR * self.max_calls
        #: ``time.monotonic()`` of the deadline; None when ``split_deadline_s`` is 0.
        self.deadline: float | None = (
            started + config.split_deadline_s if config.split_deadline_s > 0 else None
        )
        #: Set when the deadline ended a running engine call.
        self.deadline_cut = False
        #: The budget and prompt share; both None when nothing is cut for size.
        self.budget: int | None = None
        self.t_max: int | None = None
        #: Set once a count failed: units are sized by bytes for the rest of the request.
        self.bytes_mode = False
        #: Paragraphs and lines apply (text, or html without any tag); else tags apply. An
        #: html piece is always an HTML unit: its missing tags can be in another piece.
        self.structure = job.fmt == "text" if job.piece else structure_applies(job.q, job.fmt)
        #: An html piece without any tag has the paragraph and line counts too, beside the
        #: html checks: an answer that stops early is seen, as in one request of such a text.
        self.count_piece_lines = (
            job.piece and job.fmt == "html" and structure_applies(job.q, job.fmt)
        )
        self.calls = 0
        self.tokenize_calls = 0
        self.units_cut = 0
        self.repairs = 0
        self.retries = 0
        self.filled_units = 0
        self.untranslated_chars = 0
        self.engine_failures = 0
        self.failed_checks: Counter[str] = Counter()
        #: Optional pieces (v0.3.0): qualifying attribute values and scripts, the kept ones
        #: (result = source text) and their characters. They never change ``passed``.
        self.attr_texts = 0
        self.attr_kept = 0
        self.script_texts = 0
        self.script_kept = 0
        self.optional_kept_chars = 0
        #: Token sums (v0.4.0) over every engine answer: ``answers`` counts the answers, and
        #: ``usage_complete`` drops to False at the first answer without both counts.
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.answers = 0
        self.usage_complete = True
        #: Cost protocol 1 (v0.6.0): the token kinds and the cost of the same answers.
        self.tally = prices.CostTally()
        #: Set at the first failed call of the optional phase: no later optional call starts.
        self.optional_stopped = False
        #: Set at the first exception of defer: later ones write no more WARNING lines.
        self.defer_failed = False
        self.first_failure: BaseException | None = None
        self.filled_by_engine = False
        #: Answers accepted without the tags that they added (see _solve).
        self.untagged_answers = 0
        self.passed = False

    def stats(
        self, outcome: str, fallback: str | None, untranslated: int, seconds: float
    ) -> TranslateStats:
        return TranslateStats(
            fmt=self.job.fmt,
            source=self.job.source_code,
            target=self.job.target_code,
            q_chars=len(self.job.q),
            calls=self.calls,
            tokenize_calls=self.tokenize_calls,
            units_cut=self.units_cut,
            repairs=self.repairs,
            retries=self.retries,
            filled_units=self.filled_units,
            untranslated_chars=untranslated,
            engine_failures=self.engine_failures,
            failed_checks=dict(self.failed_checks),
            outcome=outcome,
            fallback=fallback,
            seconds=seconds,
            attr_texts=self.attr_texts,
            attr_kept=self.attr_kept,
            script_texts=self.script_texts,
            script_kept=self.script_kept,
            optional_kept_chars=self.optional_kept_chars,
            prompt_tokens=self._usage_sum(self.prompt_tokens),
            completion_tokens=self._usage_sum(self.completion_tokens),
            cached_tokens=self.tally.cached_tokens,
            reasoning_tokens=self.tally.reasoning_tokens,
            cost=self.tally.cost,
            untagged_answers=self.untagged_answers,
        )

    def _usage_sum(self, total: int) -> int | None:
        """``total``, or None when no answer came or one answer lacked a count."""
        return total if self.answers and self.usage_complete else None

    def _call_price(self) -> tuple[prices.Price | None, datetime.datetime]:
        """The price held at the start of a call and the start in UTC (cost protocol 1)."""
        start = prices.utc_now()
        price = None if self.pricing is None else self.pricing.price_for(self.llm.model)
        return price, start

    def _count_usage(
        self, done: Completion, at_start: tuple[prices.Price | None, datetime.datetime]
    ) -> None:
        """Add the token counts of one engine answer to the request's sums, and its cost at the
        price held at the start of its call."""
        price, start = at_start
        self.tally.add(
            price=price,
            start=start,
            prompt=done.prompt_tokens,
            completion=done.completion_tokens,
            cached=done.cached_tokens,
            reasoning=done.reasoning_tokens,
        )
        self.answers += 1
        if done.prompt_tokens is None or done.completion_tokens is None:
            self.usage_complete = False
            return
        self.prompt_tokens += done.prompt_tokens
        self.completion_tokens += done.completion_tokens

    # --- the request ----------------------------------------------------------------------

    async def execute(self) -> tuple[str, str | None, int]:
        """Return ``(translated, fallback, untranslated_chars)``; raise as design 5.6 says."""
        job, q = self.job, self.job.q
        if job.piece and not q.strip():
            # Nothing but whitespace: there is nothing to translate, so no call is made and q
            # is served as it came, not marked.
            return q, None, 0
        await self._set_budget()
        whole = Segment(q, True, KIND_TEXT if self.structure else KIND_HTML)
        # A piece is a unit that the client cut: the unit rules apply from the first call.
        outputs = await (self._cut_units([whole]) if job.piece else self._fit_or_cut(whole))
        # The spaces go in here, so each later check sees the text that is served.
        raw: list[str | Deferred] = with_spaces(outputs)
        rules = CheckRules(
            structure=self.structure,
            markup=not self.structure,
            cut=False,
            html=job.fmt == "html",
        )
        visible_failed: tuple[str, ...] = ()
        if not self.filled_units and any(isinstance(p, Deferred) for p in raw):
            # The optional phase starts only when the join of the visible text passes (LS-13).
            source = as_source(raw)
            visible_failed = self._join_failed(source, join_segments(source), rules)
        parts = await self._optional(raw, send=not visible_failed)
        translated = join_segments(parts)
        if not self.passed and self.first_failure is not None:
            raise self.first_failure
        if not self.passed and self.deadline_cut:
            return q, FALLBACK_LLM_TIMEOUT, len(q)
        if self.filled_units:
            reason = FALLBACK_LLM_ERROR if self.filled_by_engine else FALLBACK_INCOMPLETE
            return translated, reason, self.untranslated_chars
        if job.piece and job.fmt == "html" and ends_open(translated):
            # The client joins the pieces without a check: the next piece could close this
            # open end and hide text. Only a copied part can bring it here (see _solve).
            self.failed_checks[CHECK_JOIN] += 1
            _log.error(
                "translate piece ends inside an open tag (q_chars=%d src=%s tgt=%s)",
                len(q),
                job.source_code,
                job.target_code,
            )
            return q, FALLBACK_INCOMPLETE, len(q)
        failed = visible_failed or self._join_failed(parts, translated, rules)
        if failed and any(
            isinstance(p, Deferred) and (p.values or p.body is not None) for p in raw
        ):
            # Safety net (design 10.24): the source text goes back into every optional piece
            # and the join is checked again; an optional piece never marks a request.
            parts = as_source(raw)
            translated = join_segments(parts)
            self._keep_optional(raw, kept_all=True)
            _log.info(
                "optional pieces taken back at the join (checks=%s attr=%d script=%d)",
                ",".join(failed),
                self.attr_texts,
                self.script_texts,
            )
            failed = self._join_failed(parts, translated, rules)
        if not failed:
            return translated, None, 0
        self.failed_checks[CHECK_JOIN] += 1
        _log.error(
            "translate join check failed (checks=%s q_chars=%d fmt=%s src=%s tgt=%s)",
            ",".join(failed),
            len(q),
            job.fmt,
            job.source_code,
            job.target_code,
        )
        return translated, FALLBACK_INCOMPLETE, len(q)

    async def _fit_or_cut(self, whole: Segment) -> list[str | Deferred | Part]:
        """The output parts of a request: ``whole`` sent as one when it fits, else its cut."""
        q = whole.text
        prompt = self._prompt(whole, whole=True)
        count = sizing.byte_count(q)
        piece: int | None = None
        if self.t_max is not None and not sizing.fits_by_bytes(q, self.t_max):
            counted = await self._count(prompt)
            if counted is None:
                piece = sizing.piece_chars(self.t_max, len(q), sizing.utf8_len(q))
            elif counted <= self.t_max:
                count = counted
            else:
                piece = sizing.piece_chars(self.t_max, len(q), counted)
        if piece is None:
            return await self._solve(whole, prompt, count, whole=True)
        segments = self._first_cut(piece)
        self.units_cut += sum(s.send for s in segments)
        return await self._cut_units(segments)

    def _join_failed(
        self, parts: Sequence[str], translated: str, rules: CheckRules
    ) -> tuple[str, ...]:
        """The join check of the joined ``translated`` and its ``parts``, on the text as it is
        served: a piece is not polished."""
        q = self.job.q
        copy_style = self.config.copy_source_style
        served = translated if self.job.piece else finish(q, translated, copy_style=copy_style)
        failed = check_structure(q, served, rules, joined=True)
        if self.job.fmt == "html" and hidden_at_join(parts, translated):
            # Text visible in the parts became markup once they were joined.
            failed = (*failed, CHECK_HIDDEN)
        return (*failed, *self._lost_lines(q, served))

    def _lost_lines(self, source: str, answer: str) -> tuple[str, ...]:
        """The failed paragraph and line counts of a unit of an html piece without a tag; ``()``
        for every other unit (:func:`check_answer` counts those of a text)."""
        if not self.count_piece_lines:
            return ()
        return check_structure(source, answer, _LINE_RULES)

    # --- optional pieces (design parts A and B, 10.23) --------------------------------------

    async def _optional(self, parts: list[str | Deferred], *, send: bool = True) -> list[str]:
        """The parts as text, after the optional phase: the text attributes of the copied
        tags, sent in batches, and the bodies of the copied scripts, once all visible text is
        done.

        Nothing is sent when a visible unit was filled or ``send`` is False (the join of the
        visible text failed). The phase never changes the outcome of the request: a failed
        batch keeps the source text of its values, a failed script piece keeps its source
        body, and the deadline flag is the one of the visible text. An exception of the phase
        (not a cancellation) gives every part its source, with one WARNING (ruling 20).
        """
        deferred = [p for p in parts if isinstance(p, Deferred)]
        values = list(dict.fromkeys(s.value for d in deferred for s in d.attrs))
        scripts = [d for d in deferred if d.script is not None]
        self.attr_texts = len(values)
        self.script_texts = len(scripts)
        try:
            if (values or scripts) and send and not self.filled_units:
                saved = self.deadline_cut
                try:
                    answers = await self._optional_pieces(values, scripts)
                finally:
                    self.deadline_cut = saved
                for d in deferred:
                    d.values.update(
                        {s.value: answers[s.value] for s in d.attrs if s.value in answers}
                    )
            out = rendered(parts)
        except Exception as exc:  # noqa: BLE001 - the optional phase never fails a request
            self._optional_error("phase", exc)
            self._keep_optional(parts, kept_all=True)
            return as_source(parts)
        self._keep_optional(parts, kept_all=False)
        return out

    @staticmethod
    def _optional_error(place: str, exc: BaseException) -> None:
        """One WARNING for an exception of the optional phase: the place and the exception
        type only (its message can quote the text of the request)."""
        _log.warning("optional piece failed (place=%s type=%s)", place, type(exc).__name__)

    async def _optional_pieces(self, values: list[str], scripts: list[Deferred]) -> dict[str, str]:
        """Send ``values`` in batches, then the body of each of ``scripts``, one task each.

        Returns the accepted answer of each value; the merged body of a script whose answer
        ended normally goes to its :attr:`Deferred.body`. The phase ends at
        :data:`OPTIONAL_PHASE_S` after it starts or at the request deadline, the earlier one:
        calls that still run are cancelled and the answers accepted by then are kept.
        """
        answers: dict[str, str] = {}
        rules = CheckRules(structure=True, markup=False, cut=True, html=False)
        t_max = self.t_max

        def fits(text: str) -> bool:
            return t_max is None or sizing.fits_by_bytes(text, t_max)

        # Each task catches its own exception (not a cancellation): an exception that left a
        # task would make the task group cancel the other tasks and the request task (R-5).
        async def send(batch: list[str]) -> None:
            try:
                sent = batch_text(batch)
                done = await self._optional_call(sent, self.config.split_expansion)
                if done is None:
                    return
                lines = answer_lines(batch, done.text)
                if check_answer(sent, done.text, done.finish_reason, rules) or lines is None:
                    return
                answers.update(zip(batch, lines, strict=True))
            except Exception as exc:  # noqa: BLE001 - the batch keeps its source
                self._optional_error("batch", exc)

        async def send_script(d: Deferred, slot: ScriptSlot) -> None:
            try:
                body = d.source[slot.start : slot.end]
                done = await self._optional_call(body.strip(), SCRIPT_EXPANSION)
                if done is None or done.finish_reason not in (None, "stop"):
                    return
                d.body = merge_script(body, done.text, slot.kind)
            except Exception as exc:  # noqa: BLE001 - the script keeps its source body
                self._optional_error("script", exc)

        limit = OPTIONAL_PHASE_S
        if self.deadline is not None:
            limit = min(limit, self._left(self.deadline))
        window = asyncio.timeout(limit)
        try:
            async with window, asyncio.TaskGroup() as group:
                for batch in batches([v for v in values if not _holds_think_close(v)], fits):
                    group.create_task(send(batch))
                for d in scripts:
                    if d.script is not None:
                        group.create_task(send_script(d, d.script))
        except TimeoutError:
            if not window.expired():
                raise
            self.optional_stopped = True
        return answers

    async def _optional_call(self, text: str, expansion: float) -> Completion | None:
        """One optional call, or None when the phase has stopped, the text does not fit or
        holds ``</think>`` (LS-02), or the call failed (which stops the phase: no retry, no
        engine-failure count). The answer cap is the count times ``expansion``.

        The phase is checked again once the call holds a slot of the parallel limit, so a
        batch that waited for a slot is not sent after the first failure.
        """
        if self.optional_stopped or _holds_think_close(text):
            return None
        if self.t_max is not None and not sizing.fits_by_bytes(text, self.t_max):
            return None
        job, config = self.job, self.config
        builder = PromptBuilder()
        builder.set_source_language(job.unit_source_name)
        builder.set_target_language(job.target_name)
        builder.set_format("text")
        prompt = builder.build(text)
        cap = sizing.unit_cap(
            sizing.byte_count(text),
            self.budget,
            expansion,
            config.llm_max_tokens_floor,
            config.llm_max_tokens,
        )
        await self.semaphore.acquire()
        if self.optional_stopped:
            self.semaphore.release()
            return None
        try:
            return await self._call(prompt, cap, bounded=True, held=True)
        except Exception:  # noqa: BLE001 - an optional call never fails a request (_NoCall too)
            self.optional_stopped = True
            return None

    def _keep_optional(self, parts: Sequence[str | Deferred], *, kept_all: bool) -> None:
        """Count the unique attribute values and the scripts whose result is their source
        text (all of them with ``kept_all``) and their characters (a script: its body).

        It changes no part, in spite of its name: it only sets ``attr_kept``, ``script_kept``
        and ``optional_kept_chars`` (CT-20)."""
        kept: dict[str, None] = {}
        kept_bodies: list[str] = []
        for p in parts:
            if isinstance(p, Deferred):
                for s in p.attrs:
                    if kept_all or s.value not in p.values:
                        kept[s.value] = None
                if p.script is not None:
                    body = p.source[p.script.start : p.script.end]
                    if kept_all or p.body is None or p.body == body:
                        kept_bodies.append(body)
        self.attr_kept = len(kept)
        self.script_kept = len(kept_bodies)
        self.optional_kept_chars = sum(len(v) for v in kept) + sum(len(b) for b in kept_bodies)

    async def _set_budget(self) -> None:
        """``B`` and ``T_max``; left None when ``B`` is unknown or ``T_max`` is too small.

        A ``T_max`` at or below the allowance would cut a text into single characters, so the
        request runs as if ``B`` were unknown (sent whole, no count, caps without a budget);
        that is logged once per :class:`EngineInfo`.
        """
        budget = sizing.budget(await self.engine.model_limit(), self.config.split_max_tokens)
        if budget is None:
            return
        t_max = sizing.prompt_share(budget, self.config.split_expansion)
        if t_max <= sizing.ALLOWANCE_TOKENS:
            if not self.engine.small_budget_warned:
                self.engine.small_budget_warned = True
                _log.warning("split budget too small (t_max=%d); texts are sent whole", t_max)
            return
        self.budget, self.t_max = budget, t_max

    def _first_cut(self, piece: int) -> list[Segment]:
        """The first cut of a text that does not fit, into pieces of about ``piece`` chars."""
        return first_cut(self.job.q, piece, fmt=self.job.fmt, structure=self.structure)

    # --- units ----------------------------------------------------------------------------

    def _prompt(self, segment: Segment, *, whole: bool = False) -> Prompt:
        job = self.job
        builder = PromptBuilder()
        builder.set_source_language(job.source_name if whole else job.unit_source_name)
        builder.set_target_language(job.target_name)
        builder.set_format("text" if segment.kind == KIND_RUN else job.fmt)
        return builder.build(job.q if whole else sent_text(segment))

    async def _count(self, prompt: Prompt) -> int | None:
        """The prompt's ``/tokenize`` count; None switches the request to bytes mode."""
        self.tokenize_calls += 1
        count = await self.engine.count(prompt.system, prompt.user)
        if count is None:
            self.bytes_mode = True
        return count

    def _counting(self) -> bool:
        """True while units may still be counted over ``/tokenize``."""
        return (
            self.t_max is not None and not self.bytes_mode and self.tokenize_calls < self.max_counts
        )

    async def _unit_count(self, segment: Segment, prompt: Prompt) -> tuple[int, bool]:
        """A cut unit's count (``/tokenize``, else its bytes plus the allowance) and whether
        the caller now holds a slot of the request's parallel limit.

        A ``/tokenize`` count runs in a slot of the same semaphore the engine calls use, and,
        with a deadline, within the time left to it. The slot is kept on return, for the
        unit's first call: a unit is counted only when it is about to be sent, so counts never
        run ahead of calls (a caller that does not send releases it). Raises :class:`_NoCall`
        (no slot held) when a limit stopped new calls by the time the unit holds a slot, or the
        deadline ended the count (a count in flight then sets the deadline flag, like a running
        call). Once the request made ``max_counts`` counts, units are sized by bytes.
        """
        if not self._counting():
            return sizing.byte_count(sent_text(segment)), False
        deadline = self.deadline
        window = asyncio.timeout(None if deadline is None else self._left(deadline))
        held = running = False
        try:
            async with window:
                await self.semaphore.acquire()
                held = True
                stop = self._stop(bounded=True)
                if stop is not None:
                    raise stop
                count = None
                if self._counting():
                    running = True
                    count = await self._count(prompt)
        except BaseException as exc:
            if held:
                self.semaphore.release()
            if isinstance(exc, TimeoutError) and window.expired():
                if running:
                    self.deadline_cut = True
                raise _NoCall(by_engine=False) from None
            raise
        if count is None:
            count = sizing.byte_count(sent_text(segment))
        return count, True

    @contextlib.asynccontextmanager
    async def _slot(self, held: bool) -> AsyncIterator[None]:
        """A slot of the parallel limit: taken here unless ``held`` (the caller's), and
        released on exit either way."""
        if not held:
            await self.semaphore.acquire()
        try:
            yield
        finally:
            self.semaphore.release()

    async def _cut_units(self, segments: list[Segment]) -> list[str | Deferred | Part]:
        """The output parts of ``segments``: copies as they are, send units run concurrently.

        A copy of an ``html`` text that holds tags becomes a :class:`~.optional.Deferred` when
        it has optional pieces (:meth:`_deferred`; the optional phase translates them).

        A unit whose task ended cancelled while the request itself goes on is filled. An
        unexpected error of a unit leaves as itself, not wrapped in an exception group,
        unless the request is being cancelled too: then it ends cancelled.

        The task group runs in a task of its own: a group whose unit fails cancels its parent
        task, and on Python 3.12 does not take that request back, so only a parent the group
        never touches tells a cancel of the request from the group's own.
        """
        current = asyncio.current_task()
        before = 0 if current is None else current.cancelling()
        try:
            tasks = await asyncio.create_task(self._unit_tasks(segments))
        except BaseExceptionGroup as grouped:
            if current is not None and current.cancelling() > before:
                raise asyncio.CancelledError from None
            raise _first_error(grouped) from None
        parts: list[str | Deferred | Part] = []
        for segment, task in zip(segments, tasks, strict=True):
            if task is None:
                parts.append(self._deferred(segment.text))
            elif task.cancelled():
                if self.deadline is not None and time.monotonic() >= self.deadline:
                    self.deadline_cut = True
                parts.extend(self._fill(segment, by_engine=False))
            else:
                parts.extend(task.result())
        return parts

    def _deferred(self, text: str) -> str | Deferred:
        """The copy ``text`` as a :class:`~.optional.Deferred` when ``html_texts`` is on, the
        request is ``html`` with tags and the copy has optional pieces (script slots only with
        ``html_script_texts`` too); else ``text``. An exception of :func:`~.optional.defer`
        gives ``text``, with one WARNING (ruling 20)."""
        config = self.config
        if not (config.html_texts and self.job.fmt == "html" and not self.structure):
            return text
        try:
            return defer(text, scripts=config.html_script_texts) or text
        except Exception as exc:  # noqa: BLE001 - the copy stays as it is
            if not self.defer_failed:  # one line for each request, not one for each copy
                self.defer_failed = True
                self._optional_error("defer", exc)
            return text

    async def _unit_tasks(
        self, segments: list[Segment]
    ) -> list[asyncio.Task[list[str | Deferred | Part]] | None]:
        """Run the send units of ``segments`` in one task group; the finished tasks."""
        async with asyncio.TaskGroup() as group:
            return [group.create_task(self._cut_unit(s)) if s.send else None for s in segments]

    async def _cut_unit(self, segment: Segment) -> list[str | Deferred | Part]:
        """A unit made by a cut: counted, halved while above ``T_max``, then solved.

        A unit reached after a limit stopped new calls is filled without being counted.
        """
        stop = self._stop(bounded=True)
        if stop is not None:
            return self._fill(segment, by_engine=stop.by_engine)
        prompt = self._prompt(segment)
        try:
            count, held = await self._unit_count(segment, prompt)
        except _NoCall as stopped:
            return self._fill(segment, by_engine=stopped.by_engine)
        if self.t_max is not None and count > self.t_max:
            if held:  # never held across the halves' own units
                self.semaphore.release()
            halves = self._halve(segment)
            if halves is None:
                return self._fill(segment, by_engine=False)
            self.units_cut += sum(s.send for s in halves)
            return await self._cut_units(halves)
        return await self._solve(segment, prompt, count, whole=False, held=held)

    async def _solve(
        self, segment: Segment, prompt: Prompt, count: int, *, whole: bool, held: bool = False
    ) -> list[str | Deferred | Part]:
        """Send one unit until it passes, is repaired into smaller units, or is filled.

        With ``held`` the caller's slot of the parallel limit is used by the first call.
        """
        config = self.config
        rules = CheckRules(
            structure=self.structure,
            markup=not self.structure and segment.kind == KIND_HTML,
            cut=not whole,
            html=self.job.fmt == "html" and segment.kind != KIND_RUN,
        )
        if whole:
            cap = sizing.first_call_cap(self.job.first_cap, self.budget, count)
        else:
            cap = sizing.unit_cap(
                count,
                self.budget,
                config.split_expansion,
                config.llm_max_tokens_floor,
                config.llm_max_tokens,
            )
        text = sent_text(segment)
        first = whole
        length_retried = engine_retried = resent = False
        while True:
            try:
                use, held = held, False  # the held slot serves the first call only
                done = await self._call(prompt, cap, bounded=not first, held=use)
            except _NoCall as stop:
                return self._fill(segment, by_engine=stop.by_engine)
            except Exception as exc:
                if first:
                    if _is_engine_failure(exc):
                        self._engine_failed(exc)
                    raise
                if not _is_engine_failure(exc):
                    return self._fill(segment, by_engine=False)
                self._engine_failed(exc)
                if engine_retried:
                    return self._fill(segment, by_engine=True)
                engine_retried = True
                self.retries += 1
                continue
            finally:
                first = False
            failed = self._check(text, done, rules)
            if failed and rules.html and CHECK_CUT not in failed and is_one_sentence(text):
                # The answer may be good but for formatting tags that it added to a text
                # without markup. Without them it must pass the same checks; else the answer
                # is refused as it came, under the names of its own failed checks. A text of
                # more lines or sentences goes to the repair, as before: no check sees that a
                # short answer dropped a sentence, and the line breaks beside the added tags
                # could hide a dropped line.
                bare = drop_added_tags(text, done.text)
                if bare is not None:
                    untagged = replace(done, text=bare)
                    if not self._check(text, untagged, rules):
                        self.untagged_answers += 1
                        done, failed = untagged, ()
            # A cut of the runner copies the scripts; a whole text or a piece can hold one.
            scripts = whole or (self.job.piece and rules.html)
            if not failed and scripts and self.job.fmt == "html" and not self.structure:
                # Proof D: each script pairs with a source script by its start tag and keeps
                # the code of its source; only the proven strings of the answer are taken
                # (with script texts on). Scripts that do not pair, a fixed answer that fails
                # the checks, or an error here count as a failed tags check (ruling 11, 20).
                fixed: str | None
                try:
                    fixed = fix_scripts(
                        text,
                        done.text,
                        texts=config.html_script_texts and config.html_texts,
                    )
                except Exception as exc:  # noqa: BLE001 - a script fix fails the answer, not the request
                    _log.warning("script fix failed: %s", type(exc).__name__)
                    fixed = None
                if fixed is None or check_answer(text, fixed, done.finish_reason, rules):
                    failed = (CHECK_TAGS,)
                else:
                    self.passed = True
                    return [fixed if whole else _output(segment, render_answer(segment, fixed))]
            if not failed:
                self.passed = True
                if not whole:
                    return [_output(segment, render_answer(segment, done.text))]
                return [done.text]
            self.failed_checks.update(failed)
            if (
                CHECK_CUT in failed
                and done.finish_reason == "length"
                and not length_retried
                and cap is not None
            ):
                p = done.prompt_tokens if done.prompt_tokens is not None else count
                allowed = sizing.length_retry_cap(
                    p, self.budget, config.split_expansion, config.llm_max_tokens
                )
                if cap < allowed:
                    length_retried = True
                    cap = allowed
                    self.retries += 1
                    continue
            parts = self._repair(segment)
            if parts is not None:
                self.repairs += 1
                return await self._cut_units(parts)
            if resent:
                return self._fill(segment, by_engine=False)
            resent = True
            self.retries += 1

    def _check(self, text: str, done: Completion, rules: CheckRules) -> tuple[str, ...]:
        """The names of the checks that the answer ``done`` to the unit ``text`` fails, but for
        the proof of the scripts (see :meth:`_solve`); ``()`` when it passes."""
        failed = check_answer(text, done.text, done.finish_reason, rules)
        failed = (*failed, *self._lost_lines(text, done.text))
        if done.reasoning_stripped and CHECK_CUT not in failed and _holds_think_close(text):
            # The client dropped the answer up to the unit's own </think> (or one the
            # engine decoded from its references): what is left cannot be checked, so
            # the answer counts as cut off.
            failed = (*failed, CHECK_CUT)
        if self.job.piece and rules.html and ends_open(done.text):
            # No check follows the client's join of the pieces, so an open end fails here.
            failed = (*failed, CHECK_HIDDEN)
        return failed

    def _stop(self, *, bounded: bool) -> _NoCall | None:
        """Why no new call may start (engine failures, call limit, deadline), or None.

        The deadline stops only ``bounded`` calls: the whole first attempt never.
        """
        if self.engine_failures >= MAX_ENGINE_FAILURES:
            return _NoCall(by_engine=True)
        if self.calls >= self.max_calls:
            return _NoCall(by_engine=False)
        if bounded and self.deadline is not None and time.monotonic() >= self.deadline:
            return _NoCall(by_engine=False)
        return None

    async def _call(
        self, prompt: Prompt, cap: int | None, *, bounded: bool, held: bool = False
    ) -> Completion:
        """One engine call under the request's parallel limit and its counters.

        Every call but the whole first attempt is ``bounded``: with a deadline it gets the
        time left as its timeout, and the wait for a slot and the call are cancelled at the
        deadline. Raises :class:`_NoCall` when no call may start or the deadline ended it; a
        timeout of the call's own that lands at the deadline counts as the deadline's. With
        ``held`` the call uses (and releases) the caller's slot instead of waiting for one.
        """
        deadline = self.deadline if bounded else None
        if deadline is None:
            async with self._slot(held):
                self._start(bounded=bounded)
                at_start = self._call_price()
                done = await self.llm.complete(prompt.system, prompt.user, cap)
                self._count_usage(done, at_start)
                return replace(done, text=prompt.clean(done.text))
        running = False
        window = asyncio.timeout(self._left(deadline))
        try:
            async with window, self._slot(held):
                self._start(bounded=True)
                running = True
                at_start = self._call_price()
                done = await self.llm.complete(
                    prompt.system, prompt.user, cap, timeout_s=self._left(deadline)
                )
                self._count_usage(done, at_start)
                return replace(done, text=prompt.clean(done.text))
        except TimeoutError:
            if not window.expired():
                raise
            if running:  # a unit still waiting for a slot is filled without the flag
                self.deadline_cut = True
            raise _NoCall(by_engine=False) from None
        except _NoCall:
            raise
        except Exception as exc:
            at_deadline = self._left(deadline) <= _DEADLINE_TOLERANCE_S
            if running and at_deadline and fallback_reason(exc) == FALLBACK_LLM_TIMEOUT:
                self.deadline_cut = True
                raise _NoCall(by_engine=False) from exc
            raise

    def _start(self, *, bounded: bool) -> None:
        """Count one call about to start, or raise :class:`_NoCall` when none may."""
        stop = self._stop(bounded=bounded)
        if stop is not None:
            raise stop
        self.calls += 1

    @staticmethod
    def _left(deadline: float) -> float:
        """Seconds left until ``deadline`` (``time.monotonic()``), never below 0."""
        return max(0.0, deadline - time.monotonic())

    def _engine_failed(self, exc: BaseException) -> None:
        status = getattr(exc, "upstream_status", None)
        if status is None and isinstance(exc, httpx.HTTPStatusError):
            status = exc.response.status_code
        # The class name and status only: an exception's message can quote the engine's
        # answer or the client's text.
        _log.warning(
            "translate engine failure (type=%s status=%s)",
            type(exc).__name__,
            "-" if status is None else status,
        )
        self.engine_failures += 1
        if self.first_failure is None:
            self.first_failure = exc

    def _fill(self, segment: Segment, *, by_engine: bool) -> list[str | Deferred | Part]:
        """The unit's source span stands in its place."""
        self.filled_units += 1
        self.untranslated_chars += len(segment.text)
        self.filled_by_engine = self.filled_by_engine or by_engine
        return [_output(segment, segment.text)]

    # --- cutting a unit ---------------------------------------------------------------------

    def _repair(self, segment: Segment) -> list[Segment] | None:
        """A failed unit cut into smaller units, or None when it cannot be cut.

        HTML: repair step 1, else step 2 (its text runs; the unit is not sent again). Between
        the two, a unit of a piece without a tag is cut at its paragraphs or lines, as a text
        is (:func:`_repair_lines`). A cut whose send parts are not all strictly shorter than
        the unit is no repair (None).
        """
        parts: list[Segment] | None
        if segment.kind == KIND_HTML:
            parts = repair_html(segment.text)
            if parts is None and self.count_piece_lines and count_lines(segment.text) >= 2:
                parts = self._by_stretch(segment, _repair_lines)
            parts = parts or html_text_runs(segment.text)
        else:
            parts = self._by_stretch(segment, repair_text)
        return _shrinks(segment, parts)

    def _halve(self, segment: Segment) -> list[Segment] | None:
        """A unit above ``T_max`` cut in two, or None when it cannot be cut."""
        if segment.kind == KIND_HTML:
            halves = halve_html(segment.text)
        else:
            html = self.job.fmt == "html"
            halves = self._by_stretch(segment, lambda text, kind: halve_text(text, kind, html=html))
        return _shrinks(segment, halves)

    def _by_stretch(self, segment: Segment, cutter: Cutter) -> list[Segment] | None:
        """``cutter`` applied to each send stretch of the unit; None when nothing was cut."""
        return by_stretch(segment, cutter, html=self.job.fmt == "html")


async def run_translation(
    job: TranslateJob,
    *,
    config: Config,
    llm: LLMClient,
    engine: EngineInfo,
    observer: TranslateObserver | None = None,
    started: float | None = None,
    pricing: Pricing | None = None,
) -> RunResult:
    """Translate ``job.q``: whole when it fits, else in counted units; check, repair, join.

    Raises the first engine failure when no unit passed (and, unchanged, any failure of the
    first attempt on a whole text that fits). When no unit passed, no engine failure occurred
    and the deadline (``split_deadline_s`` from ``started``) ended a running call, the result
    is ``q`` itself with the reason ``llm_timeout``. Cancelling it cancels every running
    engine call. Calls :func:`~.observer.publish` exactly once when it returns or raises,
    never when it is cancelled.

    ``pricing`` gives the price of each call at its start (cost protocol 1); None: no call has
    a price, so the stats have no cost.
    """
    started = time.monotonic() if started is None else started
    run = _Run(job, config, llm, engine, started, pricing)
    try:
        translated, fallback, untranslated = await run.execute()
    except Exception:  # a cancellation is a BaseException: never published
        seconds = time.monotonic() - started
        publish(run.stats(OUTCOME_RAISED, None, run.untranslated_chars, seconds), observer)
        raise
    outcome = OUTCOME_OK if fallback is None else OUTCOME_MARKED
    stats = run.stats(outcome, fallback, untranslated, time.monotonic() - started)
    publish(stats, observer)
    return RunResult(translated, fallback, untranslated, stats)
