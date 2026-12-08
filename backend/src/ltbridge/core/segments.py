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
        text = html.unescape(text)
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


def sent_text(segment: Segment) -> str:
    """The text the engine receives for this segment."""
    return html.unescape(segment.text) if segment.kind == KIND_RUN else segment.text


def render_answer(segment: Segment, answer: str) -> str:
    """The answer as it goes into the joined result."""
    out = answer.strip()
    return html.escape(out, quote=False) if segment.kind == KIND_RUN else out
