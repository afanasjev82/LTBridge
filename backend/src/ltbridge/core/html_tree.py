"""Reading HTML for loss-proof translation: a tolerant tokenizer and a strict tree parser.

Pure functions, standard library only. :func:`tokenize_html` never raises: its tokens cover the
text exactly, in order. Its rules are those of the smartech-translate proxy's HTML cutter: a
``<`` not followed by a tag name is text (``a < b``, ``<3``); a ``>`` inside a quoted attribute
value does not end a tag, and a quote opens a value only right after ``=`` and optional HTML
whitespace; a comment ends at the first ``-->`` or ``--!>`` (``<!-->`` and ``<!--->`` are
complete empty comments); ``script`` and ``style`` contents are skipped unparsed up to their
closing tag. :func:`parse_html` builds a tree only from well-formed markup and returns None
otherwise.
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
_CDATA_CLOSE = "]]>"


@dataclass(frozen=True)
class Token:
    """One token of a text: ``text[start:end]``.

    ``kind`` is ``"text"``, ``"start"`` (start tag), ``"end"`` (end tag), ``"opaque"`` (a
    comment, CDATA section, ``<!...>``, ``<?...>``, or a whole ``script``/``style`` element) or
    ``"broken"`` (an unterminated tag, comment or raw element, running to the end of the text).
    ``name`` is the lower-cased tag name of a tag or raw element; ``self_closing`` marks a start
    tag ending in ``/>``.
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


def _tag_end(text: str, pos: int) -> int:
    """Index of the ``>`` closing the tag whose attributes start at ``pos``, skipping quoted
    attribute values; ``-1`` when the tag is unterminated or a ``<`` appears unquoted first.

    A quote opens a quoted value only right after ``=`` and optional HTML whitespace (the HTML
    tokenizer's "before attribute value" state); anywhere else it is an ordinary character.
    """
    quote = ""
    named = False  # an attribute name was read and no value yet: "=" starts its value
    before_value = False  # after that "=" and optional whitespace
    unquoted = False  # inside an unquoted attribute value
    for i in range(pos, len(text)):
        ch = text[i]
        if quote:
            if ch == quote:
                quote = ""  # back to "before attribute name"
            continue
        if ch == ">":
            return i
        if ch == "<":
            return -1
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
        elif ch not in _HTML_SPACE:
            named = True  # a name character, quotes and a leading "=" included
    return -1


def _markup_at(text: str, lt: int) -> Token | None:
    """The markup token starting at the ``<`` at ``lt``; None when that ``<`` is text."""
    n = len(text)
    if text.startswith("<!-->", lt) or text.startswith("<!--->", lt):
        # An abruptly closed empty comment (HTML spec): it ends at its own ">".
        return Token("opaque", lt, text.index(">", lt + 4) + 1)
    if text.startswith("<!--", lt):
        m = _COMMENT_CLOSE.search(text, lt + 4)
        return Token("opaque", lt, m.end()) if m else Token("broken", lt, n)
    if text.startswith(_CDATA_OPEN, lt):
        close = text.find(_CDATA_CLOSE, lt + len(_CDATA_OPEN))
        if close == -1:
            return Token("broken", lt, n)
        return Token("opaque", lt, close + len(_CDATA_CLOSE))
    nxt = text[lt + 1 : lt + 2]
    if nxt in ("!", "?"):
        close = text.find(">", lt)
        return Token("opaque", lt, close + 1) if close != -1 else Token("broken", lt, n)
    closing = nxt == "/"
    m = _TAG_NAME.match(text, lt + 2 if closing else lt + 1)
    if m is None:
        return None  # a literal "<" in the text, e.g. "a < b"
    name = m.group().lower()
    gt = _tag_end(text, m.end())
    if gt == -1:
        return Token("broken", lt, n, name)
    if closing:
        return Token("end", lt, gt + 1, name)
    self_closing = gt > m.end() and text[gt - 1] == "/"
    if name in RAW_TAGS and not self_closing:
        raw_close = re.compile(rf"</{name}\b", re.IGNORECASE).search(text, gt + 1)
        if raw_close is None:
            return Token("broken", lt, n, name)
        close_gt = _tag_end(text, raw_close.end())
        if close_gt == -1:
            return Token("broken", lt, n, name)
        return Token("opaque", lt, close_gt + 1, name)
    return Token("start", lt, gt + 1, name, self_closing)


def tokenize_html(text: str) -> list[Token]:
    """Split ``text`` into tokens covering it exactly, in order; never raises."""
    tokens: list[Token] = []
    pos = 0  # start of the pending text run
    i = 0
    while True:
        lt = text.find("<", i)
        if lt == -1:
            break
        tok = _markup_at(text, lt)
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

    Malformed: a broken token, an end tag that does not match the innermost open element, an
    element left open at the end, or a self-closed non-void element (``<div/>``).
    """
    # Each frame: the open element's start token and the children read so far.
    stack: list[tuple[Token, list[Node]]] = []
    top: list[Node] = []
    for tok in tokenize_html(text):
        siblings = stack[-1][1] if stack else top
        if tok.kind == "broken":
            return None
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
    """True when ``text`` holds at least one tag, comment, other markup or broken markup."""
    return any(t.kind != "text" for t in tokenize_html(text))


def has_tags(text: str) -> bool:
    """True when ``text`` holds at least one start, end or broken tag (opaque markup alone,
    such as a comment or doctype, is not a tag)."""
    return any(t.kind in ("start", "end", "broken") for t in tokenize_html(text))


def opening_tag_counts(text: str) -> Counter[str]:
    """Count start tags by name, void and self-closing ones included."""
    return Counter(t.name for t in tokenize_html(text) if t.kind == "start")


def strip_markup(text: str) -> str:
    """Keep the text tokens, replace every other token by one space, then decode entities."""
    parts = [text[t.start : t.end] if t.kind == "text" else " " for t in tokenize_html(text)]
    return html.unescape("".join(parts))
