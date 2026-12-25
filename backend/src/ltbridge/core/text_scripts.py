"""Properties of characters by script: the amount of text, word spaces and sentence marks.

A script is not a language. Each rule here covers all scripts that have the property, and no rule
names a language. Python does not know the script of a character, so the tables come from the
generated module :mod:`._unicode_data`. They follow the Unicode property Script_Extensions, so a
character that some of these scripts share (the long vowel mark of Hiragana and Katakana, the
ideographic full stop) belongs to them. A character that Latin texts use too is in none of these script tables.
"""

from __future__ import annotations

import sys
import unicodedata
from bisect import bisect_right
from collections import Counter

from . import _unicode_data as _data

__all__ = ["SENTENCE_TERMINALS", "is_no_space", "text_amount", "text_size"]

#: Each character with the Unicode property Sentence_Terminal, for example the full stop.
SENTENCE_TERMINALS: frozenset[str] = frozenset(map(chr, _data.SENTENCE_TERMINALS))

# One character of a dense script holds the text of some letters of an alphabet.
_HAN_AMOUNT = 3
_KANA_AMOUNT = 2
_HANGUL_SYLLABLE_AMOUNT = 2
_FIRST_HANGUL_SYLLABLE = "\uac00"
_LAST_HANGUL_SYLLABLE = "\ud7a3"

_ASCII_WITHOUT_AMOUNT = bytes(code for code in range(128) if not chr(code).isalnum())


def _in_ranges(ch: str, ranges: tuple[tuple[int, int], ...]) -> bool:
    """Say if a sorted range table holds the character."""
    code = ord(ch)
    index = bisect_right(ranges, (code, sys.maxunicode))
    return index > 0 and code <= ranges[index - 1][1]


def _char_amount(ch: str) -> int:
    """Give the amount of one character."""
    if _in_ranges(ch, _data.HAN_COUNTED):
        return _HAN_AMOUNT
    if _in_ranges(ch, _data.KANA_COUNTED):
        return _KANA_AMOUNT
    if _FIRST_HANGUL_SYLLABLE <= ch <= _LAST_HANGUL_SYLLABLE:
        return _HANGUL_SYLLABLE_AMOUNT
    return 1 if unicodedata.category(ch)[0] in "LNM" else 0


def text_amount(text: str) -> int:
    """Measure how much text a string holds, comparable between scripts.

    Letters, numbers and combining marks (Unicode categories L, N and M) count. White space,
    punctuation and symbols do not. A character of a dense script counts more than one: Han 3,
    Hiragana and Katakana 2, a Hangul syllable 2. Each other character counts 1, also a single
    jamo of Hangul.

    A long text has few different characters, so the function looks at each of them one time.
    """
    if text.isascii():
        return len(text.encode("ascii").translate(None, _ASCII_WITHOUT_AMOUNT))
    return sum(count * _char_amount(ch) for ch, count in Counter(text).items())


def text_size(text: str) -> int:
    """Measure the length of a string, comparable between scripts.

    Each character counts one, as in ``len``, also white space and punctuation. A character of a
    dense script counts its amount (:func:`text_amount`).
    """
    if text.isascii():
        return len(text)
    return sum(count * max(1, _char_amount(ch)) for ch, count in Counter(text).items())


def is_no_space(ch: str) -> bool:
    """Say if one character belongs to a script that puts no space between two words.

    The scripts are Han, Hiragana, Katakana, Bopomofo, Yi, Thai, Lao, Khmer, Myanmar and Tibetan:
    those of the languages that LTBridge offers and their near relatives, not all such scripts.
    The marks that they share belong to them too, for example the ideographic full stop and the
    corner brackets. A mark that Unicode gives to no script, for example the fullwidth question
    mark, does not.
    """
    return _in_ranges(ch, _data.NO_SPACE_SCRIPTS)
