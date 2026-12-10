"""Reading JavaScript and JSON script bodies, and taking the proven strings of a translated one.

Pure functions, standard library only. A small reader splits a script into code, strings
(``'`` or ``"``), template strings (backtick), line comments, block comments and
regular-expression literals. The *frame* of a script (:func:`frame`) is its text with the
content of each string, each template string and each comment replaced by one fixed marker;
the quotes and comment delimiters stay. A template string that holds ``${...}`` keeps its
expressions in the frame and its text parts out of it, so a translation of its text keeps the
frame, but such a template string always keeps its source text. A regular-expression literal
is code.

:func:`merge_script` builds the result from the source script and takes from the answer only
what is proven safe: the frames must be equal (else the source comes back), and a string of the
answer is taken only when the source string is sentence-like (:func:`sentence_like`), the answer
string is not empty and holds no ``<``, ``>`` or line break (a line break is allowed in a
template string), and the source string is not a key. A comment always keeps its source text.
:func:`fix_scripts` applies this to each JavaScript or JSON script of an HTML answer.

Limit: if the reader takes a part of the code for the content of a string (a missed
regular-expression literal, for example), the frame does not hold that code. The
sentence-like rule closes most of this: code is almost never two plain words with none of the
code characters.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass

from ltbridge.core.html_attrs import tag_attrs
from ltbridge.core.html_tree import _ASCII_LOWER, Token, raw_bounds, tokenize_html

_JS_TYPES: frozenset[str] = frozenset({"", "text/javascript", "application/javascript", "module"})
_JSON_TYPES: frozenset[str] = frozenset({"application/ld+json", "application/json"})

#: Characters that a sentence-like string never holds.
_CODE_CHARS: frozenset[str] = frozenset("={}<>/\\_[]|&+*#@;")
_LETTER_RUN = re.compile(r"[^\W\d_]+")
_END_MARKS = ".!?…"

#: The marker that replaces the content of a string or comment in a frame.
_MARK = "\x00"
#: Characters that end a line comment and a regular-expression literal.
_LINE_ENDS = "\n\r  "
#: The last significant character before a ``/`` that starts a regular-expression literal.
_REGEX_AFTER: frozenset[str] = frozenset("(,=:[!&|?{};")
_REGEX_WORDS: frozenset[str] = frozenset({"return", "typeof"})
_WORD = re.compile(r"[\w$]+")


class _Unterminated(Exception):
    """A string, template string, block comment or ``${`` without its end."""


@dataclass(frozen=True)
class _Slot:
    """One part whose content is out of the frame: ``text[inner_start:inner_end]``.

    ``kind`` is ``"string"``, ``"template"`` (a template string without ``${``), ``"comment"``
    or ``"keep"`` (a text part of a template string with ``${``, or a part inside its
    expressions). ``[outer_start, outer_end)`` is the part with its delimiters. ``before`` is
    the last significant character before a string (``""`` at the start of the text).
    """

    kind: str
    outer_start: int
    outer_end: int
    inner_start: int
    inner_end: int
    before: str = ""


def script_kind(type_value: str | None) -> str | None:
    """``"js"`` or ``"json"`` for the ``type`` attribute value of a script, else None.

    ``"js"``: no attribute, ``""``, ``text/javascript``, ``application/javascript``,
    ``module``. ``"json"``: ``application/ld+json``, ``application/json``. The value is
    compared after ``strip()`` and ASCII lower case.
    """
    if type_value is None:
        return "js"
    value = type_value.strip().translate(_ASCII_LOWER)
    if value in _JS_TYPES:
        return "js"
    if value in _JSON_TYPES:
        return "json"
    return None


def sentence_like(s: str) -> bool:
    """True when ``s`` reads as a sentence for a person, not as code.

    All of: no character of ``={}<>/\\_[]|&+*#@;``; at least two runs of letters and some
    whitespace in the stripped text; the first letter is upper case, or the last character is
    one of ``.!?…``.
    """
    t = s.strip()
    if any(ch in _CODE_CHARS for ch in t):
        return False
    runs = _LETTER_RUN.findall(t)
    if len(runs) < 2 or not any(ch.isspace() for ch in t):
        return False
    return runs[0][0].isupper() or t[-1] in _END_MARKS


def _string_end(text: str, i: int) -> int:
    """The index after the closing quote of the string whose quote is at ``i``."""
    quote = text[i]
    j = i + 1
    while j < len(text):
        ch = text[j]
        if ch == "\\":
            j += 3 if text.startswith("\r\n", j + 1) else 2
        elif ch == quote:
            return j + 1
        elif ch in "\n\r":
            raise _Unterminated
        else:
            j += 1
    raise _Unterminated


def _regex_end(text: str, i: int) -> int:
    """The end of the regular-expression literal whose ``/`` is at ``i``: after its closing
    ``/``, or at a line end, or at the end of the text."""
    in_class = False
    j = i + 1
    while j < len(text):
        ch = text[j]
        if ch in _LINE_ENDS:
            return j
        if ch == "\\":
            j += 2
            continue
        if ch == "[":
            in_class = True
        elif ch == "]":
            in_class = False
        elif ch == "/" and not in_class:
            return j + 1
        j += 1
    return len(text)


def _template(text: str, i: int, before: str, slots: list[_Slot]) -> int:
    """Read the template string whose backtick is at ``i``; return the index after it."""
    parts: list[_Slot] = []
    j = quasi = i + 1
    while j < len(text):
        ch = text[j]
        if ch == "\\":
            j += 2
        elif ch == "`":
            if not parts:
                slots.append(_Slot("template", i, j + 1, i + 1, j, before))
            else:
                parts.append(_Slot("keep", quasi, j, quasi, j))
                slots.extend(parts)
            return j + 1
        elif ch == "$" and text.startswith("{", j + 1):
            parts.append(_Slot("keep", quasi, j, quasi, j))
            inner: list[_Slot] = []
            j = quasi = _read(text, j + 2, inner, nested=True)
            parts.extend(
                _Slot("keep", s.outer_start, s.outer_end, s.inner_start, s.inner_end) for s in inner
            )
        else:
            j += 1
    raise _Unterminated


def _read(text: str, pos: int, slots: list[_Slot], nested: bool = False) -> int:
    """Read code from ``pos`` and append its slots, in text order.

    Return ``len(text)``; or, when ``nested`` (the expression of a ``${``), the index after the
    ``}`` that closes it.
    """
    n = len(text)
    i = pos
    last = ""  # the last significant character (comments are not significant)
    word = ""  # the word read last, when it is the last significant token
    depth = 0
    while i < n:
        ch = text[i]
        if ch in "'\"":
            end = _string_end(text, i)
            slots.append(_Slot("string", i, end, i + 1, end - 1, last))
            last, word, i = ch, "", end
        elif ch == "`":
            i = _template(text, i, last, slots)
            last, word = ch, ""
        elif ch == "/" and text.startswith("/", i + 1):
            end = i + 2
            while end < n and text[end] not in _LINE_ENDS:
                end += 1
            slots.append(_Slot("comment", i, end, i + 2, end))
            i = end
        elif ch == "/" and text.startswith("*", i + 1):
            close = text.find("*/", i + 2)
            if close == -1:
                raise _Unterminated
            slots.append(_Slot("comment", i, close + 2, i + 2, close))
            i = close + 2
        elif ch == "/":
            if last == "" or last in _REGEX_AFTER or word in _REGEX_WORDS:
                i = _regex_end(text, i)
            else:
                i += 1  # a division
            last, word = "/", ""
        elif ch.isspace():
            i += 1
        elif m := _WORD.match(text, i):
            word = m.group()
            last, i = word[-1], m.end()
        else:
            last, word, i = ch, "", i + 1
            if nested and ch == "{":
                depth += 1
            elif nested and ch == "}":
                if depth == 0:
                    return i
                depth -= 1
    if nested:
        raise _Unterminated
    return n


def _slots(text: str) -> list[_Slot] | None:
    """The slots of ``text`` in text order; None when a part is unterminated, or when template
    strings nest deeper than the reader can recurse (one level per ``${``)."""
    slots: list[_Slot] = []
    try:
        _read(text, 0, slots)
    except (_Unterminated, RecursionError):
        return None
    return slots


def _frame(text: str, slots: list[_Slot]) -> str:
    out: list[str] = []
    pos = 0
    for s in slots:
        out.append(text[pos : s.inner_start])
        out.append(_MARK)
        pos = s.inner_end
    out.append(text[pos:])
    return "".join(out)


def frame(text: str) -> str | None:
    """The frame of the script ``text``; None when a part of it is unterminated."""
    slots = _slots(text)
    return None if slots is None else _frame(text, slots)


def _is_key(text: str, slot: _Slot, comments: dict[int, int]) -> bool:
    """True when the string ``slot`` is in key position: the last significant character
    before it is ``{`` or ``,`` and the first after it is ``:``. Whitespace and the comments
    (``comments``: start to end of each comment of ``text``) are skipped."""
    if slot.before not in ("{", ","):
        return False
    j = slot.outer_end
    while j < len(text):
        if text[j].isspace():
            j += 1
        elif j in comments:
            j = comments[j]
        else:
            return text[j] == ":"
    return False


def _taken(source: str, s: _Slot, comments: dict[int, int], answer: str, a: _Slot) -> bool:
    """True when the answer string ``a`` may replace the source string ``s``."""
    if s.kind not in ("string", "template") or a.kind != s.kind:
        return False
    if not sentence_like(source[s.inner_start : s.inner_end]):
        return False
    text = answer[a.inner_start : a.inner_end]
    if not text or "<" in text or ">" in text:
        return False
    if s.kind == "string" and any(ch in _LINE_ENDS for ch in text):
        return False
    return not _is_key(source, s, comments)


def merge_script(source: str, answer: str, kind: str) -> str:
    """The script body ``source`` with the proven strings of ``answer`` (see the module).

    The result is the edge whitespace of ``source`` around its core, with the taken strings of
    ``answer.strip()``. It is ``source`` when the frames differ, and when ``kind == "json"``
    and the result does not parse with ``json.loads``.
    """
    lead = len(source) - len(source.lstrip())
    core = source.strip()
    trail = source[lead + len(core) :]
    reply = answer.strip()
    s_slots = _slots(core)
    a_slots = _slots(reply)
    if s_slots is None or a_slots is None or _frame(core, s_slots) != _frame(reply, a_slots):
        return source
    comments = {s.outer_start: s.outer_end for s in s_slots if s.kind == "comment"}
    out: list[str] = [source[:lead]]
    pos = 0
    for s, a in zip(s_slots, a_slots, strict=True):
        out.append(core[pos : s.inner_start])
        if _taken(core, s, comments, reply, a):
            out.append(reply[a.inner_start : a.inner_end])
        else:
            out.append(core[s.inner_start : s.inner_end])
        pos = s.inner_end
    out.append(core[pos:])
    out.append(trail)
    result = "".join(out)
    if kind == "json":
        try:
            json.loads(result)
        except (ValueError, RecursionError):
            return source
    return result


def _scripts(text: str) -> list[Token]:
    return [t for t in tokenize_html(text) if t.kind == "opaque" and t.name == "script"]


def _type_value(text: str, start: int, end: int) -> str | None:
    """The decoded value of the first ``type`` attribute of the start tag ``text[start:end]``."""
    for a in tag_attrs(text, start, end):
        if a.name == "type":
            return html.unescape(text[a.start : a.end])
    return None


def fix_scripts(source: str, answer: str) -> str:
    """``answer`` with the body of each JavaScript or JSON script merged with its source.

    The ``script`` elements of the two HTML texts pair by position; when their numbers differ,
    ``answer`` is returned. For each pair whose source start tag has a :func:`script_kind`, the
    answer body is replaced by :func:`merge_script` of the two bodies. The start and end tags of
    the answer are kept.
    """
    src_scripts = _scripts(source)
    ans_scripts = _scripts(answer)
    if len(src_scripts) != len(ans_scripts):
        return answer
    out: list[str] = []
    pos = 0
    for s, a in zip(src_scripts, ans_scripts, strict=True):
        s_body = raw_bounds(source, s)
        a_body = raw_bounds(answer, a)
        if s_body is None or a_body is None:  # pragma: no cover - a script token has a body
            continue
        kind = script_kind(_type_value(source, s.start, s_body[0]))
        if kind is None:
            continue
        out.append(answer[pos : a_body[0]])
        out.append(merge_script(source[s_body[0] : s_body[1]], answer[a_body[0] : a_body[1]], kind))
        pos = a_body[1]
    out.append(answer[pos:])
    return "".join(out)
