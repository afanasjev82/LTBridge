"""Answer checks: does an engine answer look complete for the unit it was sent? (pure)

``check_answer`` runs the seven checks on one unit's answer; ``check_structure`` runs only the
structure and markup checks, for the joined answer of a whole request (the join guard).
"""

from __future__ import annotations

from dataclasses import dataclass

from ltbridge.core import html_tree
from ltbridge.core.segments import PARAGRAPH_BREAK

CHECK_CUT = "cut"
CHECK_EMPTY = "empty"
CHECK_SHORT = "short"
CHECK_PARAGRAPHS = "paragraphs"
CHECK_LINES = "lines"
CHECK_TAGS = "tags"
CHECK_NEW_TAG = "new_tag"
# The join guard's failure name; used only in stats.
CHECK_JOIN = "join"

SHORT_MIN_CHARS = 200
SHORT_RATIO = 0.25
SHORT_RATIO_DENSE = 0.08
DENSE_LANGUAGES = frozenset({"zh", "zt", "ja", "ko"})


@dataclass(frozen=True)
class CheckRules:
    """Which checks apply to a unit.

    ``structure``: paragraphs and lines apply. ``markup``: tags apply (and ``new_tag`` when
    ``cut``). ``cut``: the unit was made by a cut. ``dense``: the short check uses
    ``SHORT_RATIO_DENSE``.
    """

    structure: bool
    markup: bool
    cut: bool
    dense: bool


def _normalise(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def count_paragraphs(text: str) -> int:
    """Non-blank blocks between paragraph breaks, after CRLF and CR become LF."""
    return sum(1 for block in PARAGRAPH_BREAK.split(_normalise(text)) if block.strip())


def count_lines(text: str) -> int:
    """Non-blank lines, after CRLF and CR become LF."""
    return sum(1 for line in _normalise(text).split("\n") if line.strip())


def count_alnum(text: str, markup: bool) -> int:
    """Letters and digits (``str.isalnum``), markup dropped first when ``markup``."""
    if markup:
        text = html_tree.strip_markup(text)
    return sum(1 for ch in text if ch.isalnum())


def _base_code(code: str) -> str:
    return code.replace("_", "-").split("-", 1)[0].lower()


def is_dense_pair(target: str, source: str) -> bool:
    """True when the target language is Chinese, Japanese or Korean and the source is not."""
    return _base_code(target) in DENSE_LANGUAGES and _base_code(source) not in DENSE_LANGUAGES


def check_answer(
    unit: str, answer: str, finish_reason: str | None, rules: CheckRules
) -> tuple[str, ...]:
    """Names of the failed checks, in the order cut, empty, short, paragraphs, lines, tags,
    new_tag; ``()`` when the answer passes."""
    failed: list[str] = []
    if finish_reason is not None and finish_reason != "stop":
        failed.append(CHECK_CUT)
    letters_text = html_tree.strip_markup(unit) if rules.markup else unit
    answer_alnum = count_alnum(answer, rules.markup)
    if answer_alnum == 0 and any(ch.isalpha() for ch in letters_text):
        failed.append(CHECK_EMPTY)
    if len(unit) >= SHORT_MIN_CHARS:
        ratio = SHORT_RATIO_DENSE if rules.dense else SHORT_RATIO
        if answer_alnum < ratio * count_alnum(unit, rules.markup):
            failed.append(CHECK_SHORT)
    failed.extend(check_structure(unit, answer, rules))
    if rules.markup and rules.cut:
        unit_names = html_tree.opening_tag_counts(unit)
        if any(name not in unit_names for name in html_tree.opening_tag_counts(answer)):
            failed.append(CHECK_NEW_TAG)
    return tuple(failed)


def check_structure(source: str, answer: str, rules: CheckRules) -> tuple[str, ...]:
    """Only the paragraphs, lines and tags checks (the join guard)."""
    failed: list[str] = []
    if rules.structure:
        paragraphs = count_paragraphs(source)
        if paragraphs >= 2 and count_paragraphs(answer) < paragraphs:
            failed.append(CHECK_PARAGRAPHS)
        lines = count_lines(source)
        if lines >= 2 and count_lines(answer) < lines:
            failed.append(CHECK_LINES)
    if rules.markup:
        answer_counts = html_tree.opening_tag_counts(answer)
        source_counts = html_tree.opening_tag_counts(source)
        if any(answer_counts[name] < n for name, n in source_counts.items()):
            failed.append(CHECK_TAGS)
    return tuple(failed)
