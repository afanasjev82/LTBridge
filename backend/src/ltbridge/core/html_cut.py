"""HTML cutting: the first cut, repair step 1, step-2 text runs, halving and the opaque split.

:func:`cut_html` groups the top-level nodes of a document into balanced units of at most
``target_chars`` characters, opening (tags copied, children grouped the same way) any element
that is too long or holds an opaque span. :func:`repair_html` cuts a failed unit at block
boundaries, walking down through a single wrapper; :func:`html_text_runs` sends every text run
on its own; :func:`halve_html` cuts a unit in two; :func:`split_opaque` takes opaque spans out
of the units of a text cut.

Opaque spans (comments, doctypes, CDATA, whole ``script``/``style`` elements) are never part of
a sent segment in any unit made by a cut: they are copied. Every function returns
:class:`~ltbridge.core.segments.Segment` lists whose texts join back to the input exactly.
Malformed markup (or a tree nested deeper than :data:`MAX_TREE_DEPTH`) is cut flat at block
tags and ``br``/``hr``; a flat span is cut or halved further only outside its tags, never inside
one. Pure: no I/O, no logging, no module state read at call time.
"""

from __future__ import annotations

import bisect
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise

from ltbridge.core.html_tree import (
    BLOCK_TAGS,
    BREAK_TAGS,
    Node,
    Token,
    parse_html,
    tokenize_html,
)
from ltbridge.core.segments import (
    KIND_HTML,
    KIND_RUN,
    Segment,
    copy,
    edge_split,
    has_letters,
    unit,
)
from ltbridge.core.text_cut import (
    _CHARACTER,
    _LEVEL_PENALTY,
    _PARAGRAPH,
    MAX_REPAIR_PARTS,
    _balanced_cuts,
    _char_cuts,
    _cuts_within,
    _Gap,
    _heading_cuts,
    _min_pieces,
    _next_content,
    _outside_entity,
    _segments,
    _text_gaps,
    _Unit,
    cut_text,
    halve_text,
)

#: A tree nested deeper than this is cut like malformed markup (flat), so the recursive walks
#: below stay far from Python's recursion limit whatever the input.
MAX_TREE_DEPTH = 64

#: Every gap between two nodes of a group is the same level to ``_cuts_within``: no penalty.
_GAP_LEVEL = 1


@dataclass(frozen=True)
class _Item:
    """One span ``[start, end)`` of a sibling list. ``segs`` is None for a span that may be
    grouped with its neighbours; otherwise the span is settled as these segments. ``node`` is
    the tree node behind a groupable span (None in a flat cut)."""

    start: int
    end: int
    segs: tuple[Segment, ...] | None = None
    node: Node | None = None


#: Settles a groupable span ``(start, end, node)``: segments, or None to keep it groupable.
_Fix = Callable[[int, int, Node | None], list[Segment] | None]
#: The segments of an opened element's content, ``[inner_start, inner_end)``.
_Inner = Callable[[Node], list[Segment]]
#: The segments of one run of groupable items (they cover the run's first start to last end).
_RunCut = Callable[[list[_Item]], list[Segment]]


def cut_html(q: str, target_chars: int) -> list[Segment]:
    """Cut ``q`` into balanced units of at most ``target_chars`` characters, cutting only
    between nodes.

    Neighbouring top-level nodes are grouped into the fewest, then most even, units; the
    whitespace between units and at the edges is copied. A node longer than the target, or an
    element whose subtree holds an opaque span, is opened: its tags are copied and its children
    grouped the same way. Opaque spans are copied. A text node longer than the target is cut by
    :func:`~ltbridge.core.text_cut.cut_text`; a void or childless element longer than the
    target stays one unit. Malformed markup is cut flat (see :func:`_flat_items`); a flat span
    longer than the target is cut like plain text but only outside its tags (see
    :func:`_cut_span`), so a sent piece never holds part of a tag.

    Every sent segment is :data:`KIND_HTML`. Invariant: ``"".join(s.text for s in result) ==
    q``.
    """
    target = max(1, target_chars)

    def fix(s: int, e: int, node: Node | None) -> list[Segment] | None:
        if e - s <= target:
            return None
        if node is not None and node.kind == "element" and node.children:
            return _opened(q, node, inner(node))
        if node is None or node.kind == "text":
            return _cut_span(q[s:e], target)
        return [unit(q[s:e], KIND_HTML)]

    def inner(node: Node) -> list[Segment]:
        items = _items(q, node.children, inner, fix)
        return _emit(q, node.inner_start, node.inner_end, items, group)

    def group(run: list[_Item]) -> list[Segment]:
        units = _units(run)
        nxt = _next_content(units, None)
        every = [True] * len(units)
        k = _min_pieces(units, target, every, nxt)[0]
        return _run_segments(q, units, _cuts_within(units, target, k, every, nxt, None))

    nodes = _tree(q)
    items = _flat_items(q, fix) if nodes is None else _items(q, nodes, inner, fix)
    return _emit(q, 0, len(q), items, group)


def repair_html(text: str, max_parts: int = MAX_REPAIR_PARTS) -> list[Segment] | None:
    """Repair step 1: cut a failed unit at block boundaries into at most ``max_parts``
    balanced parts.

    From the top level down: a level whose siblings have an allowed boundary (between two
    siblings either of which is a block element or a ``br``/``hr``) is cut into ``min(max_parts,
    spans)`` balanced parts at allowed boundaries only; a level that is one element plus
    whitespace is descended into, its tags copied; an inline-only level gives None. Opaque spans
    are copied and split the level; an element holding one is opened. Malformed markup is cut
    flat at block tags and ``br``/``hr``. A part without letters rides with a neighbour.

    An opaque span is a cut of its own, whatever the level: an inline-only level that holds one
    (``Hello <b>x</b> <!-- c --> world``) is cut there, and every stretch between opaque spans
    is at least one part, so the result may hold more than ``max_parts`` sent parts.

    Returns None when no cut gives at least two sent parts, or ``max_parts < 2``. Invariant:
    ``"".join(s.text for s in result) == text``.
    """
    if max_parts < 2:
        return None

    def inner(node: Node) -> list[Segment]:
        items = _items(text, node.children, inner)
        return _repair_blocks(text, node.inner_start, node.inner_end, items, max_parts)

    def level(nodes: list[Node] | tuple[Node, ...], lo: int, hi: int) -> list[Segment] | None:
        items = _items(text, nodes, inner)
        units = [it for it in items if it.segs is None]
        barrier = len(units) < len(items)
        if barrier or any(_allowed(a, b) for a, b in pairwise(units)):
            return _repair_blocks(text, lo, hi, items, max_parts)
        node = units[0].node if len(units) == 1 else None
        if node is None or node.kind != "element" or not node.children:
            return None
        sub = level(node.children, node.inner_start, node.inner_end)
        if sub is None:
            return None
        around = [copy(text[lo : node.start]), *_opened(text, node, sub), copy(text[node.end : hi])]
        return _nonempty(around)

    nodes = _tree(text)
    if nodes is None:
        segs: list[Segment] | None = _repair_blocks(
            text, 0, len(text), _flat_items(text), max_parts
        )
    else:
        segs = level(nodes, 0, len(text))
    if segs is None or sum(s.send for s in segs) < 2:
        return None
    return segs


def html_text_runs(text: str) -> list[Segment]:
    """Repair step 2: every markup token is copied; every text token is sent on its own as a
    :data:`KIND_RUN` unit, its edge whitespace copied (a run without letters is copied).

    Works on any markup, malformed included. Invariant: ``"".join(s.text for s in result) ==
    text``.
    """
    out: list[Segment] = []
    for tok in tokenize_html(text):
        piece = text[tok.start : tok.end]
        out.extend(edge_split(piece, KIND_RUN) if tok.kind == "text" else [copy(piece)])
    return out


def halve_html(text: str) -> list[Segment] | None:
    """Cut ``text`` in two for the count rule.

    Several top-level nodes: two balanced groups between them. A single element with children
    is opened (tags copied) and its children halved; a single text node is halved by
    :func:`~ltbridge.core.text_cut.halve_text`. Opaque spans are copied and split the level (each
    stretch between them is one group, so there may be more than two sent parts); an element
    holding one is opened. Malformed markup is halved over its flat spans the same way, and a
    single flat span only outside its tags (see :func:`_halve_span`).

    Returns None for a void, a childless element, an opaque span, a single tag, a text under 2
    characters, or anything else with no part to send. Invariant: ``"".join(s.text for s in
    result) == text``.
    """

    def inner(node: Node) -> list[Segment]:
        # The items are built once: building them again after a None would redo every nested
        # opened element, twice per level.
        items = _items(text, node.children, inner)
        lo, hi = node.inner_start, node.inner_end
        return from_items(items, lo, hi) or _emit(text, lo, hi, items, whole)

    def whole(run: list[_Item]) -> list[Segment]:
        return _run_segments(text, _units(run), [])

    def halves(run: list[_Item]) -> list[Segment]:
        units = _units(run)
        nxt = _next_content(units, None)
        span = units[-1][1] - units[0][0]
        return _run_segments(
            text, units, _cuts_within(units, span, 2, [True] * len(units), nxt, None)
        )

    def single(item: _Item) -> list[Segment] | None:
        node = item.node
        if node is not None and node.kind == "element" and node.children:
            sub = level(node.children, node.inner_start, node.inner_end)
            return None if sub is None else _opened(text, node, sub)
        if node is None or node.kind == "text":
            return _halve_span(text[item.start : item.end])
        return None

    def from_items(items: list[_Item], lo: int, hi: int) -> list[Segment] | None:
        units = [it for it in items if it.segs is None]
        if len(units) == 1:
            sub = single(units[0])
            if sub is None:
                return None
            items = [_Item(it.start, it.end, tuple(sub)) if it is units[0] else it for it in items]
        # One run of two or more nodes is halved; several runs (split by opaque spans) are
        # already two or more parts, each run one group.
        runs = sum(1 for block in _blocks(items) if block[0].segs is None)
        segs = _emit(text, lo, hi, items, halves if runs == 1 else whole)
        return segs if any(s.send for s in segs) else None

    def level(nodes: list[Node] | tuple[Node, ...], lo: int, hi: int) -> list[Segment] | None:
        return from_items(_items(text, nodes, inner), lo, hi)

    nodes = _tree(text)
    if nodes is None:
        return from_items(_flat_items(text), 0, len(text))
    return level(nodes, 0, len(text))


def split_opaque(segments: list[Segment]) -> list[Segment]:
    """Take opaque spans out of sent segments.

    Every sent segment whose text holds an opaque token (a comment, doctype, CDATA section or
    whole ``script``/``style`` element, however many line breaks it spans) is replaced by those
    tokens as copies and each stretch between them as ``edge_split(stretch, segment.kind)``;
    every other segment is kept as is. Invariant: the joined text is unchanged.
    """
    out: list[Segment] = []
    for seg in segments:
        tokens = tokenize_html(seg.text) if seg.send else []
        if not any(t.kind == "opaque" for t in tokens):
            out.append(seg)
            continue
        pos = 0
        for tok in tokens:
            if tok.kind == "opaque":
                out.extend(edge_split(seg.text[pos : tok.start], seg.kind))
                out.append(copy(seg.text[tok.start : tok.end]))
                pos = tok.end
        out.extend(edge_split(seg.text[pos:], seg.kind))
    return out


# --- a span that may hold tags, cut like plain text but never inside a tag --------------------


def _cut_span(q: str, target: int) -> list[Segment]:
    """:func:`~ltbridge.core.text_cut.cut_text` for a :data:`KIND_HTML` span that may hold
    tags, cut only outside them.

    The gaps are those of plain text (paragraph, line, sentence, whitespace) that lie in the
    span's text tokens; a stretch still too long without one is cut between its tokens and, inside
    a text token, at character boundaries outside a character reference. A tag token is never
    cut: one longer than ``target`` is a piece of its own, and the stretches around it are
    balanced as usual. A span without tags is ``cut_text(q, target, KIND_HTML)``. Invariant:
    ``"".join(s.text for s in result) == q``.
    """
    tokens = tokenize_html(q)
    if all(t.kind == "text" for t in tokens):
        return cut_text(q, target, KIND_HTML)
    start = len(q) - len(q.lstrip())
    end = len(q.rstrip())
    if end - start <= target:
        return edge_split(q, KIND_HTML)
    gaps = _span_gaps(q, tokens, start, end)
    units = _span_units(q, tokens, gaps, start, end, target)
    cuts: set[int] = set()
    m = len(units)
    i = 0
    while i < m:
        if units[i][1] - units[i][0] > target:  # a tag longer than the target
            cuts.update(b for b in (i - 1, i) if 0 <= b < m - 1)
            i += 1
            continue
        j = i
        while j < m and units[j][1] - units[j][0] <= target:
            j += 1
        cuts.update(i + b for b in _run_cuts(q, units[i:j], gaps, start, target))
        i = j
    return _segments(q, units, sorted(cuts), KIND_HTML)


def _run_cuts(q: str, run: list[_Unit], gaps: list[_Gap], start: int, target: int) -> list[int]:
    """``cut_text``'s balanced, heading-aware cut choice over ``run`` (units that each fit)."""
    content: list[bool] | None = [has_letters(q[s:e], KIND_HTML) for s, e, _ in run]
    if not any(content or []):
        content = None
    headings = _heading_cuts(q, gaps, start, run, KIND_HTML)
    cuts = _balanced_cuts(run, target, headings, content)
    if isinstance(cuts, str):
        cuts = _balanced_cuts(run, target, headings, None)
    if isinstance(cuts, str):  # unreachable: every unit fits alone, so cutting after each does
        cuts = list(range(len(run) - 1))
    return cuts


def _span_gaps(q: str, tokens: list[Token], start: int, end: int) -> list[_Gap]:
    """The plain-text gaps of ``q[start:end]`` that lie in a text token (none inside a tag)."""
    texts = [(t.start, t.end) for t in tokens if t.kind == "text"]
    text_starts = [s for s, _ in texts]
    out: list[_Gap] = []
    for gap in _text_gaps(q, start, end):
        k = bisect.bisect_right(text_starts, gap[0]) - 1
        if k >= 0 and gap[1] <= texts[k][1]:
            out.append(gap)
    return out


def _span_units(
    q: str, tokens: list[Token], gaps: list[_Gap], start: int, end: int, max_chars: int
) -> list[_Unit]:
    """``q[start:end]`` cut into units of at most ``max_chars`` (a longer tag excepted), with
    the strongest gap level that works inside each block, like ``text_cut._text_units``; a
    stretch without any gap that is too long is cut into its tokens, and a text token longer
    than ``max_chars`` at character boundaries."""
    units: list[_Unit] = []
    gap_starts = [g[0] for g in gaps]
    tok_starts = [t.start for t in tokens]

    def atoms(s: int, e: int, follow: int) -> None:
        first = max(0, bisect.bisect_right(tok_starts, s) - 1)
        pieces: list[tuple[int, int]] = []
        for tok in tokens[first:]:
            if tok.start >= e:
                break
            a, b = max(tok.start, s), min(tok.end, e)
            if a >= b:
                continue
            if tok.kind == "text":
                prev = a
                for point in _char_cuts(q, a, b, max_chars, KIND_HTML):
                    pieces.append((prev, point))
                    prev = point
                pieces.append((prev, b))
            else:
                pieces.append((a, b))
        for a, b in pieces[:-1]:
            units.append((a, b, _CHARACTER))
        units.append((pieces[-1][0], pieces[-1][1], follow))

    def cut(s: int, e: int, level: int, follow: int) -> None:
        if e - s <= max_chars:
            units.append((s, e, follow))
            return
        if level >= _CHARACTER:
            atoms(s, e, follow)
            return
        lo = bisect.bisect_right(gap_starts, s)
        hi = bisect.bisect_left(gap_starts, e)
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


def _halve_span(text: str) -> list[Segment] | None:
    """:func:`~ltbridge.core.text_cut.halve_text` for a :data:`KIND_HTML` span that may hold
    tags: the best gap near the middle among those in its text tokens (same score), else the
    middle character when it falls in a text token (outside a character reference), else the
    token boundary nearest the middle. The middle is that of the stretch from the first letter
    to the last, so a run of tags at one end does not pull the cut away from the text. None
    when no cut leaves two non-empty parts: a single tag or a text under 2 characters."""
    tokens = tokenize_html(text)
    if all(t.kind == "text" for t in tokens):
        return halve_text(text, KIND_HTML)
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    if end - start < 2:
        return None
    letters = [
        i for t in tokens if t.kind == "text" for i in range(t.start, t.end) if text[i].isalpha()
    ]
    lo, hi = (letters[0], letters[-1] + 1) if letters else (start, end)
    half = (hi - lo) / 2
    best: tuple[int, int] | None = None
    best_score = 0.0
    for g_start, g_end, level in _span_gaps(text, tokens, start, end):
        score = abs(g_start - lo - half) + level * _LEVEL_PENALTY * len(text)
        if best is None or score < best_score:
            best, best_score = (g_start, g_end), score
    if best is None:
        mid = lo + (hi - lo) // 2
        tok = next(t for t in tokens if t.start <= mid < t.end)
        if tok.kind == "text" and tok.start < mid:
            point = _outside_entity(text, tok.start, mid, tok.end - 1, KIND_HTML)
        else:  # mid inside a tag (or at a token's start): the nearer edge of that token
            point = min((tok.start, tok.end), key=lambda p: (abs(p - mid), p))
            if not start < point < end:
                point = max(tok.start, tok.end) if point == tok.start else tok.start
        if not start < point < end:
            return None
        best = (point, point)
    units = [(start, best[0], _CHARACTER), (best[1], end, _PARAGRAPH)]
    return _segments(text, units, [0], KIND_HTML)


# --- shared machinery -------------------------------------------------------------------------


def _tree(q: str) -> list[Node] | None:
    """``parse_html(q)``, or None when it is malformed or nested deeper than
    :data:`MAX_TREE_DEPTH`."""
    nodes = parse_html(q)
    if nodes is None:
        return None
    stack = [(node, 1) for node in nodes]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_TREE_DEPTH:
            return None
        stack.extend((child, depth + 1) for child in node.children)
    return nodes


def _holds_opaque(node: Node) -> bool:
    """True when an opaque node is anywhere under ``node``."""
    stack = list(node.children)
    while stack:
        child = stack.pop()
        if child.kind == "opaque":
            return True
        stack.extend(child.children)
    return False


def _is_break(node: Node | None) -> bool:
    """A block element or a ``br``/``hr``: a repair may cut on either side of it."""
    if node is None:
        return True  # a span of a flat cut: the cut points are block tags already
    if node.kind == "element":
        return node.name in BLOCK_TAGS
    return node.kind == "void" and node.name in BREAK_TAGS


def _allowed(a: _Item, b: _Item) -> bool:
    return _is_break(a.node) or _is_break(b.node)


def _opened(q: str, node: Node, inner: list[Segment]) -> list[Segment]:
    """An element with its tags copied around ``inner`` (the segments of its content)."""
    return _nonempty(
        [copy(q[node.start : node.inner_start]), *inner, copy(q[node.inner_end : node.end])]
    )


def _nonempty(segs: list[Segment]) -> list[Segment]:
    return [s for s in segs if s.text]


def _items(
    q: str, nodes: list[Node] | tuple[Node, ...], inner: _Inner, fix: _Fix | None = None
) -> list[_Item]:
    """The items of one sibling list: an opaque node is a copy; an element holding an opaque
    node is opened with ``inner``; a whitespace-only text node is left out (it is a gap); any
    other node is groupable (a text node without its edge whitespace) unless ``fix`` settles it.
    """
    items: list[_Item] = []
    for node in nodes:
        if node.kind == "opaque":
            items.append(_Item(node.start, node.end, (copy(q[node.start : node.end]),)))
            continue
        if node.kind == "element" and _holds_opaque(node):
            items.append(_Item(node.start, node.end, tuple(_opened(q, node, inner(node)))))
            continue
        s, e = node.start, node.end
        if node.kind == "text":
            s, e = _stripped(q, s, e)
            if s == e:
                continue
        settled = fix(s, e, node) if fix is not None else None
        items.append(_Item(s, e, None if settled is None else tuple(settled), node))
    return items


def _flat_items(q: str, fix: _Fix | None = None) -> list[_Item]:
    """Malformed markup cut flat, whatever the nesting: before every block start tag, after
    every block end tag and every ``br``/``hr``, and around every opaque token (a copy). Each
    span without its edge whitespace is groupable unless ``fix`` settles it."""
    items: list[_Item] = []
    cur = 0

    def close(at: int) -> None:
        nonlocal cur
        s, e = _stripped(q, cur, at)
        if s < e:
            settled = fix(s, e, None) if fix is not None else None
            items.append(_Item(s, e, None if settled is None else tuple(settled)))
        cur = at

    for tok in tokenize_html(q):
        if tok.kind == "opaque":
            close(tok.start)
            items.append(_Item(tok.start, tok.end, (copy(q[tok.start : tok.end]),)))
            cur = tok.end
        elif tok.kind == "start" and tok.name in BLOCK_TAGS:
            close(tok.start)
        elif (tok.kind == "end" and tok.name in BLOCK_TAGS) or (
            tok.kind == "start" and tok.name in BREAK_TAGS
        ):
            close(tok.end)
    close(len(q))
    return items


def _stripped(q: str, s: int, e: int) -> tuple[int, int]:
    """``[s, e)`` without its edge whitespace (``(e, e)`` when it is all whitespace)."""
    piece = q[s:e]
    core = piece.strip()
    if not core:
        return e, e
    start = s + len(piece) - len(piece.lstrip())
    return start, start + len(core)


def _blocks(items: list[_Item]) -> list[list[_Item]]:
    """``items`` as blocks: each settled item alone, each run of groupable items together."""
    blocks: list[list[_Item]] = []
    for item in items:
        if item.segs is None and blocks and blocks[-1][0].segs is None:
            blocks[-1].append(item)
        else:
            blocks.append([item])
    return blocks


def _emit(q: str, lo: int, hi: int, items: list[_Item], run_cut: _RunCut) -> list[Segment]:
    """The segments of ``q[lo:hi]``: settled items as they are, each run of groupable items cut
    by ``run_cut``, and the whitespace before, between and after them copied."""
    out: list[Segment] = []
    pos = lo
    for block in _blocks(items):
        out.append(copy(q[pos : block[0].start]))
        segs = block[0].segs
        out.extend(run_cut(block) if segs is None else segs)
        pos = block[-1].end
    out.append(copy(q[pos:hi]))
    return _nonempty(out)


def _units(run: list[_Item]) -> list[_Unit]:
    return [(it.start, it.end, _GAP_LEVEL) for it in run]


def _run_segments(q: str, units: list[_Unit], cuts: list[int] | None) -> list[Segment]:
    """``units`` (a run) cut after each index in ``cuts``: sent :data:`KIND_HTML` groups with
    the whitespace between them copied; covers the first unit's start to the last unit's end.
    ``cuts`` is None only when a caller asked for a bound its units do not fit: a bug, so it
    fails loudly rather than change the output's shape."""
    assert cuts is not None, "every caller's units fit the bound it asked for"
    s0 = units[0][0]
    shifted = [(s - s0, e - s0, level) for s, e, level in units]
    return _segments(q[s0 : units[-1][1]], shifted, cuts, KIND_HTML)


def _repair_blocks(q: str, lo: int, hi: int, items: list[_Item], max_parts: int) -> list[Segment]:
    """``q[lo:hi]`` cut for a repair: each run of groupable items is merged into spans at its
    allowed boundaries (a span without letters joins a neighbour), and the runs together get
    ``max(runs, min(max_parts, spans))`` balanced parts, each extra part going to the run whose
    parts are longest."""
    runs = [block for block in _blocks(items) if block[0].segs is None]
    spans = [_letter_spans(q, run) for run in runs]
    parts = [1] * len(runs)
    extra = min(max_parts, sum(len(s) for s in spans)) - len(runs)
    for _ in range(max(0, extra)):
        open_runs = [i for i in range(len(runs)) if parts[i] < len(spans[i])]
        if not open_runs:
            break
        i = max(open_runs, key=lambda j: (spans[j][-1][1] - spans[j][0][0]) / parts[j])
        parts[i] += 1
    plan = {run[0].start: (span, k) for run, span, k in zip(runs, spans, parts)}

    def run_cut(run: list[_Item]) -> list[Segment]:
        units, k = plan[run[0].start]
        bound = units[-1][1] - units[0][0]
        nxt = _next_content(units, None)
        cuts = _cuts_within(units, bound, k, [True] * len(units), nxt, None)
        return _run_segments(q, units, cuts)

    return _emit(q, lo, hi, items, run_cut)


def _letter_spans(q: str, run: list[_Item]) -> list[_Unit]:
    """A run merged into spans at its allowed boundaries; a span without letters joins the
    span with letters before it (the next one when it leads). One span when none has
    letters."""
    spans: list[_Unit] = []
    for prev, item in zip([None, *run], run):
        if prev is not None and not _allowed(prev, item):
            spans[-1] = (spans[-1][0], item.end, _GAP_LEVEL)
        else:
            spans.append((item.start, item.end, _GAP_LEVEL))
    merged: list[_Unit] = []
    lead: int | None = None
    for s, e, level in spans:
        if has_letters(q[s:e], KIND_HTML):
            merged.append((s if lead is None else lead, e, level))
            lead = None
        elif merged:
            merged[-1] = (merged[-1][0], e, level)
        elif lead is None:
            lead = s
    return merged or [(run[0].start, run[-1].end, _GAP_LEVEL)]
