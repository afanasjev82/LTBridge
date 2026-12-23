"""Translation prompt builder.

Port of LTEngine's prompt.rs — produces the same system/user prompt pair
that the Rust implementation sends to the LLM.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

#: A model also writes the label in the target language itself. The forms of Estonian, Finnish,
#: Latvian, Lithuanian and Russian were read in saved translations (21 Dec 2026).
_OWN_NAMES: dict[str, tuple[str, ...]] = {
    "Dutch": ("Nederlands",),
    "Estonian": ("Eesti keel", "Eesti keeles", "Eesti"),
    "Finnish": ("Suomi", "Suomeksi", "Finniksi"),
    "French": ("Français",),
    "German": ("Deutsch",),
    "Italian": ("Italiano",),
    "Latvian": ("Latviešu", "Latviešu valoda", "Latviešu valodā", "Latviski"),
    "Lithuanian": ("Lietuvių", "Lietuvių kalba", "Lietuviškai"),
    "Polish": ("Polski",),
    "Russian": ("Русский",),
    "Spanish": ("Español",),
    "Swedish": ("Svenska",),
    "Ukrainian": ("Українська",),
}


@dataclass
class Prompt:
    system: str
    user: str
    #: The text and the language names that the user prompt holds (for :meth:`clean`). ``source``
    #: is empty for an auto source.
    text: str = field(default="", compare=False)
    target: str = field(default="", compare=False)
    source: str = field(default="", compare=False)

    def clean(self, answer: str) -> str:
        """``answer`` without the label that ends the prompt, ``<target language>:``.

        For a text that is already in the target language a model can answer with the end of the
        prompt: the text, the label, then sometimes the translation. The later checks see only
        what this method returns, so it must not lose text. When it is not sure, it keeps the
        label. It removes:

        - each label, when the rest is the source text word for word;
        - the part above the first label, when that part is the source text word for word (with or
          without the prompt's source label) and the part under the label is long enough to be the
          full translation;
        - a label that is alone on its line, when the answer has that many lines more than the
          source. A label with text after it can be a real word (``Eesti: 3 päeva``) and stays;
        - a label before the first tag, when the source starts with a tag;
        - the prompt's ``Text:`` at the start, when the source does not start with that word.

        A source that has such a label itself, or as many colons and dashes as the answer, is
        left as it is: there the label can be the translation of a word of the source.
        """
        if not self.target or _count(_SEPARATOR, answer) <= _count(_SEPARATOR, self.text):
            return answer
        if not _TEXT_WORD.match(self.text):
            answer = _TEXT_LABEL.sub("", answer)
        names = sorted((self.target, *_OWN_NAMES.get(self.target, ())), key=len, reverse=True)
        # A model can also write a full stop after a label that ends the answer.
        label = re.compile(
            rf"^[ \t\r]*(?:{'|'.join(map(re.escape, names))}):(?:[ \t\r]*\.(?=\s*\Z))?[ \t\r]*",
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
        copy = _words(answer[: first.start()])
        if copy in (source, _words(self.source) + source) and set(rest) <= set(alone):
            after = self._without(answer, rest, first.end())
            if _is_full(_words(after), source):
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


#: The word before the text in the prompt of an auto source, as it is or translated.
_TEXT_WORD = re.compile(r"\s*(?:Text|Текст|Tekst|Tekstas|Teksts|Teksti)\b", re.IGNORECASE)
_TEXT_LABEL = re.compile(rf"\A{_TEXT_WORD.pattern}\s*:\s*", re.IGNORECASE)
#: A colon or a dash between two words. A translation can write one for the other. A colon
#: between two digits is a time or a ratio.
_SEPARATOR = re.compile(r"(?<!\d):|:(?!\d)|[\uff1a\ufe55\u2013\u2014]|(?<=\s)-(?=\s)")
_LINE = re.compile(r"^.*\S", re.MULTILINE)
_PARAGRAPH = re.compile(r"\n[ \t\r]*\n")


def _is_full(words: list[str], source: list[str]) -> bool:
    """False when ``words`` are too short for ``source``, or are only a part of its words."""
    long_enough = 2 * sum(map(len, words)) >= sum(map(len, source))
    return long_enough and not Counter(words) < Counter(source)


def _count(pattern: re.Pattern[str], text: str) -> int:
    return sum(1 for _ in pattern.finditer(text))


def _words(text: str) -> list[str]:
    """The words of ``text`` in order, without tags and without case."""
    return re.findall(r"\w+", re.sub(r"<[^<>]*>", " ", text).casefold())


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

        if self._source == "auto":
            user = (
                f"Translate the text below to {self._target}.\n\nText: {text}\n\n{self._target}:\n"
            )
        else:
            user = (
                f"Translate the text below from {self._source} to {self._target}.\n\n"
                f"{self._source}: {text}\n\n"
                f"{self._target}:\n"
            )

        source = "" if self._source == "auto" else self._source
        return Prompt(system=system, user=user, text=text, target=self._target, source=source)
