"""The first cut of a text, shared by the translation runner and the plan route.

Pure functions of the text and the format. No Litestar import.
"""

from __future__ import annotations

from collections.abc import Callable

from ..core.html_cut import cut_html, split_opaque
from ..core.html_tree import has_tags
from ..core.segments import KIND_TEXT, Segment, copy
from ..core.text_cut import cut_text

Cutter = Callable[[str, str], "list[Segment] | None"]


def structure_applies(q: str, fmt: str) -> bool:
    """True when paragraphs and lines apply (text, or html without any tag); else tags do."""
    return fmt == "text" or not has_tags(q)


def by_stretch(segment: Segment, cutter: Cutter, *, html: bool) -> list[Segment] | None:
    """``cutter`` applied to each send stretch of the unit; None when nothing was cut.

    For an ``html`` request the opaque spans (comments, ``script``/``style`` blocks) are
    taken out first and copied, so no cut can fall inside one and none is ever sent.
    """
    pieces = split_opaque([segment]) if html else [segment]
    changed = len(pieces) > 1
    out: list[Segment] = []
    for piece in pieces:
        cut = cutter(piece.text, piece.kind) if piece.send else None
        if cut is None:
            out.append(piece)
        else:
            out.extend(cut)
            changed = True
    if not changed or not any(s.send for s in out):
        return None
    return out


def first_cut(q: str, piece: int, *, fmt: str, structure: bool) -> list[Segment]:
    """The first cut of a text that does not fit, into pieces of about ``piece`` chars."""
    if not structure:
        return cut_html(q, piece)
    whole = Segment(q, True, KIND_TEXT)
    html = fmt == "html"
    cut = by_stretch(whole, lambda text, kind: cut_text(text, piece, kind, html=html), html=html)
    return [copy(q)] if cut is None else cut
