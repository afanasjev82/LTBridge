"""Optional pieces of an HTML request: the texts of copied tags and the strings of scripts
(design parts A and B, 10.13-14, 10.17; fix wave rulings 17 to 21).

A copied segment of a cut ``format=html`` text that holds tags can carry text attributes
(``title``, ``alt``, ...). :func:`defer` reads each one whose value, decoded as a browser decodes
it (:func:`~ltbridge.core.html_attrs.attr_value`), is plain text
(:func:`~ltbridge.core.html_attrs.plain_text`) and holds a letter into a :class:`Deferred`. The
runner sends the values in batches (:func:`batches`) after all visible text, as numbered lines
(:func:`batch_text`), takes an answer only when each line keeps its number and passes the value
rules (:func:`answer_lines`, :func:`value_ok`), and stores the accepted ones in
:attr:`Deferred.values`. :meth:`Deferred.render` writes them back escaped, so an answer cannot
make markup or end its attribute. With script texts on, a copy that is one JavaScript or JSON
script with a string that can be taken (:func:`~ltbridge.core.script_text.takeable`) gets a
:class:`ScriptSlot`; the runner sends its body and stores the merged body
(:func:`~ltbridge.core.script_text.merge_script`) in :attr:`Deferred.body`. Pure functions, no
engine.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from ..core.html_attrs import attr_value, plain_text, start_tags, tag_attrs, text_attrs
from ..core.html_tree import raw_bounds, tokenize_html
from ..core.script_text import script_kind, takeable
from ..core.text_scripts import text_amount

#: A character reference as written: ``&name;``, ``&#n;`` or ``&#xh;``.
_CHARREF = re.compile(r"&(?:[A-Za-z][A-Za-z0-9]*|#[0-9]+|#[xX][0-9A-Fa-f]+);")
#: Characters that an answer value never holds (:func:`value_ok`); LF is checked apart.
_BAD_CHARS = frozenset("<>\x7f\u2028\u2029" + "".join(chr(c) for c in range(0x20) if c != 0x0A))


@dataclass(frozen=True)
class AttrSlot:
    """One text attribute value of a copied segment.

    ``source[start:end]`` is the raw value (references not decoded). ``value`` is the value
    that a browser reads (:func:`~ltbridge.core.html_attrs.attr_value`) without its edge
    whitespace: the text that is sent. ``lead`` and ``trail`` are the decoded edge whitespace,
    put back around the answer.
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
    :func:`~ltbridge.core.script_text.script_kind` and whose body holds a string that can be
    taken (:func:`~ltbridge.core.script_text.takeable`); else None."""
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
        (attr_value(text[a.start : a.end]) for a in tag_attrs(text, 0, start) if a.name == "type"),
        None,
    )
    kind = script_kind(type_value)
    if kind not in ("js", "json") or not takeable(text[start:end], kind):
        return None
    return ScriptSlot(start, end, kind)


def defer(text: str, *, scripts: bool = False) -> Deferred | None:
    """The optional pieces of the copied segment ``text``, or None when it has none.

    With ``scripts`` (the runner passes ``html_script_texts and html_texts``) a ``text`` that is
    one JavaScript or JSON script with a string that can be taken gets its script slot
    (:func:`_script_slot`). Else the pieces are the text attributes of every start tag that have
    a quoted value whose decoded value (:func:`~ltbridge.core.html_attrs.attr_value`) holds a
    letter and is plain text (:func:`~ltbridge.core.html_attrs.plain_text`). Every other value
    stays as its source bytes and is not a piece.
    """
    if scripts:
        script = _script_slot(text)
        if script is not None:
            return Deferred(text, script=script)
    slots: list[AttrSlot] = []
    for name, start, end in start_tags(text):
        for a in text_attrs(text, name, tag_attrs(text, start, end)):
            if not a.quote:
                continue
            decoded = attr_value(text[a.start : a.end])
            if not any(ch.isalpha() for ch in decoded) or not plain_text(decoded):
                continue
            value = decoded.strip()
            lead = decoded[: len(decoded) - len(decoded.lstrip())]
            slots.append(AttrSlot(a.start, a.end, lead, value, decoded[len(lead) + len(value) :]))
    return Deferred(text, tuple(slots)) if slots else None


def _multiline(value: str) -> bool:
    return len(value.splitlines()) > 1


def batch_text(batch: Sequence[str]) -> str:
    """The request text of ``batch``: one value as it is; two or more as one line for each
    value, ``[k] value`` with ``k`` from 1 in order (ruling 18)."""
    if len(batch) == 1:
        return batch[0]
    return "\n".join(f"[{k}] {v}" for k, v in enumerate(batch, 1))


def batches(
    values: Sequence[str],
    fits: Callable[[str], bool] | None = None,
    max_values: int = 20,
    max_chars: int = 2000,
) -> list[list[str]]:
    """The values in document order, each once, in batches of at most ``max_values`` values.

    The :func:`batch_text` of a batch of two or more values has at most ``max_chars``
    characters, and ``fits`` (the byte test of the optional call, numbers counted) is True for
    it. A value with a line break is alone. A value that is alone over ``max_chars`` is still a
    batch; a value whose own text does not ``fit`` is in no batch (it is not sent).
    """
    out: list[list[str]] = []
    current: list[str] = []

    def close() -> None:
        nonlocal current
        if current:
            out.append(current)
            current = []

    def ok(batch: list[str]) -> bool:
        text = batch_text(batch)
        if len(batch) > 1 and len(text) > max_chars:
            return False
        return fits is None or fits(text)

    for value in dict.fromkeys(values):
        if fits is not None and not fits(value):
            continue
        if _multiline(value):
            close()
            out.append([value])
            continue
        if current and (len(current) >= max_values or not ok([*current, value])):
            close()
        current.append(value)
    close()
    return out


def value_ok(source: str, answer: str) -> bool:
    """True when ``answer`` can stand for the sent value ``source`` (ruling 18, B3).

    The answer holds a letter; it holds no ``<``, no ``>``, no character below U+0020 (an LF
    only when ``source`` holds one), no U+007F, U+2028 or U+2029; it holds no character
    reference (``&name;``, ``&#n;``, ``&#xh;``) that ``source`` does not hold; its text amount
    (:func:`~ltbridge.core.text_scripts.text_amount`) is at least one fifth of the amount of
    ``source``; and its length is at most ``5 * len(source) + 20``.
    """
    if len(answer) > 5 * len(source) + 20 or text_amount(answer) < text_amount(source) // 5:
        return False
    if not any(ch.isalpha() for ch in answer):
        return False
    if "\n" in answer and "\n" not in source:
        return False
    if any(ch in _BAD_CHARS for ch in answer):
        return False
    return set(_CHARREF.findall(answer)) <= set(_CHARREF.findall(source))


def split_lines(answer: str, n: int) -> list[str] | None:
    """The stripped lines of ``answer``; None when there are not ``n`` or one is empty."""
    lines = [line.strip() for line in answer.strip().splitlines()]
    if len(lines) != n or not all(lines):
        return None
    return lines


def _numbered_lines(answer: str, n: int) -> list[str] | None:
    """The texts of the ``n`` numbered lines of ``answer``: exactly ``n`` lines that are not
    empty, line ``k`` starts with ``[k]`` and one or more spaces; else None."""
    rows = [line.strip() for line in answer.splitlines() if line.strip()]
    if len(rows) != n:
        return None
    out: list[str] = []
    for k, row in enumerate(rows, 1):
        prefix = f"[{k}]"
        rest = row[len(prefix) :]
        if not row.startswith(prefix) or not rest.startswith(" "):
            return None
        out.append(rest.lstrip(" "))
    return out


def _same_text(line: str) -> str:
    """``line`` with each whitespace run made one space, stripped and casefolded: two answer
    lines with an equal result are the same text (R-1, check D M-c)."""
    return " ".join(line.split()).casefold()


def answer_lines(batch: Sequence[str], answer: str) -> list[str] | None:
    """The answer of each value of ``batch``, or None when ``answer`` does not fit it.

    A batch that is one value with a line break (:func:`batches` sends it alone) takes the
    whole stripped answer, because a faithful answer to it has more than one line. A batch of
    one other value takes :func:`split_lines` with one line. A batch of two or more values takes
    one numbered line for each value (:func:`_numbered_lines`); because the values of a batch
    are different, two lines with the same text (compared by :func:`_same_text`: whitespace
    runs collapsed and ``casefold()``) make it None (R-1, check D M-c).
    Each answer must pass :func:`value_ok` against its value, or the whole batch is None.
    """
    lines: list[str] | None
    if len(batch) == 1 and _multiline(batch[0]):
        whole = answer.strip()
        lines = [whole] if whole else None
    elif len(batch) == 1:
        lines = split_lines(answer, 1)
    else:
        lines = _numbered_lines(answer, len(batch))
        if lines is not None and len({_same_text(line) for line in lines}) != len(lines):
            lines = None  # R-1: two different values got the same text
    if lines is None or not all(value_ok(s, v) for s, v in zip(batch, lines, strict=True)):
        return None
    return lines


def rendered(parts: Sequence[str | Deferred]) -> list[str]:
    """Each part as text, a :class:`Deferred` with its accepted answers in place."""
    return [p.render() if isinstance(p, Deferred) else p for p in parts]


def as_source(parts: Sequence[str | Deferred]) -> list[str]:
    """Each part as text, a :class:`Deferred` as its source."""
    return [p.source if isinstance(p, Deferred) else p for p in parts]
