"""Reading the attributes of HTML start tags: text attributes and protected attributes.

Pure functions, standard library only. :func:`tag_attrs` reads the attributes of one start tag
as :func:`~ltbridge.core.html_tree.tokenize_html` delimits it, with the rules of
``html_tree._tag_end``: a quote opens a value only after ``=`` and optional HTML whitespace, and
an unquoted value ends at whitespace or ``>``. :func:`attr_value` decodes a value as a browser
reads it. A *text attribute* holds text that a person reads (:func:`text_attrs`). A *free
attribute* (:data:`FREE_ATTRS`) is neither text nor protected. Every other attribute is
*protected*. :func:`protected_attrs` gives one entry for each start tag (:func:`tag_entry`):
its name, its protected attributes and the names of its text attributes that have a value, so
that a check can prove that an answer kept each tag with its attributes (proof C).
"""

from __future__ import annotations

import html
import html.entities
import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from ltbridge.core.html_tree import (
    _ASCII_LOWER,
    _BROWSER_NAME_END,
    _HTML_SPACE,
    _STRAY_START,
    _TAG_NAME,
    MENDABLE_TAGS,
    RAW_TAGS,
    _mended_name,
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
#: Elements whose ``title`` is not a text attribute: it names a style sheet set.
_STYLE_SHEET_TAGS: frozenset[str] = frozenset({"style", "link"})

#: The character references that ``html.unescape`` decodes (the same expression).
_CHARREF = re.compile(r"&(#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[^\t\n\f <&#;]{1,32};?)")
_ASCII_ALNUM = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")
#: What makes a value not plain text (:func:`plain_text`).
_NOT_PLAIN = re.compile(
    r"[{}<>\\`]|\[\[|\]\]|://|[%$][A-Za-z0-9{]|[\x00-\x09\x0b\x0c\x0e-\x1f\x7f\u2028\u2029]"
)

#: One proof C entry: the browser name of a start tag, its protected attributes as
#: ``(name, decoded value)`` sorted by name (stable), and the sorted names of its text
#: attributes whose decoded value holds a character that is not whitespace.
TagEntry = tuple[str, tuple[tuple[str, str], ...], tuple[str, ...]]


def _charref(text: str, m: re.Match[str]) -> str:
    """The decoded reference ``m`` of the attribute value ``text`` (see :func:`attr_value`)."""
    name = m.group(1)
    if name[0] != "#":
        table = html.entities.html5
        if name in table:
            matched, after = name, text[m.end() : m.end() + 1]
        else:
            # The longest name of the table that starts the reference, as html.unescape finds.
            x = next((x for x in range(len(name) - 1, 1, -1) if name[:x] in table), 0)
            if x == 0:
                return m.group()
            matched, after = name[:x], name[x]
        if not matched.endswith(";") and (after == "=" or after in _ASCII_ALNUM):
            return m.group()
    return html.unescape(m.group())


def attr_value(raw: str) -> str:
    """The value that a browser reads from ``raw``, the text of an attribute value as written.

    CRLF and a lone CR become LF. Character references are decoded as ``html.unescape``
    decodes them, with one exception (WHATWG HTML 13.2.5.73): a named reference that does not
    end with ``;`` stays as written when the next character is ``=`` or an ASCII letter or
    digit (``?a&region=1`` stays, ``a &copy b`` gives ``a © b``).
    """
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    if "&" not in text:
        return text
    return _CHARREF.sub(lambda m: _charref(text, m), text)


def plain_text(value: str) -> bool:
    """False when the decoded ``value`` holds a mark of code, a template or an address: one of
    ``{ } < >``, a backslash, a backtick, ``[[``, ``]]``, ``://``, a ``%`` or ``$`` directly
    before an ASCII letter, digit or ``{``, a control character other than LF and CR (a tab is
    such a character: the value rules of an answer refuse it, R-3), U+007F, U+2028 or U+2029.
    Else True."""
    return _NOT_PLAIN.search(value) is None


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


def start_tags(text: str, *, mended: bool = False) -> Iterator[tuple[str, int, int]]:
    """``(browser name, start, end)`` of each start tag of ``text``, in text order: each
    ``start`` token, and the start tag of each opaque ``script``/``style`` token. With
    ``mended`` the name is the mended name
    (:func:`~ltbridge.core.html_tree.mended_tag_counts`: ``<tr">`` is a ``tr``; ``script`` and
    ``style`` are not in :data:`~ltbridge.core.html_tree.MENDABLE_TAGS` and keep their browser
    name)."""
    name_of = _mended_name if mended else browser_name
    for tok in tokenize_html(text):
        if tok.kind == "start":
            yield name_of(text, tok), tok.start, tok.end
        elif tok.kind == "opaque" and tok.name in RAW_TAGS:
            bounds = raw_bounds(text, tok)
            if bounds is not None:
                yield name_of(text, tok), tok.start, bounds[0]


def _keyword(text: str, attrs: Sequence[Attr], name: str) -> str:
    """The decoded value (:func:`attr_value`) of the first attribute ``name``, in ASCII lower
    case and not stripped; ``""`` when there is none.

    A browser does not strip these values: the ``type`` keyword of an ``input`` and the
    ``name`` of a ``meta`` are compared ASCII case-insensitively as written, so
    ``type=" submit"`` is not a button. ``property`` (Open Graph) is not part of the HTML
    standard; it is read in the same way, so a value with edge whitespace is not text.
    """
    for a in attrs:
        if a.name == name:
            return attr_value(text[a.start : a.end]).translate(_ASCII_LOWER)
    return ""


def text_attrs(text: str, name: str, attrs: Sequence[Attr]) -> list[Attr]:
    """The text attributes among ``attrs``, the attributes of one tag whose name is ``name``:
    a name in :data:`TEXT_ATTRS` (but not ``title`` of a ``style`` or ``link``, which names a
    style sheet set); ``value`` of an ``input`` whose ``type`` is in :data:`BUTTON_TYPES` and
    that has no ``name`` attribute (with a name the value is form data); ``content`` of a
    ``meta`` whose ``name`` or ``property`` is in :data:`META_TEXT`. Any quote form."""
    button = (
        name == "input"
        and _keyword(text, attrs, "type") in BUTTON_TYPES
        and all(a.name != "name" for a in attrs)
    )
    described = name == "meta" and (
        _keyword(text, attrs, "name") in META_TEXT or _keyword(text, attrs, "property") in META_TEXT
    )
    titled = name not in _STYLE_SHEET_TAGS
    return [
        a
        for a in attrs
        if (a.name in TEXT_ATTRS and (titled or a.name != "title"))
        or (button and a.name == "value")
        or (described and a.name == "content")
    ]


def tag_entry(text: str, name: str, start: int, end: int) -> TagEntry | None:
    """The proof C entry of the start tag ``text[start:end]`` whose browser name is ``name``.

    ``(name, protected, texts)``: ``protected`` holds ``(attribute name, attr_value)`` of each
    attribute that is not a text attribute (:func:`text_attrs`) and not in :data:`FREE_ATTRS`,
    sorted by name with a stable sort (two attributes of one name keep their order; an
    attribute with no value has ``""``); ``texts`` holds the sorted names of the text
    attributes whose decoded value holds a character that is not whitespace. None when both
    are empty, except for a ``script`` or ``style`` start tag (browser name), which always has
    an entry.
    """
    attrs = tag_attrs(text, start, end)
    texts = text_attrs(text, name, attrs)
    protected = sorted(
        (
            (a.name, attr_value(text[a.start : a.end]))
            for a in attrs
            if a.name not in FREE_ATTRS and a not in texts
        ),
        key=lambda pair: pair[0],
    )
    named = sorted(a.name for a in texts if attr_value(text[a.start : a.end]).strip())
    if not protected and not named and name not in RAW_TAGS:
        return None
    return name, tuple(protected), tuple(named)


def protected_attrs(text: str, *, mended: bool = False) -> Counter[TagEntry]:
    """Count the :func:`tag_entry` of each :func:`start_tags` tag of ``text`` that has one.

    Proof C compares these counts tag by tag: an attribute that moves to another tag, two
    values that change places between tags, a dropped or emptied text attribute and a
    ``script`` start tag that gets another name all change them; whole tags that change places
    and attributes that change order inside one tag do not. With ``mended`` each entry has the
    mended name of its tag (:func:`start_tags`), for a comparison with a malformed source
    (:func:`~ltbridge.core.html_tree.is_malformed`)."""
    counts: Counter[TagEntry] = Counter()
    for name, start, end in start_tags(text, mended=mended):
        entry = tag_entry(text, name, start, end)
        if entry is not None:
            counts[entry] += 1
    return counts


def stray_entries(text: str) -> Counter[TagEntry]:
    """Count the proof C entries of the unterminated start tags in the text tokens of ``text``
    (see :func:`~ltbridge.core.html_tree.stray_markup_count`), each read as if a ``>`` closed
    it where the next ``<`` or the end of its text token is: ``<td x='1'<b>`` gives the entry
    of ``<td x='1'>``. The name is the mended name: the tokenizer name when it is in
    :data:`~ltbridge.core.html_tree.MENDABLE_TAGS`, else the browser name. An answer to a
    malformed source that closes such a tag may hold this entry (proof C of
    :func:`~ltbridge.core.checks.check_structure`)."""
    counts: Counter[TagEntry] = Counter()
    for t in tokenize_html(text):
        if t.kind != "text":
            continue
        for m in _STRAY_START.finditer(text, t.start, t.end):
            nxt = text.find("<", m.end(), t.end)
            tag = text[m.start() : t.end if nxt < 0 else nxt] + ">"
            name = m.group(1).translate(_ASCII_LOWER)
            if name not in MENDABLE_TAGS:
                end = _BROWSER_NAME_END.search(tag, 1)
                name = tag[1 : end.start() if end else len(tag)].translate(_ASCII_LOWER)
            entry = tag_entry(tag, name, 0, len(tag))
            if entry is not None:
                counts[entry] += 1
    return counts
