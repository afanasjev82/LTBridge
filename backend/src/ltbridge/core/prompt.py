"""Translation prompt builder.

Port of LTEngine's prompt.rs. The system prompts and the user prompt of an auto source are equal
to the ones of the Rust program. For a named source the Rust program writes the name of the
source language before the text. LTBridge writes ``Text:`` there too, because a model copied the
name into its answer.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .fence import drop_fence
from .text_scripts import text_amount, text_size

#: The label before the text in the user prompt.
TEXT_LABEL = "Text:"


@dataclass
class Prompt:
    system: str
    user: str
    #: The text and the name of the target language in the user prompt (for :meth:`clean`).
    text: str = field(default="", compare=False)
    target: str = field(default="", compare=False)

    def clean(self, answer: str) -> str:
        """``answer`` without the echo of the user prompt and without a code fence around it.

        A model can answer with parts of the prompt: the label ``Text:``, the text, the label
        ``<target language>:``, then sometimes the translation. It can also write a label in
        another language. The later checks see only what this method returns, so it must not lose
        text. When it is not sure, it keeps the label. Each step gets the result of the step
        before it:

        - the label ``<target language>:`` goes (:meth:`_without_target_label`);
        - a label in another language goes (:func:`_without_unknown_label`);
        - the label ``Text:`` at the start goes, when the rest is the source text word for word.

        An answer with no more colons and dashes than the source keeps its labels: there the label
        can be the translation of a word of the source.

        The fence goes before and after these steps (:func:`~.fence.drop_fence`), because a label
        can stand inside or outside the code block. A prompt that does not know its text changes
        nothing.
        """
        if not self.text:
            return answer
        answer = drop_fence(self.text, answer)
        if not self.target or not _has_more_separators(answer, self.text):
            return answer
        answer = _without_unknown_label(self._without_target_label(answer), self.text)
        rest = _TEXT_LABEL_START.sub("", answer)
        words = _words(rest)
        return drop_fence(self.text, rest if words and words == _words(self.text) else answer)

    def _without_target_label(self, answer: str) -> str:
        """``answer`` without the label that ends the prompt, ``<target language>:``.

        It removes:

        - each label, when the rest is the source text word for word;
        - the part above the first label, when that part is the source text word for word, with or
          without the label ``Text:``, and the part under the label is long enough to be the full
          translation;
        - a label that is alone on its line, when the answer has that many lines more than the
          source. A label with text after it can be a real word (``English: yes``) and stays;
        - a label before the first tag, when the source starts with a tag.

        A source that has such a label itself is not touched.
        """
        # A model can also write a full stop after a label that ends the answer.
        label = re.compile(
            rf"^[ \t\r]*{re.escape(self.target)}:(?:[ \t\r]*\.(?=\s*\Z))?[ \t\r]*",
            re.IGNORECASE | re.MULTILINE,
        )
        if label.search(self.text):
            return answer
        if self.text.lstrip().startswith("<") and (m := label.match(start := answer.lstrip())):
            tail = start[m.end() :].lstrip()
            answer = tail if tail.startswith("<") else answer
        labels = list(label.finditer(answer))
        source = _words(self.text)
        if not labels or not source:
            return answer
        bare = self._without(answer, labels)
        if not bare:
            # The text is the name of the language ("English"): only the colon goes.
            return answer.strip().rstrip(":") if _words(answer) == source else ""
        if _words(bare) == source:
            return bare
        alone = [m for m in labels if answer[m.end() : m.end() + 1] in ("", "\n")]
        first, rest = labels[0], labels[1:]
        above = answer[: first.start()]
        copies = _words(above), _words(_TEXT_LABEL_START.sub("", above))
        if source in copies and set(rest) <= set(alone):
            after = self._without(answer, rest, first.end())
            if _is_translation(after, self.text):
                return after
        if alone and len(alone) <= _count(_LINE, answer) - _count(_LINE, self.text):
            return self._without(answer, alone)
        return answer

    def _without(self, answer: str, labels: list[re.Match[str]], start: int = 0) -> str:
        """``answer`` from ``start`` without ``labels``; the parts keep a line or paragraph break."""
        gap = "\n\n" if _PARAGRAPH.search(self.text) else "\n"
        begins = [start, *(m.end() for m in labels)]
        ends = [*(m.start() for m in labels), len(answer)]
        out = ""
        for begin, end in zip(begins, ends, strict=True):
            part = answer[begin:end].strip()
            if out and part and not out.endswith(">") and not part.startswith("<"):
                out += gap
            out += part
        return out


_TEXT_LABEL_START = re.compile(rf"\A\s*{TEXT_LABEL[:-1]}\s*:\s*", re.IGNORECASE)
#: A colon or a dash between two words. A translation can write one for the other. A colon
#: between two digits is a time or a ratio.
_SEPARATOR = re.compile(r"(?<!\d):|:(?!\d)|[\uff1a\ufe55\u2013\u2014]|(?<=\s)-(?=\s)")
_LINE = re.compile(r"^.*\S", re.MULTILINE)
_PARAGRAPH = re.compile(r"\n[ \t\r]*\n")
_TAG = re.compile(r"<[^<>]*>")
#: A line that ends with a colon. A full stop can follow the colon.
_COLON_LINE = re.compile(r"^.*[:\uff1a][^\S\n]*(?:\.[^\S\n]*)?$", re.MULTILINE)
#: The largest label: its size with the colon (:func:`~.text_scripts.text_size`: a sentence of a
#: script without word spaces is short and has one "word"), and its words.
_LABEL_CHARS = 40
_LABEL_WORDS = 4


def _without_unknown_label(answer: str, source: str) -> str:
    """``answer`` without a label that the prompt does not hold.

    A model can write the label of the prompt in another language. A line is a label by its form
    (:func:`_is_label`), so no list of names is necessary. A label goes in two places only:

    - As the last line, after a blank line, when the answer has exactly one line with a colon at
      its end more than the source, has more lines than the source, and is long enough without
      the label. The prompt has a blank line before its last label, and the echo copies it. The
      part above the label must also end as the source ends (:func:`_kind_of_end`). If it does
      not, the last words of the translation can be in the last line. A source that ends with a
      mark is an exception, because some scripts write no mark at the end of a sentence.
    - As the only line, when the source does not end with a colon and the label is too short to
      be the translation. The result is empty, and the later checks refuse it.

    In all other cases the line can be a part of the translation, and it stays. The answer also
    stays as it is when it has no more colons and dashes than the source. Known limits:

    - The last sentence of a translation goes too when the engine puts a blank line before it
      that the source does not have, and ends it with a colon.
    - A very short translation that ends with a colon, alone in the answer, counts as a label
      (``Notes:`` for a long sentence). The checks then refuse the empty result.
    """
    if not _has_more_separators(answer, source):
        return answer
    above, last = _split_last_line(answer)
    if not _is_label(last):
        return answer
    if not above:
        return answer if _ends_with_colon(source) or _is_full(last, source) else ""
    one_more = _count(_COLON_LINE, answer) == _count(_COLON_LINE, source) + 1
    more_lines = _count(_LINE, answer) > _count(_LINE, source)
    apart = _last_line_stands_apart(answer)
    same_end = _kind_of_end(source) in ("mark", _kind_of_end(above))
    is_echo = one_more and more_lines and apart and same_end and _is_full(above, source)
    return above if is_echo else answer


def _is_label(line: str) -> bool:
    """True when ``line`` has the form of a label: short, a letter, one colon at the end, no other
    colon or dash, no tag."""
    line = line.strip()
    name = line.rstrip(".").rstrip()[:-1]
    return (
        text_size(line) <= _LABEL_CHARS
        and len(name.split()) <= _LABEL_WORDS
        and _SEPARATOR.search(name) is None
        and _COLON_LINE.fullmatch(line) is not None
        and any(map(str.isalpha, name))
        and "<" not in line
        and ">" not in line
    )


def _split_last_line(text: str) -> tuple[str, str]:
    """The part above the last line that is not blank, and that line."""
    above, _, last = text.rstrip().rpartition("\n")
    return above.strip(), last


def _last_line_stands_apart(text: str) -> bool:
    """True when a blank line stands before the last line that is not blank."""
    above = text.rstrip().rpartition("\n")[0]
    return not above.rpartition("\n")[2].strip()


def _kind_of_end(text: str) -> str:
    """What the last character of ``text`` is: the end of a tag, a part of a word, or a mark."""
    last = text.rstrip()[-1:]
    return "tag" if last == ">" else "word" if text_amount(last) else "mark"


def _ends_with_colon(text: str) -> bool:
    return _COLON_LINE.fullmatch(_split_last_line(text)[1]) is not None


def _is_translation(under: str, source: str) -> bool:
    """True when ``under``, the part under a label, is long enough to be the full translation.

    Its last line can be one more label. Then the words of that line do not count.
    """
    above, last = _split_last_line(under)
    if _is_label(last) and not _ends_with_colon(source):
        under = above
    return _is_full(under, source)


def _is_full(part: str, source: str) -> bool:
    """False when ``part`` is too short for ``source``, or holds only a part of its words."""
    long_enough = 2 * text_amount(_TAG.sub(" ", part)) >= text_amount(_TAG.sub(" ", source))
    return long_enough and not Counter(_words(part)) < Counter(_words(source))


def _has_more_separators(answer: str, source: str) -> bool:
    return _count(_SEPARATOR, answer) > _count(_SEPARATOR, source)


def _count(pattern: re.Pattern[str], text: str) -> int:
    return sum(1 for _ in pattern.finditer(text))


def _words(text: str) -> list[str]:
    """The words of ``text`` in order, without tags and without case."""
    return re.findall(r"\w+", _TAG.sub(" ", text).casefold())


_SYSTEM_TEXT = (
    "You are an expert linguist, specializing in translation. "
    "You are able to capture the nuances of the languages you translate. "
    "You pay attention to masculine/feminine/plural and proper use of articles and grammar. "
    "You always provide natural sounding translations that fully preserve the meaning of the original text. "
    "You never provide explanations for your work. "
    "You always answer with the translated text and nothing else."
)

_SYSTEM_HTML = (
    "You are an expert linguist, specializing in translation. "
    "You are able to capture the nuances of the languages you translate. "
    "You pay attention to masculine/feminine/plural and proper use of articles and grammar. "
    "You always provide natural sounding translations that fully preserve the meaning of the original text. "
    "You never provide explanations for your work. "
    "You must preserve all HTML tags and elements in the translation. "
    "You always answer with the translated text and nothing else."
)


class PromptBuilder:
    """Builds system+user prompts for translation (mirrors LTEngine's PromptBuilder)."""

    def __init__(self) -> None:
        self._source: str = "auto"
        self._target: str = "English"
        self._format: str = "text"

    def set_source_language(self, name: str) -> PromptBuilder:
        self._source = name
        return self

    def set_target_language(self, name: str) -> PromptBuilder:
        self._target = name
        return self

    def set_format(self, fmt: str) -> PromptBuilder:
        self._format = fmt
        return self

    def build(self, text: str) -> Prompt:
        system = _SYSTEM_HTML if self._format == "html" else _SYSTEM_TEXT

        named = "" if self._source == "auto" else f"from {self._source} "
        user = (
            f"Translate the text below {named}to {self._target}.\n\n"
            f"{TEXT_LABEL} {text}\n\n"
            f"{self._target}:\n"
        )
        return Prompt(system=system, user=user, text=text, target=self._target)
