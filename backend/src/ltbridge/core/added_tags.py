"""Formatting tags that an answer added to a text without markup, removed (pure).

An engine that is asked for HTML can add ``<b>`` or ``<ul>`` to a good translation of a text
that has no tag. Rule T (:func:`~ltbridge.core.checks.check_structure`) refuses such an answer,
and a text of one sentence cannot be cut, so the reader would get the source text.
:func:`drop_added_tags` gives the answer without these tags; the caller checks the result as it
checks an answer. The caller must not use it for a text of more than one line or sentence
(:func:`~ltbridge.core.text_cut.is_one_sentence`): a removed block tag leaves a line break, which
can stand for a line that the answer dropped, and no check counts the sentences of a short text.
"""

from __future__ import annotations

import html
import re

from ltbridge.core import html_tree

#: Added tags of these names are removed with nothing in their place.
INLINE_TAGS: frozenset[str] = frozenset({"b", "strong", "i", "em", "u", "span"})
#: Added tags of these names are removed; a line break keeps the text on their two sides apart.
#:
#: Not in the two sets, on purpose: ``ol`` (a browser shows its numbers, which would be lost),
#: ``sup`` and ``sub`` (``10<sup>6</sup>`` would become ``106``), ``a``, ``img``, the names of a
#: table, ``s``, ``del``, ``code``, ``pre`` and every other name.
BLOCK_TAGS: frozenset[str] = frozenset(
    {"p", "div", "br", "ul", "li", "h1", "h2", "h3", "h4", "h5", "h6"}
)

#: What may follow the name of a tag without attributes: HTML whitespace and one ``/``. The
#: quantifiers are possessive, so a long run of whitespace is read one time only.
_BARE_END = re.compile(r"[ \t\n\f\r]*+/?+[ \t\n\f\r]*+>")
_LINE_BREAK = re.compile(r"(\r\n|\r|\n)")

#: Stands for a removed tag until the white space is done. It cannot be in the text around it:
#: :func:`drop_added_tags` refuses an answer that has a ``<`` outside a tag.
_MARK = "<"


def drop_added_tags(source: str, answer: str) -> str | None:
    """``answer`` without the formatting tags that it added to ``source``, or None when the
    rule does not apply.

    It applies only when all of these hold:

    - ``source`` can show no ``<``: none is in the text or in one of its character references.
      The ``<b>`` in the answer to ``Use the &lt;b&gt; tag`` can be visible text of the source.
    - Every markup token of ``answer`` is a start tag or an end tag of a name in
      :data:`INLINE_TAGS` or :data:`BLOCK_TAGS`, read as a browser reads it
      (:func:`~ltbridge.core.html_tree.browser_name`), without attributes, and no ``<`` is
      outside these tags (``< Back``, ``5 < 10``, ``<<b>script>``). So the result holds no
      ``<``, and no markup.
    - At least one tag is removed.
    - The visible text stays the same: the removal joins no character reference
      (``&<b>lt;</b>`` shows ``&lt;``, but ``&lt;`` shows ``<``).

    White space: a block tag between two characters that are not white space leaves one
    ``"\\n"`` (one for a run of tags). A line that held only removed tags is removed, with its
    line break. The indentation before a removed tag at the start of a line is removed.
    Everything else, a blank line of the answer too, stays as it is.

    Known limit: a source can name a tag and show no ``<`` (``Use the b tag``, a reference
    escaped twice, ``&amp;lt;b&amp;gt;``, or a character that only looks like ``<``, such as
    U+FF1C). When the engine writes ``<b>`` for that name, the name is removed with the tag.
    """
    # html.unescape keeps a "<" of the text itself, so this one test sees both forms.
    if "<" in html.unescape(source):
        return None
    parts: list[str] = []
    before = ""  # the text before the current run of tags
    block = False  # that run holds a block tag
    for tok in html_tree.tokenize_html(answer):
        if tok.kind == "text":
            text = answer[tok.start : tok.end]
            if _MARK in text:
                return None
            if block and before and not before[-1].isspace() and not text[0].isspace():
                parts.append("\n")
            parts.append(text)
            before, block = text, False
            continue
        name = _bare_tag_name(answer, tok)
        if name not in INLINE_TAGS and name not in BLOCK_TAGS:
            return None
        parts.append(_MARK)
        block = block or name in BLOCK_TAGS
    marked = "".join(parts)
    if _MARK not in marked:
        return None
    cleaned = _without_marks(marked)
    return cleaned if _visible(cleaned) == _visible(answer) else None


def _bare_tag_name(text: str, tok: html_tree.Token) -> str:
    """The browser name of the markup token ``tok``; ``""`` when attribute text follows it. For
    a token that is no tag it is what follows its ``<`` (``!--``, ``?xml``, ``script``), which
    is no name of :data:`INLINE_TAGS` or :data:`BLOCK_TAGS`."""
    name = html_tree.browser_name(text, tok)
    name_end = tok.start + (2 if tok.kind == "end" else 1) + len(name)
    return name if _BARE_END.fullmatch(text, name_end, tok.end) else ""


def _without_marks(marked: str) -> str:
    """``marked`` without its marks, its lines as :func:`drop_added_tags` says."""
    pieces = _LINE_BREAK.split(marked)
    out: list[str] = []
    only_tags = False
    for line, line_break in zip(pieces[::2], [*pieces[1::2], ""], strict=True):
        indent, mark, rest = line.partition(_MARK)
        text = (rest if mark and not indent.strip() else line).replace(_MARK, "")
        only_tags = bool(mark) and not text.strip()
        if not only_tags:
            out += [text, line_break]
    if only_tags and out:
        out.pop()  # the last line is gone, so the line before it ends the text
    return "".join(out)


def _visible(text: str) -> str:
    """The text that a browser shows, without its white space."""
    return "".join(html_tree.strip_markup(text).split())
