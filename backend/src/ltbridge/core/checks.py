"""Answer checks: does an engine answer look complete for the unit it was sent? (pure)

``check_answer`` runs the seven checks on one unit's answer; ``check_structure`` runs only the
structure and markup checks, for the joined answer of a whole request (the join guard), and
``hidden_at_join`` asks whether joining the parts hid text in markup.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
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
# The join guard's name for text the join hid (see ``hidden_at_join``); used only in the log.
CHECK_HIDDEN = "hidden"

SHORT_MIN_CHARS = 200
#: The short check's ratios, in percent: compared in integers, so the boundary does not depend
#: on float rounding.
SHORT_PERCENT = 25
SHORT_PERCENT_DENSE = 8
SHORT_RATIO = SHORT_PERCENT / 100
SHORT_RATIO_DENSE = SHORT_PERCENT_DENSE / 100
DENSE_LANGUAGES = frozenset({"zh", "zt", "ja", "ko"})


@dataclass(frozen=True)
class CheckRules:
    """Which checks apply to a unit.

    ``structure``: paragraphs and lines apply. ``markup``: tags apply (and ``new_tag`` when
    ``cut``). ``cut``: the unit was made by a cut. ``dense``: the short check uses
    ``SHORT_RATIO_DENSE``. ``html``: the request's format is ``html`` and the unit is not a
    :data:`~ltbridge.core.segments.KIND_RUN` text run (a run's answer is escaped, so it cannot
    make markup): opaque spans are kept (:func:`opaque_kept`), no stray markup may be added
    even where ``markup`` is False, the empty and short checks count visible text only, and a
    unit's answer may not end in a ``<`` its unit does not end in.
    """

    structure: bool
    markup: bool
    cut: bool
    dense: bool
    html: bool = False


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
    new_tag; ``()`` when the answer passes.

    With ``markup`` or ``html`` the empty and short checks count the text outside markup only,
    so text an answer moved into a comment or a script counts as missing. With ``html`` the
    tags check also fails an answer that ends in ``<`` (trailing whitespace aside) when the unit
    does not: that ``<`` could open markup with the text of the next part once the parts are
    joined (``5 <`` then ``!-- ...``). Only units are held to this; a ``<`` at the very end of a
    whole result hides nothing, and a ``<`` that pairs at a part boundary is caught after the
    join by :func:`hidden_at_join`."""
    failed: list[str] = []
    if finish_reason is not None and finish_reason != "stop":
        failed.append(CHECK_CUT)
    strip = rules.markup or rules.html
    unit_text = html_tree.strip_markup(unit) if strip else unit
    answer_text = html_tree.strip_markup(answer) if strip else answer
    answer_alnum = sum(1 for ch in answer_text if ch.isalnum())
    # Empty: no letter or digit came back for a unit that has one, or nothing at all came
    # back for a unit that holds any text (digits or punctuation only included).
    if (answer_alnum == 0 and any(ch.isalnum() for ch in unit_text)) or (
        not answer_text.strip() and unit_text.strip()
    ):
        failed.append(CHECK_EMPTY)
    if len(unit) >= SHORT_MIN_CHARS:
        percent = SHORT_PERCENT_DENSE if rules.dense else SHORT_PERCENT
        if answer_alnum * 100 < percent * count_alnum(unit, strip):
            failed.append(CHECK_SHORT)
    failed.extend(check_structure(unit, answer, rules))
    if (
        rules.html
        and CHECK_TAGS not in failed
        and answer.rstrip().endswith("<")
        and not unit.rstrip().endswith("<")
    ):
        failed.append(CHECK_TAGS)
    if rules.markup and rules.cut:
        # Start tags only: the pseudo-names of opaque spans never raise new_tag.
        unit_names = html_tree.opening_tag_counts(unit, opaque=False)
        answer_names = html_tree.opening_tag_counts(answer, opaque=False)
        if any(name not in unit_names for name in answer_names):
            failed.append(CHECK_NEW_TAG)
    return tuple(failed)


def check_structure(source: str, answer: str, rules: CheckRules) -> tuple[str, ...]:
    """Only the paragraphs, lines and tags checks (the join guard).

    With ``markup`` the tags check counts script and style elements, comments, doctypes and
    CDATA sections as well as start tags (see
    :func:`~ltbridge.core.html_tree.opening_tag_counts`). With ``markup`` or ``html`` it also
    fails when the answer holds more unterminated markup than the source
    (:func:`~ltbridge.core.html_tree.stray_markup_count`): a stray ``<!--`` or ``<script>``
    could pair with markup copied after it in the joined text and hide what lies between.
    With ``html`` it fails when the answer does not keep the source's opaque spans
    (:func:`opaque_kept`): the engine may rewrite the inside of one (translate a comment or a
    string in a script), but may not add one, drop one, or let one swallow another, because a
    span that swallows another opener can hold text the engine wrote, hidden from the reader
    (``<!-- translation <!-- copied -->`` is one comment).
    """
    failed: list[str] = []
    if rules.structure:
        paragraphs = count_paragraphs(source)
        if paragraphs >= 2 and count_paragraphs(answer) < paragraphs:
            failed.append(CHECK_PARAGRAPHS)
        lines = count_lines(source)
        if lines >= 2 and count_lines(answer) < lines:
            failed.append(CHECK_LINES)
    tags = False
    if rules.markup:
        answer_counts = html_tree.opening_tag_counts(answer)
        source_counts = html_tree.opening_tag_counts(source)
        tags = any(answer_counts[name] < n for name, n in source_counts.items())
    if (rules.markup or rules.html) and not tags:
        tags = html_tree.stray_markup_count(answer) > html_tree.stray_markup_count(source)
    if rules.html and not tags:
        tags = not opaque_kept(source, answer)
    if tags:
        failed.append(CHECK_TAGS)
    return tuple(failed)


#: The opener of each opaque kind the engine may rewrite; a rewritten span may not hold a
#: second one. Kinds not listed (``!doctype`` and ``""``, other ``<!...>`` / ``<?...>``) must
#: be exact copies.
_REWRITABLE_OPENERS = {
    "script": "<script",
    "style": "<style",
    "!--": "<!--",
    "![cdata[": "<![cdata[",
}


def opaque_kept(source: str, answer: str) -> bool:
    """True when the answer keeps the source's opaque spans
    (:func:`~ltbridge.core.html_tree.opaque_spans`).

    A span of the answer that is not an exact copy is a rewrite: per kind, the rewritten spans
    are as many as the source spans of that kind not copied (none added, none dropped); a
    doctype or other ``<!...>`` / ``<?...>`` span is never rewritten; and no rewritten span
    holds a second opener of its own kind after its first character (``<!-- text <!-- copied
    -->`` is one comment that swallowed the text before the copied one)."""
    answer_spans = html_tree.opaque_spans(answer)
    source_spans = html_tree.opaque_spans(source)
    extra = answer_spans - source_spans
    missing = source_spans - answer_spans
    extra_by_name: Counter[str] = Counter()
    missing_by_name: Counter[str] = Counter()
    for (name, _), n in extra.items():
        extra_by_name[name] += n
    for (name, _), n in missing.items():
        missing_by_name[name] += n
    if extra_by_name != missing_by_name:
        return False
    for name, span in extra:
        opener = _REWRITABLE_OPENERS.get(name)
        if opener is None or opener in span.lower()[1:]:
            return False
    return True


def hidden_at_join(parts: Sequence[str], joined: str) -> bool:
    """True when text visible in the parts became markup once they were joined: ``joined``
    shows fewer letters and digits (:func:`~ltbridge.core.html_tree.visible_alnum`) than the
    parts do one by one (``5 <`` and ``zehn und 20> 15`` make a ``<zehn ...>`` tag)."""
    return html_tree.visible_alnum(joined) < sum(html_tree.visible_alnum(p) for p in parts)
