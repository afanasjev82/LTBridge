"""The runner on answers that are good translations and were refused: tags that the engine
added to a text without markup, and a line without letters that it dropped.

Every test runs against the per-unit :class:`~tests.unit.fake_engine.FakeEngine`. Texts are
written here; none is client text.
"""

from __future__ import annotations

import logging
import random
from collections.abc import Callable
from typing import Any

import pytest
from ltbridge.core.prompt import PromptBuilder
from ltbridge.pipeline import runner
from ltbridge.pipeline.observer import TranslateStats

from tests.unit.fake_engine import FakeEngine, Reply, fake_translate, run

CONNECTOR = "Connector: HDMI female u003c-u003e USB-C male Color: Black"
CONNECTOR_ANSWER = "Pistik: HDMI-pesa <u>USB-C-pistik</u>\nVarv: must"
FEATURES = "pFeatures: /p ul liSmall size, fits any bag; liLong life battery; /ul"
FEATURES_ANSWER = (
    "<b>Omadused:</b>\n<ul>\n  <li>Vaike suurus, mahub igasse kotti;</li>\n"
    "  <li>Pika elueaga aku;</li>\n</ul>"
)
_HTML_SYSTEM = PromptBuilder().set_format("html").build("x").system
#: One sentence of more than 200 characters: no cut can repair it.
LONG_SENTENCE = "One long sentence about a lantern " + "and a river " * 20 + "ends here."


def _always(content: str, **fields: Any) -> FakeEngine:
    return FakeEngine(reply=lambda unit, payload: Reply(content=content, **fields))


def _answers(table: dict[str, str]) -> FakeEngine:
    """The answer of each unit of ``table``; every other unit is a test error."""
    return FakeEngine(reply=lambda unit, payload: Reply(content=table[unit]))


def _is_html(payload: dict[str, Any]) -> bool:
    """The request has the system prompt for html, not the one for a text."""
    return bool(payload["messages"][0]["content"] == _HTML_SYSTEM)


def _record(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """The ``(source, answer)`` pairs that the runner gives to ``drop_added_tags``."""
    seen: list[tuple[str, str]] = []
    real: Callable[[str, str], str | None] = runner.drop_added_tags

    def recorder(source: str, answer: str) -> str | None:
        seen.append((source, answer))
        return real(source, answer)

    monkeypatch.setattr(runner, "drop_added_tags", recorder)
    return seen


# --- tags that the answer added ---------------------------------------------------------------


@pytest.mark.parametrize("piece", [False, True])
@pytest.mark.parametrize(
    ("q", "answer", "expected"),
    [
        (CONNECTOR, CONNECTOR_ANSWER, "Pistik: HDMI-pesa USB-C-pistik\nVarv: must"),
        (
            FEATURES,
            FEATURES_ANSWER,
            "Omadused:\nVaike suurus, mahub igasse kotti;\nPika elueaga aku;",
        ),
    ],
)
async def test_an_answer_with_added_tags_is_served_without_them(
    q: str, answer: str, expected: str, piece: bool
) -> None:
    res, fake = await run(q, fmt="html", engine=_always(answer), piece=piece)
    assert res.fallback is None
    assert res.translated == expected
    assert res.untranslated_chars == 0
    assert len(fake.chats) == 1
    assert res.stats.filled_units == res.stats.retries == res.stats.repairs == 0
    # The answer was accepted, so no check counts it as a failed answer.
    assert res.stats.failed_checks == {}
    assert res.stats.untagged_answers == 1


async def test_a_unit_without_a_tag_of_a_document_with_tags_is_cleaned_too() -> None:
    q = "Alpha one is here.\n<div>Beta two is here.</div>"
    engine = _answers(
        {
            q: "Alfa on siin. Beeta on siin.",
            "Alpha one is here.": "<b>Alfa</b> on siin.",
            "<div>Beta two is here.</div>": "<div>Beeta on siin.</div>",
        }
    )
    res, fake = await run(q, fmt="html", engine=engine)
    assert res.fallback is None
    assert res.translated == "Alfa on siin.\n<div>Beeta on siin.</div>"
    assert len(fake.chats) == 3
    assert res.stats.untagged_answers == 1


async def test_a_cleaned_answer_that_is_too_short_is_refused() -> None:
    """The refused answer keeps the names of its own failed checks, not those of the cleaned
    one."""
    res, fake = await run(LONG_SENTENCE, fmt="html", engine=_always("<b>x</b>"))
    assert res.fallback == "incomplete"
    assert res.translated == LONG_SENTENCE
    assert res.untranslated_chars == len(LONG_SENTENCE)
    assert len(fake.chats) == 2
    assert res.stats.failed_checks == {"short": 2, "tags": 2}
    assert res.stats.untagged_answers == 0


async def test_an_empty_cleaned_answer_is_refused() -> None:
    res, fake = await run(CONNECTOR, fmt="html", engine=_always("<b></b>"))
    assert res.fallback == "incomplete"
    assert res.translated == CONNECTOR
    assert len(fake.chats) == 2


async def test_an_answer_that_was_cut_off_is_not_cleaned(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _record(monkeypatch)
    engine = _always(CONNECTOR_ANSWER, finish_reason="length")
    res, _ = await run(CONNECTOR, fmt="html", engine=engine)
    assert res.fallback == "incomplete"
    assert res.translated == CONNECTOR
    assert res.stats.failed_checks["cut"] == res.stats.failed_checks["tags"] >= 2
    assert res.stats.untagged_answers == 0
    assert seen == []


async def test_an_answer_without_its_start_is_not_cleaned(monkeypatch: pytest.MonkeyPatch) -> None:
    """The client drops the answer up to the ``</think>`` of the unit itself. The source shows
    no ``<`` (its references are escaped twice), so only the cut rule stops the removal."""
    seen = _record(monkeypatch)
    q = "Write &amp;lt;/think&amp;gt; at the end of the text"
    engine = _always("Kirjuta </think> teksti <b>loppu</b>")
    res, _ = await run(q, fmt="html", engine=engine)
    assert res.fallback == "incomplete"
    assert res.translated == q
    assert seen == []


@pytest.mark.parametrize("piece", [False, True])
async def test_a_cleaned_answer_that_lost_a_line_goes_to_the_repair(piece: bool) -> None:
    q = "Alpha one is here.\nBeta two is here."
    engine = _answers(
        {
            q: "<b>Alfa on siin.</b> Beeta on siin.",
            "Alpha one is here.": "Alfa on siin.",
            "Beta two is here.": "Beeta on siin.",
        }
    )
    res, fake = await run(q, fmt="html", engine=engine, piece=piece)
    assert res.fallback is None
    assert res.translated == "Alfa on siin.\nBeeta on siin."
    assert len(fake.chats) == 3
    assert res.stats.repairs == 1
    # The answer keeps the names of its own failed checks; a piece has the new_tag check too.
    names = {"lines", "tags", "new_tag"} if piece else {"lines", "tags"}
    assert res.stats.failed_checks == dict.fromkeys(names, 1)
    assert res.stats.untagged_answers == 0


def _with_letters(text: str) -> str:
    """``text`` without its lines that hold no letter."""
    return "\n".join(line for line in text.split("\n") if any(ch.isalpha() for ch in line))


@pytest.mark.parametrize("piece", [False, True])
@pytest.mark.parametrize(
    ("q", "answer"),
    [
        # The removal of a block tag makes the line that is missing.
        (
            "Small size. Long life battery.\n15,99",
            "<ul><li>Vaike suurus.</li><li>Pika elueaga aku.</li></ul>",
        ),
        ("1.\nChoose it today, not later.", "Vali see tana,<br>mitte hiljem."),
        (
            "Small size.\nLong life battery.\nFits any bag.",
            "<b>Vaike suurus.</b>\nPika elueaga<br>aku.",
        ),
        # The engine makes it, between two blocks or inside a line.
        (
            "Small size. Long life battery.\n\n4 990",
            "<p>Vaike suurus.</p>\n\n<p>Pika elueaga aku.</p>",
        ),
        ("2024\nConnector: HDMI\nColor: Black", "<b>Pistik:</b>\nHDMI\nVarv: must"),
        ("Nice cable\nConnector: HDMI\nColor: Black", "<b>Pistik:</b>\nHDMI\nVarv: must"),
        # The number of the lost line is also in another line.
        ("16\nHDMI 16\nBlack", "<b>HDMI</b> 16\nMust\nvarv"),
    ],
)
async def test_a_line_that_a_tagged_answer_dropped_is_not_lost(
    q: str, answer: str, piece: bool
) -> None:
    """The engine adds tags to the whole text and drops a line. The answer without its tags has
    as many lines as the source, so the counts of the checks do not see the loss: a text of
    more than one line is repaired, and each line comes back.

    MUTATION: the removal for a text of more than one line -> observed red."""

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=answer if unit == q else fake_translate(_with_letters(unit)))

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply), piece=piece)
    assert res.translated == fake_translate(q)
    assert res.fallback is None
    assert res.untranslated_chars == 0
    assert res.stats.untagged_answers == 0
    assert len(fake.chats) > 1


@pytest.mark.parametrize("piece", [False, True])
@pytest.mark.parametrize(
    ("q", "answer"),
    [
        (
            "Small size. Long life battery. 15,99",
            "<ul><li>Vaike suurus.</li><li>Pika elueaga aku.</li></ul>",
        ),
        (
            " ".join(f"The part number {n} is red." for n in range(1, 8)),
            "<p>Osa number 1 on punane.</p><p>Osa number 7 on punane.</p>",
        ),
    ],
)
async def test_a_sentence_that_a_tagged_answer_dropped_is_not_lost(
    q: str, answer: str, piece: bool
) -> None:
    """No check counts the sentences of a short text, so a text of more than one sentence is
    repaired, and each sentence comes back. A piece of one line goes on as one text run.

    MUTATION: the removal for each text of one line -> observed red."""

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        tagged = unit == q and _is_html(payload)
        return Reply(content=answer if tagged else fake_translate(unit))

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply), piece=piece)
    assert res.translated == fake_translate(q)
    assert res.fallback is None
    assert res.stats.untagged_answers == 0
    assert len(fake.chats) > 1


async def test_a_number_after_the_only_sentence_is_not_lost_without_a_mark() -> None:
    """The repair cannot cut this text, because the number holds no letter. The answer dropped
    the number, so it stays refused and the request is marked."""
    q = "Long life battery. 15,99"
    res, _ = await run(q, fmt="html", engine=_always("<b>Pika elueaga aku.</b>"))
    assert res.translated == q
    assert res.fallback == "incomplete"
    assert res.stats.untagged_answers == 0


async def test_a_unit_of_two_lines_of_a_document_with_tags_is_not_cleaned() -> None:
    """The line counts do not apply in a document with tags, so nothing else would see that
    the first answer to the unit lost the number."""
    first = "Alpha one is here.\n2024"
    q = f"{first}\n<div>Beta two is here.</div>"
    answers = {
        q: ["Alfa on siin."],
        first: ["<b>Alfa</b> on siin.", "Alfa on siin.\n2024"],
        "<div>Beta two is here.</div>": ["<div>Beeta on siin.</div>"],
    }
    engine = FakeEngine(reply=lambda unit, payload: Reply(content=answers[unit].pop(0)))
    res, fake = await run(q, fmt="html", engine=engine)
    assert res.translated == "Alfa on siin.\n2024\n<div>Beeta on siin.</div>"
    assert res.fallback is None
    assert fake.units.count(first) == 2
    assert res.stats.untagged_answers == 0


_LINES = [
    *("15,99", "4 990", "2024", "1.", "~", "Small size is here.", "Fits bag 7, or bag 8."),
    *("Long life. Good battery 12.", "Color: Black", "Alpha 3, beta 4. Gamma 5."),
]


def _tagging_engine(seed: int) -> FakeEngine:
    """An engine that drops lines and adds allowed tags, always the same for one unit. It makes
    a new line only with a tag, or between two tags."""

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        rng = random.Random(f"{seed} {unit}")
        lines = [line for line in unit.split("\n") if line.strip()]
        if rng.random() < 0.5:
            lines = _with_letters(unit).split("\n")
        if len(lines) > 1 and rng.random() < 0.2:
            lines.pop(rng.randrange(len(lines)))
        out = fake_translate("\n".join(lines))
        if rng.random() < 0.7:
            for mark in (". ", ", ", ": "):
                tag = rng.choice(["<br>", "</li><li>", "</li>\n<li>", "</p>\n\n<p>", " "])
                out = out.replace(mark, mark.strip() + tag)
            form = rng.choice(["<b>{0}</b>", "<p>{0}</p>", "<ul>\n<li>{0}</li>\n</ul>"])
            out = form.format(out)
        return Reply(content=out)

    return FakeEngine(reply=reply)


@pytest.mark.parametrize("piece", [False, True])
async def test_no_number_is_lost_without_a_mark(piece: bool) -> None:
    """MUTATION: the removal for a text of more than one line -> observed red."""
    cleaned = 0
    for case in range(400):
        rng = random.Random(case)
        lines = [rng.choice(_LINES) for _ in range(rng.randint(1, 5))]
        q = rng.choice(["\n", "\n", "\n\n"]).join(lines)
        res, _ = await run(q, fmt="html", engine=_tagging_engine(case), piece=piece)
        cleaned += res.stats.untagged_answers
        if res.fallback is None:
            digits = [ch for ch in res.translated if ch.isdigit()]
            assert digits == [ch for ch in q if ch.isdigit()], case
    assert cleaned > 100


async def test_a_tag_that_the_source_shows_is_not_removed() -> None:
    q = "Use the &lt;b&gt; tag"
    res, fake = await run(q, fmt="html", engine=_always("Kasuta <b> silti"))
    assert res.fallback == "incomplete"
    assert res.translated == q
    assert len(fake.chats) == 2
    assert res.stats.untagged_answers == 0


@pytest.mark.parametrize(
    ("q", "answer"),
    [
        ("Hello world.", "Tere maailm."),
        # Rule T allows an added end tag and an added void tag.
        ("Hello world.", "Tere</b> maailm."),
        ("Hello world.", "  Tere<br>maailm.\n"),
        ("<p>Hello <b>world</b>.</p>", "<p>Tere <b>maailm</b>.</p>"),
        ("5 < 10 is true", "5 < 10 on tosi"),
    ],
)
async def test_an_answer_that_passes_is_not_changed(
    q: str, answer: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _record(monkeypatch)
    res, fake = await run(q, fmt="html", engine=_always(answer))
    assert res.translated == answer
    assert res.fallback is None
    assert len(fake.chats) == 1
    assert res.stats.untagged_answers == 0
    assert seen == []


async def test_format_text_is_not_cleaned(monkeypatch: pytest.MonkeyPatch) -> None:
    """In a text the tags are characters. Without the rule the removal would put a line break
    for ``<br>`` and the line check would pass."""
    seen = _record(monkeypatch)
    q = "Alpha one is here.\nBeta two is here."
    engine = _answers(
        {
            q: "Alfa on siin.<br>Beeta on siin.",
            "Alpha one is here.": "Alfa on siin.",
            "Beta two is here.": "Beeta on siin.",
        }
    )
    res, fake = await run(q, fmt="text", engine=engine)
    assert res.translated == "Alfa on siin.\nBeeta on siin."
    assert len(fake.chats) == 3
    assert res.stats.untagged_answers == 0
    assert seen == []


async def test_a_text_run_is_not_cleaned(monkeypatch: pytest.MonkeyPatch) -> None:
    """The answer of a text run is escaped: its tags are visible text."""
    seen = _record(monkeypatch)
    q = "<p>Alpha one is here</p>"
    engine = _answers({q: "Alfa on siin", "Alpha one is here": ""})
    res, _ = await run(q, fmt="html", engine=engine)
    assert res.fallback == "incomplete"
    assert res.translated == q
    assert seen == [(q, "Alfa on siin")]


# --- a line without letters that the answer dropped -------------------------------------------


@pytest.mark.parametrize(("fmt", "piece"), [("html", False), ("html", True), ("text", False)])
@pytest.mark.parametrize(
    ("lead", "trail"),
    [("", "\n\n~"), ("~\n\n", ""), ("", "\n\n    \n  \n\n~"), ("---\n", "\n\n~\n\n~"), ("1\n", "")],
)
async def test_a_dropped_line_without_letters_is_copied(
    lead: str, trail: str, fmt: str, piece: bool
) -> None:
    q = f"{lead}Choose it today.{trail}"
    res, fake = await run(q, fmt=fmt, engine=_always("Vali see tana."), piece=piece)
    assert res.fallback is None
    assert res.translated == f"{lead}Vali see tana.{trail}"
    assert res.untranslated_chars == 0
    assert fake.units == [q, "Choose it today."]
    assert res.stats.repairs == 1
    assert res.stats.retries == res.stats.filled_units == 0


@pytest.mark.parametrize("rule", ["", "~\n"])
async def test_a_numbered_list_with_refused_tags_costs_no_more_calls(rule: str) -> None:
    """An html piece without a tag: the engine puts each html answer in an ``ol``, whose
    numbers a browser shows, so no tag is removed. A failed item goes on as a text run at once.
    One more html request for each item would reach the call limit, and the rest of the list
    would be filled.

    MUTATION: the sentence of an item stays an html unit -> observed red."""
    items = [f"{n + 1}.\n{rule}The item number {chr(98 + n)} is here." for n in range(24)]
    q = "\n".join(items)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        text = fake_translate(unit)
        return Reply(content=f"<ol>{text}</ol>" if _is_html(payload) else text)

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply), piece=True)
    assert res.fallback is None
    assert res.translated == fake_translate(q)
    assert res.untranslated_chars == res.stats.filled_units == 0
    # As before the letterless lines were copied: 37 html requests and 24 text runs.
    assert len(fake.chats) == 61
    assert sum(_is_html(chat) for chat in fake.chats) == 37
    assert res.stats.repairs == 37


async def test_a_dropped_last_line_after_two_paragraphs_is_copied() -> None:
    """The line without letters rides with the last paragraph in the first repair; the second
    repair copies it."""
    first, last = "Alpha one is here.", "Beta two is here."
    q = f"{first}\n\n{last}\n\n~"
    engine = FakeEngine(
        reply=lambda unit, payload: Reply(content=fake_translate(unit.removesuffix("\n\n~")))
    )
    res, fake = await run(q, fmt="html", engine=engine)
    assert res.fallback is None
    assert res.translated == fake_translate(q)
    assert fake.units == [q, first, f"{last}\n\n~", last]
    assert res.stats.repairs == 2


# --- what the operator sees -------------------------------------------------------------------


def _messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "ltbridge.split"]


async def test_the_removal_writes_one_info_line_with_counts_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="ltbridge.split")
    await run(CONNECTOR, fmt="html", engine=_always(CONNECTOR_ANSWER))
    assert _messages(caplog) == [
        f"translate added tags removed (answers=1 calls=1 q_chars={len(CONNECTOR)})"
    ]
    assert [r.levelno for r in caplog.records if r.name == "ltbridge.split"] == [logging.INFO]


async def test_a_request_with_more_than_one_cleaned_answer_writes_one_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="ltbridge.split")
    q = "Alpha one is here.\nBeta two is here."
    engine = _answers(
        {
            q: "Alfa on siin.",
            "Alpha one is here.": "<b>Alfa</b> on siin.",
            "Beta two is here.": "<p>Beeta on siin.</p>",
        }
    )
    res, _ = await run(q, fmt="html", engine=engine)
    assert res.translated == "Alfa on siin.\nBeeta on siin."
    assert isinstance(res.stats, TranslateStats)
    assert res.stats.untagged_answers == 2
    lines = _messages(caplog)
    assert len(lines) == 2  # the request line and the line of the removal
    assert lines[1] == f"translate added tags removed (answers=2 calls=3 q_chars={len(q)})"
