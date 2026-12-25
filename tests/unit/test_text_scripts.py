"""Tests for the script properties of characters (``ltbridge.core.text_scripts``).

All texts are made up: single words, letters of one script or random characters.
"""

from __future__ import annotations

import itertools
import random
import re
import unicodedata
from pathlib import Path

import pytest
from ltbridge.core import _unicode_data as data
from ltbridge.core.text_scripts import (
    SENTENCE_TERMINALS,
    is_no_space,
    text_amount,
    text_size,
)

_TABLES = {
    "NO_SPACE_SCRIPTS": data.NO_SPACE_SCRIPTS,
    "HAN_COUNTED": data.HAN_COUNTED,
    "KANA_COUNTED": data.KANA_COUNTED,
}


def _codes(ranges: tuple[tuple[int, int], ...]) -> set[int]:
    return {code for first, last in ranges for code in range(first, last + 1)}


# --- text_amount: the weight of each script class ---


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("", 0),
        ("water", 5),
        ("Wasserfläche", 12),
        ("вода", 4),
        ("νερό", 4),
        ("ماء", 3),
        ("מים", 3),
        ("水", 3),
        ("净水器", 9),
        ("\U00020000\U00031350", 6),  # Han above U+FFFF
        ("々", 3),  # the repeat mark is Han
        ("みず", 4),
        ("ミズ", 4),
        ("ﾐｽ", 4),  # halfwidth Katakana
        ("カーテン", 8),  # Hiragana and Katakana share the mark of a long vowel
        ("ﾄﾞｱ", 6),  # and the marks of a voiced sound
        ("か\u3099", 4),
        ("〆", 3),
        ("ㄅㄆ", 2),  # Bopomofo has no word spaces, but it is not dense
        ("물병", 4),
        ("\uac00\ud7a3", 4),  # the first and the last Hangul syllable
        ("\u1106\u116e\u11af", 3),  # conjoining jamo: one syllable, three letters
        ("น้ำ", 3),  # Thai: a consonant, a tone mark, a vowel
        ("ນ້ຳ", 3),
        ("水 water, みず!", 12),
    ],
)
def test_text_amount_of_each_script_class(text: str, amount: int) -> None:
    assert text_amount(text) == amount


def test_combining_marks_count() -> None:
    # Two consonants, a vowel sign and a virama: Hindi writes most vowels as marks.
    assert text_amount("\u0915\u093f\u0924\u094d") == 4
    assert text_amount("e\u0301") == 2
    # Katakana and Latin texts share these two marks. They count as marks of Latin.
    assert text_amount("a\u0323o\u0305") == 4


@pytest.mark.parametrize(
    ("text", "amount"),
    [("2026", 4), ("٤٢", 2), ("४२", 2), ("x²", 2), ("½", 1), ("Ⅻ", 1), ("〇", 3)],
)
def test_digits_and_numbers_count(text: str, amount: int) -> None:
    assert text_amount(text) == amount


@pytest.mark.parametrize(
    "text",
    [
        " \t\r\n\x00\x7f",
        "\u00a0\u2009\u3000\u200b\ufeff",
        "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~",
        "。、「」！？：；・〜",
        "«»„“”…–—",
        "€№°×±",
        "\U0001f600\u2764\ufffd",
        "\u2e80",  # a Han radical is a symbol, not a letter
        "\ud800",  # a lone surrogate
    ],
    ids=ascii,
)
def test_punctuation_white_space_and_symbols_count_zero(text: str) -> None:
    assert text_amount(text) == 0


def _slow_amount(text: str) -> int:
    """The rule in its simplest form. It reads the script from the Unicode name."""
    amount = 0
    for ch in text:
        if unicodedata.category(ch)[0] not in "LNM":
            continue
        name = unicodedata.name(ch)
        if name.startswith("CJK UNIFIED IDEOGRAPH"):
            amount += 3
        elif name.startswith(("HIRAGANA LETTER", "KATAKANA LETTER", "HANGUL SYLLABLE")):
            amount += 2
        else:
            amount += 1
    return amount


_POOLS = [
    (0x0020, 0x007E),  # ASCII
    (0x00A1, 0x024F),  # Latin with accents
    (0x0400, 0x04FF),  # Cyrillic
    (0x0621, 0x0669),  # Arabic letters, marks and digits
    (0x0904, 0x0970),  # Devanagari letters, marks and digits
    (0x0E01, 0x0E3A),  # Thai
    (0x1100, 0x11FF),  # conjoining jamo
    (0x2010, 0x2027),  # punctuation
    (0x3041, 0x3096),  # Hiragana
    (0x30A1, 0x30FA),  # Katakana
    (0x4E00, 0x9FFF),  # Han
    (0xAC00, 0xD7A3),  # Hangul syllables
    (0x1F600, 0x1F64F),  # emoji
    (0x20000, 0x2A6DF),  # Han above U+FFFF
]


@pytest.mark.parametrize("seed", range(20))
def test_text_amount_equals_the_slow_rule_on_random_mixed_text(seed: int) -> None:
    rng = random.Random(seed)
    text = "".join(chr(rng.randint(*rng.choice(_POOLS))) for _ in range(3000))
    assert text_amount(text) == _slow_amount(text)


@pytest.mark.parametrize("seed", range(5))
def test_the_ascii_path_equals_the_slow_rule(seed: int) -> None:
    rng = random.Random(seed)
    text = "".join(chr(rng.randrange(128)) for _ in range(3000))
    assert text_amount(text) == _slow_amount(text)
    # One character outside ASCII takes the other path.
    assert text_amount(text + "é") == text_amount(text) + 1


# --- text_size ---


@pytest.mark.parametrize(
    ("text", "size"),
    [
        ("", 0),
        ("a b, 5\n", 7),
        ("é ü.", 4),
        ("水 b。", 6),
        ("みず", 4),
        ("물", 2),
        ("\u0e19\u0e49\u0e33", 3),
        ("e\u0301", 2),
        ("\ud800", 1),
    ],
)
def test_text_size_is_the_length_plus_the_extra_of_the_dense_characters(
    text: str, size: int
) -> None:
    assert text_size(text) == size


@pytest.mark.parametrize("seed", range(5))
def test_text_size_and_text_amount_give_a_dense_character_the_same_extra(seed: int) -> None:
    rng = random.Random(seed)
    text = "".join(chr(rng.randint(*rng.choice(_POOLS))) for _ in range(3000))
    counted = sum(1 for ch in text if unicodedata.category(ch)[0] in "LNM")
    assert text_size(text) - len(text) == text_amount(text) - counted


# --- is_no_space ---


def _code_id(ch: str) -> str:
    return f"U+{ord(ch):04X}"


@pytest.mark.parametrize(
    "ch",
    ["水", "\U00020000", "み", "ミ", "ﾐ", "ㄅ", "\ua000", "ก", "ກ", "ក", "က", "\u0f40"],
    ids=_code_id,
)
def test_is_no_space_for_each_script_without_word_spaces(ch: str) -> None:
    assert is_no_space(ch) is True


@pytest.mark.parametrize("ch", "ーｰ゛。、「」『』【】《》〈〉・｡､〆〜", ids=_code_id)
def test_is_no_space_for_characters_that_these_scripts_share(ch: str) -> None:
    assert is_no_space(ch) is True


@pytest.mark.parametrize(
    "ch",
    ["a", "é", "я", "ω", "ա", "ا", "א", "क", "물", "\u1106", "7", " ", ".", "।", "“", "\ud800"],
    ids=_code_id,
)
def test_is_no_space_is_false_for_other_scripts_digits_and_punctuation(ch: str) -> None:
    assert is_no_space(ch) is False


@pytest.mark.parametrize(
    "ch", ["\u0303", "\u0305", "\u0323", "\u0331", "\u00b7", "\u02bc", "\u02c7"], ids=_code_id
)
def test_is_no_space_is_false_for_characters_that_latin_texts_use_too(ch: str) -> None:
    # Unicode names Thai, Katakana, Han or Bopomofo as a script of each of them, and Latin too.
    assert is_no_space(ch) is False


def test_is_no_space_knows_both_ends_of_each_range() -> None:
    for first, last in data.NO_SPACE_SCRIPTS:
        assert is_no_space(chr(first)) and is_no_space(chr(last))
        assert not is_no_space(chr(first - 1)) and not is_no_space(chr(last + 1))
    assert not is_no_space(chr(0)) and not is_no_space(chr(0x10FFFF))


# --- the generated table ---


@pytest.mark.parametrize("name", _TABLES)
def test_generated_ranges_are_sorted_and_do_not_overlap(name: str) -> None:
    ranges = _TABLES[name]
    assert ranges
    assert all(0 <= first <= last <= 0x10FFFF for first, last in ranges)
    # There is a gap between two ranges: two ranges that touch are one range.
    assert all(left[1] + 1 < right[0] for left, right in itertools.pairwise(ranges))


@pytest.mark.parametrize("name", _TABLES)
def test_no_generated_range_holds_an_ascii_character(name: str) -> None:
    assert min(first for first, _ in _TABLES[name]) > 0x7F


def test_generated_ranges_agree_with_each_other_and_with_python() -> None:
    han, kana = _codes(data.HAN_COUNTED), _codes(data.KANA_COUNTED)
    assert han < _codes(data.NO_SPACE_SCRIPTS)
    assert kana < _codes(data.NO_SPACE_SCRIPTS)
    assert not han & kana
    # The table can hold characters that the Unicode data of this Python does not know ("Cn").
    categories = {unicodedata.category(chr(code)) for code in han | kana} - {"Cn"}
    assert {category[0] for category in categories} <= {"L", "N", "M"}


def test_generated_sentence_terminals_are_sorted_without_a_double() -> None:
    codes = data.SENTENCE_TERMINALS
    assert list(codes) == sorted(set(codes))
    assert frozenset(map(chr, codes)) == SENTENCE_TERMINALS


def test_generated_file_names_its_version_and_has_only_ascii_text() -> None:
    assert re.fullmatch(r"\d+\.\d+", data.UNICODE_VERSION)
    text = Path(data.__file__).read_text(encoding="utf-8")
    assert text.isascii()
    assert "DO NOT EDIT" in text
    assert "node scripts/gen_unicode_data.mjs" in text


# --- SENTENCE_TERMINALS ---


@pytest.mark.parametrize(
    "code",
    [0x21, 0x2E, 0x3F, 0x0589, 0x061F, 0x06D4, 0x0964, 0x1362, 0x3002, 0xFF01, 0xFF0E, 0xFF61],
    ids=lambda code: f"U+{code:04X}",
)
def test_known_sentence_terminals(code: int) -> None:
    assert chr(code) in SENTENCE_TERMINALS


def test_other_characters_are_no_sentence_terminals() -> None:
    assert isinstance(SENTENCE_TERMINALS, frozenset)
    assert not SENTENCE_TERMINALS & set(",:;-…、，：；·\"'()„“”«» \n")
    assert not any(ch.isalnum() for ch in SENTENCE_TERMINALS)
