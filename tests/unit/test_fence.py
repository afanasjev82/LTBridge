"""Tests for ``ltbridge.core.fence``: a Markdown code fence that an engine put around an answer.

Texts are written or generated here; none is client text. ``B`` is a fence of three backticks.
"""

from __future__ import annotations

import random
import re
import time

import pytest
from ltbridge.core.fence import drop_fence, has_fence

B = "`" * 3
SOURCE = "Red lamp"
HTML_SOURCE = "<p>Red lamp</p>"
TEXT = "Raudona lempa"
HTML_TEXT = "<p>Raudona lempa</p>"
LINE_BREAKS = ["\n", "\r\n", "\r"]


# --- has_fence --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [B, "`" * 4, "`" * 50, f"a{B}b", f"{B}html\ntext\n{B}", f"text\n{B}", f"`` {B}", f"灯{B}"],
)
def test_three_or_more_backticks_in_a_run_are_a_fence(text: str) -> None:
    assert has_fence(text)


@pytest.mark.parametrize(
    "text",
    ["", "text", "`", "``", "`code`", "``code``", "`` `", "`\n`\n`", "~~~\ntext\n~~~", "'''"],
)
def test_fewer_backticks_or_another_character_are_no_fence(text: str) -> None:
    assert not has_fence(text)


# --- a closing fence only ---------------------------------------------------------------------


@pytest.mark.parametrize("br", LINE_BREAKS)
def test_a_closing_fence_on_the_last_line_goes(br: str) -> None:
    assert drop_fence(SOURCE, f"{TEXT}{br}{B}") == TEXT
    assert drop_fence(SOURCE, f"{TEXT}{br}{br}{B}{br}{br}") == TEXT


def test_a_closing_fence_directly_after_the_text_goes() -> None:
    assert drop_fence(SOURCE, f"{TEXT}{B}") == TEXT
    assert drop_fence(HTML_SOURCE, f"{HTML_TEXT}{B}") == HTML_TEXT
    assert drop_fence(SOURCE, f"{TEXT} {B}\n") == TEXT


def test_a_closing_fence_alone_leaves_the_start_of_the_answer() -> None:
    assert drop_fence(SOURCE, f"  {TEXT}\n{B}") == f"  {TEXT}"


# --- an opening line --------------------------------------------------------------------------


@pytest.mark.parametrize("br", LINE_BREAKS)
@pytest.mark.parametrize(
    "word", ["", "html", "php", "lithuanian", "c++", "C#", "x-y_z.1", "b2", "a" * 20]
)
def test_an_opening_line_and_a_closing_line_go(br: str, word: str) -> None:
    assert drop_fence(HTML_SOURCE, f"{B}{word}{br}{HTML_TEXT}{br}{B}") == HTML_TEXT
    assert drop_fence(SOURCE, f"{B}{word}{br}{TEXT}{br}{B}{br}") == TEXT


@pytest.mark.parametrize("br", LINE_BREAKS)
def test_an_opening_line_without_a_closing_fence_goes(br: str) -> None:
    assert drop_fence(SOURCE, f"{B}{br}{TEXT}") == TEXT
    assert drop_fence(HTML_SOURCE, f"{B}html{br}{HTML_TEXT}") == HTML_TEXT


def test_an_opening_line_alone_leaves_the_end_of_the_answer() -> None:
    assert drop_fence(SOURCE, f"{B}\n{TEXT}\n") == f"{TEXT}\n"


def test_an_opening_line_and_a_closing_fence_after_the_text_go() -> None:
    assert drop_fence(SOURCE, f"{B}\n{TEXT}{B}") == TEXT


def test_white_space_outside_and_beside_the_fences_goes() -> None:
    answer = f" \r\n\t{B} html \t\r\n \r\n\r\n  {TEXT} \r\n\r\n\t {B} \r\n\r\n"
    assert drop_fence(SOURCE, answer) == TEXT


def test_lines_and_indentation_inside_the_text_stay() -> None:
    source = "Red lamp\n\n  - small\n  - big"
    text = "Raudona lempa\r\n\r\n  - maza\n\t- didele"
    assert drop_fence(source, f"{B}text\n{text}\n{B}") == text


@pytest.mark.parametrize(("first", "last"), [(3, 3), (4, 4), (3, 5), (5, 3), (40, 7)])
def test_the_two_fences_can_be_of_any_length(first: int, last: int) -> None:
    answer = f"{'`' * first}html\n{HTML_TEXT}\n{'`' * last}"
    assert drop_fence(HTML_SOURCE, answer) == HTML_TEXT
    assert drop_fence(SOURCE, f"{TEXT}{'`' * last}") == TEXT


@pytest.mark.parametrize("text", ["红色的灯", "赤いランプ", "โคมไฟสีแดง", "مصباح أحمر", "लाल दीपक"])
def test_a_text_in_any_script(text: str) -> None:
    assert drop_fence(SOURCE, f"{B}\n{text}\n{B}") == text
    assert drop_fence(SOURCE, f"{text}{B}") == text
    # Only ASCII characters make an info word, so this first line can be the translation.
    assert drop_fence(SOURCE, f"{B}{text}\n{B}") == f"{B}{text}\n{B}"
    assert drop_fence(SOURCE, f"{B}{text}\n{text}\n{B}") == f"{B}{text}\n{text}\n{B}"


def test_inline_code_in_the_text_stays() -> None:
    source = "Use the `rm` command"
    text = "Naudokite komanda `rm`"
    assert drop_fence(source, f"{B}\n{text}\n{B}") == text
    assert drop_fence(source, f"{text}\n{B}") == text
    assert drop_fence(source, f"{text} {B}") == text
    assert drop_fence(source, f"{B}\n`rm` komanda\n{B}") == "`rm` komanda"
    assert drop_fence(source, f"{B}\n{text}") == text


# --- no change: a fence is left ---------------------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        f"Here is the translation:\n{B}html\n{TEXT}\n{B}",
        f"{B}\n{TEXT}\n{B}\nThis is the translation.",
        f"{TEXT}\n{B}\n{TEXT}\n{B}",
        f"{B}\n{TEXT}\n{B}\n{B}\n{TEXT}\n{B}",
        f"{B}\nRaudona\n{B}\nlempa\n{B}",
        f"Raudona {B} lempa",
        f"{B}{TEXT}{B}",
        f"{B}{TEXT}",
        f"{B}{TEXT}\n{B}",
        f"{B}html {TEXT}\n{B}",
        f"{B}{HTML_TEXT}\n{B}",
        f"{TEXT}\n{B}html",
        f"<p>{B}</p>\n<p>{TEXT}</p>",
        f"{HTML_TEXT[:-4]}\n{B}</p>",
        f"{B}\n{B}\n{TEXT}",
        f"{B}{'a' * 21}\n{TEXT}\n{B}",
        # An info word starts with a letter: a number on that line can be a part of the text.
        f"{B}2026\n{TEXT}\n{B}",
        f"{B}5\n{TEXT}",
        f"{B} 3.5 \r\n{TEXT}\r\n{B}",
        f"{B}1a\n{TEXT}\n{B}",
        f"{B}-html\n{TEXT}\n{B}",
        f"{B}.\n{TEXT}\n{B}",
        f"{B}\x0b{TEXT}\n{B}",
        f"{B}\u2028{TEXT}\n{B}",
        f"  {TEXT}\n{B}\n.\n ",
    ],
)
def test_an_answer_with_a_fence_left_stays_as_it_came(answer: str) -> None:
    assert drop_fence(SOURCE, answer) == answer
    assert drop_fence(HTML_SOURCE, answer) == answer


def test_a_label_after_the_block_must_go_first() -> None:
    block = f"{B}lithuanian\n{TEXT}\n{B}\n\n"
    assert drop_fence(SOURCE, f"{block}Lithuanian:\n") == f"{block}Lithuanian:\n"
    assert drop_fence(SOURCE, block) == TEXT


# --- no change: the text would be lost --------------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [B, f"{B}\n{B}", f"\n{B}\n\n{B}\n", f"{B}lempa\n{B}", f"{B}lempa\n", f"{B}\n...\n{B}", f"_{B}"],
)
def test_an_answer_without_a_letter_or_digit_left_stays_as_it_came(answer: str) -> None:
    assert drop_fence(SOURCE, answer) == answer
    assert drop_fence("5", answer) == answer
    assert drop_fence("灯", answer) == answer


def test_a_source_without_a_letter_or_digit_needs_none_in_the_answer() -> None:
    assert drop_fence("---", f"{B}\n---\n{B}") == "---"
    assert drop_fence("_", f"_{B}") == "_"


def test_a_digit_is_enough() -> None:
    assert drop_fence("5", f"{B}\n5\n{B}") == "5"
    assert drop_fence("Five", f"{B}\n٥\n{B}") == "٥"


@pytest.mark.parametrize(
    ("source", "answer"),
    [
        ("Use `rm`", f"Naudokite `rm`{B}"),
        ("Use rm", f"Naudokite `rm`{B}"),
        ("Press `", f"Paspauskite `{B}"),
        ("Use ``rm``", f"{B}\nNaudokite ``rm``{B}"),
        ("`", f"`{B}"),
    ],
)
def test_a_fence_joined_to_a_backtick_of_the_text_stays(source: str, answer: str) -> None:
    # One run of backticks holds the end of the text and the fence.
    assert drop_fence(source, answer) == answer


@pytest.mark.parametrize("br", LINE_BREAKS)
def test_a_longer_fence_on_its_own_line_goes_from_a_text_with_inline_code(br: str) -> None:
    text = "Naudokite `rm`"
    assert drop_fence("Use `rm`", f"`{B}{br}{text}{br} `{B}{br}") == text


# --- no change: no rule applies ---------------------------------------------------------------


@pytest.mark.parametrize("source", [f"{B}\nRed lamp\n{B}", f"Red {B} lamp", f"Red lamp{B}`"])
def test_a_source_with_its_own_fence_turns_the_rule_off(source: str) -> None:
    for answer in (f"{B}\n{TEXT}\n{B}", f"{TEXT}\n{B}", f"{B}html\n{TEXT}", TEXT):
        assert drop_fence(source, answer) == answer


@pytest.mark.parametrize(
    "answer",
    ["", " \n", TEXT, f" {TEXT}\n", "`code`", "``\ncode\n``", "`\n", f"~~~\n{TEXT}\n~~~"],
)
def test_an_answer_without_a_fence_stays_as_it_came(answer: str) -> None:
    assert drop_fence(SOURCE, answer) == answer


# --- known limit ------------------------------------------------------------------------------


def test_known_limit_one_ascii_word_on_the_opening_line_is_an_info_word() -> None:
    # The first word of the translation can stand there; nothing tells it from an info word.
    assert drop_fence("Red\nlamp", f"{B}Raudona\nlempa\n{B}") == "lempa"


# --- properties -------------------------------------------------------------------------------

_HEAD = re.compile(r"\s*`{3,}[ \t]*(?:[A-Za-z][A-Za-z0-9+#._-]{0,19})?[ \t]*(?:\r\n|\r|\n)\s*")
_TAIL = re.compile(r"\s*`{3,}\s*")
_PIECES = [
    *(B, B, B, "`" * 4, "`", "``", " ", "\t", "\n", "\n", "\r\n", "\r", "\u00a0", "\u2028"),
    *("html", "php", "lempa", "Raudona", "5", "-", "_", ".", "<p>", "</p>", "灯", "ไฟ", "~~~"),
    "\ud800",
]


def _removed_only_the_wrapper(answer: str, result: str) -> bool:
    """``answer`` is an opening line or nothing, ``result``, a closing fence or nothing."""
    at = answer.find(result)
    while at >= 0:
        head, tail = answer[:at], answer[at + len(result) :]
        if (not head or _HEAD.fullmatch(head)) and (not tail or _TAIL.fullmatch(tail)):
            return True
        at = answer.find(result, at + 1)
    return False


def test_property_only_the_wrapper_is_removed_and_every_other_character_stays() -> None:
    rng = random.Random(7)
    changed = 0
    for _ in range(40_000):
        answer = "".join(rng.choices(_PIECES, k=rng.randint(0, 9)))
        source = rng.choice([SOURCE, "5", "...", "", "`a`", f"{B}\na"])
        result = drop_fence(source, answer)
        if result == answer:
            continue
        changed += 1
        assert not has_fence(source)
        assert not has_fence(result), (source, answer)
        assert _removed_only_the_wrapper(answer, result), (source, answer, result)
        assert any(map(str.isalnum, result)) or not any(map(str.isalnum, source))
        assert drop_fence(source, result) == result
    assert changed > 2_000


def test_property_a_wrapped_text_comes_back() -> None:
    rng = random.Random(8)
    words = ["Raudona", "lempa", "5", "<b>", "</b>", "`x`", "灯", "-", "\n", "\r\n\r\n", "  ", "\t"]
    for _ in range(5_000):
        text = ("a" + "".join(rng.choices(words, k=rng.randint(0, 8)))).strip()
        br = rng.choice(LINE_BREAKS)
        opening = rng.choice(["", f"{B}{br}", f"{B}html{br}{br}", f"{br}`{B} php {br} "])
        closing = rng.choice([f"{br}{B}", f"{br}{br} `{B}{br}", f" {B} "])
        assert drop_fence(SOURCE, f"{opening}{text}{closing}") == text


# --- time -------------------------------------------------------------------------------------

_LONG = 5_000_000


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(" " * 1_000_000, id="spaces"),
        pytest.param("`" * 1_000_000, id="backticks"),
        pytest.param("\n" * 1_000_000, id="line breaks"),
        pytest.param("\r\n" * 1_000_000, id="CRLF"),
        pytest.param(" " * _LONG + B, id="spaces before a fence"),
        pytest.param(B + " " * _LONG, id="spaces after a fence"),
        pytest.param(B + " " * _LONG + "a" + " " * _LONG + "b", id="spaces around a word"),
        pytest.param(B + "\n" * _LONG + B, id="line breaks between two fences"),
        pytest.param(B + "a" * _LONG, id="a long word"),
        pytest.param("`` " * (_LONG // 3) + B, id="pairs of backticks"),
        pytest.param(f"{B}\n" * (_LONG // 4), id="many fences"),
        pytest.param(f"{B}\n" + "." * _LONG + f"\n{B}", id="no letter"),
        pytest.param(f"{B}html\n" + "lempa " * (_LONG // 6) + f"\n{B}", id="a long text"),
    ],
)
def test_time_is_linear(answer: str) -> None:
    start = time.process_time()
    drop_fence(SOURCE, answer)
    drop_fence("." * _LONG, answer)
    has_fence(answer)
    assert time.process_time() - start < 1.0
