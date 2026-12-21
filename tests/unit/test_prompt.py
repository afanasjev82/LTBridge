import pytest
from ltbridge.core.prompt import Prompt, PromptBuilder

SYSTEM_TEXT = (
    "You are an expert linguist, specializing in translation. "
    "You are able to capture the nuances of the languages you translate. "
    "You pay attention to masculine/feminine/plural and proper use of articles and grammar. "
    "You always provide natural sounding translations that fully preserve the meaning of the original text. "
    "You never provide explanations for your work. "
    "You always answer with the translated text and nothing else."
)


def test_explicit_source_user_prompt() -> None:
    p = (
        PromptBuilder()
        .set_source_language("English")
        .set_target_language("Russian")
        .set_format("text")
        .build("Hello")
    )
    assert p.system == SYSTEM_TEXT
    assert (
        p.user
        == "Translate the text below from English to Russian.\n\nEnglish: Hello\n\nRussian:\n"
    )


def test_auto_source_user_prompt() -> None:
    p = PromptBuilder().set_source_language("auto").set_target_language("German").build("Hi")
    assert p.user == "Translate the text below to German.\n\nText: Hi\n\nGerman:\n"


def test_html_system_prompt_has_tag_sentence() -> None:
    p = PromptBuilder().set_format("html").set_target_language("French").build("<b>x</b>")
    assert "You must preserve all HTML tags and elements in the translation. " in p.system
    assert p.system.endswith("You always answer with the translated text and nothing else.")


def _prompt(text: str, target: str = "English") -> Prompt:
    return PromptBuilder().set_source_language("auto").set_target_language(target).build(text)


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Foot Warmer\n\nEnglish:\n", "Foot Warmer"),
        ("Foot Warmer\n\nEnglish:", "Foot Warmer"),
        ("Foot Warmer\n\nENGLISH:\nFOOT WARMER", "FOOT WARMER"),
        ("Foot Warmer\n\nEnglish:\nWarmer for feet\n", "Warmer for feet"),
        ("English:\nFoot warmer", "Foot warmer"),
        ("Foot Warmer\r\n\r\nEnglish:\r\nFoot warmer", "Foot warmer"),
        ("Foot warmer", "Foot warmer"),
        ("Language, English: yes", "Language, English: yes"),
        ("Foot\n\nRussian:\n", "Foot\n\nRussian:\n"),
    ],
)
def test_clean_removes_the_echo_of_the_label(answer: str, expected: str) -> None:
    assert _prompt("Foot Warmer").clean(answer) == expected


def test_clean_keeps_a_label_line_of_the_source() -> None:
    text = "Manual\nEnglish:\npage 4"
    assert _prompt(text).clean(text) == text


def test_clean_changes_nothing_without_a_target() -> None:
    assert Prompt(system="s", user="u").clean("a\n\nEnglish:") == "a\n\nEnglish:"


@pytest.mark.parametrize(
    ("target", "label"),
    [
        ("Russian", "РУССКИЙ"),
        ("Estonian", "Eesti keel"),
        ("Lithuanian", "Lietuvių kalba"),
        ("Latvian", "Latviešu"),
        ("Finnish", "Suomi"),
    ],
)
def test_clean_knows_the_label_in_the_target_language(target: str, label: str) -> None:
    assert _prompt("60", target).clean(f"60\n\n{label}:\n") == "60"
    assert _prompt("60").clean(f"60\n\n{label}:\n") == f"60\n\n{label}:\n"


def test_clean_loses_no_part_of_a_long_text() -> None:
    text = "Best cases<br>RACK server cases are strong"
    assert _prompt(text).clean("Best cases<br>\n\nEnglish:RACK server cases are strong") == text
    text = "One two three.\nFour five six."
    answer = "One two three.\n\nEnglish:\nFour five six.\n\nEnglish:"
    assert _prompt(text).clean(answer) == text


@pytest.mark.parametrize(
    ("text", "target", "answer", "expected"),
    [
        ("Original", "English", "Text: Original", "Original"),
        ("None", "Latvian", "Teksts: Nav\n\nLatviski:", "Nav"),
        ("Text: a", "English", "Text: a", "Text: a"),
        ("English", "English", "English:", "English"),
        ("Inglise: jah", "English", "English: yes", "English: yes"),
        ("Bag Zipper", "Lithuanian", "Bag Zipper\n\nLietuvių: Rankinė", "Rankinė"),
    ],
)
def test_clean_knows_the_other_words_of_the_prompt(
    text: str, target: str, answer: str, expected: str
) -> None:
    assert _prompt(text, target).clean(answer) == expected
