"""A Markdown code fence that an engine put around its answer, removed (pure).

An engine can write a good translation as a Markdown code block: a line of three backticks,
often with a word such as ``html`` or the name of a language, then the text, then three
backticks. Some answers hold only the closing fence. A reader would see the backticks as text.
:func:`drop_fence` gives the answer without this wrapper. A fence is a run of three or more
backticks (:func:`has_fence`).

Lost text is the worst fault, so the rule removes the wrapper only when nothing else can be
meant. In each other case the answer comes back as it came, with its fence, and the caller
refuses it: a source without a fence must not get an answer that has one.

Known limits:

- One word that starts with an ASCII letter, alone on the opening line, is read as an info word.
  When the engine starts the translation on that line and breaks the line after one such word,
  the word is lost. The check of the lines sees this only when the source has two or more lines.
- An opening line without a closing fence is removed too. An answer that the engine did not
  finish can have this form, and only the finish reason tells it.
- A wrapper of ``~~~`` or of one or two backticks is not seen.
"""

from __future__ import annotations

import re

_FENCE = "`" * 3

#: An opening fence with its line: the fence, at most one info word and the line break. The
#: quantifiers are possessive, so a long run of one character is read one time only.
_OPENING_LINE = re.compile(
    r"`{3,}+[ \t]*+(?:[A-Za-z][A-Za-z0-9+#._-]{0,19}+[ \t]*+)?+(?:\r\n|\r|\n)", re.ASCII
)
_LINE_BREAK = re.compile(r"[\r\n]")
_LETTER_OR_DIGIT = re.compile(r"[^\W_]")


def has_fence(text: str) -> bool:
    """True when ``text`` holds a run of three or more backticks."""
    return _FENCE in text


def drop_fence(source: str, answer: str) -> str:
    """``answer`` without the code fence around it, or ``answer`` itself when the rule does not
    apply.

    Two things are removed, each one also without the other:

    - An opening line at the start: a fence and at most one info word (an ASCII letter, then
      ASCII letters, digits and ``+#._-``, at most 20 characters), alone on the line, with its
      line break (LF, CRLF or CR).
    - A closing fence at the end, alone on the last line or directly after the text.

    The white space on the two sides of a removed fence goes with it. Everything else stays as
    it is.

    ``answer`` comes back unchanged when one of these holds:

    - ``source`` has a fence: the fences of the answer can be a part of the text.
    - A fence is left after the removal: a comment stands before or after the block, the text
      is there two times, a fence stands inside the text, or an opening fence has text after it
      on its line. A number after the fence is no info word: it can be a part of the text.
    - No letter and no digit is left, and ``source`` holds one.
    - The closing fence stands on the line of the text, it is longer than three backticks, and
      the source or the rest of the answer holds a backtick. Its first backtick can then be the
      last character of the text (``rm`` in inline code, with a fence directly after it).
    """
    if has_fence(source) or not has_fence(answer):
        return answer
    text = answer
    start = answer.lstrip()
    if opening := _OPENING_LINE.match(start):
        text = start[opening.end() :].lstrip()
    end = text.rstrip()
    rest = end.rstrip("`")
    run = len(end) - len(rest)
    if run >= len(_FENCE):
        body = rest.rstrip()
        own_line = _LINE_BREAK.search(rest, len(body))
        if not own_line and run > len(_FENCE) and ("`" in source or "`" in body):
            return answer
        text = body
    if has_fence(text):
        return answer
    if _LETTER_OR_DIGIT.search(source) and not _LETTER_OR_DIGIT.search(text):
        return answer
    return text
