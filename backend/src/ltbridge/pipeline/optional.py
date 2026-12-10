"""Optional pieces of an HTML request: the texts of copied tags and the strings of scripts
(design parts A and B, 10.13-14, 10.17).

A copied segment of a cut ``format=html`` text that holds tags can carry text attributes
(``title``, ``alt``, ...). :func:`defer` reads them into a :class:`Deferred`; the runner sends
their values in batches (:func:`batches`) after all visible text, splits each answer into its
lines (:func:`split_lines`) and stores the accepted ones in :attr:`Deferred.values`.
:meth:`Deferred.render` writes them back escaped, so an answer cannot make markup or end its
attribute. A copy that is one JavaScript or JSON script gets a :class:`ScriptSlot`; the runner
sends its body and stores the merged body (:func:`~ltbridge.core.script_text.merge_script`) in
:attr:`Deferred.body`. Pure functions, no engine.
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass, field

from ..core.html_attrs import start_tags, tag_attrs, text_attrs
from ..core.html_tree import raw_bounds, tokenize_html
from ..core.script_text import script_kind
from ..core.segments import KIND_RUN, KIND_TEXT, has_letters


@dataclass(frozen=True)
class AttrSlot:
    """One text attribute value of a copied segment.

    ``source[start:end]`` is the raw value (entities not decoded). ``value`` is the decoded
    value without its edge whitespace: the text that is sent. ``lead`` and ``trail`` are the
    decoded edge whitespace, put back around the answer.
    """

    start: int
    end: int
    lead: str
    value: str
    trail: str


@dataclass(frozen=True)
class ScriptSlot:
    """The body of the script that is a copied segment: ``source[start:end]``, with its edge
    whitespace. ``kind`` is ``"js"`` or ``"json"`` (:func:`~ltbridge.core.script_text.script_kind`).
    """

    start: int
    end: int
    kind: str


@dataclass
class Deferred:
    """A copied segment whose optional pieces are translated after the visible text.

    ``values`` maps a sent value to its accepted answer; ``body`` is the merged script body.
    """

    source: str
    attrs: tuple[AttrSlot, ...] = ()
    script: ScriptSlot | None = None
    values: dict[str, str] = field(default_factory=dict)
    body: str | None = None

    def render(self) -> str:
        """``source`` with each accepted answer put in place, escaped with its quotes."""
        edits: list[tuple[int, int, str]] = [
            (s.start, s.end, html.escape(s.lead + self.values[s.value] + s.trail, quote=True))
            for s in self.attrs
            if s.value in self.values
        ]
        if self.script is not None and self.body is not None:
            edits.append((self.script.start, self.script.end, self.body))
        out: list[str] = []
        pos = 0
        for start, end, text in sorted(edits):
            out.append(self.source[pos:start])
            out.append(text)
            pos = end
        out.append(self.source[pos:])
        return "".join(out)


def _script_slot(text: str) -> ScriptSlot | None:
    """The body of ``text`` when it is exactly one ``script`` element whose start tag has a
    :func:`~ltbridge.core.script_text.script_kind` and whose body holds a letter; else None."""
    tokens = tokenize_html(text)
    if len(tokens) != 1:
        return None
    tok = tokens[0]
    if tok.kind != "opaque" or tok.name != "script" or tok.start != 0 or tok.end != len(text):
        return None
    bounds = raw_bounds(text, tok)
    if bounds is None:  # pragma: no cover - a script token has a body
        return None
    start, end = bounds
    type_value = next(
        (
            html.unescape(text[a.start : a.end])
            for a in tag_attrs(text, 0, start)
            if a.name == "type"
        ),
        None,
    )
    kind = script_kind(type_value)
    if kind is None or not has_letters(text[start:end], KIND_TEXT):
        return None
    return ScriptSlot(start, end, kind)


def defer(text: str) -> Deferred | None:
    """The text attributes of every start tag of the copied segment ``text`` that have a
    quoted value with a letter, and the script slot when ``text`` is one JavaScript or JSON
    script whose body holds a letter (:func:`_script_slot`); None when there is neither."""
    script = _script_slot(text)
    if script is not None:
        return Deferred(text, script=script)
    slots: list[AttrSlot] = []
    for name, start, end in start_tags(text):
        for a in text_attrs(text, name, tag_attrs(text, start, end)):
            raw = text[a.start : a.end]
            if not a.quote or not has_letters(raw, KIND_RUN):
                continue
            decoded = html.unescape(raw)
            value = decoded.strip()
            lead = decoded[: len(decoded) - len(decoded.lstrip())]
            slots.append(AttrSlot(a.start, a.end, lead, value, decoded[len(lead) + len(value) :]))
    return Deferred(text, tuple(slots)) if slots else None


def _multiline(value: str) -> bool:
    return len(value.splitlines()) > 1


def batches(values: Sequence[str], max_values: int = 20, max_chars: int = 2000) -> list[list[str]]:
    """The values in document order, each once, in batches of at most ``max_values`` values
    and ``max_chars`` characters joined with ``"\\n"``; a value with a line break is alone."""
    out: list[list[str]] = []
    current: list[str] = []
    chars = 0
    for value in dict.fromkeys(values):
        if _multiline(value):
            if current:
                out.append(current)
                current, chars = [], 0
            out.append([value])
            continue
        size = len(value) + (1 if current else 0)
        if current and (len(current) >= max_values or chars + size > max_chars):
            out.append(current)
            current, chars, size = [], 0, len(value)
        current.append(value)
        chars += size
    if current:
        out.append(current)
    return out


def split_lines(answer: str, n: int) -> list[str] | None:
    """The stripped lines of ``answer``; None when there are not ``n`` or one is empty."""
    lines = [line.strip() for line in answer.strip().splitlines()]
    if len(lines) != n or not all(lines):
        return None
    return lines


def answer_lines(batch: Sequence[str], answer: str) -> list[str] | None:
    """The answer of each value of ``batch``, or None when ``answer`` does not fit it.

    A batch that is one value with a line break (:func:`batches` sends it alone) takes the
    whole stripped answer, because a faithful answer to it has more than one line. Every other
    batch takes :func:`split_lines` with one line for each value.
    """
    if len(batch) == 1 and _multiline(batch[0]):
        whole = answer.strip()
        return [whole] if whole else None
    return split_lines(answer, len(batch))


def rendered(parts: Sequence[str | Deferred]) -> list[str]:
    """Each part as text, a :class:`Deferred` with its accepted answers in place."""
    return [p.render() if isinstance(p, Deferred) else p for p in parts]


def as_source(parts: Sequence[str | Deferred]) -> list[str]:
    """Each part as text, a :class:`Deferred` as its source."""
    return [p.source if isinstance(p, Deferred) else p for p in parts]
