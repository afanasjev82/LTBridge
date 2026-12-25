"""Piece mode of the runner: a job with ``piece=True`` is one unit of a longer text.

A client that shows each part of a long text sends the parts one by one. Each part must get
the rules of a unit that the runner cut itself: the unit prompt and cap, the repair, the one
retry, the deadline, no polish. The client joins the answers without a check, so an ``html``
answer may never end inside an open ``<``.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, cast

import httpx
import pytest
from ltbridge.config import Config
from ltbridge.core import sizing
from ltbridge.core.errors import LlmError
from ltbridge.core.html_tree import ends_open
from ltbridge.core.languages import detect_language
from ltbridge.core.prompt import PromptBuilder
from ltbridge.llm_client import LLMClient
from ltbridge.pipeline.cut import structure_applies
from ltbridge.pipeline.engine import EngineInfo
from ltbridge.pipeline.runner import _Run, make_job

from tests.unit.fake_engine import (
    FakeEngine,
    Reply,
    fake_translate,
    run,
    token_count,
)
from tests.unit.split_request_corpus import CASES

_SENTENCES = [
    "The small tool opens the settings panel.",
    "Every new item is saved quickly.",
    "The green button moves the window.",
    "The last report keeps old data.",
    "A large list shows every user.",
    "The blue page checks the file.",
]
_HTML_SYSTEM = PromptBuilder().set_format("html").build("x").system


def _config(**overrides: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **overrides)


def _echo(unit: str, payload: dict[str, Any]) -> Reply:
    return Reply(content=unit)


def _system(payload: dict[str, Any]) -> str:
    text = payload["messages"][0]["content"]
    assert isinstance(text, str)
    return text


def _user(payload: dict[str, Any]) -> str:
    text = payload["messages"][1]["content"]
    assert isinstance(text, str)
    return text


def _replies(*replies: Reply) -> Callable[[str, dict[str, Any]], Reply]:
    """The given replies in order; :class:`Reply` defaults after the last one."""
    queue = list(replies)
    return lambda unit, payload: queue.pop(0) if queue else Reply()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5 <", True),
        ("5 < \n", True),
        ("a </", True),
        ("a <b", True),
        ('x <a href="u', True),
        ("x <a href='u", True),
        ("a <!-- b", True),
        ("a <!-- b <i>c</i>", True),
        ('x <a href="u <b>x</b>', True),
        # A tag left open goes on over a later "<".
        ("<p <5", True),
        ("<b<5", True),
        ("</b<5", True),
        ("<p href<5", True),
        ("<i <=", True),
        ('<b <"', True),
        ("<b < a", True),
        ('a <b title="x>y" <5', True),
        # "</" before a character that is not a letter opens a comment up to the next ">".
        ("</ b", True),
        ("</5", True),
        ('</"', True),
        ("a <? b", True),
        ("a <!doctype b", True),
        ("<script>if (a <b) c();</script> d <p <5", True),
        ("", False),
        ("a < b", False),
        ("5 <3", False),
        ("<b>a</b>", False),
        ("a &lt;", False),
        ("<table><tr><td</td></tr></table> text", False),
        ("<p>a <b</b> g</p>", False),
        ("a <b <5> c", False),
        ("a </ b> c", False),
        ("a </> b", False),
        ("a <!--> b", False),
        ("a <!-- <b --> c", False),
        ("a <? b> c", False),
        ('<b title="x>y">a</b>', False),
        ('<p "a>b', False),
        ("<script>a = '<i d=' + b;</script> c", False),
    ],
)
def test_ends_open_table(text: str, expected: bool) -> None:
    """MUTATIONS, each one observed red: only a ``<`` at the end counts; a ``<`` ends the scan
    of a tag (``over_lt`` off); ``</`` before a non-letter is text; the body of a ``script``
    is read as markup."""
    assert ends_open(text) is expected


async def test_malformed_source_that_is_closed_is_served_as_it_is() -> None:
    q = "<table><tr><td</td></tr></table> text here"
    result, _ = await run(q, fmt="html", engine=FakeEngine(reply=_echo), piece=True)
    assert result.translated == q
    assert result.fallback is None
    assert result.stats.calls == 1


async def test_piece_answer_is_stripped_and_not_polished() -> None:
    engine = FakeEngine(reply=lambda unit, payload: Reply(content="  privet mir  "))
    result, _ = await run("Hello world.", engine=engine, piece=True)
    assert result.translated == "privet mir"
    assert result.fallback is None
    assert result.stats.calls == 1
    assert result.stats.units_cut == 0


async def test_piece_join_check_reads_the_text_as_served() -> None:
    """With ``copy_source_style`` the polish of a whole text removes the last ``.`` here, and with
    it the last line; the join check of a whole text then fails. A piece is served with both lines.

    MUTATION: ``_join_failed`` polishes a piece too -> observed red."""
    q = "Wait here\n-"

    def answer(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content="Zhdi zdes\n.")

    config = _config(copy_source_style=True)
    result, _ = await run(q, engine=FakeEngine(reply=answer), config=config, piece=True)
    assert result.translated == "Zhdi zdes\n."
    assert result.fallback is None
    control, _ = await run(q, engine=FakeEngine(reply=answer), config=config)
    assert control.fallback == "incomplete"
    plain, _ = await run(q, engine=FakeEngine(reply=answer))
    assert (plain.translated, plain.fallback) == ("Zhdi zdes\n.", None)


async def test_piece_uses_the_unit_prompt_and_cap() -> None:
    q = " ".join(_SENTENCES)
    detected = detect_language(q)
    assert detected.confidence > 0
    assert detected.language.name == "English"
    result, engine = await run(q, source="auto", piece=True)
    assert result.fallback is None
    assert len(engine.chats) == 1
    chat = engine.chats[0]
    count = token_count(_system(chat) + _user(chat))
    assert chat["max_tokens"] == sizing.unit_cap(count, 8192, 3.5, 64, 0)
    assert _user(chat).startswith("Translate the text below from English to Russian.")
    assert f"\n\nText: {q}\n\n" in _user(chat)
    assert "auto" not in _user(chat)


async def test_html_piece_with_a_tag_keeps_html_rules() -> None:
    """A line break in a text with a tag is not content: a lost one is no fault.

    MUTATION: the paragraph and line counts for each html piece -> observed red."""

    def joined_lines(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=unit.replace("\n", " "))

    q = "<p>" + "\n".join(_SENTENCES) + "</p>"
    result, engine = await run(q, fmt="html", engine=FakeEngine(reply=joined_lines), piece=True)
    assert result.translated == q.replace("\n", " ")
    assert result.fallback is None
    assert len(engine.chats) == 1


@pytest.mark.parametrize("extra", ["", "<!-- a note -->\n\n", "<script>var a = 1;</script>\n\n"])
@pytest.mark.parametrize("separator", ["\n\n", "\n"])
@pytest.mark.parametrize("fmt", ["text", "html"])
async def test_piece_without_a_tag_keeps_all_paragraphs(
    fmt: str, separator: str, extra: str
) -> None:
    """The engine stops after half of the parts and says ``stop``. The answer is long enough for
    the short check, so only the paragraph and line counts see the loss.

    MUTATION: no paragraph and line counts for an html piece -> observed red (html)."""
    q = extra + separator.join(_SENTENCES)

    def stops_early(unit: str, payload: dict[str, Any]) -> Reply:
        parts = unit.split(separator)
        return Reply(content=fake_translate(separator.join(parts[: (len(parts) + 1) // 2])))

    result, engine = await run(q, fmt=fmt, engine=FakeEngine(reply=stops_early), piece=True)
    assert result.fallback is None
    for sentence in _SENTENCES:
        assert fake_translate(sentence) in result.translated
    assert len(engine.chats) > 1
    if fmt == "html":  # the repair keeps the html prompt: the parts stay html text
        assert {_system(chat) for chat in engine.chats} == {_HTML_SYSTEM}


async def test_html_piece_that_stays_short_is_marked() -> None:
    """An engine that never gives the second line: the loss is marked, not silent."""
    q = "\n".join(_SENTENCES[:2])

    def first_line(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content="" if unit == _SENTENCES[1] else fake_translate(unit.split("\n")[0]))

    result, _ = await run(q, fmt="html", engine=FakeEngine(reply=first_line), piece=True)
    assert result.fallback == "incomplete"
    assert result.translated == f"{fake_translate(_SENTENCES[0])}\n{_SENTENCES[1]}"
    assert result.untranslated_chars == len(_SENTENCES[1])


async def test_html_piece_gets_a_dropped_line_of_digits_back() -> None:
    """The dropped line has no letters: the repair copies it, so nothing is lost or marked."""
    q = f"{_SENTENCES[0]}\n12345"

    def first_line(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=fake_translate(unit.split("\n")[0]))

    result, _ = await run(q, fmt="html", engine=FakeEngine(reply=first_line), piece=True)
    assert result.fallback is None
    assert result.translated == f"{fake_translate(_SENTENCES[0])}\n12345"


async def test_html_piece_format_in_the_prompt() -> None:
    for q in ("<p>The tool opens.</p>", "The tool opens."):
        _, engine = await run(q, fmt="html", piece=True)
        assert [_system(c) for c in engine.chats] == [_HTML_SYSTEM]


async def test_engine_failure_is_retried_once_then_raised() -> None:
    engine = FakeEngine(reply=_replies(Reply(status=500), Reply(status=500)))
    with pytest.raises(LlmError, match="500"):
        await run(_SENTENCES[0], engine=engine, piece=True)
    assert len(engine.chats) == 2
    engine = FakeEngine(reply=_replies(Reply(status=500)))
    result, _ = await run(_SENTENCES[0], engine=engine, piece=True)
    assert result.translated == fake_translate(_SENTENCES[0])
    assert result.fallback is None
    assert result.stats.retries == 1


async def test_failed_answer_is_repaired() -> None:
    q = "\n\n".join(_SENTENCES[:4])
    cut = Reply(content=fake_translate("\n\n".join(_SENTENCES[:3])))
    result, _ = await run(q, engine=FakeEngine(reply=_replies(cut)), piece=True)
    assert result.translated == fake_translate(q)
    assert result.fallback is None
    assert result.stats.repairs == 1


def _long_piece() -> str:
    return " ".join(f"{i} {s}" for i in range(20) for s in _SENTENCES)[:4000].strip()


@pytest.mark.parametrize("fmt", ["text", "html"])
async def test_piece_above_t_max_is_halved(fmt: str) -> None:
    q = _long_piece()
    result, engine = await run(q, fmt=fmt, engine=FakeEngine(max_model_len=2048), piece=True)
    assert len(engine.units) > 1
    assert result.translated == fake_translate(q)
    assert result.fallback is None


async def test_deadline_fills_the_piece() -> None:
    q = _SENTENCES[0]
    engine = FakeEngine(reply=lambda unit, payload: Reply(delay_s=5.0), timeout_early_s=0.0)
    started = time.monotonic()
    result, _ = await run(q, engine=engine, config=_config(split_deadline_s=0.2), piece=True)
    assert time.monotonic() - started < 3.0
    assert result.translated == q
    assert result.fallback == "llm_timeout"


async def test_html_answer_that_ends_open_is_never_accepted() -> None:
    """MUTATION: the ``ends_open`` tests in ``_solve`` and at the end of ``execute`` removed
    -> observed red; only the one in ``_solve`` removed -> observed red."""

    def open_end(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=unit + " 5 <" if _system(payload) == _HTML_SYSTEM else unit)

    q = "<p>alpha beta gamma delta</p> epsilon zeta"
    result, _ = await run(q, fmt="html", engine=FakeEngine(reply=open_end), piece=True)
    assert result.fallback is not None or not ends_open(result.translated)
    assert "hidden" in result.stats.failed_checks


async def test_script_in_a_piece_keeps_its_code() -> None:
    """A short html text is one piece, scripts included, and the runner's own cuts never send
    a script. So the script check of a whole text applies to a piece too.

    MUTATION: the script check for a whole text only -> observed red."""
    q = "<p>The tool opens.</p><script>var total = 2; show(total);</script>"

    def renamed(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=f"  {unit.replace('total', 'summa')}  ")

    result, _ = await run(q, fmt="html", engine=FakeEngine(reply=renamed), piece=True)
    assert result.translated == q
    assert result.fallback is None
    assert result.stats.calls == 1


async def test_source_piece_that_ends_open() -> None:
    q = "alpha beta 5 <"
    result, _ = await run(q, fmt="html", engine=FakeEngine(reply=_echo), piece=True)
    assert result.fallback is not None or not ends_open(result.translated)
    if result.fallback is not None:
        assert result.translated == q
    assert result.stats.calls <= 64


async def test_copied_open_end_is_marked_with_the_source() -> None:
    """The open end holds no letter, so the repair copies it as it is: only the last guard
    sees it.

    MUTATION: the ``ends_open`` test at the end of ``execute`` removed -> observed red."""
    q = "<p>alpha beta gamma</p> 5 <"
    result, _ = await run(q, fmt="html", piece=True)
    assert result.translated == q
    assert result.fallback == "incomplete"
    assert result.untranslated_chars == len(q)
    assert result.stats.failed_checks["join"] == 1


@pytest.mark.parametrize("stray", ["<b <5", "</ b"])
async def test_open_end_kept_or_moved_by_the_engine_is_not_accepted(stray: str) -> None:
    """The source piece holds the malformed markup, so the tags check passes: only
    ``ends_open`` sees that the answer ends inside it.

    MUTATION: ``ends_open`` with the closer list of its first version -> observed red."""

    def moved(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=f"{unit.replace(stray + ' ', '')} {stray}" if stray in unit else unit)

    inside = f"Every new item {stray} is saved quickly and well."
    at_end = f"Every new item is saved quickly. {stray}"
    for q, reply in ((inside, moved), (at_end, _echo)):
        result, _ = await run(q, fmt="html", engine=FakeEngine(reply=reply), piece=True)
        assert "hidden" in result.stats.failed_checks
        if result.fallback is None:
            assert not ends_open(result.translated)
        else:
            assert result.translated == q
        assert result.stats.calls <= 64


async def test_open_end_is_accepted_without_piece() -> None:
    q = "<p>alpha beta gamma</p> 5 <"
    result, _ = await run(q, fmt="html", engine=FakeEngine(reply=_echo))
    assert result.translated == q
    assert result.fallback is None
    assert result.stats.calls == 1


async def test_piece_with_outer_whitespace_and_without_letters() -> None:
    result, _ = await run("  alpha beta  ", piece=True)
    assert result.translated == fake_translate("alpha beta")
    assert result.fallback is None
    result, _ = await run("12345", piece=True)
    assert result.translated == "12345"
    assert result.fallback is None


@pytest.mark.parametrize("fmt", ["text", "html"])
@pytest.mark.parametrize("q", ["", " \n "])
async def test_whitespace_piece_makes_no_engine_call(fmt: str, q: str) -> None:
    """A piece with nothing but whitespace is echoed as it is: no call, no mark.

    MUTATION: remove the whitespace condition in _Run.execute -> observed red.
    """
    engine = FakeEngine(reply=_echo)
    result, _ = await run(q, fmt=fmt, engine=engine, piece=True)
    assert result.translated == q
    assert result.fallback is None
    assert result.stats.calls == 0
    assert not engine.chats


@pytest.mark.parametrize(
    ("name", "fmt", "cut"),
    [
        ("short-plain", "text", False),
        ("short-attrs-script", "html", False),
        ("long-malformed", "html", True),
    ],
)
async def test_job_without_piece_is_unchanged(name: str, fmt: str, cut: bool) -> None:
    """The recorded requests of ``test_split_requests_golden.py`` prove the bytes; this test
    pins that ``piece`` is off by default and that the first request is the whole text."""
    q = dict(CASES)[name]
    config = _config(split_parallel=1)
    result, engine = await run(q, fmt=fmt, source="auto", config=config)
    again, engine_again = await run(q, fmt=fmt, source="auto", config=config, piece=False)
    assert engine.chats == engine_again.chats
    assert result.translated == again.translated
    assert (len(engine.chats) > 1) is cut
    if not cut:  # the whole first attempt: source "auto", no cap (a piece has a cap)
        expected = PromptBuilder().set_target_language("Russian").set_format(fmt).build(q)
        assert _user(engine.chats[0]) == expected.user
        assert "max_tokens" not in engine.chats[0]
    job = make_job(q=q, fmt=fmt, source_code="en", target_code="ru", detected=None, config=config)
    assert job.piece is False
    llm = LLMClient(url="http://e", model="m", http_client=cast(httpx.AsyncClient, engine))
    state = _Run(job, config, llm, EngineInfo(llm), time.monotonic())
    assert state.structure == structure_applies(q, fmt)
