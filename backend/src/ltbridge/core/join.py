"""The space between the answers of two parts of a cut text (pure).

Some scripts put no space between two sentences, so a cut can fall between two characters that
stand together. An answer in a script with spaces needs a space there: the answers ``Hello.`` and
``Goodbye.`` must not give ``Hello.Goodbye.``. :func:`space_between` has the rule for one border,
and :func:`with_spaces` uses it for all parts of a result.

The page joins its pieces itself and has the same rule. The examples for both are in
``tests/fixtures/join_space_examples.json``.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from .text_scripts import SENTENCE_TERMINALS, is_no_space

__all__ = ["Part", "space_between", "with_spaces"]

#: The categories of punctuation after which a space can stand: a closing bracket or quote and
#: the marks without a direction. An opening bracket or quote, a dash and ``_`` are not here.
_CLOSING = frozenset({"Pe", "Pf", "Po"})
#: The categories of punctuation before which a space can stand: an opening bracket or quote.
_OPENING = frozenset({"Ps", "Pi"})


def _last_char(text: str) -> str:
    """The last character that is no combining mark (a mark belongs to its letter), or ``""``."""
    return next((ch for ch in reversed(text) if unicodedata.category(ch)[0] != "M"), "")


def _stands_without_space(ch: str) -> bool:
    """True when the source can put no space beside ``ch``, although a sentence or a word ends."""
    return is_no_space(ch) or (ch in SENTENCE_TERMINALS and not ch.isascii())


def space_between(source_left: str, source_right: str, left: str, right: str) -> bool:
    """True when one space goes between ``left`` and ``right``, the answers to two parts that
    stood together in the source.

    All of these hold:

    - There is no white space at the border of the source, and one character there is of a script
      without word spaces (:func:`~.text_scripts.is_no_space`) or is a sentence mark outside
      ASCII.
    - ``left`` ends with a letter, a digit, or a mark that is no opening bracket or quote, no
      dash and no low line. ``right`` starts with a letter, a digit, or an opening bracket or
      quote. They are not two digits.
    - The two characters are not of a script without word spaces.

    Two parts that both keep their source text get no space: their text does not change.
    """
    before, after = _last_char(source_left), source_right[:1]
    end, start = _last_char(left), right[:1]
    if not (before and after and end and start):
        return False
    if (left, right) == (source_left, source_right):
        return False
    if before.isspace() or after.isspace():
        return False
    if not (_stands_without_space(before) or _stands_without_space(after)):
        return False
    end_kind, start_kind = unicodedata.category(end), unicodedata.category(start)
    if not (end_kind[0] in "LN" or end_kind in _CLOSING):
        return False
    if not (start_kind[0] in "LN" or start_kind in _OPENING):
        return False
    if end_kind[0] == start_kind[0] == "N":
        return False
    return not (is_no_space(end) or is_no_space(start))


@dataclass(frozen=True)
class Part:
    """The result of one sent part of the text: ``text`` stands in the place of ``source``."""

    source: str
    text: str


def with_spaces[T](parts: Sequence[str | Part | T]) -> list[str | T]:
    """The texts of ``parts`` in their order, with one space at the end of each part that needs
    one before the next part (:func:`space_between`).

    An object that is no :class:`Part`, for example a copied tag, stays as it is. The rule does
    not apply to the parts on its two sides, because they are no neighbours.
    """
    out: list[str | T] = []
    left: Part | None = None
    for part in parts:
        if not isinstance(part, Part):
            out.append(part)
            left = None
            continue
        if left is not None and space_between(left.source, part.source, left.text, part.text):
            out[-1] = left.text + " "
        out.append(part.text)
        left = part
    return out
