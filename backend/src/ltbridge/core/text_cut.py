"""Plain-text cutting: the first cut, the repair cut and halving.

:func:`cut_text` is a port of the smartech-translate proxy's ``text_split`` (plain-text path):
it cuts ``q`` into balanced, heading-aware pieces of at most ``target_chars`` characters. Unlike
the proxy it never gives up: a run without whitespace longer than the target is cut at character
boundaries, and a text whose content-free blocks have no room beside a neighbour is still cut.
:func:`repair_text` cuts a failed unit at its coarsest structural boundary into a few balanced
parts, or takes the lines without letters off a unit of one sentence; :func:`halve_text` cuts
one in two near the middle.

Every function returns :class:`~ltbridge.core.segments.Segment` lists whose texts join back to
the input exactly: whitespace at the edges and between pieces is copied, never sent, and a piece
without letters is copied too. Pure: no I/O, no logging, no module state read at call time.
"""

from __future__ import annotations

import bisect
import collections
import re
import unicodedata
from collections.abc import Callable, Iterable

from ltbridge.core.segments import (
    KIND_HTML,
    KIND_RUN,
    KIND_TEXT,
    PARAGRAPH_BREAK,
    Segment,
    copy,
    edge_split,
    has_letters,
    unit,
)
from ltbridge.core.text_scripts import SENTENCE_TERMINALS, is_no_space

#: Gap levels, strongest first. A plain text is cut at the strongest level that gets every piece
#: under the limit; a weaker level is used only inside a block that is too long on its own.
_PARAGRAPH = 1
_LINE = 2
_SENTENCE = 3
_WHITESPACE = 4
#: A character boundary inside a run without whitespace: the cut of last resort.
_CHARACTER = 5

#: Penalty, in units of the piece-size bound, a balanced cut pays per level below a paragraph
#: break: among the cuts that keep the largest piece minimal, a line break wins over a paragraph
#: break only when it is ``bound / 20`` closer to the ideal piece size.
_LEVEL_PENALTY = 1 / 20

#: A plain-text paragraph shorter than this many characters is *heading-like*: a piece that ends
#: on one tends to come back without it, so a cut right after it is used only when no other set
#: of cuts keeps every piece under the limit.
HEADING_MAX_CHARS = 80

#: The most parts :func:`repair_text` cuts a failed unit into.
MAX_REPAIR_PARTS = 4

#: Why :func:`_balanced_cuts` found no cuts.
_NO_BOUNDARY = "no_boundary"
_CONTENT_FREE = "content_free"

_WS_RUN = re.compile(r"\s+")


def _of_category(*categories: str) -> frozenset[str]:
    """Each character of the Unicode categories; for quotes and brackets all are in the BMP."""
    return frozenset(c for c in map(chr, range(0x10000)) if unicodedata.category(c) in categories)


def _char_class(chars: Iterable[str]) -> str:
    """The regular expression class that matches one of ``chars``."""
    return "[" + re.escape("".join(sorted(chars))) + "]"


#: Sentence terminators of each script, and the ellipsis.
_SENTENCE_END = SENTENCE_TERMINALS | {"…"}
#: Closing quotes and brackets: directly after a terminator they still belong to its sentence.
_CLOSERS = _of_category("Pe", "Pf") | {'"', "'"}
#: Quotes that open a quotation in some languages and close it in others (``„so“``): after a
#: terminator one closes only when whitespace follows.
_INITIAL_QUOTES = _of_category("Pi")
#: Variation selectors: one after a terminator (an emoji such as ``‼``) is a part of it.
_SELECTORS = frozenset(map(chr, range(0xFE00, 0xFE10)))
#: What may stand between a terminator and the whitespace after its sentence.
_SENTENCE_TAIL = _CLOSERS | _INITIAL_QUOTES | _SELECTORS
#: A terminator outside ASCII, the terminators after it (of ASCII only ``!`` and ``?``: a dot can
#: start a name) and the closing marks. The runs are possessive and the match cannot fail after
#: its first character, so a long run is read one time and no stop is cut from its closing mark.
#: A class tests its characters above U+FFFF one by one, which is slow. So the first class takes
#: the whole range, and only then the lookbehind looks for the terminators in it.
_OTHER_STOPS = sorted(c for c in SENTENCE_TERMINALS if not c.isascii())
_STOP = re.compile(
    "[" + "".join(c for c in _OTHER_STOPS if c <= "\uffff") + "\U00010000-\U0010ffff]"
    + f"(?<={_char_class(_OTHER_STOPS)})"
    + _char_class((_SENTENCE_END - {"."}) | _SELECTORS)
    + "*+"
    + _char_class(_CLOSERS | _SELECTORS)
    + "*+"
)
#: What follows a :data:`_STOP` that has no gap of its own: whitespace or the end, also after an
#: initial quote (there the whitespace is the gap).
_NO_STOP_GAP = re.compile(_char_class(_SENTENCE_TAIL) + r"*+(?:\s|\Z)")
#: The other forms of the ASCII dot. One of them can stand inside a word (:func:`_in_word`).
_DOTS = frozenset(c for c in _OTHER_STOPS if unicodedata.normalize("NFKC", c) == ".")
#: Thai and Lao have no sentence mark: a space between two words of these scripts can end a
#: sentence. A word starts with a letter, not with a digit or the repetition mark (category
#: Lm), and ends with any letter or a combining mark.
_THAI_AND_LAO = tuple(map(chr, range(0xE00, 0xF00)))
_PHRASE_START = frozenset(c for c in _THAI_AND_LAO if unicodedata.category(c) == "Lo")
_PHRASE_END = frozenset(c for c in _THAI_AND_LAO if unicodedata.category(c)[0] in "LM")
#: A character reference: ``&name;``, ``&#n;`` or ``&#xh;``.
_ENTITY = re.compile(r"&(?:#[0-9]+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);")
#: Kinds whose text carries character references a character-boundary cut must not split.
_ENTITY_KINDS = frozenset({KIND_RUN, KIND_HTML})

#: A unit: ``(start, end, level)`` — the span of an uncuttable run of ``q`` and the level of the
#: gap that FOLLOWS it (the last unit's level is unused).
_Unit = tuple[int, int, int]
#: A gap: ``(start, end, level)`` — a whitespace span (possibly empty) that may separate pieces.
_Gap = tuple[int, int, int]


def cut_text(
    q: str, target_chars: int, kind: str = KIND_TEXT, *, html: bool = False
) -> list[Segment]:
    """Cut ``q`` into balanced pieces of at most ``target_chars`` characters each.

    Invariant: ``"".join(s.text for s in result) == q``. Every sent segment has no edge
    whitespace, holds a letter and has at most ``target_chars`` characters (at least 1: a
    smaller target is read as 1). Outer whitespace and the separators between pieces are copy
    segments; a piece without letters is a copy segment.

    The pieces are as few as possible and of roughly equal size (balanced, not greedy). They are
    cut at paragraph breaks (a blank line); a paragraph longer than the target on its own is cut
    at line breaks, a line at sentence ends (see :func:`_text_gaps`), then at whitespace, and a
    run without whitespace at character boundaries into equal slices. A space between two Thai or
    Lao words has the level of a sentence end here too: it wins over a space beside another
    script, and because the pieces are filled to the target, a long text of many such phrases
    still gives few balanced pieces, not one for each phrase. A character-boundary cut avoids a
    combining mark, a joiner or a variation selector when the room allows; with ``kind``
    :data:`KIND_RUN` or :data:`KIND_HTML`, or with ``html`` (the text of an html request, cut as
    plain text), it never falls inside a character reference. A cut right after a heading-like
    paragraph (see :data:`HEADING_MAX_CHARS`) is avoided when possible, and every piece holds a
    letter when the target allows it (else content-free pieces are cut like any other and
    copied).

    When ``q`` without its outer whitespace fits, the result is ``edge_split(q, kind)``. Never
    returns None and never raises on a ``str``.
    """
    target = max(1, target_chars)
    start = len(q) - len(q.lstrip())
    end = len(q.rstrip())
    if end - start <= target:
        return edge_split(q, kind)
    gaps = _text_gaps(q, start, end)
    units = _text_units(q, gaps, start, end, target, KIND_HTML if html else kind)
    content: list[bool] | None = [has_letters(q[s:e], kind) for s, e, _ in units]
    if not any(content or []):
        content = None
    headings = _heading_cuts(q, gaps, start, units, kind)
    cuts = _balanced_cuts(units, target, headings, content)
    if isinstance(cuts, str):
        cuts = _balanced_cuts(units, target, headings, None)
    if isinstance(cuts, str):  # unreachable: every unit fits alone, so cutting after each does
        cuts = list(range(len(units) - 1))
    return _segments(q, units, cuts, kind)


def repair_text(
    text: str, kind: str = KIND_TEXT, max_parts: int = MAX_REPAIR_PARTS
) -> list[Segment] | None:
    """Cut a failed unit into at most ``max_parts`` balanced parts at its coarsest boundary.

    The level is the coarsest of paragraph break, line break and sentence end (never plain
    whitespace, never inside a sentence) at which ``text`` has at least two spans with letters.
    A span without letters rides with the span before it (the first span with letters when it
    leads), so every part holds a letter. A space between two Thai or Lao words counts as a
    sentence end, because these scripts have no sentence mark. The spans are grouped into
    ``min(max_parts, number of spans)`` parts that keep the largest part as small as possible.

    When no level gives two spans with letters, the lines without letters (``~``, ``---``,
    ``12``) before and after the one line with letters are copied, and that line is the one
    unit: an engine that drops such a line gives a good answer to the rest. Known limit: for
    :data:`KIND_TEXT` a line of numeric character references only (``&#1055;&#1088;``) has no
    letters, as in :func:`cut_text`, so it is copied too.

    Invariant: ``"".join(s.text for s in result) == text``; edge whitespace and separators are
    copy segments. Returns None when no level gives two spans with letters and there is no line
    without letters around the one with letters, or ``max_parts < 2``.
    """
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    if start >= end or max_parts < 2:
        return None
    gaps = _text_gaps(text, start, end)
    for level in (_PARAGRAPH, _LINE, _SENTENCE):
        units = _letter_spans(text, [g for g in gaps if g[2] <= level], start, end, kind)
        if len(units) >= 2:
            break
    else:
        return _copy_letterless_lines(text, gaps, start, end, kind)
    k = min(max_parts, len(units))
    every = [True] * len(units)
    cuts = _cuts_within(units, len(text), k, every, _next_content(units, None), None)
    if cuts is None:  # unreachable: every unit holds a letter and k <= len(units)
        return None
    return _segments(text, units, cuts, kind)


def is_one_sentence(text: str) -> bool:
    """True when ``text`` has no paragraph break, no line break and no sentence end before its
    last word: nothing in it can be missing from an answer as a whole line or sentence.

    A Thai or Lao text with a space between two words gives False: these scripts have no
    sentence mark, so the space can be a sentence end."""
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    return not any(level <= _SENTENCE for _, _, level in _text_gaps(text, start, end))


def _copy_letterless_lines(
    text: str, gaps: list[_Gap], start: int, end: int, kind: str
) -> list[Segment] | None:
    """``text`` (its gaps are ``gaps``) as one unit from its first to its last line with
    letters, with the lines before and after them copied; None when there is no such line to
    copy, or no line has letters."""
    line_gaps = [g for g in gaps if g[2] <= _LINE]
    starts = [start, *(g_end for _, g_end, _ in line_gaps)]
    ends = [*(g_start for g_start, _, _ in line_gaps), end]
    lines = [(s, e) for s, e in zip(starts, ends, strict=True) if has_letters(text[s:e], kind)]
    if not lines:
        return None
    first, last = lines[0][0], lines[-1][1]
    if (first, last) == (start, end):
        return None
    segments = [copy(text[:first]), unit(text[first:last], kind), copy(text[last:])]
    return [seg for seg in segments if seg.text]


def halve_text(text: str, kind: str = KIND_TEXT, *, html: bool = False) -> list[Segment] | None:
    """Cut ``text`` in two at the gap nearest its middle, else at the middle character.

    A gap of any level qualifies; each scores ``abs(left - half) + level * _LEVEL_PENALTY *
    len(text)`` (``left`` the length of the first part, ``half`` half the stripped length) and
    the lowest score wins. A text without a gap is cut at its middle character, off a joined
    boundary when possible (see :func:`cut_text`) and outside a character reference for
    :data:`KIND_RUN`, :data:`KIND_HTML` or ``html``.

    Invariant: ``"".join(s.text for s in result) == text``. Returns None when the stripped text
    has fewer than 2 characters.
    """
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    if end - start < 2:
        return None
    half = (end - start) / 2
    best: tuple[int, int] | None = None
    best_score = 0.0
    for g_start, g_end, level in _text_gaps(text, start, end):
        score = abs(g_start - start - half) + level * _LEVEL_PENALTY * len(text)
        if best is None or score < best_score:
            best, best_score = (g_start, g_end), score
    if best is None:
        ref_kind = KIND_HTML if html else kind
        mid = _cut_boundary(text, start, start + (end - start) // 2, end - 1, ref_kind)
        if mid >= end:  # one character reference: it is not cut
            return None
        best = (mid, mid)
    units = [(start, best[0], _CHARACTER), (best[1], end, _PARAGRAPH)]
    return _segments(text, units, [0], kind)


def _segments(q: str, units: list[_Unit], cuts: list[int], kind: str) -> list[Segment]:
    """``q`` as segments: the pieces ``units`` cut after each index in ``cuts``, with the
    whitespace before, between and after them copied."""
    out = [copy(q[: units[0][0]])]
    prev_end = units[0][0]
    first = 0
    for last in [*cuts, len(units) - 1]:
        s, e = units[first][0], units[last][1]
        out.append(copy(q[prev_end:s]))
        out.append(unit(q[s:e], kind))
        prev_end = e
        first = last + 1
    out.append(copy(q[prev_end:]))
    return [seg for seg in out if seg.text]


def _letter_spans(text: str, gaps: list[_Gap], start: int, end: int, kind: str) -> list[_Unit]:
    """``text[start:end]`` cut at ``gaps`` into spans, each span without letters joined to the
    span with letters before it (the first one when it leads); ``[]`` when none has letters."""
    spans: list[_Unit] = []
    seg_start = start
    for g_start, g_end, level in gaps:
        spans.append((seg_start, g_start, level))
        seg_start = g_end
    spans.append((seg_start, end, _PARAGRAPH))
    units: list[_Unit] = []
    lead: int | None = None
    for s, e, level in spans:
        if has_letters(text[s:e], kind):
            units.append((s if lead is None else lead, e, level))
            lead = None
        elif units:
            units[-1] = (units[-1][0], e, level)
        elif lead is None:
            lead = s
    return units


def _outside_entity(q: str, lo: int, pos: int, hi: int, kind: str) -> int:
    """``pos``, a character-boundary cut in ``q[lo:]``, moved out of a character reference it
    would split: to the reference's ``&`` when that is after ``lo``, else past its ``;`` when
    that is at most ``hi``, else left as is (the reference is longer than the room). Only for
    :data:`KIND_RUN` and :data:`KIND_HTML`."""
    if kind not in _ENTITY_KINDS:
        return pos
    amp = q.rfind("&", lo, pos)
    if amp == -1:
        return pos
    m = _ENTITY.match(q, amp)
    if m is None or m.end() <= pos:
        return pos
    if amp > lo:
        return amp
    if m.end() <= hi:
        return m.end()
    return pos


_ZWJ = chr(0x200D)  # zero-width joiner


def _joined(q: str, pos: int) -> bool:
    """True when a cut at ``pos`` would split a character from what is attached to it: before a
    combining mark (category ``M*``), a zero-width joiner or a variation selector, or right
    after a zero-width joiner."""
    ch = q[pos]
    if q[pos - 1] == _ZWJ or ch == _ZWJ:
        return True
    code = ord(ch)
    if 0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF:
        return True
    return unicodedata.category(ch).startswith("M")


def _outside_cluster(q: str, lo: int, pos: int, hi: int) -> int:
    """``pos``, a character-boundary cut in ``q[lo:]``, moved off a joined boundary (see
    :func:`_joined`): back to the nearest free boundary after ``lo``, else forward to the
    nearest one at most ``hi``, else left as is (the cluster is longer than the room)."""
    if not _joined(q, pos):
        return pos
    p = pos - 1
    while p > lo and _joined(q, p):
        p -= 1
    if p > lo:
        return p
    p = pos + 1
    while p <= hi and _joined(q, p):
        p += 1
    return p if p <= hi else pos


def _in_entity(q: str, lo: int, pos: int) -> int | None:
    """The end of the character reference that a cut at ``pos`` would split (one starting
    after ``lo``, or at it), else None."""
    amp = q.rfind("&", lo, pos)
    if amp == -1:
        return None
    m = _ENTITY.match(q, amp)
    return m.end() if m is not None and m.end() > pos else None


def _cut_boundary(q: str, lo: int, pos: int, hi: int, kind: str) -> int:
    """``pos`` moved out of a character reference (:func:`_outside_entity`) and off a joined
    boundary (:func:`_outside_cluster`), within ``(lo, hi]``.

    For :data:`KIND_RUN` and :data:`KIND_HTML` the reference rule has the last word: when the
    moves do not settle on a position that satisfies both rules, the position nearest ``pos``
    in ``(lo, hi]`` that does is taken; when there is none, the nearest one outside every
    reference; and when every position of the room is inside a reference, the end of the
    reference holding ``hi`` (beyond ``hi``, possibly the end of the run: no cut).
    """
    start = pos
    for _ in range(4):  # each move is short; a few rounds settle any mix of the two
        moved = _outside_cluster(q, lo, _outside_entity(q, lo, pos, hi, kind), hi)
        if moved == pos:
            break
        pos = moved
    if kind not in _ENTITY_KINDS or (_in_entity(q, lo, pos) is None and not _joined(q, pos)):
        return pos
    order = sorted(range(lo + 1, hi + 1), key=lambda p: (abs(p - start), p))
    for p in order:
        if _in_entity(q, lo, p) is None and not _joined(q, p):
            return p
    if _in_entity(q, lo, pos) is None:
        return pos
    for p in order:
        if _in_entity(q, lo, p) is None:
            return p
    end = _in_entity(q, lo, hi)
    return pos if end is None else end


def _char_cuts(q: str, s: int, e: int, max_chars: int, kind: str) -> list[int]:
    """Cut positions inside ``q[s:e]`` (a run without whitespace) giving slices of at most
    ``max_chars`` characters, as equal as possible. A cut never splits a character reference
    (for :data:`KIND_RUN` and :data:`KIND_HTML`) and avoids a joined boundary (a combining
    mark, a joiner or a variation selector) whenever the room allows."""
    points: list[int] = []
    prev = s
    while e - prev > max_chars:
        left = e - prev
        slices = -(-left // max_chars)
        pos = prev + -(-left // slices)
        pos = _cut_boundary(q, prev, pos, min(prev + max_chars, e - 1), kind)
        if pos >= e:  # the rest is one character reference: it is not cut
            break
        points.append(pos)
        prev = pos
    return points


def _ends_sentence(q: str, pos: int) -> bool:
    """True when ``q[:pos]``, with whitespace after it, ends with a sentence terminator, closing
    marks after it allowed."""
    j = pos - 1
    while j >= 0 and q[j] in _SENTENCE_TAIL:
        j -= 1
    return j >= 0 and q[j] in _SENTENCE_END


def _between_phrases(q: str, start: int, end: int) -> bool:
    """True when the whitespace ``q[start:end]`` stands between two Thai or Lao words."""
    return q[start - 1 : start] in _PHRASE_END and q[end : end + 1] in _PHRASE_START


def _in_word(q: str, start: int, end: int) -> bool:
    """True when the stop ``q[start:end]`` is one form of the ASCII dot between two letters or
    digits of scripts with word spaces: a decimal point (``３．５``) or a part of a name
    (``www．example．com``). Every other stop there ends a sentence: the next one can start with a
    year."""
    if q[start:end] not in _DOTS:
        return False
    beside = q[start - 1 : start], q[end : end + 1]
    return all(ch.isalnum() and not is_no_space(ch) for ch in beside)


def _text_gaps(q: str, start: int, end: int) -> list[_Gap]:
    """Every gap inside ``q[start:end]``, in order, with its level.

    A sentence ends in three places: at whitespace after a terminator of any script and its
    closing marks; right after a terminator outside ASCII and its closing marks when no
    whitespace follows (a gap of no length), but not after a dot inside a word; and at whitespace
    between two Thai or Lao words.
    """
    gaps: list[_Gap] = []
    for m in _WS_RUN.finditer(q, start, end):
        run = m.group()
        if "\n" in run or "\r" in run:
            blank_line = PARAGRAPH_BREAK.search(run.replace("\r\n", " \n").replace("\r", "\n"))
            level = _PARAGRAPH if blank_line else _LINE
        elif _ends_sentence(q, m.start()) or _between_phrases(q, m.start(), m.end()):
            level = _SENTENCE
        else:
            level = _WHITESPACE
        gaps.append((m.start(), m.end(), level))
    if not q.isascii():
        for m in _STOP.finditer(q, start, end):
            if not (_NO_STOP_GAP.match(q, m.end(), end) or _in_word(q, m.start(), m.end())):
                gaps.append((m.end(), m.end(), _SENTENCE))
        gaps.sort()
    return gaps


def _text_units(
    q: str, gaps: list[_Gap], start: int, end: int, max_chars: int, kind: str
) -> list[_Unit]:
    """``q[start:end]`` (whose gaps are ``gaps``) cut into units, each ``<= max_chars``, using
    the strongest gap level that works inside each block; a run without any gap that is too long
    is cut at character boundaries (see :func:`_char_cuts`)."""
    units: list[_Unit] = []
    starts = [g[0] for g in gaps]  # sorted: a block's gaps are one slice of ``gaps``

    def cut(s: int, e: int, level: int, follow: int) -> None:
        if e - s <= max_chars:
            units.append((s, e, follow))
            return
        if level >= _CHARACTER:
            prev = s
            for point in _char_cuts(q, s, e, max_chars, kind):
                units.append((prev, point, _CHARACTER))
                prev = point
            units.append((prev, e, follow))
            return
        lo = bisect.bisect_right(starts, s)
        hi = bisect.bisect_left(starts, e)
        inner = [g for g in gaps[lo:hi] if g[1] < e and g[2] <= level]
        if not inner:
            cut(s, e, level + 1, follow)
            return
        seg_start = s
        for g_start, g_end, g_level in inner:
            cut(seg_start, g_start, level + 1, g_level)
            seg_start = g_end
        cut(seg_start, e, level + 1, follow)

    cut(start, end, _PARAGRAPH, _PARAGRAPH)
    return units


def _heading_cuts(q: str, gaps: list[_Gap], start: int, units: list[_Unit], kind: str) -> set[int]:
    """Indices ``b`` of the units a cut after which would end a piece on a heading-like
    paragraph: the gap after unit ``b`` is a paragraph break and the paragraph that ends there
    is shorter than :data:`HEADING_MAX_CHARS` or has no letters (a rule line such as
    ``=====``, whatever its length)."""
    para_starts = [start] + [g_end for _, g_end, level in gaps if level == _PARAGRAPH]
    headings: set[int] = set()
    for b, (_, e, level) in enumerate(units[:-1]):
        if level != _PARAGRAPH:
            continue
        para_start = para_starts[bisect.bisect_right(para_starts, e - 1) - 1]
        if e - para_start < HEADING_MAX_CHARS or not has_letters(q[para_start:e], kind):
            headings.add(b)
    return headings


#: "Not coverable" in :func:`_min_pieces`.
_INFINITE = 1 << 60


def _next_content(units: list[_Unit], content: list[bool] | None) -> list[int]:
    """``result[a]``: the first unit ``b >= a`` with content (``len(units)`` when none): a piece
    starting at unit ``a`` must reach at least unit ``result[a]``. ``content=None``: every unit
    has content."""
    m = len(units)
    if content is None:
        return list(range(m + 1))
    result = [m] * (m + 1)
    for a in range(m - 1, -1, -1):
        result[a] = a if content[a] else result[a + 1]
    return result


def _cover_row(
    units: list[_Unit],
    bound: int,
    nxt: list[int],
    value: Callable[[int], int],
    row: list[int] | None = None,
) -> list[int]:
    """``row[a]``: the smallest ``value(b)`` over the last units ``b`` a piece starting at unit
    ``a`` may have — ``nxt[a] <= b`` (the piece holds content) and ``units[a:b+1]`` spans at
    most ``bound`` characters — or :data:`_INFINITE` when there is none; ``row[len(units)] ==
    0``.

    Both ends of the window ``[nxt[a], reach(a)]`` only slide left as ``a`` does, so one pass
    with a sliding-window minimum does it: ``O(len(units))``. ``value(b)`` is asked once per
    ``b``, after every ``row[a']`` with ``a' > b`` is set, so it may read the row being built
    (pass that list as ``row``, filled with :data:`_INFINITE` and a final ``0``).
    """
    m = len(units)
    if row is None:
        row = [_INFINITE] * m + [0]
    window: collections.deque[tuple[int, int]] = collections.deque()  # (b, value), min at right
    low = m  # every b >= low has been offered to the window
    reach = m - 1
    for a in range(m - 1, -1, -1):
        while low > nxt[a]:
            low -= 1
            v = value(low)
            if v >= _INFINITE:
                continue
            while window and window[0][1] >= v:
                window.popleft()
            window.appendleft((low, v))
        while reach > a and units[reach][1] - units[a][0] > bound:
            reach -= 1
        while window and window[-1][0] > reach:
            window.pop()
        if window and units[a][1] - units[a][0] <= bound:
            row[a] = window[-1][1]
    return row


def _min_pieces(units: list[_Unit], bound: int, allowed: list[bool], nxt: list[int]) -> list[int]:
    """``result[a]``: the fewest pieces, each spanning at most ``bound`` characters and holding
    content (``nxt``, see :func:`_next_content`), that cover ``units[a:]`` cutting only after a
    unit ``b`` with ``allowed[b]`` (:data:`_INFINITE` when none do); ``result[len(units)] ==
    0``."""
    m = len(units)
    result = [_INFINITE] * m + [0]

    def value(b: int) -> int:
        if not (allowed[b] or b == m - 1) or result[b + 1] >= _INFINITE:
            return _INFINITE
        return 1 + result[b + 1]

    return _cover_row(units, bound, nxt, value, result)


def _heading_table(
    units: list[_Unit], bound: int, k: int, cost: list[int], nxt: list[int]
) -> list[list[int]]:
    """``table[j][a]``: the fewest heading cuts (``cost[b]`` is 1 for a cut after a heading
    unit ``b``, else 0) that cover ``units[a:]`` with at most ``j`` pieces, each spanning at
    most ``bound`` characters and holding content (:data:`_INFINITE` when none do);
    ``table[j][len(units)] == 0``.

    ``table[j][a] = min over the piece's last unit b of table[j-1][b+1] + cost[b]`` (``b`` the
    last unit: no cut, cost 0); each row is one :func:`_cover_row` pass: ``O(k * len(units))``.
    """
    m = len(units)
    table = [[_INFINITE] * m + [0]]
    for _ in range(k):
        prev = table[-1]

        def value(b: int, prev: list[int] = prev) -> int:
            if b == m - 1:
                return 0
            return min(prev[b + 1] + cost[b], _INFINITE)

        table.append(_cover_row(units, bound, nxt, value))
    return table


#: Above this many cells (pieces × units) the exact fewest-heading-cuts search is skipped and a
#: heading cut that cannot be avoided allows every other one (the earlier all-or-nothing rule).
#: The cap bounds the search, which runs on the event loop and rebuilds its table at every step
#: of a binary search, to about 20 ms (measured at 32,000 characters: about 3 ms per 1,000
#: cells).
_HEADING_SEARCH_CELLS = 5_000


def _balanced_cuts(
    units: list[_Unit], max_chars: int, headings: set[int], content: list[bool] | None
) -> list[int] | str:
    """Indices ``b`` of the units after which to cut; :data:`_NO_BOUNDARY` when no cuts keep
    every piece ``<= max_chars``, :data:`_CONTENT_FREE` when some do but only with a piece
    without content.

    Every piece holds a unit with content (``content[b]``; ``None``: every unit has content),
    so a content-free unit rides with a neighbour, on whichever side the steps below choose:
    a cut right after a short one is a heading cut like any other.

    1. The fewest pieces ``k`` with every gap allowed (the count never grows for a heading
       or for a content-free unit).
    2. The fewest cuts right after a heading-like paragraph (``headings``) that ``k`` pieces
       under the limit need: usually none; when some are unavoidable, still as few as possible.
    3. The smallest bound ``M`` on the largest piece that still allows ``k`` pieces with that
       many heading cuts (a binary search: min-max balance).
    4. The cuts themselves, one by one, each closest to ``remaining / pieces_left`` (plus a
       small penalty per weaker gap level) among the cuts that keep every piece ``<= M`` and
       leave the rest coverable by the pieces left within the heading-cut budget — so no piece
       is a tiny remainder when an even partition exists.
    """
    m = len(units)
    every = [True] * m
    nxt = _next_content(units, content)
    k = _min_pieces(units, max_chars, every, nxt)[0]
    if k >= _INFINITE:
        if _min_pieces(units, max_chars, every, _next_content(units, None))[0] < _INFINITE:
            return _CONTENT_FREE
        return _NO_BOUNDARY
    no_heading = [b not in headings for b in range(m)]
    if _min_pieces(units, max_chars, no_heading, nxt)[0] <= k:
        cuts = _cuts_within(units, max_chars, k, no_heading, nxt, None)
    elif k * m > _HEADING_SEARCH_CELLS:
        cuts = _cuts_within(units, max_chars, k, every, nxt, None)
    else:
        cost = [0 if ok else 1 for ok in no_heading]
        budget = _heading_table(units, max_chars, k, cost, nxt)[k][0]
        cuts = _cuts_within(units, max_chars, k, every, nxt, (cost, budget))
    return _NO_BOUNDARY if cuts is None else cuts


def _cuts_within(
    units: list[_Unit],
    max_chars: int,
    k: int,
    allowed: list[bool],
    nxt: list[int],
    heading_budget: tuple[list[int], int] | None,
) -> list[int] | None:
    """Steps 3 and 4 of :func:`_balanced_cuts`: ``k`` pieces cut only where ``allowed``, and,
    with ``heading_budget = (cost, budget)``, with at most ``budget`` heading cuts."""
    m = len(units)

    def covers(bound: int) -> bool:
        if heading_budget is None:
            return _min_pieces(units, bound, allowed, nxt)[0] <= k
        cost, budget = heading_budget
        return _heading_table(units, bound, k, cost, nxt)[k][0] <= budget

    lo = max(e - s for s, e, _ in units)
    hi = max_chars
    while lo < hi:
        mid = (lo + hi) // 2
        if covers(mid):
            hi = mid
        else:
            lo = mid + 1
    bound = lo

    if heading_budget is None:
        fewest = _min_pieces(units, bound, allowed, nxt)
        # most[a]: the most pieces units[a:] can be cut into (one per allowed cut, plus one;
        # an upper bound when some units have no content). It never binds: `k` is the fewest
        # pieces, so fewest[b + 1] >= left - 1 for any first piece within the limit.
        most = [0] * (m + 1)
        for a in range(m - 1, -1, -1):
            most[a] = most[a + 1] + (1 if allowed[a] and a < m - 1 else 0)
        most = [n + 1 for n in most]

        def ok(b: int, left: int) -> bool:
            return allowed[b] and nxt[a] <= b and fewest[b + 1] <= left - 1 <= most[b + 1]

    else:
        cost, budget_left = heading_budget
        table = _heading_table(units, bound, k, cost, nxt)

        # A suffix covered by FEWER than `left - 1` pieces would make fewer than `k` pieces in
        # all, and `k` is the fewest, so "at most" here is exactly `left - 1` pieces.
        def ok(b: int, left: int) -> bool:
            return nxt[a] <= b and table[left - 1][b + 1] + cost[b] <= budget_left

    cuts: list[int] = []
    a = 0
    left = k
    total_end = units[-1][1]
    while left > 1:
        ideal = (total_end - units[a][0]) / left
        best_b = -1
        best_score = 0.0
        b = a
        while b < m - 1 and units[b][1] - units[a][0] <= bound:
            if ok(b, left):
                length = units[b][1] - units[a][0]
                score = abs(length - ideal) + (units[b][2] - 1) * _LEVEL_PENALTY * bound
                if best_b == -1 or score < best_score:
                    best_b, best_score = b, score
            b += 1
        if best_b == -1:
            return None  # unreachable: the search above proved a k-piece cover within `bound`
        cuts.append(best_b)
        if heading_budget is not None:
            budget_left -= heading_budget[0][best_b]
        a = best_b + 1
        left -= 1
    return cuts
