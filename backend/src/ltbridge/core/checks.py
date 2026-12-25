"""Answer checks: does an engine answer look complete for the unit it was sent? (pure)

``check_answer`` runs the eight checks on one unit's answer; ``check_structure`` runs only the
structure and markup checks, for the joined answer of a whole request (the join guard), and
``hidden_at_join`` asks whether joining the parts hid text in markup.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from ltbridge.core import html_attrs, html_tree
from ltbridge.core.fence import has_fence
from ltbridge.core.segments import PARAGRAPH_BREAK
from ltbridge.core.text_scripts import text_amount, text_size

CHECK_CUT = "cut"
CHECK_EMPTY = "empty"
CHECK_SHORT = "short"
CHECK_FENCE = "fence"
CHECK_PARAGRAPHS = "paragraphs"
CHECK_LINES = "lines"
CHECK_TAGS = "tags"
CHECK_NEW_TAG = "new_tag"
# The join guard's failure name; used only in stats.
CHECK_JOIN = "join"
# The join guard's name for text the join hid (see ``hidden_at_join``); used only in the log.
CHECK_HIDDEN = "hidden"

#: The short check starts at this length of the unit
#: (:func:`~ltbridge.core.text_scripts.text_size`: a dense character counts more than one).
SHORT_MIN_CHARS = 200
#: The least part of the text amount of the unit that the answer must hold, in percent: compared
#: in integers, so the boundary does not depend on float rounding. One rule for each language
#: pair, because :func:`~ltbridge.core.text_scripts.text_amount` can be compared between scripts.
SHORT_PERCENT = 25


@dataclass(frozen=True)
class CheckRules:
    """Which checks apply to a unit.

    ``structure``: paragraphs and lines apply. ``markup``: tags apply (and ``new_tag`` when
    ``cut``). ``cut``: the unit was made by a cut. ``html``: the request's format is ``html``
    and the unit is not a :data:`~ltbridge.core.segments.KIND_RUN` text run (a run's answer is
    escaped, so it cannot make markup): the answer may not add or drop a start tag, drop an end tag
    (:func:`~ltbridge.core.html_tree.tag_counts`; an added end tag is allowed) or add or drop
    a marker that hides text in a browser (:func:`~ltbridge.core.html_tree.swallow_counts`),
    or, when ``structure`` is False, change a start tag with its protected attributes (proof
    C, :func:`~ltbridge.core.html_attrs.protected_attrs`), no
    stray markup may be added even where ``markup`` is False, and the empty and short
    checks count visible text only. For a mendable malformed source
    (:func:`~ltbridge.core.html_tree.is_mendable`) an answer that mends the markup passes (see
    :func:`check_structure`). Known limit:
    an answer that moves text into a comment, a script or a text attribute and keeps every count
    is not seen by these rules; only the empty and short checks on visible text apply to it.
    """

    structure: bool
    markup: bool
    cut: bool
    html: bool = False


def _normalise(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def count_paragraphs(text: str) -> int:
    """Non-blank blocks between paragraph breaks, after CRLF and CR become LF."""
    return sum(1 for block in PARAGRAPH_BREAK.split(_normalise(text)) if block.strip())


def count_lines(text: str) -> int:
    """Non-blank lines, after CRLF and CR become LF."""
    return sum(1 for line in _normalise(text).split("\n") if line.strip())


def _has_alnum(text: str) -> bool:
    return any(map(str.isalnum, text))


def check_answer(
    unit: str, answer: str, finish_reason: str | None, rules: CheckRules
) -> tuple[str, ...]:
    """Names of the failed checks, in the order cut, empty, short, fence, paragraphs, lines,
    tags, new_tag; ``()`` when the answer passes.

    The short check compares the amount of text
    (:func:`~ltbridge.core.text_scripts.text_amount`): below :data:`SHORT_PERCENT` of the unit
    the answer fails, for a unit of :data:`SHORT_MIN_CHARS` or more.

    The fence check fails an answer with a Markdown code fence to a unit without one. The caller
    removes a fence that is only a wrapper before the check
    (:func:`~ltbridge.core.fence.drop_fence`), so such an answer holds more than the translation.

    With ``markup`` or ``html`` the empty and short checks count the text outside markup only,
    so text an answer moved into a comment or a script counts as missing. A ``<`` at the end of
    an answer is not held against it: one that pairs with the next part once the parts are
    joined is caught after the join (:func:`check_structure` on the joined text, and
    :func:`hidden_at_join`)."""
    failed: list[str] = []
    if finish_reason is not None and finish_reason != "stop":
        failed.append(CHECK_CUT)
    strip = rules.markup or rules.html
    unit_text = html_tree.strip_markup(unit) if strip else unit
    answer_text = html_tree.strip_markup(answer) if strip else answer
    # Empty: no letter or digit came back for a unit that has one, or nothing at all came
    # back for a unit that holds any text (digits or punctuation only included).
    if (not _has_alnum(answer_text) and _has_alnum(unit_text)) or (
        not answer_text.strip() and unit_text.strip()
    ):
        failed.append(CHECK_EMPTY)
    if text_size(unit) >= SHORT_MIN_CHARS and (
        text_amount(answer_text) * 100 < SHORT_PERCENT * text_amount(unit_text)
    ):
        failed.append(CHECK_SHORT)
    if has_fence(answer) and not has_fence(unit):
        failed.append(CHECK_FENCE)
    failed.extend(check_structure(unit, answer, rules))
    if rules.markup and rules.cut:
        # Start tags only: the pseudo-names of opaque spans never raise new_tag.
        unit_names = html_tree.opening_tag_counts(unit, opaque=False)
        answer_names = html_tree.opening_tag_counts(answer, opaque=False)
        if any(name not in unit_names for name in answer_names):
            failed.append(CHECK_NEW_TAG)
    return tuple(failed)


def check_structure(
    source: str, answer: str, rules: CheckRules, *, joined: bool = False
) -> tuple[str, ...]:
    """Only the paragraphs, lines and tags checks (the join guard).

    With ``markup`` the tags check counts script and style elements, comments, doctypes and
    CDATA sections as well as start tags (see
    :func:`~ltbridge.core.html_tree.opening_tag_counts`). With ``markup`` or ``html`` it also
    fails when the answer holds more unterminated markup than the source
    (:func:`~ltbridge.core.html_tree.stray_markup_count`): a stray ``<!--`` or ``<script>``
    could pair with markup copied after it in the joined text and hide what lies between.

    With ``html`` it fails when the answer adds or drops a start tag of any name, or holds
    fewer end tags of some name than the source (:func:`~ltbridge.core.html_tree.tag_counts`,
    by browser name; rule T). The start tags are compared both ways and the end tags one way:
    an added start tag can open an element that hides what follows (an added ``<svg>`` hides
    the rest of the page), and a dropped end tag can leave one open (a dropped ``</details>``);
    an added end tag can only close an element early, so it is allowed (optional closers such
    as ``</li>`` and ``</p>``, ``<path/>`` written as ``<path></path>``). Inline tags may change
    their order. The rule is the same for a unit, a whole first attempt and the join.

    With ``html`` and not ``structure`` (the request holds a tag; a text with scripts and no
    tag stays as v0.2.1, design 10.26) it also fails when the start tags of the answer are not
    those of the source tag by tag (proof C,
    :func:`~ltbridge.core.html_attrs.protected_attrs`): the same entries with the same counts,
    one for each start tag (``<script>`` and ``<style>`` included) that has a protected
    attribute or a text attribute with a value, and one for each ``script`` or ``style`` start
    tag. An entry is the browser name, the protected attributes of that tag with their values
    as a browser reads them, and the names of its text attributes that have a value. So whole
    tags may change places, and attributes may change order inside a tag; an attribute that
    moves to another tag, or a text attribute that is dropped or emptied, fails. Text
    attributes (``title``, ``alt``) may be translated, and free attributes (``lang``) may
    change. The rule is the same with ``joined``. It also fails when the answer's
    :func:`~ltbridge.core.html_tree.swallow_counts` differ from the source's: the engine may
    rewrite the inside of a comment or a script (translate its text or a string), but may not
    add or drop a marker after which a browser hides what follows (``<!-- translation <!--
    copied -->`` is one comment; ``</ `` and ``<script/>`` hide the rest). The count is on the
    raw text, the same reading for source and answer, so an honest rewrite of a span that
    already holds its own opener, or a ``<`` that opens nothing (``< Back``, ``5 < 10``),
    passes. With ``joined`` (the join guard) the marker rule is one-sided: it fails only when
    the answer holds more of some marker than the source. Every sent unit was already compared
    both ways; at the join only a marker that the concatenation formed can hide text, and a
    marker that a text-run repair escaped (``-->`` back as ``--&gt;``) is no risk.

    With ``html`` and a mendable source (:func:`~ltbridge.core.html_tree.is_mendable`: a
    malformed source (stray markup, a tag such as ``<tr">`` whose browser name is not its
    tokenizer name, or a ``</`` in text) whose :func:`~ltbridge.core.html_tree.swallow_counts`
    hold no key other than ``"</"`` (no comment, CDATA, ``<!``, ``<?``, script, style,
    textarea, title or other swallow marker in any position) and whose unterminated start tags
    are all directly followed by ``</`` or by the end of the text (``<td</td>``, no character
    between the name and the ``</``)), an answer that mends the markup passes: the tags are
    counted by mended name
    (:func:`~ltbridge.core.html_tree.mended_tag_counts`, ``<tr>`` pays for ``<tr">``), the answer
    may hold more start tags only of names in :data:`~ltbridge.core.html_tree.MENDABLE_TAGS`,
    each added one the bare mend of an unterminated source tag of its name
    (:func:`_mended_tags_fail`), no start tag may hold attribute text that the source does not
    hold (:func:`_new_attributes_fail`), and fewer start or end tags of no
    name, it may not hold more bad tags of a browser name than
    the source, and the answer may hold fewer ``"</"`` markers than the source (the mend of
    ``and</or``) but not more; every other marker (``-->``, ``</script``, ...) is compared both
    ways, because a dropped closer hides the text after its opener. The source holds none of
    those other markers, so an answer to a mendable source may hold none of them either (no
    comment, no script, no style, no textarea, no title), with and without ``joined``. Proof C
    (without ``structure``) counts the entries by mended name too (:func:`_mended_attrs_fail`):
    no entry of the source may be missing in the answer. An answer entry that the source does
    not give is attribute text that the source does not hold, so rule T fails it with and
    without ``structure``. A source that is not mendable, malformed or not, is checked as
    above (the v0.4.0 rule, byte for byte): the relaxed rule does not count markup that the
    tokenizer or a browser reads in a special way (a script or a style that the answer takes
    out of a comment, CDATA, an unknown element or the content of a textarea or a title), and
    proof C gives an unterminated start tag no entry, so the protected attributes of a stray
    that carries text (``<a href="u0"<b>``) are kept only by the v0.4.0 rule; a browser reads a
    stray directly followed by a start tag as one tag (``<span<video>`` is an unknown element),
    and its mend could make a hiding element real, so that source gets the v0.4.0 rule too.
    Known limit:
    an answer that moves text into a comment, a script or a text attribute and keeps every count
    is not seen by these rules; only the empty and short checks on visible text apply to it.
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
    mendable = rules.html and html_tree.is_mendable(source)
    if mendable and not tags:
        tags = _mended_tags_fail(source, answer)
    elif rules.html and not tags:
        answer_starts, answer_ends = html_tree.tag_counts(answer)
        source_starts, source_ends = html_tree.tag_counts(source)
        tags = answer_starts != source_starts or any(
            answer_ends[name] < n for name, n in source_ends.items()
        )
    if mendable and not rules.structure and not tags:
        tags = _mended_attrs_fail(source, answer)
    elif rules.html and not rules.structure and not tags:
        tags = html_attrs.protected_attrs(answer) != html_attrs.protected_attrs(source)
    if rules.html and not tags:
        answer_markers = html_tree.swallow_counts(answer)
        source_markers = html_tree.swallow_counts(source)
        if joined:
            tags = any(n > source_markers[key] for key, n in answer_markers.items())
        elif mendable:
            tags = answer_markers["</"] > source_markers["</"] or any(
                answer_markers[key] != source_markers[key]
                for key in answer_markers.keys() | source_markers.keys()
                if key != "</"
            )
        else:
            tags = answer_markers != source_markers
    if tags:
        failed.append(CHECK_TAGS)
    return tuple(failed)


def _mended_tags_fail(source: str, answer: str) -> bool:
    """Rule T for a mendable source (:func:`~ltbridge.core.html_tree.is_mendable`), by mended
    name (:func:`~ltbridge.core.html_tree.mended_tag_counts`): True when the answer holds fewer
    start or end tags of some name than the source, more start tags of a name outside
    :data:`~ltbridge.core.html_tree.MENDABLE_TAGS` (of any name when the source or the answer
    holds a container of :data:`~ltbridge.core.html_tree.NO_ADDED_TAG_CONTAINERS`), more start
    tags of a name than the source holds plus the unterminated source tags of that name that
    the answer closed (:func:`~ltbridge.core.html_tree.stray_tag_counts`: source strays minus
    answer strays; an added start tag is only the mend of such a tag), more bad
    tags of some browser name, or attribute text that the source does not hold
    (:func:`_new_attributes_fail`)."""
    answer_starts, answer_ends, answer_bad = html_tree.mended_tag_counts(answer)
    source_starts, source_ends, source_bad = html_tree.mended_tag_counts(source)
    no_added = html_tree.holds_no_added_tag_container(
        source
    ) or html_tree.holds_no_added_tag_container(answer)
    source_strays = html_tree.stray_tag_counts(source)
    answer_strays = html_tree.stray_tag_counts(answer)

    def closed_strays(name: str) -> int:
        return source_strays[name] - answer_strays[name]

    return (
        any(answer_starts[name] < n for name, n in source_starts.items())
        or any(
            n > source_starts[name]
            and (
                no_added
                or name not in html_tree.MENDABLE_TAGS
                or n - source_starts[name] > closed_strays(name)
            )
            for name, n in answer_starts.items()
        )
        or any(answer_ends[name] < n for name, n in source_ends.items())
        or any(n > source_bad[key] for key, n in answer_bad.items())
        or _new_attributes_fail(source, answer)
    )


def _mended_attrs_fail(source: str, answer: str) -> bool:
    """Proof C for a mendable source (:func:`~ltbridge.core.html_tree.is_mendable`): True
    when an entry of the source (:func:`~ltbridge.core.html_attrs.protected_attrs` by mended
    name, so ``<i" class="k">`` and ``<i class="k">`` give one entry) is missing in the answer
    (a dropped ``href``, a dropped or emptied text attribute, an attribute moved to another
    tag).

    An answer entry that the source does not give is attribute text that the source does not
    hold, which rule T fails (:func:`_new_attributes_fail`, with and without ``structure``);
    an entry is a function of the mended name and the attribute text. The names are a function
    of the browser name, so an answer that passes the two-sided comparison of a well-formed
    source passes here too.

    No entry is a ``script`` or ``style`` entry (rule T does not see these opaque tags): such
    an entry needs a ``<script`` or ``<style`` marker of
    :func:`~ltbridge.core.html_tree.swallow_counts` in the raw text. A mendable source holds
    none, and the marker rule of :func:`check_structure` fails an answer that holds one. So a
    comparison of these entries both ways (round 4, commit 9e05f62) cannot change a result,
    and is not made.

    No entry is needed for an unterminated source tag (a stray, which the tokenizer reads as
    text): every stray of a mendable source is directly followed by ``</`` or by the end of the
    text, so it holds no protected attribute that an answer could drop."""
    source_entries = html_attrs.protected_attrs(source, mended=True)
    answer_entries = html_attrs.protected_attrs(answer, mended=True)
    return bool(source_entries - answer_entries)


def _new_attributes_fail(source: str, answer: str) -> bool:
    """True when the answer to a mendable source holds attribute text that the source does not
    hold (``<p hidden>`` for ``<p">``, ``<a style="display:none">`` for ``<a>``, a translated
    ``title``).

    For each mended name (:func:`~ltbridge.core.html_tree.start_tag_attributes`, void tags and
    bad tags included), the attribute texts of the answer start tags that are not ``""`` must
    be contained (multiset, by equality) in the attribute texts of the source start tags of
    that name. Each source text pays one time. No stray tail pays: every stray of a mendable
    source is directly followed by ``</`` or by the end of the text
    (:func:`~ltbridge.core.html_tree.is_mendable`), so a tag that closes one holds no attribute
    text. Every name is checked,
    not only a name with an added start tag, so a changed or translated attribute fails (the
    request then falls back to smaller units). A bad tag's text is what follows its browser
    name: ``<i" class="k">`` holds ``class="k"``, but ``<i"class="k">`` holds ``""`` (a browser
    reads one name ``i"class="k"``), so its mend ``<i class="k">`` fails.

    KNOWN LIMITS (round 2 attack, not closed by this rule):

    - I2: the rules follow the tokenizer, and a browser can read a stray in another way. The
      parts "a tail pays where a browser did not apply it" (round 2) and "a stray and the start
      tag after it are one tag for a browser" (``<a<b href="u0">``, ``<span<video>``; bare
      review m-2) are closed: a stray of a mendable source is directly followed by ``</`` or
      by the end of the text. What stays: a browser reads ``<td</p>`` as one tag ``td<`` and
      swallows the ``</p>`` (an empty attribute ``p``); the mend ``<td></p>`` makes that end tag
      real, so an element can close earlier than in the source. An end tag only closes; it
      hides no text. A stray in ``title`` or ``textarea`` is not reached: a source with such a
      marker is not mendable.
    - I3: two tags of one name may swap attribute texts (``hidden`` moves to another span).
    - I4: an added special start tag (``<p>``, ``<li>``) makes a later end tag be ignored, so
      text after it stays in a hidden element, even for a faithful mend.
    - I6: the freed ``"</"`` or stray budget pays for new hiding markup (a new ``</`` or an
      unterminated ``<div hidden``).
    - With ``structure`` (no proof C) an answer may drop the attribute text of a source bad
      tag (``<a" href="u0">`` mended as ``<a>``). The runner sets ``structure`` only for a text
      with no start or end token, and its units are pieces of such a text outside its opaque
      spans, so in production such a source holds no tag to drop (gate review I-A).
    - A source stray that carries text (``<a href="u0"<b>``), or that is followed by a start
      tag, another stray or a space (``<td<b>``, ``<td </p>``), is not mendable: the v0.4.0
      rule fails an honest close of it as a whole, and the request falls back to smaller
      units."""
    answer_attrs = html_tree.start_tag_attributes(answer)
    source_attrs = html_tree.start_tag_attributes(source)
    for name, attrs in answer_attrs.items():
        pool = source_attrs.get(name, Counter())
        if any(n > pool[attr] for attr, n in attrs.items() if attr):
            return True
    return False


def hidden_at_join(parts: Sequence[str], joined: str) -> bool:
    """True when text visible in the parts became markup once they were joined: ``joined``
    shows fewer letters and digits (:func:`~ltbridge.core.html_tree.visible_alnum`) than the
    parts do one by one (``5 <`` and ``zehn und 20> 15`` make a ``<zehn ...>`` tag)."""
    return html_tree.visible_alnum(joined) < sum(html_tree.visible_alnum(p) for p in parts)
