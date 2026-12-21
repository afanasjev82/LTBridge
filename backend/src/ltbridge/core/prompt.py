"""Translation prompt builder.

Port of LTEngine's prompt.rs — produces the same system/user prompt pair
that the Rust implementation sends to the LLM.
"""

from __future__ import annotations

import re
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
    #: The text and the target language name that the user prompt holds (for :meth:`clean`).
    text: str = field(default="", compare=False)
    target: str = field(default="", compare=False)

    def clean(self, answer: str) -> str:
        """``answer`` without an echo of the prompt's own last line, ``<target language>:``.

        For a text that is already in the target language a model can answer with the end of the
        prompt: the text, the label, then sometimes the translation. When the part above the
        label repeats the source, the part under it is the answer. In every other case only the
        label goes, so no text is lost. A label counts at the start of the answer or of a line.
        The prompt's ``Text:`` at the start of the answer goes too.
        A source text that has such a label itself is left as it is.
        """
        # A label always adds a colon: `Inglise: jah` is `English: yes`.
        if not self.target or answer.count(":") <= self.text.count(":"):
            return answer
        if _TEXT_WORD.match(answer) and not _TEXT_WORD.match(self.text):
            answer = _TEXT_WORD.sub("", answer)
        names = sorted((self.target, *_OWN_NAMES.get(self.target, ())), key=len, reverse=True)
        label = re.compile(
            rf"(?:(?:^|[ \t\r]*\n)\s*)(?:{'|'.join(map(re.escape, names))}):(?P<rest>[ \t\r]*\n?)",
            re.IGNORECASE,
        )
        found = label.search(answer)
        if found is None or label.search(self.text):
            return answer
        after = answer[found.end() :].strip()
        echo = answer[: found.start()]
        if after and echo and not label.search(after) and _repeats(echo, self.text):
            return after

        def gap(m: re.Match[str]) -> str:
            left, right = answer[: m.start()], answer[m.end() :]
            if not left.strip() or not right.strip() or left.endswith(">") or right.startswith("<"):
                return ""
            return "\n"

        clean = label.sub(gap, answer).strip()
        # The text is the name of the language ("English"): only the colon goes.
        return clean or (answer.strip().rstrip(":") if _repeats(answer, self.text) else "")


#: The word before the text in the prompt of an auto source, as it is or translated.
_TEXT_WORD = re.compile(r"^\s*(?:Text|Текст|Tekst|Tekstas|Teksts|Teksti)\s*:\s*", re.IGNORECASE)


def _repeats(part: str, source: str) -> bool:
    """True when ``part`` has mostly the words of ``source``."""
    a, b = (set(re.findall(r"\w+", re.sub(r"<[^<>]*>", " ", t).casefold())) for t in (part, source))
    return bool(a) and len(a & b) >= 0.6 * len(a | b)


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

        return Prompt(system=system, user=user, text=text, target=self._target)
