import re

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


RACK = (
    "The rack holds ten servers and two switches.",
    "It ships with rails and screws.",
    "Warranty is five years.",
)
RU = "Стойка вмещает десять серверов. Гарантия пять лет."


@pytest.mark.parametrize(
    ("text", "target", "answer"),
    [
        # The label is before the last sentence of one paragraph.
        (" ".join(RACK), "English", f"{RACK[0]} {RACK[1]}\n\nEnglish:\n{RACK[2]}"),
        # All tags are under the label.
        (
            "Steel case for heavy tools. <b>Weight 4 kg</b><br>Made in Estonia",
            "English",
            "Steel case for heavy tools.\n\nEnglish:\n<b>Weight 4 kg</b><br>Made in Estonia",
        ),
        # Repeated words: the part above the label has each word of the source, but not the text.
        (
            "Red cable, one metre. Blue cable, two metre. Red cable, two metre.",
            "English",
            "Red cable, one metre. Blue cable, two metre.\n\nEnglish:\nRed cable, two metre.",
        ),
        # The part above the label is not complete, the part under it is long.
        (
            "Стойка вмещает десять серверов и два коммутатора. Гарантия пять лет.",
            "English",
            (
                "Стойка вмещает десять серверов и два коммутатора.\n\nEnglish:\n"
                "The warranty period for this product is five years."
            ),
        ),
        # The source is complete above the label, the part under it is not a full translation.
        (RU, "English", f"{RU}\n\nEnglish:\nThe rack holds."),
        (" ".join(RACK), "English", f"{' '.join(RACK)}\n\nEnglish:\n{RACK[0]} {RACK[1]}"),
    ],
)
def test_clean_drops_no_text_around_a_label(text: str, target: str, answer: str) -> None:
    # MUTATION: a word-set ratio in place of the word-for-word test, or no `_is_full`, turns a
    # row red.
    out = _prompt(text, target).clean(answer)
    words = re.findall(r"\w+", answer.replace("English:", ""))
    assert re.findall(r"\w+", out.replace("English:", "")) == words


@pytest.mark.parametrize(
    ("text", "target", "answer"),
    [
        ("Estonia – 3 days\nFinland – 5 days", "Estonian", "Eesti: 3 päeva\nSoome: 5 päeva"),
        ("Estonia - 3 days", "Estonian", "Eesti:\n3 päeva"),
        ("Estonia\n3 days", "Estonian", "Eesti:\n3 päeva"),
        ("Estonia - 9.00", "Estonian", "Eesti:\n9:00"),
        ("Manual\nEnglish:\npage 4 of 9", "English", "Manual\nEnglish:\npage: 4\nof 9"),
        ("Keyboard, English", "English", "  Keyboard\nEnglish: yes \n"),
        ("🇬🇧 ✓", "English", "English: Yes"),
        ("Finland, free delivery", "Finnish", "Suomi: ilmainen toimitus"),
        ("Estonia 9.00–17.00", "Estonian", "Eesti: 9:00–17:00"),
        ("英语：有", "English", "English: Yes"),
        ("文本：红色", "English", "Text: red"),
        ("Text up to 10 characters", "Estonian", "Tekst: kuni 10 tähemärki"),
    ],
)
def test_clean_keeps_a_real_word_that_equals_a_label(text: str, target: str, answer: str) -> None:
    # MUTATION: a count of ASCII colons only, or the removal of a label with text after it, turns
    # a row red.
    assert _prompt(text, target).clean(answer) == answer


@pytest.mark.parametrize(
    ("text", "target", "answer", "expected"),
    [
        # A real answer of a worker: only the last line is the prompt's label.
        (
            "语言\n英语：有\n俄语：无",
            "English",
            "Language\nEnglish: Yes\nRussian: No\n\nEnglish:",
            "Language\nEnglish: Yes\nRussian: No",
        ),
        ("Samsung - 256GB", "English", "Samsung - 256GB\n\nEnglish:", "Samsung - 256GB"),
        ("Foot Warmer", "English", "Foot Warmer\n\nEnglish:\n\nEnglish:\n", "Foot Warmer"),
        ("Foot Warmer", "English", "Foot\n\nEnglish:\nWarmer\n\nEnglish:.", "Foot\nWarmer"),
        (
            "Foot Warmer",
            "English",
            "Foot Warmer\n\nEnglish:\nFoot warmer\n\nEnglish:",
            "Foot warmer",
        ),
        # The last line can be a word of the translation, so the copy above it stays too.
        (
            "Foot Warmer",
            "English",
            "Foot Warmer\n\nEnglish:\nFoot warmer\nEnglish: yes",
            "Foot Warmer\nFoot warmer\nEnglish: yes",
        ),
        ("A a.\n\nB b.", "English", "A a.\n\nEnglish:\nB b.", "A a.\n\nB b."),
        (RU, "English", f"{RU}\n\nEnglish:\nIt holds ten servers. Warranty is five years.", None),
        ("<p>Hi</p>\n<p>a</p>", "Estonian", "Eesti:\t<p>Tere</p><p>a</p>", "<p>Tere</p><p>a</p>"),
        ("Tooteinfo", "Finnish", "Tuotetiedot\n\nSuomi:.", "Tuotetiedot"),
        ("Hammer", "English", "English:", ""),
    ],
)
def test_clean_removes_only_the_label(
    text: str, target: str, answer: str, expected: str | None
) -> None:
    # MUTATION: no line count, no stop after the last label, or one line break for a paragraph
    # break turns a row red.
    if expected is None:
        expected = answer.rpartition("\n")[2]
    assert _prompt(text, target).clean(answer) == expected


def test_clean_knows_the_source_label_before_a_copy() -> None:
    # MUTATION: a copy test without the source label turns this red.
    builder = PromptBuilder().set_source_language("Russian").set_target_language("English")
    prompt = builder.build("Стальной стеллаж")
    assert prompt.clean("Russian: Стальной стеллаж\n\nEnglish:\nSteel rack") == "Steel rack"
    # No full copy: the word can be a part of the translation.
    assert prompt.clean("Russian: steel rack") == "Russian: steel rack"


def test_clean_keeps_every_word_wherever_the_label_is() -> None:
    # The label before each word of a copy: the answer is the source, word for word.
    # MUTATION: the drop of a part that is not the full source turns this red.
    words = " ".join(RACK).split()
    for i in range(1, len(words)):
        answer = f"{' '.join(words[:i])}\n\nEnglish:\n{' '.join(words[i:])}"
        assert _prompt(" ".join(words)).clean(answer).split() == words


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
