"""Guards: the code has no rule for one language (words of a language, lists of languages).

LTBridge serves each language in the same way. A property of a script or a Unicode
property is allowed. The two guards read the source files of the package:

1. No letter outside ASCII, in code, strings, comments or docstrings.
2. No tuple, list, set or dict literal with two or more languages of ``LANGUAGES``.

A name is the English name or an own name (see ``OWN_NAMES``). A name always counts.
A code counts only when each string of the literal is a code, because ``is``, ``it``,
``id``, ``th`` or ``tr`` are also normal words and html tag names. In a dict the keys
and the values are two groups for this rule. The case of a letter does not matter.
"""

from __future__ import annotations

import ast
import unicodedata
from pathlib import Path

import pytest
from ltbridge.core.languages import LANGUAGES

PACKAGE = Path(__file__).resolve().parents[2] / "backend" / "src" / "ltbridge"

# These files hold the language data of the Rust program.
LANGUAGE_DATA = {"core/languages.py", "core/whatlang.py", "core/_whatlang_data.py"}
# The generated Unicode table is no rule for a language.
LETTERS_ALLOWED = LANGUAGE_DATA | {"core/_unicode_data.py"}

# The own names of languages that the clean-up of v0.6.3 held.
OWN_NAMES = (
    "Nederlands",
    "Eesti keel",
    "Eesti keeles",
    "Eesti",
    "Suomi",
    "Suomeksi",
    "Finniksi",
    "Fran\u00e7ais",
    "Deutsch",
    "Italiano",
    "Latvie\u0161u",
    "Latvie\u0161u valoda",
    "Latvie\u0161u valod\u0101",
    "Latviski",
    "Lietuvi\u0173",
    "Lietuvi\u0173 kalba",
    "Lietuvi\u0161kai",
    "Polski",
    "\u0420\u0443\u0441\u0441\u043a\u0438\u0439",
    "Espa\u00f1ol",
    "Svenska",
    "\u0423\u043a\u0440\u0430\u0457\u043d\u0441\u044c\u043a\u0430",
)

NAMES = {name.casefold() for name in (*OWN_NAMES, *(lang.name for lang in LANGUAGES))}
CODES = {code.casefold() for lang in LANGUAGES for code in (lang.code, lang.internal_code)}


def _files(allowed: set[str]) -> list[tuple[str, str]]:
    files = [
        (path.relative_to(PACKAGE).as_posix(), path.read_text(encoding="utf-8"))
        for path in sorted(PACKAGE.rglob("*.py"))
    ]
    # A renamed data file must not stay in the list of exceptions.
    assert LANGUAGE_DATA <= {name for name, _ in files}
    return [(name, text) for name, text in files if name not in allowed]


def _foreign_letters(source: str) -> list[tuple[int, str]]:
    """Return the line and the character name of each letter outside ASCII."""
    return [
        (number, unicodedata.name(char, f"U+{ord(char):04X}"))
        for number, line in enumerate(source.split("\n"), 1)
        for char in line
        if not char.isascii() and unicodedata.category(char).startswith("L")
    ]


def _strings(node: ast.expr | None) -> list[str]:
    """Return the string constants of an element, also from the literals inside it."""
    if isinstance(node, ast.Constant):
        return [node.value.casefold()] if isinstance(node.value, str) else []
    if isinstance(node, ast.Dict):
        return [s for item in (*node.keys, *node.values) for s in _strings(item)]
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return [s for item in node.elts for s in _strings(item)]
    return []


def _language_literals(source: str) -> list[tuple[int, list[str]]]:
    """Return the line and the languages of each literal that lists languages."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Dict):
            groups = [
                [s for item in items for s in _strings(item)]
                for items in (node.keys, node.values)
            ]
        elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            groups = [_strings(node)]
        else:
            continue
        hits = {s for group in groups for s in group if s in NAMES}
        for group in groups:
            if all(s in CODES for s in group):
                hits.update(group)
        if len(hits) >= 2:
            found.append((node.lineno, sorted(hits)))
    return found


def test_no_letter_outside_ascii() -> None:
    faults = [
        f"{name}:{line}: {char}"
        for name, text in _files(LETTERS_ALLOWED)
        for line, char in _foreign_letters(text)
    ]
    assert not faults, "\n".join(faults)


def test_no_list_of_languages() -> None:
    faults = [
        f"{name}:{line}: {hits!a}"
        for name, text in _files(LANGUAGE_DATA)
        for line, hits in _language_literals(text)
    ]
    assert not faults, "\n".join(faults)


def test_the_letter_guard_sees_each_place() -> None:
    source = 'WORD = "\u0422"\n# \u00e9\n"""\u4e2d"""\n\u0101 = 1\n'
    assert [line for line, _ in _foreign_letters(source)] == [1, 2, 3, 4]
    assert _foreign_letters(source)[0] == (1, "CYRILLIC CAPITAL LETTER TE")


def test_the_letter_guard_allows_marks_and_escapes() -> None:
    assert _foreign_letters('DOTS = "\u2026\uff1a\u201c"  # \\u4e2d \\N{EM DASH}\n') == []


@pytest.mark.parametrize(
    "source",
    [
        # Own names, as v0.6.3 had them.
        'NAMES = {"Dutch": ("Nederlands",), "German": ("Deutsch",)}',
        'NAMES = ["Suomi", "Polski"]',
        'NAMES = ("lietuvi\\u0173", "ESPA\\u00d1OL")',
        'NAMES = {1: "English", 2: "french"}',
        'DENSE = frozenset({"zh", "ja", "ko"})',
        'DENSE = ("ZH", "zh-Hant")',
        'FACTORS = {"zh": 3, "ja": 2}',
        'FACTORS = [("zh", 3), ("ja", 2)]',
        'PAIRS = {"a": "et", "b": "fi"}',
    ],
)
def test_the_list_guard_sees_a_list_of_languages(source: str) -> None:
    assert _language_literals(source)


@pytest.mark.parametrize(
    "source",
    [
        'TAGS = ("thead", "tr", "th", "td")',
        'WORDS = ["is", "it", "name"]',
        'CHECKS = {"id": "join", "code": "en"}',
        'DEFAULT = {"code": "en", "name": "English"}',
        'ONE = ("de", "DE")',
        'text = "Translate from English to German."',
    ],
)
def test_the_list_guard_allows_normal_words(source: str) -> None:
    assert _language_literals(source) == []
