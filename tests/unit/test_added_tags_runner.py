"""The runner on answers that are good translations and were refused: tags that the engine
added to a text without markup, and a line without letters that it dropped.

Every test runs against the per-unit :class:`~tests.unit.fake_engine.FakeEngine`. Texts are
written here; none is client text.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import pytest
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
#: One sentence of more than 200 characters: no cut can repair it.
LONG_SENTENCE = "One long sentence about a lantern " + "and a river " * 20 + "ends here."


def _always(content: str, **fields: Any) -> FakeEngine:
    return FakeEngine(reply=lambda unit, payload: Reply(content=content, **fields))


def _answers(table: dict[str, str]) -> FakeEngine:
    """The answer of each unit of ``table``; every other unit is a test error."""
    return FakeEngine(reply=lambda unit, payload: Reply(content=table[unit]))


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
