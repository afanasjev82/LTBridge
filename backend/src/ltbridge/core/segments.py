"""Segment model: a source span that is either sent to the engine or copied verbatim."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from ltbridge.core import html_tree

KIND_TEXT = "text"
KIND_HTML = "html"
# A text run of HTML repair step 2: sent as plain text with entities decoded, answer escaped.
KIND_RUN = "run"

PARAGRAPH_BREAK = re.compile(r"\n\s*\n")


@dataclass(frozen=True)
class Segment:
    """One span of the source. ``text`` is exact; ``send=False`` means copied unchanged."""

    text: str
    send: bool
    kind: str = KIND_TEXT


def has_letters(text: str, kind: str) -> bool:
    """True when the span holds at least one alphabetic character once markup is dropped."""
    if kind == KIND_HTML:
        text = html_tree.strip_markup(text)
    elif kind == KIND_RUN:
        text = html_tree.unescape(text)
    return any(ch.isalpha() for ch in text)


def copy(text: str) -> Segment:
    """A span copied verbatim into the answer."""
    return Segment(text, False, KIND_TEXT)


def unit(text: str, kind: str) -> Segment:
    """A span sent to the engine, unless it has no letters (then it is copied)."""
    return Segment(text, has_letters(text, kind), kind)


def edge_split(text: str, kind: str) -> list[Segment]:
    """Copy the leading and trailing whitespace; the core becomes a unit."""
    core = text.strip()
    if not core:
        return [copy(text)] if text else []
    start = len(text) - len(text.lstrip())
    end = start + len(core)
    parts = [copy(text[:start]), unit(core, kind), copy(text[end:])]
    return [p for p in parts if p.text]


def _run_edges(segment: Segment) -> tuple[str, str, str]:
    """A text run decoded and cut into ``(leading whitespace, core, trailing whitespace)``.

    Decoding can put whitespace at the edges that the raw run does not show (``&nbsp;``,
    ``&#160;``); it is kept out of the sent text and put back around the answer.
    """
    decoded = html_tree.unescape(segment.text)
    core = decoded.strip()
    if not core:
        return decoded, "", ""
    start = len(decoded) - len(decoded.lstrip())
    return decoded[:start], core, decoded[start + len(core) :]


def sent_text(segment: Segment) -> str:
    """The text the engine receives for this segment.

    A :data:`KIND_RUN` is sent decoded, without the whitespace decoding leaves at its edges.
    """
    return _run_edges(segment)[1] if segment.kind == KIND_RUN else segment.text


def render_answer(segment: Segment, answer: str) -> str:
    """The answer as it goes into the joined result.

    A :data:`KIND_RUN` answer gets the run's decoded edge whitespace back around it and is
    escaped, so a source ``&nbsp;`` at an edge comes back as the character it stands for.
    """
    out = answer.strip()
    if segment.kind != KIND_RUN:
        return out
    lead, _core, trail = _run_edges(segment)
    return html.escape(lead + out + trail, quote=False)
