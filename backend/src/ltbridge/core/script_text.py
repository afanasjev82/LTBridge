"""Reading JavaScript and JSON script bodies, and taking the proven strings of a translated one.

Pure functions, standard library only. A small reader splits a script into code, strings
(``'`` or ``"``), template strings (backtick), line comments, block comments and
regular-expression literals. The *frame* of a script (:func:`frame`) is its text with the
content of each string, each template string and each comment replaced by one fixed marker;
the quotes and comment delimiters stay. A template string that holds ``${...}`` keeps its
expressions in the frame and its text parts out of it, so a translation of its text keeps the
frame, but such a template string always keeps its source text. A regular-expression literal
is code.

The reader never guesses. A ``/`` that is not a comment starts a regular expression after a
punctuation character other than ``)``, ``]`` and ``}``, after ``=>`` and after the words of
:data:`_REGEX_WORDS` (but not after such a word that follows ``.`` or ``?.``: that is a property
name); it is a division after another word, a number, ``]`` and the end of a
string, a template string or a regular expression. After ``)``, ``}``, ``++`` and ``--`` the
reader cannot know: such a script, and a script that holds ``<!--`` or ``-->``, is *not read*
(its frame is None).

:func:`merge_script` builds the result from the source script and takes from the answer only
what is proven safe: the frames must be equal (else the source comes back), the source string
passes the source rules (:func:`_source_ok`: sentence-like, not a key, and in JavaScript not a
bracket key, a compared value, a ``case`` label, the first argument of a lookup call or a
value assigned to a listed property; in JSON-LD only the direct value of a key of
:data:`_JSON_TEXT_KEYS`), and the answer string passes the answer rules (:func:`_answer_ok`:
a backslash only before its own quote, no ``<``, ``>`` or control character, two letters or
more, one fifth of the text amount of the source or more). A comment always keeps its source
text.
:func:`takeable` tells whether a script holds a string that can be taken. :func:`fix_scripts`
pairs the scripts of an HTML answer with the scripts of its source by the proof C key of their
start tags and, inside a key group, by proof only (:func:`_pair`: a unique frame, the one script
left, or equal multisets of bodies), and gives each answer script its source body, or (with
script texts on) the merge of the two; it gives None when the scripts do not pair.

Limit: if the reader takes a part of the code for the content of a string, the frame does not
hold that code. The rules above close most of this: code is almost never two plain words with
none of the code characters.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass

from ltbridge.core.html_attrs import TagEntry, attr_value, tag_attrs, tag_entry
from ltbridge.core.html_tree import (
    _ASCII_LOWER,  # private names of html_tree, as in html_attrs (CT-20): the ASCII
    _HTML_SPACE,  # lower-case table and the HTML whitespace of the tokenizer
    Token,
    browser_name,
    raw_bounds,
    tokenize_html,
)
from ltbridge.core.text_scripts import text_amount

#: ``type`` values (the part before ``;``) of a JavaScript script: the JavaScript MIME type
#: essences of the HTML standard, ``module`` and the empty value.
_JS_TYPES: frozenset[str] = frozenset(
    {
        "",
        "module",
        "text/javascript",
        "application/javascript",
        "text/ecmascript",
        "application/ecmascript",
        "application/x-javascript",
        "application/x-ecmascript",
        "text/x-javascript",
        "text/x-ecmascript",
        "text/jscript",
        "text/livescript",
        *(f"text/javascript1.{n}" for n in range(6)),
    }
)
#: ``type`` values of a JSON script whose strings can be texts. ``application/json`` is page
#: state that the scripts of the page read: it is never read.
_JSON_TYPES: frozenset[str] = frozenset({"application/ld+json"})

#: Characters that a sentence-like string never holds.
_CODE_CHARS: frozenset[str] = frozenset("={}<>/\\_[]|&+*#@;")
_LETTER_RUN = re.compile(r"[^\W\d_]+")
_END_MARKS = ".!?…"

#: The marker that replaces the content of a string or comment in a frame.
_MARK = "\x00"
#: Characters that end a line comment and a regular-expression literal.
_LINE_ENDS = "\n\r\u2028\u2029"
#: Words after which a ``/`` starts a regular-expression literal.
_REGEX_WORDS: frozenset[str] = frozenset(
    {
        *("return", "typeof", "else", "case", "throw", "in", "of", "void", "delete", "new"),
        *("yield", "await", "do", "instanceof", "default"),
    }
)
#: Tokens after which a ``/`` can be a division or a regular expression: the script is not read.
_SLASH_UNKNOWN: frozenset[str] = frozenset({")", "}", "++", "--"})
#: The token of a regular-expression literal (no word or punctuator reads like it).
_REGEX_TOKEN = "/re/"
#: Tokens after which a ``/`` is a division (with each word not in :data:`_REGEX_WORDS`).
_SLASH_DIVIDES: frozenset[str] = frozenset({"]", "'", '"', "`", _REGEX_TOKEN})
_WORD = re.compile(r"[\w$]+")
#: One punctuator, the longest first (``/``, quotes and backticks are read before).
_PUNCT = re.compile(
    r">>>=|\.\.\.|===|!==|\*\*=|<<=|>>=|>>>|&&=|\|\|=|\?\?=|=>|==|!=|<=|>=|&&|\|\||\?\?"
    r"|\+\+|--|\+=|-=|\*=|%=|&=|\|=|\^=|\*\*|<<|>>|.",
    re.DOTALL,
)
#: Operators that compare a string with a value.
_COMPARE: frozenset[str] = frozenset({"==", "===", "!=", "!=="})
_AFTER = re.compile(r"===|!==|==|!=|\]")
#: Calls whose first argument is a key, a selector, an event name or a format, not a text.
_LOOKUP_CALLS: frozenset[str] = frozenset(
    {
        *("Date", "RegExp", "Event", "CustomEvent", "require", "import", "getElementById"),
        *("getElementsByClassName", "querySelector", "querySelectorAll", "closest", "matches"),
        *("addEventListener", "removeEventListener", "dispatchEvent", "postMessage", "getItem"),
        *("setItem", "removeItem", "getAttribute", "setAttribute", "hasAttribute"),
        *("removeAttribute", "get", "set", "has", "delete", "add", "remove", "toggle"),
        *("contains", "includes", "indexOf", "startsWith", "endsWith", "split", "replace"),
        *("match", "test", "format", "parse"),
    }
)
#: Properties whose assigned string is a name, an address or a keyword, not a text.
_LISTED_PROPS: frozenset[str] = frozenset(
    {
        *("className", "id", "name", "type", "href", "src", "key", "cssText", "rel", "target"),
        *("lang", "dir", "role", "method", "action"),
    }
)
#: JSON-LD keys whose direct string value is a text for a person.
_JSON_TEXT_KEYS: frozenset[str] = frozenset(
    {
        *("name", "description", "headline", "alternativeHeadline", "alternateName"),
        *("caption", "text", "articleBody", "reviewBody", "slogan"),
        *("disambiguatingDescription", "abstract"),
    }
)


class _Unterminated(Exception):
    """A string, template string, block comment or ``${`` without its end."""


class _Unread(Exception):
    """A ``/`` that the reader cannot read as a division or a regular expression."""


@dataclass(frozen=True)
class _Slot:
    """One part whose content is out of the frame: ``text[inner_start:inner_end]``.

    ``kind`` is ``"string"``, ``"template"`` (a template string without ``${``), ``"comment"``
    or ``"keep"`` (a text part of a template string with ``${``, or a part inside its
    expressions). ``[outer_start, outer_end)`` is the part with its delimiters. ``before`` and
    ``before2`` are the last and the second last token before a string or template string
    (``""`` when there is none): a word, a punctuator, a quote for a string, a backtick for a
    template string, :data:`_REGEX_TOKEN`. ``key`` is the content of the string before the
    ``:`` that is directly before this string, else None.
    """

    kind: str
    outer_start: int
    outer_end: int
    inner_start: int
    inner_end: int
    before: str = ""
    before2: str = ""
    key: str | None = None


def script_kind(type_value: str | None) -> str | None:
    """``"js"`` or ``"json"`` for the ``type`` attribute value of a script, else None.

    The value is read before its first ``;``, with ASCII whitespace stripped (not U+00A0) and
    in ASCII lower case. ``"js"``: no attribute, the empty value, ``module`` and each
    JavaScript MIME type essence of the HTML standard (:data:`_JS_TYPES`). ``"json"``:
    ``application/ld+json`` only; ``application/json`` (page state) is None.
    """
    if type_value is None:
        return "js"
    value = type_value.split(";", 1)[0].strip(_HTML_SPACE).translate(_ASCII_LOWER)
    if value in _JS_TYPES:
        return "js"
    if value in _JSON_TYPES:
        return "json"
    return None


def sentence_like(s: str) -> bool:
    """True when ``s`` reads as a sentence for a person, not as code.

    All of: no character of ``={}<>/\\_[]|&+*#@;``; at least two runs of letters and some
    whitespace in the stripped text; its first character is upper case, or its last
    character is one of ``.!?…``.
    """
    t = s.strip()
    if any(ch in _CODE_CHARS for ch in t):
        return False
    runs = _LETTER_RUN.findall(t)
    if len(runs) < 2 or not any(ch.isspace() for ch in t):
        return False
    return t[0].isupper() or t[-1] in _END_MARKS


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


def _starts_regex(last: str, last2: str) -> bool:
    """True when a ``/`` (not a comment) after the token ``last`` starts a regular expression,
    False when it is a division; raise :class:`_Unread` when the reader cannot know.

    ``last2`` is the token before ``last``. A word of :data:`_REGEX_WORDS` directly after ``.``
    or ``?.`` is a property name (``cfg.default / 2``), so the ``/`` after it is a division
    (check D, D2-R4)."""
    if last in _SLASH_UNKNOWN:
        raise _Unread
    if not last:
        return True
    if last in _SLASH_DIVIDES:
        return False
    if _WORD.fullmatch(last):
        return last in _REGEX_WORDS and last2 not in (".", "?.")
    return True


def _template(text: str, i: int, before: tuple[str, str], slots: list[_Slot]) -> int:
    """Read the template string whose backtick is at ``i``; return the index after it."""
    parts: list[_Slot] = []
    j = quasi = i + 1
    while j < len(text):
        ch = text[j]
        if ch == "\\":
            j += 2
        elif ch == "`":
            if not parts:
                slots.append(_Slot("template", i, j + 1, i + 1, j, *before))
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
    toks: list[str] = []  # the last two tokens (comments are not tokens)
    last_string = (0, 0)  # the content of the last string read
    depth = 0

    def push(token: str) -> None:
        toks.append(token)
        if len(toks) > 2:
            del toks[0]

    while i < n:
        ch = text[i]
        before = (toks[-1] if toks else "", toks[-2] if len(toks) > 1 else "")
        if ch in "'\"":
            end = _string_end(text, i)
            key = None
            if before[0] == ":" and before[1] in ("'", '"'):
                key = text[last_string[0] : last_string[1]]
            slots.append(_Slot("string", i, end, i + 1, end - 1, *before, key))
            last_string = (i + 1, end - 1)
            push(ch)
            i = end
        elif ch == "`":
            i = _template(text, i, before, slots)
            push(ch)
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
            if _starts_regex(before[0], before[1]):
                i = _regex_end(text, i)
                push(_REGEX_TOKEN)
            else:
                i += 1
                push("/")
        elif ch.isspace():
            i += 1
        elif m := _WORD.match(text, i):
            push(m.group())
            i = m.end()
        else:
            m = _PUNCT.match(text, i)
            token = m.group() if m else ch
            push(token)
            i += len(token)
            if nested and token == "{":
                depth += 1
            elif nested and token == "}":
                if depth == 0:
                    return i
                depth -= 1
    if nested:
        raise _Unterminated
    return n


def _slots(text: str) -> list[_Slot] | None:
    """The slots of ``text`` in text order; None when the script is not read: a part is
    unterminated, a ``/`` cannot be read (:func:`_starts_regex`), the text holds ``<!--`` or
    ``-->`` (core I-1: a line that starts with ``-->`` is a comment in a classic script), or
    template strings nest deeper than the reader can recurse (one level per ``${``)."""
    if "<!--" in text or "-->" in text:
        return None
    slots: list[_Slot] = []
    try:
        _read(text, 0, slots)
    except (_Unterminated, _Unread, RecursionError):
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
    """The frame of the script ``text``; None when it is not read (see :func:`_slots`).

    :func:`fix_scripts` pairs scripts by their frames; the tests read frames directly."""
    slots = _slots(text)
    return None if slots is None else _frame(text, slots)


def _next_token(text: str, pos: int, comments: dict[int, int]) -> int:
    """The index of the first character at or after ``pos`` that is not whitespace and not in
    a comment (``comments``: start to end of each comment of ``text``)."""
    while pos < len(text):
        if text[pos].isspace():
            pos += 1
        elif pos in comments:
            pos = comments[pos]
        else:
            break
    return pos


def _is_key(text: str, slot: _Slot, comments: dict[int, int]) -> bool:
    """True when the string ``slot`` is in key position: the last token before it is ``{`` or
    ``,`` and the first after it is ``:``. Whitespace and comments are skipped."""
    if slot.before not in ("{", ","):
        return False
    return text[_next_token(text, slot.outer_end, comments) :].startswith(":")


def _source_ok(text: str, s: _Slot, comments: dict[int, int], kind: str) -> bool:
    """True when the source string ``s`` of the script ``text`` may take an answer.

    It is a string or a template string with no ``${``, sentence-like and not a key. In
    JavaScript (``kind == "js"``) it is also not a bracket key (``[`` before it, ``]`` after
    it), not next to ``==``, ``===``, ``!=`` or ``!==``, not after ``case``, not the first
    argument of a call in :data:`_LOOKUP_CALLS` and not assigned to a property in
    :data:`_LISTED_PROPS`. In JSON-LD (``kind == "json"``) it is the direct value of a key in
    :data:`_JSON_TEXT_KEYS`.
    """
    if s.kind not in ("string", "template"):
        return False
    if not sentence_like(text[s.inner_start : s.inner_end]) or _is_key(text, s, comments):
        return False
    if kind == "json":
        return s.kind == "string" and s.before == ":" and s.key in _JSON_TEXT_KEYS
    m = _AFTER.match(text, _next_token(text, s.outer_end, comments))
    after = m.group() if m else ""
    if (s.before == "[" and after == "]") or s.before in _COMPARE or after in _COMPARE:
        return False
    if s.before == "case":
        return False
    if s.before == "(" and s.before2 in _LOOKUP_CALLS:
        return False
    return not (s.before == "=" and s.before2 in _LISTED_PROPS)


def _answer_ok(answer: str, a: _Slot, source: str, kind: str) -> bool:
    """True when the content of the answer string ``a`` may replace ``source``.

    A backslash stands only directly before the quote of the string (in JSON only before
    ``"``); no ``<`` or ``>``; no character below U+0020 (a template string may hold a line
    break), no U+007F, U+2028 or U+2029; at least two letters; at least one fifth of the
    text amount of ``source`` (:func:`~ltbridge.core.text_scripts.text_amount`).
    """
    text = answer[a.inner_start : a.inner_end]
    quote = '"' if kind == "json" else answer[a.outer_start]
    for i, ch in enumerate(text):
        if ch == "\\" and text[i + 1 : i + 2] != quote:
            return False
        if ch in "<>\x7f\u2028\u2029":
            return False
        if ch < " " and not (a.kind == "template" and ch in "\n\r"):
            return False
    if sum(1 for ch in text if ch.isalpha()) < 2:
        return False
    return 5 * text_amount(text) >= text_amount(source)


def _taken(
    source: str, s: _Slot, comments: dict[int, int], answer: str, a: _Slot, kind: str
) -> bool:
    """True when the answer string ``a`` may replace the source string ``s``."""
    if a.kind != s.kind or not _source_ok(source, s, comments, kind):
        return False
    return _answer_ok(answer, a, source[s.inner_start : s.inner_end], kind)


def _comments(slots: list[_Slot]) -> dict[int, int]:
    return {s.outer_start: s.outer_end for s in slots if s.kind == "comment"}


def takeable(body: str, kind: str) -> bool:
    """True when the script body ``body`` of kind ``kind`` (``"js"`` or ``"json"``) is read
    and holds at least one string that passes the source rules (:func:`_source_ok`). The body
    is read without its edge whitespace, as :func:`merge_script` reads it."""
    core = body.strip()
    slots = _slots(core)
    if slots is None:
        return False
    comments = _comments(slots)
    return any(_source_ok(core, s, comments, kind) for s in slots)


def merge_script(source: str, answer: str, kind: str) -> str:
    """The script body ``source`` with the proven strings of ``answer`` (see the module).

    The result is the edge whitespace of ``source`` around its core, with the taken strings of
    ``answer.strip()``. It is ``source`` when either is not read or the frames differ, and
    when ``kind == "json"`` and the result does not parse with ``json.loads``.
    """
    lead = len(source) - len(source.lstrip())
    core = source.strip()
    trail = source[lead + len(core) :]
    reply = answer.strip()
    s_slots = _slots(core)
    a_slots = _slots(reply)
    if s_slots is None or a_slots is None or _frame(core, s_slots) != _frame(reply, a_slots):
        return source
    comments = _comments(s_slots)
    out: list[str] = [source[:lead]]
    pos = 0
    for s, a in zip(s_slots, a_slots, strict=True):
        out.append(core[pos : s.inner_start])
        if _taken(core, s, comments, reply, a, kind):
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
    """The decoded value (:func:`~ltbridge.core.html_attrs.attr_value`) of the first ``type``
    attribute of the start tag ``text[start:end]``."""
    for a in tag_attrs(text, start, end):
        if a.name == "type":
            return attr_value(text[a.start : a.end])
    return None


@dataclass(frozen=True)
class _Script:
    """One ``script`` element: the proof C key of its start tag, its kind and its body."""

    key: TagEntry | None
    kind: str | None
    start: int
    end: int
    body: str


def _script_list(text: str) -> list[_Script] | None:
    """The ``script`` elements of ``text``; None when one has no body bounds."""
    out: list[_Script] = []
    for tok in _scripts(text):
        bounds = raw_bounds(text, tok)
        if bounds is None:  # pragma: no cover - a script token has a body
            return None
        key = tag_entry(text, browser_name(text, tok), tok.start, bounds[0])
        kind = script_kind(_type_value(text, tok.start, bounds[0]))
        out.append(_Script(key, kind, bounds[0], bounds[1], text[bounds[0] : bounds[1]]))
    return out


def _pair(src: list[_Script], ans: list[_Script]) -> dict[int, _Script] | None:
    """Pair the answer scripts of one key group with its source scripts (ruling 11, fix E1).

    The two lists have the same length (the caller compared the key counts). Each step pairs
    only on a proof; no step guesses:

    1. A group of one script pairs.
    2. A frame of the stripped body (kinds ``"js"`` and ``"json"`` only, computed one time for
       each script) that exactly one source script and exactly one answer script of the group
       have pairs those two: their code is equal.
    3. When exactly one source script and one answer script are left, they pair.
    4. When more are left, the multiset of the answer bodies left must equal the multiset of
       the source bodies left; each answer script then pairs with a source script of equal
       body (each such choice gives the same output). Else the result is None.

    Equal body alone is no proof: the translation of one script can be equal to the source body
    of another (check D, B1). Returns ``{answer index: source script}``, or None.
    """
    if len(src) == 1:
        return {0: src[0]}

    def frame_of(s: _Script) -> str | None:
        return frame(s.body.strip()) if s.kind in ("js", "json") else None

    s_frames = [frame_of(s) for s in src]
    a_frames = [frame_of(a) for a in ans]
    s_count = Counter(f for f in s_frames if f is not None)
    a_count = Counter(f for f in a_frames if f is not None)
    pairs: dict[int, _Script] = {}
    taken: set[int] = set()
    for j, f in enumerate(s_frames):
        if f is not None and s_count[f] == 1 and a_count[f] == 1:
            pairs[a_frames.index(f)] = src[j]
            taken.add(j)
    rest = [i for i in range(len(ans)) if i not in pairs]
    left = [s for j, s in enumerate(src) if j not in taken]
    if len(rest) == 1 and len(left) == 1:
        pairs[rest[0]] = left[0]
        return pairs
    if Counter(ans[i].body for i in rest) != Counter(s.body for s in left):
        return None
    for i in rest:
        s = next(s for s in left if s.body == ans[i].body)
        pairs[i] = s
        left.remove(s)
    return pairs


def fix_scripts(source: str, answer: str, *, texts: bool) -> str | None:
    """``answer`` with the body of each script rebuilt from its paired source script, or None.

    Each script has a key: the proof C entry (:func:`~ltbridge.core.html_attrs.tag_entry`) of
    its start tag. When the counts of the keys of the two texts differ, the result is None.
    Inside each group of equal keys the scripts pair as :func:`_pair` says; when a group does
    not pair, the result is None. The body of each answer script becomes
    :func:`merge_script` of the source and answer bodies when ``texts`` is on and the kind is
    ``"js"`` or ``"json"``, and the source body in each other case. The start and end tags of
    the answer are kept.
    """
    src = _script_list(source)
    ans = _script_list(answer)
    if src is None or ans is None:  # pragma: no cover - a script token has a body
        return None
    if Counter(s.key for s in src) != Counter(a.key for a in ans):
        return None
    chosen: dict[int, _Script] = {}
    for key in {s.key for s in src}:
        idx = [i for i, a in enumerate(ans) if a.key == key]
        pairs = _pair([s for s in src if s.key == key], [ans[i] for i in idx])
        if pairs is None:
            return None
        chosen.update({idx[j]: s for j, s in pairs.items()})
    out: list[str] = []
    pos = 0
    for i, a in enumerate(ans):
        s = chosen[i]
        if texts and s.kind in ("js", "json"):
            body = merge_script(s.body, a.body, s.kind)
        else:
            body = s.body
        out.append(answer[pos : a.start])
        out.append(body)
        pos = a.end
    out.append(answer[pos:])
    return "".join(out)
