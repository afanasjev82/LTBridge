"""Reading HTML for loss-proof translation: a tolerant tokenizer and a strict tree parser.

Pure functions, standard library only. :func:`tokenize_html` never raises: its tokens cover the
text exactly, in order. Its rules are those of the smartech-translate proxy's HTML cutter: a
``<`` not followed by a tag name is text (``a < b``, ``<3``); a ``>`` inside a quoted attribute
value does not end a tag, and a quote opens a value only right after ``=`` and optional HTML
whitespace; a comment ends at the first ``-->`` or ``--!>`` (``<!-->`` and ``<!--->`` are
complete empty comments); ``script`` and ``style`` contents are skipped unparsed up to their
closing tag. Unterminated markup is text: a ``<`` whose tag meets another ``<`` (outside a
quoted value) or the end of the text before its ``>`` is a literal character, and reading goes
on right after it, so a stray ``if a <b then`` hides nothing. :func:`parse_html` builds a tree
only from well-formed markup and returns None otherwise.
"""

from __future__ import annotations

import html
import re
from collections import Counter
from dataclasses import dataclass

#: Block elements: a text may be cut after one of them.
BLOCK_TAGS: frozenset[str] = frozenset(
    {
        "p",
        "div",
        "ul",
        "ol",
        "table",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "blockquote",
        "section",
        "article",
        "pre",
        "tr",
        "td",
        "th",
        "li",
        "dt",
        "dd",
        "thead",
        "tbody",
        "tfoot",
        "dl",
        "caption",
        "figure",
        "figcaption",
        "header",
        "footer",
        "nav",
        "aside",
        "main",
        "address",
        "details",
        "summary",
    }
)
#: Void elements: never closed.
VOID_TAGS: frozenset[str] = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
#: Void elements that are themselves a cut point.
BREAK_TAGS: frozenset[str] = frozenset({"br", "hr"})
#: Elements whose content is raw text, skipped unparsed up to the closing tag.
RAW_TAGS: frozenset[str] = frozenset({"script", "style"})

_TAG_NAME = re.compile(r"[A-Za-z][A-Za-z0-9:-]*")
#: The end of a comment: ``-->``, or ``--!>`` (HTML spec, incorrectly closed comment).
_COMMENT_CLOSE = re.compile(r"--!?>")
#: Whitespace of the HTML tokenizer (tab, LF, FF, CR, space). ``str.isspace`` is wider: a
#: no-break space or a vertical tab is an ordinary character inside a tag.
_HTML_SPACE = " \t\n\f\r"
_CDATA_OPEN = "<![CDATA["
_CDATA_CLOSE = re.compile(re.escape("]]>"))
_GT = re.compile(">")
#: The closing tag of a raw element: its exact name, then whitespace, ``/`` or ``>``.
_RAW_CLOSE: dict[str, re.Pattern[str]] = {
    name: re.compile(rf"</{name}(?=[ \t\n\f\r/>])", re.IGNORECASE) for name in RAW_TAGS
}

#: ``opening_tag_counts`` name of an opaque token that is not a raw element.
_COMMENT_NAME = "!--"
_DOCTYPE_NAME = "!doctype"
_CDATA_NAME = "![cdata["


@dataclass(frozen=True)
class Token:
    """One token of a text: ``text[start:end]``.

    ``kind`` is ``"text"``, ``"start"`` (start tag), ``"end"`` (end tag) or ``"opaque"`` (a
    comment, CDATA section, ``<!...>``, ``<?...>``, or a whole ``script``/``style`` element).
    Unterminated markup is text (see :func:`_markup_at`). ``name`` is the lower-cased tag name of
    a tag or raw element; ``self_closing`` marks a start tag ending in a ``/>`` whose ``/`` is not
    part of an attribute value.
    """

    kind: str
    start: int
    end: int
    name: str = ""
    self_closing: bool = False


@dataclass(frozen=True)
class Node:
    """One node of a parsed tree: ``text[start:end]``.

    ``kind`` is ``"element"``, ``"void"``, ``"text"`` or ``"opaque"``. For an element,
    ``[start, inner_start)`` is its start tag, ``[inner_start, inner_end)`` its content and
    ``[inner_end, end)`` its end tag.
    """

    kind: str
    start: int
    end: int
    name: str = ""
    inner_start: int = 0
    inner_end: int = 0
    children: tuple[Node, ...] = ()


def _tag_end(text: str, pos: int, *, over_lt: bool = False) -> tuple[int, bool]:
    """``(index of the > closing the tag whose attributes start at pos, self-closing)``,
    skipping quoted attribute values; ``(-1, False)`` when the end of the text comes first
    (inside a quoted value or not) or a ``<`` appears outside a quoted value first.

    A quote opens a quoted value only right after ``=`` and optional HTML whitespace (the HTML
    tokenizer's "before attribute value" state); anywhere else it is an ordinary character. The
    tag is self-closing when the ``>`` directly follows a ``/`` read outside an attribute value
    (``<br/>``, ``<a b="x"/>``); the ``/`` of an unquoted value (``<a href=/>``) is not one.

    With ``over_lt`` a ``<`` is an ordinary character of the tag, as it is for a browser.
    """
    quote = ""
    named = False  # an attribute name was read and no value yet: "=" starts its value
    before_value = False  # after that "=" and optional whitespace
    unquoted = False  # inside an unquoted attribute value
    slash = False  # the previous character was a "/" outside a value
    for i in range(pos, len(text)):
        ch = text[i]
        if quote:
            if ch == quote:
                quote = ""  # back to "before attribute name"
            continue
        if ch == ">":
            return i, slash
        if ch == "<" and not over_lt:
            return -1, False
        slash = False
        if before_value:
            if ch in "\"'":
                quote = ch
                before_value = False
            elif ch not in _HTML_SPACE:
                before_value = False
                unquoted = True
        elif unquoted:
            if ch in _HTML_SPACE:
                unquoted = False
        elif ch == "=" and named:
            named = False
            before_value = True
        elif ch == "/":
            named = False
            slash = True
        elif ch not in _HTML_SPACE:
            named = True  # a name character, quotes and a leading "=" included
    return -1, False


def _markup_at(text: str, lt: int, finder: _Finder) -> Token | None:
    """The markup token starting at the ``<`` at ``lt``; None when that ``<`` is text.

    Unterminated markup is text: a tag that meets a ``<`` (outside a quoted value) or the end of
    the text before its ``>``, a comment, CDATA section or ``<!...>``/``<?...>`` without its
    close, and a ``script``/``style`` element without its closing tag. Only that ``<`` is
    decided here; the caller reads on from the character after it, so one stray ``<b`` cannot
    hide the rest of the text.
    """
    if text.startswith("<!-->", lt) or text.startswith("<!--->", lt):
        # An abruptly closed empty comment (HTML spec): it ends at its own ">".
        return Token("opaque", lt, text.index(">", lt + 4) + 1)
    if text.startswith("<!--", lt):
        span = finder.find(_COMMENT_CLOSE, lt + 4)
        return Token("opaque", lt, span[1]) if span else None
    if text.startswith(_CDATA_OPEN, lt):
        span = finder.find(_CDATA_CLOSE, lt + len(_CDATA_OPEN))
        return Token("opaque", lt, span[1]) if span else None
    nxt = text[lt + 1 : lt + 2]
    if nxt in ("!", "?"):
        span = finder.find(_GT, lt)
        return Token("opaque", lt, span[1]) if span else None
    closing = nxt == "/"
    m = _TAG_NAME.match(text, lt + 2 if closing else lt + 1)
    if m is None:
        return None  # a literal "<" in the text, e.g. "a < b"
    name = m.group().lower()
    gt, self_closing = _tag_end(text, m.end())
    if gt == -1:
        return None  # e.g. "if a <b then <i>": the "<b" is text
    if closing:
        return Token("end", lt, gt + 1, name)
    if name in RAW_TAGS and not self_closing:
        # The closing tag must name this element exactly: "</script-x>" does not close it.
        end = finder.raw_close(name, gt + 1)
        return None if end is None else Token("opaque", lt, end, name)
    return Token("start", lt, gt + 1, name, self_closing)


class _Finder:
    """``pattern.search(text, pos)`` as ``(start, end)`` or None, remembering the last answer
    per pattern: the tokenizer asks with growing ``pos``, so an unterminated comment repeated a
    thousand times costs one scan of the text, not a thousand."""

    def __init__(self, text: str) -> None:
        self.text = text
        self._memo: dict[re.Pattern[str], tuple[int, tuple[int, int] | None]] = {}
        #: Per raw element name: (asked position, start of the closer found or None, result).
        self._raw: dict[str, tuple[int, int | None, int | None]] = {}

    def find(self, pattern: re.Pattern[str], pos: int) -> tuple[int, int] | None:
        memo = self._memo.get(pattern)
        if memo is not None:
            asked, span = memo
            if asked <= pos and (span is None or span[0] >= pos):
                return span
        m = pattern.search(self.text, pos)
        span = m.span() if m else None
        self._memo[pattern] = (pos, span)
        return span

    def raw_close(self, name: str, pos: int) -> int | None:
        """The index after the ``>`` of the first closing tag of raw element ``name`` at or
        after ``pos`` that really closes (its :func:`_tag_end` is not -1); None when none does.

        Whether a closer closes depends only on its own position, so the last answer per name
        holds for any later ``pos`` not after the closer it found (for every later ``pos`` when
        none was found): many unclosed openers cost one scan of the text, not one each.
        """
        memo = self._raw.get(name)
        if memo is not None:
            asked, found, result = memo
            if asked <= pos and (found is None or pos <= found):
                return result
        pattern = _RAW_CLOSE[name]
        at = pos
        found = result = None
        while (m := pattern.search(self.text, at)) is not None:
            gt, _ = _tag_end(self.text, m.end())
            if gt != -1:
                found, result = m.start(), gt + 1
                break
            at = m.start() + 1
        self._raw[name] = (pos, found, result)
        return result


def tokenize_html(text: str) -> list[Token]:
    """Split ``text`` into tokens covering it exactly, in order; never raises."""
    tokens: list[Token] = []
    finder = _Finder(text)
    pos = 0  # start of the pending text run
    i = 0
    while True:
        lt = text.find("<", i)
        if lt == -1:
            break
        tok = _markup_at(text, lt, finder)
        if tok is None:
            i = lt + 1
            continue
        if lt > pos:
            tokens.append(Token("text", pos, lt))
        tokens.append(tok)
        pos = i = tok.end
    if pos < len(text):
        tokens.append(Token("text", pos, len(text)))
    return tokens


def parse_html(text: str) -> list[Node] | None:
    """Return the top-level nodes of ``text``, or None when the markup is malformed.

    Malformed: an end tag that does not match the innermost open element, an element left open
    at the end, or a self-closed non-void element (``<div/>``). Unterminated markup is text.
    """
    # Each frame: the open element's start token and the children read so far.
    stack: list[tuple[Token, list[Node]]] = []
    top: list[Node] = []
    for tok in tokenize_html(text):
        siblings = stack[-1][1] if stack else top
        if tok.kind in ("text", "opaque"):
            siblings.append(Node(tok.kind, tok.start, tok.end, tok.name))
        elif tok.kind == "start":
            if tok.name in VOID_TAGS:
                siblings.append(Node("void", tok.start, tok.end, tok.name))
            elif tok.self_closing:
                return None
            else:
                stack.append((tok, []))
        else:  # "end"
            if not stack or stack[-1][0].name != tok.name:
                return None
            open_tok, children = stack.pop()
            parent = stack[-1][1] if stack else top
            parent.append(
                Node(
                    "element",
                    open_tok.start,
                    tok.end,
                    tok.name,
                    open_tok.end,
                    tok.start,
                    tuple(children),
                )
            )
    if stack:
        return None
    return top


def has_markup(text: str) -> bool:
    """True when ``text`` holds at least one tag, comment or other markup."""
    return any(t.kind != "text" for t in tokenize_html(text))


def has_tags(text: str) -> bool:
    """True when ``text`` holds at least one start or end tag (opaque markup alone, such as a
    comment or doctype, is not a tag, and neither is unterminated markup such as ``x <y``)."""
    return any(t.kind in ("start", "end") for t in tokenize_html(text))


def _opaque_name(text: str, tok: Token) -> str:
    """The name an opaque token is counted under: a ``script``/``style`` element under its tag
    name, a comment under ``!--``, a doctype under ``!doctype``, a CDATA section under
    ``![cdata[``; ``""`` (not counted) for any other ``<!...>`` or ``<?...>``."""
    if tok.name:
        return tok.name
    if text.startswith("<!--", tok.start):
        return _COMMENT_NAME
    if text.startswith(_CDATA_OPEN, tok.start):
        return _CDATA_NAME
    if text[tok.start + 2 : tok.start + 9].lower() == "doctype":
        return _DOCTYPE_NAME
    return ""


def opening_tag_counts(text: str, opaque: bool = True) -> Counter[str]:
    """Count start tags by name, void and self-closing ones included, and, when ``opaque``,
    the opaque tokens that have a name (see :func:`_opaque_name`): a whole-text answer that
    drops a script, a style block, a comment, a doctype or a CDATA section then counts fewer."""
    counts: Counter[str] = Counter()
    for tok in tokenize_html(text):
        if tok.kind == "start":
            counts[tok.name] += 1
        elif tok.kind == "opaque" and opaque and (name := _opaque_name(text, tok)):
            counts[name] += 1
    return counts


#: What ends a tag name in a browser: HTML whitespace, ``/`` or ``>``.
_BROWSER_NAME_END = re.compile(r"[\t\n\f\r />]")
_ASCII_LOWER = str.maketrans(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "abcdefghijklmnopqrstuvwxyz",
)


def browser_name(text: str, tok: Token) -> str:
    """The tag name a browser reads for the start or end tag ``tok``: the characters after
    ``<`` or ``</`` up to the first tab, line feed, form feed, carriage return, space, ``/`` or
    ``>``, with ASCII letters lower-cased (other letters keep their case). For an opaque
    ``script``/``style`` token it reads the name of its start tag."""
    pos = tok.start + (2 if tok.kind == "end" else 1)
    m = _BROWSER_NAME_END.search(text, pos, tok.end)
    end = m.start() if m else tok.end
    return text[pos:end].translate(_ASCII_LOWER)


def raw_bounds(text: str, tok: Token) -> tuple[int, int] | None:
    """``(index after the > of the start tag, index of the < of the closer)`` of the opaque
    ``script``/``style`` token ``tok``: the bounds of its body. None for every other token.

    The closer is the first match of the element's closing tag after the start tag whose
    :func:`_tag_end` is not -1, the test of :meth:`_Finder.raw_close` that ended the token.
    """
    if tok.kind != "opaque" or tok.name not in RAW_TAGS:
        return None
    m = _TAG_NAME.match(text, tok.start + 1)
    if m is None:  # pragma: no cover - the tokenizer read a tag name here
        return None
    gt, _ = _tag_end(text, m.end())
    body = gt + 1
    pattern = _RAW_CLOSE[tok.name]
    at = body
    while (close := pattern.search(text, at, tok.end)) is not None:
        if _tag_end(text, close.end())[0] != -1:
            return body, close.start()
        at = close.start() + 1
    return None  # pragma: no cover - the tokenizer found this closer


def tag_counts(text: str) -> tuple[Counter[str], Counter[str]]:
    """``(start tags, end tags)`` of ``text``: the tokens of :func:`tokenize_html` of ``kind``
    ``"start"`` and ``"end"``, each counted under its browser name (:func:`browser_name`).
    Opaque tokens are not counted, and unterminated markup is text.

    The browser name, not the tokenizer's ``name``: the tokenizer ends a name at the first
    character that is not a letter, a digit, ``:`` or ``-``, so it reads ``</details_>``,
    ``</details.x>`` and ``</p`` + U+00A0 + ``>`` as ``details`` and ``p``. A browser reads
    the name up to whitespace, ``/`` or ``>``: these tags close nothing, and the rest of the
    page stays in the open element. The same holds for a start tag: ``<title_>`` is not a
    ``title``, and an answer that turns it into one must change the count. For a well-formed
    tag the two names are the same.

    Names in :data:`VOID_TAGS` (tested on the browser name) are left out of both counters: a
    void element has no content, so an added or dropped one cannot hide text (a dropped one
    still fails :func:`opening_tag_counts` in markup mode)."""
    starts: Counter[str] = Counter()
    ends: Counter[str] = Counter()
    for tok in tokenize_html(text):
        if tok.kind not in ("start", "end"):
            continue
        name = browser_name(text, tok)
        if name in VOID_TAGS:
            continue
        if tok.kind == "start":
            starts[name] += 1
        else:
            ends[name] += 1
    return starts, ends


#: A ``<`` that opens markup: before an ASCII letter, ``/`` and an ASCII letter, ``!`` or ``?``.
_MARKUP_OPEN = re.compile(r"<(?:[A-Za-z]|/[A-Za-z]|[!?])")


def stray_markup_count(text: str) -> int:
    """The ``<`` in the text tokens of :func:`tokenize_html` that open markup (followed by an
    ASCII letter, by ``/`` and an ASCII letter, by ``!`` or by ``?``): markup the tokenizer
    left as text because it is unterminated. ``a < b`` and ``<3`` are not counted."""
    return sum(
        len(_MARKUP_OPEN.findall(text, t.start, t.end))
        for t in tokenize_html(text)
        if t.kind == "text"
    )


#: A ``<`` after which a browser no longer reads text: before an ASCII letter, ``/`` (any
#: character after it), ``!`` or ``?``, or at the end of the text.
_BROWSER_OPEN = re.compile(r"<(?:(/?)([A-Za-z])|[/!?]|\Z)")


def ends_open(text: str) -> bool:
    """True when ``text`` ends inside an open ``<``: text put after it could become part of a
    tag or a comment, and a browser would then hide it.

    The stripped text is read from its start by the rules of a browser, not by those of
    :func:`tokenize_html`: a ``<`` does not end an open tag (``<p <5`` is open, ``<td</td>`` is
    one closed tag), and ``<!``, ``<?`` and ``</`` before a character that is not a letter open
    a comment up to the next ``>``. The body of a ``script`` or ``style`` element is skipped.
    An element without its end tag, a ``script`` too, is not an open ``<``. ``a < b`` and
    ``<3`` are text."""
    text = text.strip()
    finder = _Finder(text)
    pos = 0
    while (m := _BROWSER_OPEN.search(text, pos)) is not None:
        lt = m.start()
        if m.group(2) is None:
            if text.startswith("<!--", lt) and not text.startswith(("<!-->", "<!--->"), lt):
                span = finder.find(_COMMENT_CLOSE, lt + 4)
            else:
                span = finder.find(_GT, lt)
            if span is None:
                return True
            pos = span[1]
            continue
        name_end = _BROWSER_NAME_END.search(text, m.start(2))
        if name_end is None:
            return True
        gt, self_closing = _tag_end(text, name_end.start(), over_lt=True)
        if gt == -1:
            return True
        pos = gt + 1
        name = text[m.start(2) : name_end.start()].translate(_ASCII_LOWER)
        if name in RAW_TAGS and not m.group(1) and not self_closing:
            closer = finder.find(_RAW_CLOSE[name], pos)
            if closer is not None:
                pos = closer[0]
    return False


#: Elements whose content a browser does not show as text: it reads what follows the start tag
#: as script data, raw text or escapable raw text up to the matching end tag (``script``,
#: ``style``, ``textarea``, ``title``, ``xmp``, ``iframe``, ``noembed``, ``noframes``,
#: ``noscript``), to the end of the document (``plaintext``), or keeps it out of the rendered
#: page (``template``).
SWALLOW_TAGS: tuple[str, ...] = (
    "script",
    "style",
    "textarea",
    "title",
    "xmp",
    "iframe",
    "noembed",
    "noframes",
    "noscript",
    "plaintext",
    "template",
)
_SWALLOW_NAMES = "|".join(SWALLOW_TAGS)
#: The markers of :func:`swallow_counts`, as alternatives tried in this order. ``re.ASCII``
#: keeps ``[A-Za-z]`` to ASCII letters under ``re.IGNORECASE`` (the long s and the
#: Kelvin sign would match it otherwise), as a browser's tag name test does.
_SWALLOW = re.compile(
    r"<!--"
    r"|-->"
    r"|<!"
    r"|<\?"
    rf"|<(?:{_SWALLOW_NAMES})(?![A-Za-z0-9])"
    rf"|</(?:{_SWALLOW_NAMES})(?=[\t\n\f\r />]|$)",
    re.IGNORECASE | re.ASCII,
)
#: The ``"</"`` key of :func:`swallow_counts`, matched inside text tokens only.
_TEXT_END_OPENER = re.compile(r"</(?!>)")


def swallow_counts(text: str) -> Counter[str]:
    """Count the markers after which a browser takes what follows as something other than
    visible text. The key is the marker as matched, lower-cased:

    - ``<!--`` opens a comment, which runs to the next ``-->`` (or to the end of the document);
    - ``-->`` closes a comment;
    - ``<!`` (any other declaration: a doctype, CDATA, ``<!x ...>``) is a bogus comment up to
      the next ``>``;
    - ``<?`` is a bogus comment up to the next ``>``;
    - ``<script``, ``<style``, ... (:data:`SWALLOW_TAGS`, not followed by an ASCII letter or
      digit, a ``/>`` ending included: ``<script/>`` opens a script) start an element whose
      content is not shown, up to its end tag or the end of the document;
    - ``</script``, ``</style``, ... are those end tags, when the name is followed by what ends
      a tag name in a browser (whitespace, ``/``, ``>`` or the end of the text); ``</title_>``
      and ``</noscript->`` are not those end tags (they are end tags of other names);
    - ``</`` is a ``</`` (not ``</>``) inside a text token of :func:`tokenize_html`: one that the
      tokenizer did not read as an end tag. That is the opener of a bogus comment (``</ x>``,
      ``</1>``, ``</`` + a non-ASCII letter: a browser hides what follows up to the next
      ``>``) or an end-tag opener with no ``>`` after it (``and</or blue.``).

    Every key except ``</`` counts on the raw text, not on :func:`tokenize_html`'s tokens, so it
    reads the source and the answer the same way, whatever the tokenizer takes for text: an
    answer that holds other counts than its source added or dropped such a marker. ``<!--`` is
    tried before ``<!``, so a comment opener counts once, under ``<!--``.

    The ``</`` key reads the text tokens because the browser reads ``</`` + an ASCII letter
    and ``</`` + any other character in two different ways only when a ``>`` ends the tag:
    with no ``>`` after it, both forms are text in the tokenizer, and a translation that turns
    ``and</or`` into the same form with Cyrillic words hides nothing more than its source.
    A real end tag (``</b>``) is an ``end`` token and is not counted here: it belongs to
    :func:`tag_counts` (rule T of
    :func:`~ltbridge.core.checks.check_structure`), which allows an added end tag (it can only
    close an element early) and stops a dropped or renamed one. A ``</`` inside a comment, a
    script or another opaque token is not in a text token and is not counted. ``</>`` is
    ignored by a browser and is not counted. Known limit: an answer that moves text into a
    comment, a script or an attribute and keeps every count is not seen by these counts; only
    the empty and short checks on visible text apply to it."""
    counts = Counter(m.group().lower() for m in _SWALLOW.finditer(text))
    openers = sum(
        len(_TEXT_END_OPENER.findall(text, t.start, t.end))
        for t in tokenize_html(text)
        if t.kind == "text"
    )
    if openers:
        counts["</"] = openers
    return counts


#: Elements whose bare start tag cannot hide the text after it, outside the containers of
#: :data:`NO_ADDED_TAG_CONTAINERS`: an answer to a mendable source may add a start tag of one
#: of these names when it mends the markup (``<tr>`` for ``<tr">``, a ``<td`` with no ``>``
#: closed as ``<td>``), except in a text that holds such a container. No name of :data:`SWALLOW_TAGS`, and no element
#: that a browser does not show as text (``svg``, ``math``, ``select``, ``details``, ...).
#: No ``table``: with a table in scope the parser ignores an end tag such as ``</div>``, so
#: the text after an added ``<table>`` moves into an open element that can hide it.
MENDABLE_TAGS: frozenset[str] = frozenset(
    {
        *("thead", "tbody", "tfoot", "tr", "th", "td", "caption"),
        *("p", "div", "span", "ul", "ol", "li", "dl", "dt", "dd"),
        *("h1", "h2", "h3", "h4", "h5", "h6"),
        *("b", "i", "u", "s", "em", "strong", "small", "sub", "sup", "a", "font"),
        *("blockquote", "pre", "code", "center", "mark"),
    }
)


#: Containers in which an added start tag of a :data:`MENDABLE_TAGS` name can hide the text
#: after it: in ``svg`` or ``math`` (foreign content) a tag such as ``<td>`` or ``<font>`` is
#: a foreign element, and its text is not drawn; in a ``select`` (the customizable select
#: parsing of Chrome) an added ``<table>`` keeps the select open past its ``</select>``, and
#: the text after it is in the select; ``datalist`` content is not shown. An answer for a
#: text that holds one of these may add no start tag (:func:`holds_no_added_tag_container`).
NO_ADDED_TAG_CONTAINERS: tuple[str, ...] = ("svg", "math", "select", "datalist")
_NO_ADDED_TAG = re.compile(
    rf"<(?:{'|'.join(NO_ADDED_TAG_CONTAINERS)})(?![A-Za-z0-9])", re.IGNORECASE | re.ASCII
)


def holds_no_added_tag_container(text: str) -> bool:
    """True when the raw ``text`` holds ``<`` and a name of :data:`NO_ADDED_TAG_CONTAINERS`
    (any case, not followed by an ASCII letter or digit), in a tag, in unterminated markup or
    in opaque markup: the reading is on the raw text, so it errs to True."""
    return _NO_ADDED_TAG.search(text) is not None


def _is_bad_tag(text: str, tok: Token) -> bool:
    """True when the start or end tag ``tok`` has a browser name (:func:`browser_name`) that
    is not its tokenizer name (``<tr">``, ``</i">``, ``<title_>``)."""
    return browser_name(text, tok) != tok.name


#: An unterminated start tag in a text token: ``<`` and a tokenizer tag name.
_STRAY_START = re.compile(r"<([A-Za-z][A-Za-z0-9:-]*)")


def _strays_end_closed(text: str, tok: Token) -> bool:
    """True when each unterminated start tag in the text token ``tok`` is directly followed by
    ``</`` (no character between its name and them) or by the end of ``text``: ``<td</td>``,
    ``<span`` at the end. ``<td<b>``, ``<span<video>``, ``<td </p>`` and ``<a href="u0"</a>``
    give False."""
    return all(
        text.startswith("</", m.end()) or m.end() == len(text)
        for m in _STRAY_START.finditer(text, tok.start, tok.end)
    )


def _malformed_token(text: str, tok: Token) -> bool:
    """True when the token ``tok`` makes ``text`` malformed: a text token that holds
    unterminated markup (:func:`stray_markup_count`) or a ``</`` (the ``"</"`` key of
    :func:`swallow_counts`), or a start or end tag whose browser name is not its tokenizer
    name (``<tr">``, ``</i">``, ``<title_>``)."""
    if tok.kind == "text":
        return bool(
            _MARKUP_OPEN.search(text, tok.start, tok.end)
            or _TEXT_END_OPENER.search(text, tok.start, tok.end)
        )
    return tok.kind in ("start", "end") and _is_bad_tag(text, tok)


def is_mendable(text: str) -> bool:
    """True when ``text`` is a simple malformed source: a token of ``text`` makes it malformed
    (unterminated markup, a start or end tag whose browser name is not its tokenizer name such
    as ``<tr">``, ``</i">`` or ``<title_>``, or a ``</`` in text), its :func:`swallow_counts`
    hold no key other than ``"</"``, and each unterminated start tag is directly followed by
    ``</`` or by the end of the text (``<td</td>``, ``<span`` at the end).

    So the raw text holds no comment opener or closer, no ``<!``, no ``<?``, and no
    ``<script``, ``<style``, ``<textarea``, ``<title`` or other :data:`SWALLOW_TAGS` marker, in
    any position (in a comment, an attribute value or the content of an element included).
    Markup that the tokenizer or a browser reads in a special way (a comment, CDATA, a script,
    a style, the content of a textarea or a title) can make a script or a style real in the
    answer that the relaxed rules do not count (round 4 review, I-1 and I-2).

    A browser reads an unterminated start tag as a real tag up to the next ``>``, with the text
    after its name as its name or its attributes. The tokenizer reads it as text, so the
    relaxed rules see neither. With text after the name (``<a href="u0"<b>``) an answer that
    closes it bare or drops it loses a protected attribute (gate review I-A). With a start tag
    after the name (``<span<video>`` is one unknown element ``span<video`` for a browser, and
    the source shows ``w2`` of ``<span<video>w2</video>``) the honest-looking mend
    ``<span><video>`` makes a real element that hides text (bare review m-2). A stray directly
    followed by ``</`` holds no protected attribute and makes no start tag real: the browser
    reads ``<td</td>`` as one tag ``td<`` with an empty attribute ``td`` (the name of the end
    tag, which the browser swallows), and the mend ``<td></td>`` adds
    only a start tag of its own name, which the relaxed rules count (a name of
    :data:`MENDABLE_TAGS`, in the stray budget). In the real sources that need the mend, each
    stray is followed by an end tag.

    Only a source of this test gets the relaxed rules for a malformed source in
    :func:`~ltbridge.core.checks.check_structure`; every other source, malformed or not, gets
    the v0.4.0 rules, byte for byte.

    The keys of :func:`swallow_counts` other than ``"</"`` are the matches of one regular
    expression on the raw text, so this test needs no tokenizer pass for them, and it is made
    first: a text with a special marker costs no tokenizer pass. The other two tests share one
    tokenizer pass."""
    if _SWALLOW.search(text) is not None:
        return False
    malformed = False
    for t in tokenize_html(text):
        if t.kind == "text" and not _strays_end_closed(text, t):
            return False
        malformed = malformed or _malformed_token(text, t)
    return malformed


def _mended_name(text: str, tok: Token) -> str:
    """The browser name of ``tok``; its tokenizer name instead when the two differ and the
    tokenizer name is in :data:`MENDABLE_TAGS` (``<tr">`` is a ``tr``, ``<title_>`` stays a
    ``title_``)."""
    name = browser_name(text, tok)
    if name != tok.name and tok.name in MENDABLE_TAGS:
        return tok.name
    return name


def mended_tag_counts(text: str) -> tuple[Counter[str], Counter[str], Counter[str]]:
    """``(start tags, end tags, bad tags)`` of ``text``, for a comparison with a mendable
    source (:func:`is_mendable`).

    The start and end tags are counted as in :func:`tag_counts`, but under the mended name
    (:func:`_mended_name`), so the ``<tr>`` of an answer pays for the ``<tr">`` of its source;
    names in :data:`VOID_TAGS` are left out. The bad tags are the start and end tags whose
    browser name is not the tokenizer name, counted under ``"<"`` or ``"</"`` and the browser
    name (``'<tr"'``): an answer may not turn a good tag into a bad one."""
    starts: Counter[str] = Counter()
    ends: Counter[str] = Counter()
    bad: Counter[str] = Counter()
    for tok in tokenize_html(text):
        if tok.kind not in ("start", "end"):
            continue
        if _is_bad_tag(text, tok):
            bad[("<" if tok.kind == "start" else "</") + browser_name(text, tok)] += 1
        name = _mended_name(text, tok)
        if name in VOID_TAGS:
            continue
        if tok.kind == "start":
            starts[name] += 1
        else:
            ends[name] += 1
    return starts, ends, bad


def _attribute_text(text: str, tok: Token) -> str:
    """The attribute text of the start tag ``tok``: what follows its browser name up to the
    closing ``>``, without HTML whitespace and ``/`` at the two ends (``""`` for ``<b>``,
    ``<tr">`` and ``<br/>``)."""
    pos = tok.start + 1 + len(browser_name(text, tok))
    return text[pos : tok.end - 1].strip(_HTML_SPACE + "/")


def start_tag_attributes(text: str) -> dict[str, Counter[str]]:
    """The attribute texts of the start tags of ``text``, per mended name (:func:`_mended_name`),
    void tags included: ``<a title="x">`` gives ``{"a": Counter({'title="x"': 1})}``."""
    attrs: dict[str, Counter[str]] = {}
    for tok in tokenize_html(text):
        if tok.kind == "start":
            name = _mended_name(text, tok)
            attrs.setdefault(name, Counter())[_attribute_text(text, tok)] += 1
    return attrs


def stray_tag_counts(text: str) -> Counter[str]:
    """The number of unterminated start tags in the text tokens of ``text`` (see
    :func:`stray_markup_count`), per lower-cased tokenizer name: ``<td class="x"<b>`` and
    ``<TD</td>`` each give ``Counter({"td": 1})``."""
    counts: Counter[str] = Counter()
    for t in tokenize_html(text):
        if t.kind == "text":
            counts.update(
                m.group(1).translate(_ASCII_LOWER)
                for m in _STRAY_START.finditer(text, t.start, t.end)
            )
    return counts


def visible_alnum(text: str) -> int:
    """The letters and digits (``str.isalnum``) in the text tokens of :func:`tokenize_html`:
    what a reader of the rendered text sees. Entities are not decoded, so a cut inside
    ``&amp;`` counts the same on both sides of a comparison."""
    return sum(
        1
        for t in tokenize_html(text)
        if t.kind == "text"
        for ch in text[t.start : t.end]
        if ch.isalnum()
    )


#: A decimal character reference with more digits than Python reads (its limit is 4,300).
_HUGE_CHARREF = re.compile(r"&#[0-9]{4000,}+;?")


def unescape(text: str) -> str:
    """``html.unescape(text)`` that does not raise.

    Python refuses a number of more than 4,300 digits. Such a reference becomes U+FFFD, as every
    other reference to no character does. An engine that runs on with digits can write one.
    """
    try:
        return html.unescape(text)
    except ValueError:
        return html.unescape(_HUGE_CHARREF.sub("\N{REPLACEMENT CHARACTER}", text))


def strip_markup(text: str) -> str:
    """Keep the text tokens (unterminated markup included: it is text), replace every other
    token by one space, then decode entities."""
    parts = [text[t.start : t.end] if t.kind == "text" else " " for t in tokenize_html(text)]
    return unescape("".join(parts))
