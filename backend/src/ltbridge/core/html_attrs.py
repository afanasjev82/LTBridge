"""Reading the attributes of HTML start tags: text attributes and protected attributes.

Pure functions, standard library only. :func:`tag_attrs` reads the attributes of one start tag
as :func:`~ltbridge.core.html_tree.tokenize_html` delimits it, with the rules of
``html_tree._tag_end``: a quote opens a value only after ``=`` and optional HTML whitespace, and
an unquoted value ends at whitespace or ``>``. A *text attribute* holds text that a person reads
(:func:`text_attrs`). A *free attribute* (:data:`FREE_ATTRS`) is neither text nor protected.
Every other attribute is *protected*: :func:`protected_attrs` counts them, so that a check can
prove that an answer kept each one.
"""

from __future__ import annotations

import html
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from ltbridge.core.html_tree import (
    _ASCII_LOWER,
    _HTML_SPACE,
    _TAG_NAME,
    RAW_TAGS,
    browser_name,
    raw_bounds,
    tokenize_html,
)

#: Attributes whose value is text on any element.
TEXT_ATTRS: frozenset[str] = frozenset(
    {
        "title",
        "alt",
        "placeholder",
        "label",
        "summary",
        "abbr",
        "aria-label",
        "aria-description",
        "aria-placeholder",
        "aria-roledescription",
        "aria-valuetext",
    }
)
#: Attributes that are neither text nor protected: a translation may change them.
FREE_ATTRS: frozenset[str] = frozenset({"lang", "xml:lang", "dir"})
#: ``name`` or ``property`` values of a ``<meta>`` whose ``content`` is text.
META_TEXT: frozenset[str] = frozenset(
    {
        "description",
        "keywords",
        "og:title",
        "og:description",
        "og:site_name",
        "twitter:title",
        "twitter:description",
    }
)
#: ``type`` values of an ``<input>`` whose ``value`` is text (the label of a button).
BUTTON_TYPES: frozenset[str] = frozenset({"button", "submit", "reset"})


@dataclass(frozen=True)
class Attr:
    """One attribute of a start tag.

    ``name`` is in ASCII lower case. ``text[start:end]`` is the value as written (entities not
    decoded); ``start == end`` when the attribute has no value. ``quote`` is ``'"'``, ``"'"``,
    or ``""`` for an unquoted value or no value.
    """

    name: str
    start: int
    end: int
    quote: str


def tag_attrs(text: str, start: int, end: int) -> list[Attr]:
    """The attributes of the start tag ``text[start:end]``, in text order.

    The tag is one start tag as the tokenizer delimits it. Reading starts after the tag name of
    the tokenizer, in the states of ``html_tree._tag_end``. Characters that follow that name with
    no whitespace or ``/`` between (``_`` in ``<details_>``) are part of the name a browser reads
    (:func:`~ltbridge.core.html_tree.browser_name`), so the first attribute read there is not
    returned.
    """
    m = _TAG_NAME.match(text, start + 1, end)
    pos = m.end() if m else start + 1
    stop = end - 1 if end > pos and text[end - 1] == ">" else end
    attrs: list[Attr] = []
    # The tail of the tag name: dropped when it is read as the first attribute.
    tail = pos < stop and text[pos] not in _HTML_SPACE and text[pos] != "/"
    name_start = name_end = -1  # the attribute read last, not yet emitted
    in_name = False  # inside the characters of that name
    before_value = False  # after its "=" and optional whitespace
    unquoted = False  # inside an unquoted value
    quote = ""  # inside a quoted value
    value_start = 0

    def emit(first: int, last: int, q: str) -> None:
        """Close the pending attribute with the value ``text[first:last]``."""
        nonlocal name_start, tail
        if tail:
            tail = False
        else:
            name = text[name_start:name_end].translate(_ASCII_LOWER)
            attrs.append(Attr(name, first, last, q))
        name_start = -1

    for i in range(pos, stop):
        ch = text[i]
        if quote:
            if ch == quote:
                emit(value_start, i, quote)
                quote = ""
            continue
        if before_value:
            if ch in "\"'":
                quote = ch
                value_start = i + 1
                before_value = False
            elif ch not in _HTML_SPACE:
                unquoted = True
                value_start = i
                before_value = False
            continue
        if unquoted:
            if ch in _HTML_SPACE:
                emit(value_start, i, "")
                unquoted = False
            continue
        if in_name and (ch in _HTML_SPACE or ch == "/" or ch == "="):
            in_name = False
            name_end = i
        if ch == "=" and name_start != -1:
            before_value = True
        elif ch == "/":
            if name_start != -1:
                emit(name_end, name_end, "")
        elif ch not in _HTML_SPACE and not in_name:
            # A new name: a leading "=" and quotes are name characters.
            if name_start != -1:
                emit(name_end, name_end, "")
            name_start = i
            in_name = True
    if in_name:
        name_end = stop
    if quote or unquoted:
        emit(value_start, stop, quote)
    elif before_value:
        emit(stop, stop, "")
    elif name_start != -1:
        emit(name_end, name_end, "")
    return attrs


def start_tags(text: str) -> Iterator[tuple[str, int, int]]:
    """``(browser name, start, end)`` of each start tag of ``text``, in text order: each
    ``start`` token, and the start tag of each opaque ``script``/``style`` token."""
    for tok in tokenize_html(text):
        if tok.kind == "start":
            yield browser_name(text, tok), tok.start, tok.end
        elif tok.kind == "opaque" and tok.name in RAW_TAGS:
            bounds = raw_bounds(text, tok)
            if bounds is not None:
                yield browser_name(text, tok), tok.start, bounds[0]


def _keyword(text: str, attrs: Sequence[Attr], name: str) -> str:
    """The decoded value of the first attribute ``name``, stripped of HTML whitespace and in
    ASCII lower case; ``""`` when there is none."""
    for a in attrs:
        if a.name == name:
            value = html.unescape(text[a.start : a.end])
            return value.strip(_HTML_SPACE).translate(_ASCII_LOWER)
    return ""


def text_attrs(text: str, name: str, attrs: Sequence[Attr]) -> list[Attr]:
    """The text attributes among ``attrs``, the attributes of one tag whose name is ``name``:
    a name in :data:`TEXT_ATTRS`; ``value`` of an ``input`` whose ``type`` is in
    :data:`BUTTON_TYPES`; ``content`` of a ``meta`` whose ``name`` or ``property`` is in
    :data:`META_TEXT`. Any quote form."""
    button = name == "input" and _keyword(text, attrs, "type") in BUTTON_TYPES
    described = name == "meta" and (
        _keyword(text, attrs, "name") in META_TEXT or _keyword(text, attrs, "property") in META_TEXT
    )
    return [
        a
        for a in attrs
        if a.name in TEXT_ATTRS
        or (button and a.name == "value")
        or (described and a.name == "content")
    ]


def protected_attrs(text: str) -> Counter[tuple[str, str, str]]:
    """Count ``(tag name, attribute name, decoded value)`` of every attribute of every
    :func:`start_tags` tag that is not a text attribute (:func:`text_attrs`) and not in
    :data:`FREE_ATTRS`. An attribute with no value counts with ``""``."""
    counts: Counter[tuple[str, str, str]] = Counter()
    for name, start, end in start_tags(text):
        attrs = tag_attrs(text, start, end)
        texts = set(text_attrs(text, name, attrs))
        for a in attrs:
            if a.name in FREE_ATTRS or a in texts:
                continue
            counts[(name, a.name, html.unescape(text[a.start : a.end]))] += 1
    return counts
