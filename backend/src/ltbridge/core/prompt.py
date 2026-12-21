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
    "Latvian": ("Latviešu", "Latviešu valoda", "Latviešu valodā"),
    "Lithuanian": ("Lietuvių", "Lietuvių kalba"),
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
        """``answer`` without an echo of the prompt's own last lines.

        The user prompt ends with ``<text>``, an empty line and ``<target language>:``. For a
        text that is already in the target language a model can answer with that end of the
        prompt: the text, then the label, then sometimes the translation. The part after the
        label is the answer. When nothing is after it, the part before it is. A source text
        that has such a line itself, and an answer without one, are left as they are.
        """
        if not self.target:
            return answer
        names = "|".join(re.escape(n) for n in (self.target, *_OWN_NAMES.get(self.target, ())))
        label = re.compile(rf"^[ \t]*(?:{names}):[ \t\r]*$", re.IGNORECASE | re.MULTILINE)
        found = label.search(answer)
        if found is None or label.search(self.text):
            return answer
        return answer[found.end() :].strip() or answer[: found.start()].rstrip()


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
