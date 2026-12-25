"""The split runner: fit, first attempt, units, checks, repair, fill and join.

Every test runs :func:`ltbridge.pipeline.runner.run_translation` against the per-unit
:class:`~tests.unit.fake_engine.FakeEngine` (``max_model_len`` 8192, so ``T_max`` is 1820 and
the byte bound 1564). Texts are generated here; none is client text.
"""

from __future__ import annotations

import asyncio
import logging
import math
import random
import time
from collections.abc import Callable
from typing import Any

import pytest
from ltbridge.config import Config
from ltbridge.core.checks import count_lines, count_paragraphs
from ltbridge.core.errors import LlmError
from ltbridge.core.formatting import improve_formatting
from ltbridge.core.html_tree import opening_tag_counts
from ltbridge.core.languages import detect_language
from ltbridge.core.prompt import PromptBuilder
from ltbridge.core.sizing import byte_count, unit_cap, utf8_len
from ltbridge.llm_client import LLMClient
from ltbridge.pipeline import engine as engine_mod
from ltbridge.pipeline import runner
from ltbridge.pipeline.observer import TranslateStats
from ltbridge.pipeline.runner import make_job, run_translation

from tests.unit.fake_engine import (
    FakeEngine,
    Reply,
    fake_translate,
    make_info,
    run,
    token_count,
    unit_text,
)

T_MAX = 1820
BYTE_LIMIT = T_MAX - 256
_WORDS = [
    *("alpha", "beta", "gamma", "delta", "epsilon", "zeta", "theta", "kappa", "lambda"),
    *("sigma", "omega", "tempus", "lorem", "ipsum", "dolor", "amet", "harbor", "river"),
    *("meadow", "lantern", "copper", "violet", "silent", "rapid", "gentle"),
]
_RU_WORDS = [
    *("и", "в", "не", "что", "он", "на", "я", "с", "как", "а", "то", "все", "она", "так"),
    *("его", "но", "да", "ты", "к", "у", "же", "вы", "за", "бы", "по", "только", "ее"),
    *("мне", "было", "вот", "от", "меня", "еще", "нет", "о", "из", "ему", "теперь", "когда"),
    *("даже", "ну", "вдруг", "ли", "если", "уже", "или", "ни", "быть", "был", "него", "до"),
    *("вас", "опять", "уж", "вам", "сказал", "ведь", "там", "потом", "себя", "ничего", "ей"),
    *("может", "они", "тут", "где", "есть", "надо"),
]


def config(**overrides: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **overrides)


def sentence(rng: random.Random, words: int = 12) -> str:
    text = " ".join(rng.choice(_WORDS) for _ in range(words))
    return text[0].upper() + text[1:] + "."


def paragraph(seed: int, sentences: int = 4) -> str:
    rng = random.Random(seed)
    return f"P{seed}x " + " ".join(sentence(rng) for _ in range(sentences))


def paragraphs(n: int, sentences: int = 4, sep: str = "\n\n", start: int = 0) -> str:
    return sep.join(paragraph(start + i, sentences) for i in range(n))


def long_text(chars: int, sentences: int = 4) -> str:
    """Paragraphs totalling at least ``chars`` characters."""
    paras: list[str] = []
    while sum(len(p) + 2 for p in paras) < chars:
        paras.append(paragraph(len(paras), sentences))
    return "\n\n".join(paras)


def user(chat: dict[str, Any]) -> str:
    return str(chat["messages"][1]["content"])


def system(chat: dict[str, Any]) -> str:
    return str(chat["messages"][0]["content"])


def prompt_tokens(chat: dict[str, Any]) -> int:
    return token_count(system(chat) + user(chat))


def drop_last_paragraph_of(whole: str) -> Callable[[str, dict[str, Any]], Reply]:
    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == whole:
            return Reply(content=fake_translate(whole.rsplit("\n\n", 1)[0]))
        return Reply()

    return reply


def first_time(marker: str, answer: Callable[[str], Reply]) -> Callable[[str, dict], Reply]:
    """The first unit holding ``marker`` gets ``answer(unit)``; every other call passes."""
    seen: list[str] = []

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if marker in unit and not seen:
            seen.append(unit)
            return answer(unit)
        return Reply()

    return reply


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# --- cycle (a): fit, first attempt, plain-text cut, checks, repair, fill, join, errors --------


async def test_fitting_text_one_call_no_mark() -> None:
    res, fake = await run("Hello world.")
    assert len(fake.chats) == 1
    assert fake.tokenize_calls == 0
    assert res.fallback is None
    assert res.untranslated_chars == 0
    assert res.translated == fake_translate("Hello world.")


async def test_text_above_byte_bound_counted_once_and_fits() -> None:
    q = long_text(3000)
    assert utf8_len(q) + 256 > T_MAX
    res, fake = await run(q)
    assert fake.tokenize_calls == 1
    assert len(fake.chats) == 1
    assert res.fallback is None
    assert res.translated == fake_translate(q)


async def test_text_over_tmax_is_cut_into_counted_pieces() -> None:
    q = long_text(20000)
    res, fake = await run(q)
    assert len(fake.chats) > 1
    assert all(prompt_tokens(c) <= T_MAX for c in fake.chats)
    assert len(set(fake.units)) == len(fake.units)
    assert res.translated == fake_translate(q)
    assert res.fallback is None
    assert res.stats.units_cut == len(fake.chats)


async def test_dropped_last_paragraph_is_repaired() -> None:
    q = paragraphs(6, 2)
    paras = q.split("\n\n")
    res, fake = await run(q, engine=FakeEngine(reply=drop_last_paragraph_of(q)))
    assert count_paragraphs(res.translated) == 6
    assert res.translated == fake_translate(q)
    assert res.fallback is None
    assert res.stats.repairs == 1
    parts = fake.units[1:]
    assert len(fake.chats) == 1 + len(parts) == 5
    assert all(set(p.split("\n\n")) <= set(paras) for p in parts)


async def test_dropped_last_line_is_repaired() -> None:
    q = paragraphs(8, 1, sep="\n")
    last = q.rsplit("\n", 1)[1]

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if last in unit and count_lines(unit) >= 2:
            return Reply(content=fake_translate(unit.rsplit("\n", 1)[0]))
        return Reply()

    res, _ = await run(q, engine=FakeEngine(reply=reply))
    assert count_lines(res.translated) == 8
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_fifty_lines_one_dropped_at_most_16_calls() -> None:
    rng = random.Random(7)
    lines = [f"Row {i:02d} " + sentence(rng, 3) for i in range(50)]
    q = "\n".join(lines)
    target = lines[37]

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if target in unit and count_lines(unit) >= 2:
            kept = "\n".join(line for line in unit.split("\n") if line != target)
            return Reply(content=fake_translate(kept))
        return Reply()

    res, fake = await run(q, engine=FakeEngine(reply=reply))
    assert len(fake.chats) <= 16
    assert count_lines(res.translated) == 50
    assert res.fallback is None


async def test_cjk_500_chars_to_english_length_retry_is_bounded() -> None:
    q = ("字" * 9 + "。") * 50
    answers = iter([Reply(finish_reason="length")])
    fake = FakeEngine(reply=lambda unit, payload: next(answers, Reply()))
    cfg = config(llm_max_tokens=16384, llm_chars_per_token=4.0, llm_max_tokens_mult=3.0)
    res, fake = await run(q, source="zh", target="en", config=cfg, engine=fake)
    assert fake.chats[0]["max_tokens"] == 375
    p = prompt_tokens(fake.chats[0])
    assert fake.chats[1]["max_tokens"] == min(math.ceil(3.5 * p), 8192 - p)
    assert len(fake.chats) == 2
    assert res.fallback is None


async def test_length_after_retry_goes_to_repair() -> None:
    rng = random.Random(3)
    q = " ".join(sentence(rng) for _ in range(6))

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(finish_reason="length") if unit == q else Reply()

    cfg = config(llm_max_tokens=16384, llm_chars_per_token=4.0, llm_max_tokens_mult=3.0)
    res, fake = await run(q, config=cfg, engine=FakeEngine(reply=reply))
    assert fake.units.count(q) == 2
    assert len(fake.chats) > 2
    assert all(u.endswith(".") for u in fake.units[2:])
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_empty_answer_is_repaired() -> None:
    q = paragraphs(4, 2)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content="") if unit == q else Reply()

    res, _ = await run(q, engine=FakeEngine(reply=reply))
    assert res.stats.failed_checks.get("empty") == 1
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_tenth_length_answer_fails_short_and_is_repaired() -> None:
    q = paragraphs(4, 2)
    assert len(q) >= 200

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=unit[: len(unit) // 10]) if unit == q else Reply()

    res, _ = await run(q, engine=FakeEngine(reply=reply))
    assert res.stats.failed_checks.get("short") == 1
    assert res.translated == fake_translate(q)
    assert res.fallback is None


@pytest.mark.parametrize("target", ["zh", "ja", "ko", "en"])
async def test_a_dense_answer_passes_for_each_target(target: str) -> None:
    """The short check reads the text, not the languages: 1,320 letters and 120 Han."""
    q = "abcdefghij" * 132
    fake = FakeEngine(reply=lambda unit, payload: Reply(content="水" * 120))
    res, fake = await run(q, source="et", target=target, engine=fake)
    assert len(fake.chats) == 1
    assert res.stats.failed_checks == {}
    assert res.fallback is None


async def test_a_short_dense_answer_is_repaired() -> None:
    q = paragraphs(4, 2)
    assert len(q) >= 200

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content="水\n\n水\n\n水\n\n水") if unit == q else Reply()

    res, _ = await run(q, target="zh", engine=FakeEngine(reply=reply))
    assert res.stats.failed_checks == {"short": 1}
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_engine_raises_once_unit_resent() -> None:
    q = long_text(20000)
    marker = "P5x "
    fake = FakeEngine(reply=first_time(marker, lambda unit: Reply(status=503)))
    res, fake = await run(q, engine=fake)
    assert sum(marker in u for u in fake.units) == 2
    assert res.stats.retries == 1
    assert res.stats.engine_failures == 1
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_one_unit_always_failing_is_filled_llm_error() -> None:
    q = long_text(20000)
    marker = "P5x "

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(status=502) if marker in unit else Reply()

    res, fake = await run(q, engine=FakeEngine(reply=reply))
    failing = [u for u in fake.units if marker in u]
    assert len(failing) == 2 and failing[0] == failing[1]
    assert res.fallback == "llm_error"
    assert res.untranslated_chars == len(failing[0])
    assert res.stats.filled_units == 1
    assert failing[0] in res.translated


async def test_all_units_failing_raises_first_engine_failure() -> None:
    fake = FakeEngine(reply=lambda unit, payload: Reply(status=502))
    with pytest.raises(LlmError) as info:
        await run(long_text(20000), engine=fake)
    assert info.value.upstream_status == 502
    # The calls running when the third failure lands finish; no new call starts after it.
    assert 3 <= len(fake.chats) <= runner.MAX_ENGINE_FAILURES + config().split_parallel - 1


async def test_every_cut_unit_400_is_marked_incomplete_not_error() -> None:
    q = long_text(20000)
    fake = FakeEngine(reply=lambda unit, payload: Reply(status=400))
    res, fake = await run(q, engine=fake)
    assert res.translated == q
    assert res.fallback == "incomplete"
    assert res.untranslated_chars == sum(len(u) for u in fake.units)
    assert len(fake.units) == len(set(fake.units)) > 1


async def test_whole_text_first_attempt_raise_propagates() -> None:
    fake = FakeEngine(reply=lambda unit, payload: Reply(status=400))
    with pytest.raises(LlmError) as info:
        await run("Hello world.", engine=fake)
    assert info.value.upstream_status == 400
    assert len(fake.chats) == 1


async def test_uncuttable_unit_resent_once_then_filled() -> None:
    rng = random.Random(11)
    q = ""
    while len(q) < 300:
        q = (q + " " + rng.choice(_WORDS)).strip()
    fake = FakeEngine(reply=lambda unit, payload: Reply(content="x"))
    res, fake = await run(q, engine=fake)
    assert len(fake.chats) == 2
    assert res.fallback == "incomplete"
    assert res.translated == q
    assert res.untranslated_chars == len(q)


async def test_auto_source_units_use_detected_language() -> None:
    def ru_text(seed: int, words: int) -> str:
        rng = random.Random(seed)
        return " ".join(rng.choice(_RU_WORDS) for _ in range(words))

    short = ru_text(1, 12)
    assert detect_language(short).language.name == "Russian"
    _, fake = await run(short, source="auto", target="en")
    assert len(fake.chats) == 1
    assert "\n\nText: " in user(fake.chats[0])

    long = "\n\n".join(ru_text(i, 60) + "." for i in range(40))
    assert detect_language(long).language.name == "Russian"
    res, fake = await run(long, source="auto", target="en")
    assert len(fake.chats) > 1
    assert all("from Russian to English" in user(c) for c in fake.chats)
    assert res.fallback is None


async def test_unit_without_letters_copied_not_sent() -> None:
    q = long_text(9000) + "\n\n12345 67\n\n" + paragraphs(30, start=100)
    res, fake = await run(q)
    assert len(fake.chats) > 1
    assert "12345 67" not in fake.units
    assert all(any(ch.isalpha() for ch in u) for u in fake.units)
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_join_guard_marks_incomplete(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(runner, "join_segments", lambda parts: "".join(list(parts)[:-1]))
    q = long_text(20000)
    with caplog.at_level(logging.ERROR, logger="ltbridge.split"):
        res, _ = await run(q)
    assert res.fallback == "incomplete"
    assert res.untranslated_chars == len(q)
    assert res.stats.failed_checks.get("join") == 1
    errors = [
        r for r in caplog.records if r.name == "ltbridge.split" and r.levelno == logging.ERROR
    ]
    assert len(errors) == 1
    assert errors[0].getMessage().startswith("translate join check failed (checks=")


async def test_crlf_text_cut_repaired_and_joined_keeps_separators() -> None:
    # Fits: the whole loses its last paragraph and is repaired.
    q = "  " + paragraphs(5, 2, sep="\r\n\r\n") + "\r\n"
    fake = FakeEngine(
        reply=lambda unit, payload: (
            Reply(content=fake_translate(unit.rsplit("\r\n\r\n", 1)[0])) if unit == q else Reply()
        )
    )
    res, fake = await run(q, engine=fake)
    assert len(fake.chats) > 1
    assert res.translated == fake_translate(q)
    assert improve_formatting(q, res.translated).count("\r\n\r\n") == q.count("\r\n\r\n")
    assert res.fallback is None

    # Cut: one unit loses its last paragraph and is repaired.
    q = "  " + paragraphs(70, sep="\r\n\r\n") + "\r\n"
    fake = FakeEngine(
        reply=first_time(
            "P5x ",
            lambda unit: Reply(content=fake_translate(unit.rsplit("\r\n\r\n", 1)[0])),
        )
    )
    res, fake = await run(q, engine=fake)
    assert res.stats.units_cut > 1
    assert res.stats.repairs == 1
    assert res.translated == fake_translate(q)
    assert improve_formatting(q, res.translated).count("\r\n\r\n") == q.count("\r\n\r\n")
    assert res.fallback is None


async def test_mixed_text_dense_run_no_unit_above_tmax() -> None:
    q = long_text(8000) + "\n\n" + "字" * 3000 + "\n\n" + paragraphs(4, start=50)
    res, fake = await run(q)
    assert len(fake.chats) > 1
    assert all(prompt_tokens(c) <= T_MAX for c in fake.chats)
    assert res.translated == fake_translate(q)
    assert res.fallback is None


# --- cycle (b): HTML -------------------------------------------------------------------------


def p_blocks(n: int, start: int = 0) -> str:
    return "\n".join(f"<p>{paragraph(start + i)}</p>" for i in range(n))


async def test_dropped_tags_are_repaired() -> None:
    q = "\n".join(f"<p>Para {i} has <b>bold {i}</b> text here.</p>" for i in range(6))

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit.count("<p>") >= 2:
            return Reply(content=fake_translate(unit.replace("<b>", "")))
        return Reply()

    res, _ = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert opening_tag_counts(res.translated) == opening_tag_counts(q)
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_new_tag_around_cut_fragment_is_repaired() -> None:
    q = p_blocks(30)
    fake = FakeEngine(
        reply=first_time("P3x ", lambda unit: Reply(content=f"<span>{fake_translate(unit)}</span>"))
    )
    res, fake = await run(q, fmt="html", engine=fake)
    assert res.stats.units_cut > 1
    assert res.stats.repairs == 1
    assert res.stats.failed_checks.get("new_tag") == 1
    assert "<span" not in res.translated
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_inline_only_html_no_identical_resend_and_spaces_kept() -> None:
    q = "Hello <b>bold</b> and <i>it</i> here."

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if "<b>" in unit:
            return Reply(content=fake_translate(unit.replace("<b>", "")))
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert sum("<b>" in u for u in fake.units) == 1
    text_system = PromptBuilder().set_format("text").build("x").system
    assert all(system(c) == text_system for c in fake.chats[1:])
    assert all("<" not in u for u in fake.units[1:])
    assert res.translated == fake_translate(q)
    assert " <b>" in res.translated and "</b> " in res.translated
    assert res.fallback is None


def table_rows(n: int, big: dict[int, str] | None = None) -> str:
    rows = []
    for i in range(n):
        if big and i in big:
            rows.append(f"<tr><td>Cell {i} name</td><td>{big[i]}</td><td>Tail {i}</td></tr>")
        else:
            rows.append(f"<tr><td>Cell {i} name</td><td>Value {i} here</td></tr>")
    return "<table>\n" + "\n".join(rows) + "\n</table>"


async def test_table_200_rows_one_oversized_cell_opens_only_that_row() -> None:
    big = " ".join(paragraph(1000 + i) for i in range(30))
    q = table_rows(200, {100: big})
    row = q[q.index("<tr><td>Cell 100 name") :]
    row = row[: row.index("</tr>") + len("</tr>")]
    res, fake = await run(q, fmt="html")
    assert all(prompt_tokens(c) <= T_MAX for c in fake.chats)
    assert all(u.startswith("<tr") or u in row for u in fake.units)
    td_units = [u for u in fake.units if u.startswith("<td")]
    assert td_units and all(u in row for u in td_units)
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_table_piece_losing_a_tag_regroups_rows_before_cells() -> None:
    q = table_rows(200)
    marker = "Cell 50 "

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if marker in unit and unit.count("<tr") >= 2:
            return Reply(content=fake_translate(unit.replace("<td>", "", 1)))
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    failed = next(u for u in fake.units if marker in u)
    repairs = [u for u in fake.units if u != failed and u in failed]
    assert len(repairs) >= 2
    assert all(u.startswith("<tr") and u.endswith("</tr>") for u in repairs)
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_hard_wrapped_run_in_html_joined_lines_passes() -> None:
    q = "<p>line one\nline two\nline three</p>"
    fake = FakeEngine(
        reply=lambda unit, payload: Reply(content=fake_translate(unit.replace("\n", " ")))
    )
    res, fake = await run(q, fmt="html", engine=fake)
    assert len(fake.chats) == 1
    assert res.fallback is None


async def test_unclosed_tag_html_cut_flat_no_oversized_unit() -> None:
    q = "<div>" + "".join(f"<p>{paragraph(i)}" for i in range(40))
    res, fake = await run(q, fmt="html")
    assert len(fake.chats) > 1
    assert all(prompt_tokens(c) <= T_MAX for c in fake.chats)
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_entities_survive_text_run_step() -> None:
    q = "A &amp; B <b>C&lt;D</b>"

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if "<b>" in unit:
            return Reply(content=fake_translate(unit.replace("<b>", "")))
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert "A & B" in fake.units and "C<D" in fake.units
    assert res.translated == q
    assert "&amp;" in res.translated and "&lt;" in res.translated
    assert res.fallback is None


async def test_script_block_never_sent() -> None:
    script = "<script>var a = 1;\n\nif (a < 2) { a = 3; }</script>"
    q = p_blocks(30) + "\n" + script + "\n" + p_blocks(30, start=100)
    res, fake = await run(q, fmt="html")
    assert len(fake.chats) > 1
    assert all("<script" not in user(c) for c in fake.chats)
    assert script in res.translated
    assert res.fallback is None


async def test_repair_html_copies_opaque_spans() -> None:
    script = "<script>var a = 1;</script>"
    q = f"<p>One a</p>\n{script}\n<p>Two</p>\n<!-- c -->\n<p>Three</p>\n<p>Four</p>"

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == q:
            return Reply(content=fake_translate(q.replace("<p>", "", 1)))
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.chats) > 1
    assert all("<script" not in user(c) and "<!--" not in user(c) for c in fake.chats[1:])
    assert script in res.translated and "<!-- c -->" in res.translated
    assert res.fallback is None


async def test_wrapping_div_is_opened() -> None:
    q = "<div>" + p_blocks(30) + "</div>"
    res, fake = await run(q, fmt="html")
    assert len(fake.chats) > 1
    assert all("<div>" not in u for u in fake.units)
    assert res.translated.startswith("<div>")
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_html_without_tags_checked_as_plain_text_with_html_prompt() -> None:
    q = paragraphs(6, 2)
    paras = q.split("\n\n")
    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=drop_last_paragraph_of(q)))
    html_system = PromptBuilder().set_format("html").build("x").system
    assert all(system(c) == html_system for c in fake.chats)
    assert len(fake.chats) > 1
    assert all(set(u.split("\n\n")) <= set(paras) for u in fake.units[1:])
    assert count_paragraphs(res.translated) == 6
    assert res.fallback is None


async def test_html_comment_only_checked_as_plain_text() -> None:
    q = "<!-- c --> Para one is here.\n\nPara two is here."

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == q:
            return Reply(content=fake_translate("<!-- c --> Para one is here."))
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.chats) == 3
    assert all("<!--" not in user(c) for c in fake.chats[1:])
    assert res.translated.startswith("<!-- c -->")
    assert count_paragraphs(res.translated) == 2
    assert res.fallback is None


async def test_html_opaque_spans_split_before_text_cut_and_repair() -> None:
    def spans(paras: int, start: int) -> tuple[str, str]:
        comment = "<!-- " + paragraphs(paras, 1, start=start) + " -->"
        script = "<script>" + "\n\n".join(f"var v{i} = {i};" for i in range(4)) + "</script>"
        return comment, script

    def span_text_sent(units: list[str], start: int, paras: int) -> bool:
        """True when any unit holds text of the comment or of the script."""
        markers = [f"P{start + i}x " for i in range(paras)] + ["var v"]
        return any(m in u for u in units for m in markers)

    # Fits: the whole holds both spans; its repair sends neither.
    comment, script = spans(3, 700)
    q = "\n\n".join(
        [paragraph(1, 2), comment, paragraph(2, 2), script, paragraph(3, 2), paragraph(4, 2)]
    )
    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=drop_last_paragraph_of(q)))
    assert len(fake.chats) > 1
    assert all("<!--" not in user(c) and "<script" not in user(c) for c in fake.chats[1:])
    assert not span_text_sent(fake.units[1:], 700, 3)
    assert comment in res.translated and script in res.translated
    assert res.fallback is None

    # Cut: the comment is longer than a piece, yet no unit holds any of it, and a repaired
    # unit sends neither span.
    comment, script = spans(40, 800)
    q = "\n\n".join(
        [long_text(9000), comment, paragraphs(30, start=100), script, paragraphs(30, start=200)]
    )
    fake = FakeEngine(
        reply=first_time(
            "P101x ", lambda unit: Reply(content=fake_translate(unit.rsplit("\n\n", 1)[0]))
        )
    )
    res, fake = await run(q, fmt="html", engine=fake)
    assert res.stats.repairs == 1
    assert all("<!--" not in user(c) and "<script" not in user(c) for c in fake.chats)
    assert not span_text_sent(fake.units, 800, 40)
    assert comment in res.translated and script in res.translated

    def without_spans(text: str) -> str:
        return text.replace(comment, "").replace(script, "")

    assert without_spans(res.translated) == fake_translate(without_spans(q))
    assert res.fallback is None


# --- cycle (c): helpers, bytes mode, budget, observer ----------------------------------------


async def test_tokenize_down_sizes_by_bytes() -> None:
    q = long_text(6000)
    res, fake = await run(q, engine=FakeEngine(tokenize="error"))
    assert fake.tokenize_calls == 1
    assert len(fake.chats) > 1
    assert all(utf8_len(u) <= BYTE_LIMIT for u in fake.units)
    for chat, u in zip(fake.chats, fake.units, strict=True):
        assert chat["max_tokens"] == unit_cap(byte_count(u), 8192, 3.5, 64)
    assert res.translated == fake_translate(q)
    assert res.fallback is None


async def test_bytes_mode_cyrillic_and_emoji_units_within_byte_limit() -> None:
    rng = random.Random(5)
    marks = ["\U0001f600", "\U0001f680", "❤️", "\U0001f30d"]

    def para() -> str:
        words = [rng.choice(_RU_WORDS + marks) for _ in range(80)]
        return " ".join(words) + "."

    q = "\n\n".join(para() for _ in range(12))
    res, fake = await run(q, engine=FakeEngine(tokenize="404"))
    assert len(fake.chats) > 1
    assert all(utf8_len(u) <= BYTE_LIMIT for u in fake.units)
    assert all(u.encode("utf-8").decode("utf-8") == u for u in fake.units)
    assert res.translated == fake_translate(q)
    assert count_paragraphs(res.translated) == count_paragraphs(q)
    assert res.fallback is None


async def test_tokenize_404_not_called_again_within_60s() -> None:
    fake = FakeEngine(tokenize="404")
    info = make_info(fake)
    q = long_text(6000)
    await run(q, engine=fake, info=info)
    await run(q, engine=fake, info=info)
    assert fake.tokenize_calls == 1


async def test_tokenize_hanging_only_one_request_in_5s_waits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(engine_mod, "HELPER_TIMEOUT_S", 0.2)
    fake = FakeEngine(tokenize="hang")
    info = make_info(fake)
    q = long_text(3000)
    t0 = time.monotonic()
    await run(q, engine=fake, info=info)
    first = time.monotonic() - t0
    t1 = time.monotonic()
    for _ in range(3):
        await run(q, engine=fake, info=info)
    rest = time.monotonic() - t1
    assert first >= 0.15
    assert rest < 0.15
    assert fake.tokenize_calls == 1


async def test_models_hanging_small_request_not_delayed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine_mod, "HELPER_TIMEOUT_S", 0.2)
    clock = Clock()
    fake = FakeEngine()
    info = make_info(fake, clock=clock)
    await run("Hello world.", engine=fake, info=info)
    fake.models = "hang"
    clock.now += 61
    t0 = time.monotonic()
    res, _ = await run("Hello again.", engine=fake, info=info)
    assert time.monotonic() - t0 < 0.5
    assert res.fallback is None
    await asyncio.sleep(0.3)  # the background read times out on its own
    assert fake.models_calls == 2


async def test_output_cap_lowered_near_budget() -> None:
    q = long_text(3000)
    _, fake = await run(q, config=config(llm_max_tokens=16384))
    assert fake.tokenize_calls == 1
    assert fake.chats[0]["max_tokens"] == 8192 - prompt_tokens(fake.chats[0])
    _, fake = await run(q)
    assert "max_tokens" not in fake.chats[0]


async def test_helper_failures_never_fail_a_request() -> None:
    class NoGet(FakeEngine):
        def __getattribute__(self, name: str) -> Any:
            if name == "get":
                raise AttributeError(name)
            return super().__getattribute__(name)

    for fake in (NoGet(), FakeEngine(max_model_len=None)):
        res, fake = await run("Hello world.", engine=fake)
        assert len(fake.chats) == 1
        assert res.fallback is None

    q = long_text(6000)
    res, fake = await run(q, engine=FakeEngine(tokenize="garbage"))
    assert fake.tokenize_calls == 1
    assert res.fallback is None
    assert all(utf8_len(u) <= BYTE_LIMIT for u in fake.units)


async def test_budget_at_or_below_allowance_sends_whole(caplog: pytest.LogCaptureFixture) -> None:
    cfg = config(split_max_tokens=1000)
    q = long_text(10000)
    fake = FakeEngine()
    info = make_info(fake)

    def warnings() -> list[logging.LogRecord]:
        return [
            r for r in caplog.records if r.name == "ltbridge.split" and r.levelno == logging.WARNING
        ]

    with caplog.at_level(logging.WARNING, logger="ltbridge.split"):
        res, fake = await run(q, config=cfg, engine=fake, info=info)
        assert len(fake.chats) == 1
        assert fake.tokenize_calls == 0
        assert res.fallback is None
        assert len(warnings()) == 1
        assert warnings()[0].getMessage() == (
            "split budget too small (t_max=222); texts are sent whole"
        )
        await run(q, config=cfg, engine=fake, info=info)
        assert len(warnings()) == 1

    # Repair still runs, by paragraphs, with no count and no halving.
    paras = q.split("\n\n")
    res, fake = await run(q, config=cfg, engine=FakeEngine(reply=drop_last_paragraph_of(q)))
    assert len(fake.chats) == 5
    assert fake.tokenize_calls == 0
    assert all(set(u.split("\n\n")) <= set(paras) for u in fake.units[1:])
    assert res.translated == fake_translate(q)
    assert res.fallback is None


class Recorder:
    def __init__(self) -> None:
        self.stats: list[TranslateStats] = []

    def on_translate(self, stats: TranslateStats) -> None:
        self.stats.append(stats)


async def _observed(q: str, fake: FakeEngine) -> list[TranslateStats]:
    recorder = Recorder()
    cfg = config()
    llm = LLMClient(url="http://e", model="m", http_client=fake)  # type: ignore[arg-type]
    job = make_job(q=q, fmt="text", source_code="en", target_code="ru", detected=None, config=cfg)
    try:
        await run_translation(job, config=cfg, llm=llm, engine=make_info(fake), observer=recorder)
    except LlmError:
        pass
    return recorder.stats


async def test_observer_receives_stats_once() -> None:
    q = paragraphs(6, 2)
    fake = FakeEngine(reply=drop_last_paragraph_of(q))
    [stats] = await _observed(q, fake)
    assert stats.calls == len(fake.chats) == 5
    assert stats.repairs == 1
    assert stats.filled_units == 0
    assert dict(stats.failed_checks) == {"paragraphs": 1, "lines": 1}
    assert stats.outcome == "ok" and stats.fallback is None
    assert stats.q_chars == len(q)

    fake = FakeEngine(reply=lambda unit, payload: Reply(content="x"))
    [stats] = await _observed(" ".join(["word"] * 80), fake)
    assert stats.calls == 2 and stats.retries == 1
    assert stats.filled_units == 1
    assert dict(stats.failed_checks) == {"short": 2}
    assert stats.outcome == "marked" and stats.fallback == "incomplete"

    fake = FakeEngine(reply=lambda unit, payload: Reply(status=400))
    [stats] = await _observed("Hello world.", fake)
    assert stats.calls == 1
    assert stats.outcome == "raised"


def test_unit_text_reads_the_text_of_an_auto_and_a_named_source() -> None:
    for source in ("auto", "English"):
        prompt = PromptBuilder().set_source_language(source).build("a: b\n\nc")
        payload = {"messages": [{"content": prompt.system}, {"content": prompt.user}]}
        assert unit_text(payload) == "a: b\n\nc"
