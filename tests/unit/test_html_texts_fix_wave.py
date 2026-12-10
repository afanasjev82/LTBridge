"""The optional phase after the fix wave of the final review (fixer B, rulings 17 to 21).

Every test runs :func:`ltbridge.pipeline.runner.run_translation` against the per-unit
:class:`~tests.unit.fake_engine.FakeEngine` with ``format=html`` on texts long enough to be cut.
The engine answers the visible units honestly and lies or waits on the optional calls. A
``monkeypatch`` that raises is put on a step of the optional phase (never on a check) to show
the exception net. Every text is synthetic. The finding ids are those of the review reports.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
from ltbridge.config import Config
from ltbridge.core import sizing
from ltbridge.pipeline import optional, runner
from ltbridge.pipeline.runner import RunResult

from tests.unit.fake_engine import FakeEngine, Reply, fake_translate, run
from tests.unit.test_html_texts_runner import (
    ALT,
    SCRIPT,
    SCRIPT_ANSWER,
    SCRIPT_BODY,
    TITLE,
    Replier,
    attr,
    batch_indexes,
    batch_of,
    batch_values,
    gallery_alts,
    gallery_page,
    paragraphs,
    run_html,
    script_page,
    script_reply,
    wrapper_page,
)

_PAGE_END = (
    "<p>Intro text of the page for the reader to see here.</p>"
    "<p>End text of the page for the reader to see here now.</p>"
    "<p>One more paragraph of plain text that makes the page long.</p>"
    "<p>The last paragraph of the page is here.</p></main>"
)


async def run_small(q: str, reply: Replier | None = None, **overrides: Any) -> RunResult:
    """``q`` against a small engine (``max_model_len`` 2048, no ``/tokenize``): a page of a
    few hundred characters is cut, so its ``main`` start tag is copied."""
    res, _ = await run(
        q,
        fmt="html",
        source="en",
        target="et",
        config=Config(llm_url="http://e", llm_model="m", **overrides),
        engine=FakeEngine(max_model_len=2048, tokenize="404", reply=reply),
    )
    return res


def warnings_of(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.name == "ltbridge.split" and r.levelno == logging.WARNING
    ]


# --- B1: what is sent ---------------------------------------------------------------------------


async def test_a_text_attribute_is_sent_as_a_browser_reads_it_and_written_back_the_same() -> None:
    """RN-1: a legacy name with no ";" before "=" or a letter is sent and served as written.

    MUTATION: defer decodes with html.unescape in place of attr_value -> observed red.
    """
    q = (
        '<main title="Open /s?a=1&region=us in a new tab" '
        'aria-label="Price 5&cent, R&D&copy=2 &notify me &amp; you">' + _PAGE_END
    )
    sent: list[str] = []

    def identity(unit: str, payload: dict[str, Any]) -> Reply:
        if "region" in unit:
            sent.append(unit)
            return Reply(content=unit)
        return Reply()

    res = await run_small(q, identity)
    assert sent == [
        "[1] Open /s?a=1&region=us in a new tab\n[2] Price 5\xa2, R&D&copy=2 &notify me & you"
    ]
    assert 'title="Open /s?a=1&amp;region=us in a new tab"' in res.translated
    assert 'aria-label="Price 5\xa2, R&amp;D&amp;copy=2 &amp;notify me &amp; you"' in res.translated
    assert res.stats.attr_texts == 2 and res.stats.attr_kept == 0
    assert res.fallback is None


async def test_a_template_value_in_a_text_attribute_is_never_sent() -> None:
    """LS-05, tags M4 part 3: a value with template code keeps its source bytes and is not an
    attribute text.

    MUTATION: defer does not call plain_text -> observed red.
    """
    q = wrapper_page().replace('alt="', 'title="{shop_name}" alt="', 1)
    res, fake = await run_html(q)
    assert all("shop_name" not in u for u in fake.units)
    assert 'title="{shop_name}"' in res.translated
    assert res.stats.attr_texts == 2 and res.stats.attr_kept == 0
    assert res.fallback is None


async def test_scripts_are_not_sent_with_script_texts_off() -> None:
    """B1, ruling 12: the default (html_script_texts off) sends no script and counts none.

    MUTATION: the runner passes scripts=True to defer -> observed red.
    """
    res, fake = await run_html(script_page(SCRIPT), reply=script_reply(SCRIPT_ANSWER))
    assert SCRIPT_BODY.strip() not in fake.units
    assert SCRIPT in res.translated
    assert res.stats.script_texts == 0 and res.stats.script_kept == 0
    assert res.fallback is None


async def test_a_script_with_no_string_that_can_be_taken_is_not_sent() -> None:
    """CT-7, design F6: twelve analytics scripts cost no call.

    MUTATION: _script_slot does not call takeable -> observed red.
    """
    scripts = [
        f"<script>var w{i} = window; track('view', {i}); init(w{i});</script>" for i in range(12)
    ]
    q = script_page(*scripts)
    _, off = await run_html(q, html_texts=False)
    res, on = await run_html(q, html_script_texts=True)
    assert len(on.chats) == len(off.chats)
    assert res.stats.script_texts == 0
    assert res.fallback is None


async def test_a_request_text_that_holds_the_think_end_tag_is_never_sent() -> None:
    """LS-02, design F15: a value that an engine can decode to ``</think>`` and a script body with
    ``</think>`` are not sent; they keep their source.

    MUTATION: _optional_call does not test _holds_think_close -> observed red.
    MUTATION: the value filter of _optional_pieces does not test _holds_think_close ->
    observed red.
    """
    value = "Close the &amp;lt;/think&amp;gt; tag now"
    q = wrapper_page().replace(f'title="{TITLE}"', f'title="{value}"', 1)
    script = '<script>// </think>\nalert("Item removed from the list.");</script>'

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        # An engine that decodes the references: the client then cuts the answer at the tag.
        return Reply(content=fake_translate(unit.replace("&lt;", "<").replace("&gt;", ">")))

    res, fake = await run_html(q.replace("<!-- b -->", f"<!-- b -->{script}"), reply=reply)
    assert all("think" not in u for u in fake.units)
    assert f'title="{value}"' in res.translated
    assert attr("alt", ALT) in res.translated
    res, fake = await run_html(script_page(script), html_script_texts=True)
    assert all("think" not in u for u in fake.units)
    assert script in res.translated
    assert res.stats.script_texts == res.stats.script_kept == 1
    assert res.fallback is None


# --- B2: numbered batch lines --------------------------------------------------------------------

RN2_Q = (
    '<main title="A red apple on the table" aria-label="A green pear in the bowl" '
    'aria-description="Type your name here">' + _PAGE_END
)
RN2_VALUES = ["A red apple on the table", "A green pear in the bowl", "Type your name here"]


@pytest.mark.parametrize(
    "answer",
    [
        "Typë your nämë hërë\nA grëën pëär in thë bowl\nA rëd äpplë on thë täblë",
        "A rëd äpplë on thë täblë A grëën pëär in thë bowl\nTypë your\nnämë hërë",
        "A rëd äpplë on thë täblë\n-\nTypë your nämë hërë",
        "x\nx\nx",
        "[3] Typë your nämë hërë\n[2] A grëën pëär in thë bowl\n[1] A rëd äpplë on thë täblë",
        "[1] A rëd äpplë on thë täblë\n[2] -\n[3] Typë your nämë hërë",
        "[1] x\n[2] x\n[3] x",
    ],
    ids=["a", "b", "c", "d", "a-numbered", "c-numbered", "d-numbered"],
)
async def test_each_attribute_keeps_its_source_when_a_batch_answer_is_shifted_or_junk(
    answer: str,
) -> None:
    """RN-2 (a) to (d), LS-07, design F2, CT-8: no attribute gets the text of another or junk.

    MUTATION: _numbered_lines does not test the number of each line -> observed red (a-numbered).
    MUTATION: value_ok does not test the lower length bound -> observed red (d-numbered).
    """

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=answer) if "[1] A red apple" in unit else Reply()

    off = await run_small(RN2_Q, html_texts=False)
    res = await run_small(RN2_Q, reply)
    assert res.translated == off.translated
    assert res.stats.attr_texts == res.stats.attr_kept == 3
    assert res.fallback is None


async def test_each_attribute_gets_its_own_translation_from_an_honest_numbered_answer() -> None:
    res = await run_small(RN2_Q)
    for name, value in zip(("title", "aria-label", "aria-description"), RN2_VALUES, strict=True):
        assert attr(name, value) in res.translated
    assert res.stats.attr_kept == 0


@pytest.mark.parametrize(
    "answer",
    [
        "[1] A rëd äpplë on thë täblë\n[2] A rëd äpplë on thë täblë\n[3] A rëd äpplë on thë täblë",
        "[1] A rëd äpplë on thë täblë\n[2] A grëën pëär in thë bowl\n[3] A rëd äpplë on thë täblë",
    ],
    ids=["all_lines_first", "last_equals_first"],
)
async def test_each_attribute_keeps_its_source_when_a_numbered_answer_repeats_a_text(
    answer: str,
) -> None:
    """R-1 (re-review): an engine that keeps the line numbers but puts the text of one value on
    the line of another is refused when two values get the same text.

    MUTATION: answer_lines does not test for equal answer texts -> observed red.
    """

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=answer) if "[1] A red apple" in unit else Reply()

    off = await run_small(RN2_Q, html_texts=False)
    res = await run_small(RN2_Q, reply)
    assert res.translated == off.translated
    assert res.stats.attr_texts == res.stats.attr_kept == 3
    assert res.fallback is None


async def test_a_value_with_a_tab_is_not_sent_and_the_other_values_of_its_batch_are() -> None:
    """R-3 (re-review): a value with a tab was sent, its honest answer (with the tab) failed the
    value rules and the whole batch kept its source. Now the value with the tab keeps its
    source bytes, is not sent and is not counted; the other values are translated.

    MUTATION: the tab allowed again in _NOT_PLAIN -> observed red.
    """
    q = RN2_Q.replace("A green pear in the bowl", "A green pear\tin the bowl")
    res, fake = await run(
        q,
        fmt="html",
        source="en",
        target="et",
        config=Config(llm_url="http://e", llm_model="m"),
        engine=FakeEngine(max_model_len=2048, tokenize="404"),
    )
    assert all("\t" not in u for u in fake.units)
    assert "[1] A red apple on the table\n[2] Type your name here" in fake.units
    assert attr("title", RN2_VALUES[0]) in res.translated
    assert attr("aria-description", RN2_VALUES[2]) in res.translated
    assert 'aria-label="A green pear\tin the bowl"' in res.translated
    assert res.stats.attr_texts == 2 and res.stats.attr_kept == 0
    assert res.fallback is None


async def test_a_batch_answer_cut_at_the_output_limit_keeps_its_source() -> None:
    """CT-3: an answer with all its numbered lines but finish_reason "length" fails the check of
    the whole batch.

    MUTATION: send does not call check_answer -> observed red.
    """

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if "[1] A red apple" in unit:
            return Reply(content=fake_translate(unit), finish_reason="length")
        return Reply()

    off = await run_small(RN2_Q, html_texts=False)
    res = await run_small(RN2_Q, reply)
    assert res.translated == off.translated
    assert res.stats.attr_texts == res.stats.attr_kept == 3
    assert res.fallback is None


async def test_batches_are_built_by_bytes_so_every_value_that_fits_alone_is_sent() -> None:
    """RN-5: 60 long values that never went out in batches of 2,000 characters are sent in
    smaller batches; a value that does not fit alone is kept and counted.

    MUTATION: the runner calls batches without the byte test -> observed red.
    MUTATION: batches ignores fits for a batch of two or more values -> observed red.
    """
    alts = [
        f"Open the large blue panel of the main window for the next reader of this long page {i}"
        for i in range(60)
    ]
    huge = "Long text " * 200
    images = "".join(f'<img src="g{i}.png" alt="{a}">' for i, a in enumerate(alts))
    q = (
        f'{paragraphs(30, 9)}\n<!-- g --><div class="g" title="{huge.strip()}">{images}</div>'
        f"<!-- end -->\n{paragraphs(31, 18)}"
    )
    res, fake = await run_html(q)
    t_max = sizing.prompt_share(8192, 3.5)
    sent = [u for u in fake.units if u.startswith("[1] Open the large")]
    assert sent and all(sizing.fits_by_bytes(u, t_max) for u in sent)
    assert sorted(v for u in sent for v in batch_values(u)) == sorted(alts)
    assert all("Long text Long text" not in u for u in fake.units)
    assert res.stats.attr_texts == 61 and res.stats.attr_kept == 1
    assert res.stats.optional_kept_chars == len(huge.strip())
    assert res.fallback is None


# --- B4: the exception net -----------------------------------------------------------------------


class _Boom(RuntimeError):
    pass


def _raise(*args: Any, **kwargs: Any) -> Any:
    raise _Boom("a text of the request")


@pytest.mark.parametrize(
    "target,name,place",
    [
        (runner, "answer_lines", "batch"),
        (optional, "value_ok", "batch"),
        (runner, "defer", "defer"),
        (optional.Deferred, "render", "phase"),
    ],
)
async def test_an_exception_in_the_attribute_path_keeps_the_source_and_serves_the_request(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    target: Any,
    name: str,
    place: str,
) -> None:
    """LS-03, CT-9, design F14, ruling 20: the result is the html_texts=False result, with
    one WARNING.

    MUTATION: send does not catch the exception of answer_lines -> observed red (batch rows).
    MUTATION: _deferred does not catch the exception of defer -> observed red (defer row).
    MUTATION: _optional does not catch the exception of rendered -> observed red (phase row).
    """
    q = wrapper_page()
    off, _ = await run_html(q, html_texts=False)
    monkeypatch.setattr(target, name, _raise)
    with caplog.at_level(logging.WARNING, logger="ltbridge.split"):
        res, _ = await run_html(q)
    assert res.translated == off.translated
    assert res.fallback is None
    assert res.stats.failed_checks == off.stats.failed_checks
    logged = warnings_of(caplog)
    assert logged == [f"optional piece failed (place={place} type=_Boom)"]
    assert all(TITLE not in m and "request" not in m for m in logged)
    if place != "defer":
        assert res.stats.attr_texts == res.stats.attr_kept == 2


async def test_an_exception_in_one_batch_task_keeps_only_that_batch_and_cancels_nothing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """R-5 (re-review): an exception in a step of ``send`` outside its old ``try`` (here the
    building of the request text, ``batch_text``) left the task group: the group cancelled the
    other batches and the request task, which kept ``cancelling() == 1``. Now ``send`` catches
    it, writes the WARNING of its place, and only that batch keeps its source. ``batch_text``
    is not a check.

    MUTATION: send calls batch_text before its try (as in 58c533f) -> observed red.
    """
    alts = gallery_alts()
    real = optional.batch_text

    def breaks_the_second_batch(batch: list[str]) -> str:
        if batch[0] == alts[20]:
            raise _Boom("a text of the request")
        return real(batch)

    monkeypatch.setattr(runner, "batch_text", breaks_the_second_batch)
    with caplog.at_level(logging.WARNING, logger="ltbridge.split"):
        res, fake = await run_html(gallery_page())
    task = asyncio.current_task()
    assert task is not None and task.cancelling() == 0
    assert warnings_of(caplog) == ["optional piece failed (place=batch type=_Boom)"]
    assert len(batch_indexes(fake, batch_of(alts))) == 2
    for i, alt in enumerate(alts):
        expected = f'alt="{alt}"' if 20 <= i < 40 else attr("alt", alt)
        assert res.translated.count(expected) == 2
    assert res.stats.attr_texts == 50 and res.stats.attr_kept == 20
    assert res.fallback is None


async def test_an_exception_in_a_script_task_keeps_only_that_script_and_cancels_nothing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """R-5 (re-review): the same for ``send_script``: an exception before its old ``try`` (here
    in the optional call) keeps the source body of that script only; the batch of the text
    attributes is applied. ``_optional_call`` is not a check.

    MUTATION: send_script calls _optional_call before its try (as in 58c533f) -> observed red.
    """
    q = wrapper_page().replace("<!-- b -->", f"<!-- b -->{SCRIPT}", 1)
    real = runner._Run._optional_call

    async def breaks_the_script(self: Any, text: str, expansion: float) -> Any:
        if text == SCRIPT_BODY.strip():
            raise _Boom("a text of the request")
        return await real(self, text, expansion)

    monkeypatch.setattr(runner._Run, "_optional_call", breaks_the_script)
    with caplog.at_level(logging.WARNING, logger="ltbridge.split"):
        res, _ = await run_html(q, reply=script_reply(SCRIPT_ANSWER), html_script_texts=True)
    task = asyncio.current_task()
    assert task is not None and task.cancelling() == 0
    assert warnings_of(caplog) == ["optional piece failed (place=script type=_Boom)"]
    assert SCRIPT in res.translated
    assert attr("title", TITLE) in res.translated and attr("alt", ALT) in res.translated
    assert res.stats.script_texts == res.stats.script_kept == 1
    assert res.stats.attr_kept == 0
    assert res.fallback is None


async def test_an_exception_in_the_script_merge_keeps_the_source_body(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """LS-03, ruling 20.

    MUTATION: send_script does not catch the exception of merge_script -> observed red.
    """
    q = script_page(SCRIPT)
    off, _ = await run_html(q, html_texts=False)
    monkeypatch.setattr(runner, "merge_script", _raise)
    with caplog.at_level(logging.WARNING, logger="ltbridge.split"):
        res, fake = await run_html(q, reply=script_reply(SCRIPT_ANSWER), html_script_texts=True)
    assert SCRIPT_BODY.strip() in fake.units
    assert res.translated == off.translated
    assert res.fallback is None
    assert res.stats.script_texts == res.stats.script_kept == 1
    assert warnings_of(caplog) == ["optional piece failed (place=script type=_Boom)"]


# --- B5: time and size ---------------------------------------------------------------------------


async def test_the_optional_phase_ends_at_its_own_limit_and_keeps_the_answers_it_has(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """LS-04, ruling 21: calls that still run at the end of the phase are cancelled, their
    values keep the source, and the request is served with no mark. R-6 (re-review): no
    wall-clock assertion; the count of cancelled calls proves that the phase ended.

    MUTATION: the phase window of _optional_pieces is not set -> observed red.
    """
    monkeypatch.setattr(runner, "OPTIONAL_PHASE_S", 0.2)
    q = gallery_page()
    is_batch = batch_of(gallery_alts())

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if is_batch(unit) and not unit.startswith("[1] Picture 0 "):
            return Reply(delay_s=3.0)
        return Reply()

    res, fake = await run_html(q, reply=reply)
    assert len(batch_indexes(fake, is_batch)) == 3
    assert fake.cancelled == 2
    fast = gallery_alts()[:20]
    for alt in gallery_alts():
        expected = attr("alt", alt) if alt in fast else f'alt="{alt}"'
        assert res.translated.count(expected) == 2
    assert res.stats.attr_texts == 50 and res.stats.attr_kept == 30
    assert res.fallback is None and res.untranslated_chars == 0
    assert res.stats.engine_failures == 0
    assert "join" not in res.stats.failed_checks


async def test_a_script_piece_gets_an_answer_cap_of_one_and_a_half_times_its_count() -> None:
    """LS-04 (b), ruling 21; an attribute batch keeps split_expansion.

    MUTATION: send_script passes split_expansion -> observed red.
    """
    q = wrapper_page().replace("<!-- b -->", f"<!-- b -->{SCRIPT}", 1)
    res, fake = await run_html(q, reply=script_reply(SCRIPT_ANSWER), html_script_texts=True)
    caps = {u: c["max_tokens"] for u, c in zip(fake.units, fake.chats, strict=True)}
    body = SCRIPT_BODY.strip()
    batch = f"[1] {TITLE}\n[2] {ALT}"
    budget = 8192
    assert caps[body] == sizing.unit_cap(sizing.byte_count(body), budget, 1.5, 64)
    assert caps[batch] == sizing.unit_cap(sizing.byte_count(batch), budget, 3.5, 64)
    assert caps[body] < sizing.unit_cap(sizing.byte_count(body), budget, 3.5, 64)
    assert res.stats.script_texts == 1 and res.stats.script_kept == 0
    assert res.fallback is None


# --- B6: the take-back trace and the join gate ---------------------------------------------------


async def test_the_take_back_writes_one_info_line_with_the_counts(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """LS-10.

    MUTATION: the INFO line of the take-back written at DEBUG -> observed red.
    """
    q = wrapper_page()

    def broken(self: optional.Deferred) -> str:
        return self.source.replace("<div", "", 1)

    monkeypatch.setattr(optional.Deferred, "render", broken)
    with caplog.at_level(logging.INFO, logger="ltbridge.split"):
        res, _ = await run_html(q)
    infos = [
        r.getMessage()
        for r in caplog.records
        if r.name == "ltbridge.split"
        and r.levelno == logging.INFO
        and r.getMessage().startswith("optional pieces")
    ]
    assert len(infos) == 1
    assert infos[0].startswith("optional pieces taken back at the join (checks=")
    assert infos[0].endswith(" attr=2 script=0)")
    assert TITLE not in infos[0]
    assert res.fallback is None


async def test_no_optional_request_when_the_join_of_the_visible_text_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """LS-13: the optional phase starts only when the join of the visible text passes.

    MUTATION: _optional is called with send=True always -> observed red.
    """
    monkeypatch.setattr(runner, "join_segments", lambda parts: "".join(list(parts)[:-1]))
    res, fake = await run_html(wrapper_page())
    assert batch_indexes(fake, batch_of([TITLE, ALT])) == []
    assert res.fallback == "incomplete"
    assert res.stats.attr_texts == res.stats.attr_kept == 2
