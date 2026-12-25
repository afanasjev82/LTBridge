import random
import re
import time

import pytest
from ltbridge.core.prompt import TEXT_LABEL, Prompt, PromptBuilder

SYSTEM_TEXT = (
    "You are an expert linguist, specializing in translation. "
    "You are able to capture the nuances of the languages you translate. "
    "You pay attention to masculine/feminine/plural and proper use of articles and grammar. "
    "You always provide natural sounding translations that fully preserve the meaning of the original text. "
    "You never provide explanations for your work. "
    "You always answer with the translated text and nothing else."
)
SYSTEM_HTML = SYSTEM_TEXT.replace(
    "You always answer",
    "You must preserve all HTML tags and elements in the translation. You always answer",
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
        p.user == "Translate the text below from English to Russian.\n\nText: Hello\n\nRussian:\n"
    )


def test_auto_source_user_prompt() -> None:
    p = PromptBuilder().set_source_language("auto").set_target_language("German").build("Hi")
    assert p.user == "Translate the text below to German.\n\nText: Hi\n\nGerman:\n"


def test_html_system_prompt_has_tag_sentence() -> None:
    p = PromptBuilder().set_format("html").set_target_language("French").build("<b>x</b>")
    assert p.system == SYSTEM_HTML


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
        ("Английский – 3 дня\nFinnish – 5", "English", "English: 3 days\nFinnish: 5 days"),
        ("Английский - 3 дня", "English", "English:\n3 days"),
        ("Английский\n3 дня", "English", "English:\n3 days"),
        ("Manual\nEnglish:\npage 4 of 9", "English", "Manual\nEnglish:\npage: 4\nof 9"),
        ("Keyboard, English", "English", "  Keyboard\nEnglish: yes \n"),
        ("🇬🇧 ✓", "English", "English: Yes"),
        ("Finland, free delivery", "Finnish", "Suomi: ilmainen toimitus"),
        ("Estonia 9.00–17.00", "Estonian", "Eesti: 9:00–17:00"),
        ("英语：有", "English", "English: Yes"),
        ("文本：红色", "English", "Text: red"),
        ("Text up to 10 characters", "Estonian", "Tekst: kuni 10 tähemärki"),
        ("Text up to 10 characters", "German", "Text: bis zu 10 Zeichen"),
        ("Текст до 10 символов", "English", "Text: up to 10 characters"),
        ("Hello there, my friend", "Lithuanian", "Text: Labas, drauge"),
        ("✓", "English", "Text: ★"),
        # The label can have text after it: it is no whole line, so it can be a real word.
        ("Bag Zipper", "Lithuanian", "Bag Zipper\n\nLietuvių: Rankinė"),
        ("<p>Hi</p>\n<p>a</p>", "Estonian", "Eesti:\t<p>Tere</p><p>a</p>"),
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
        (
            "<p>Hi</p>\n<p>a</p>",
            "Estonian",
            "Estonian:\t<p>Tere</p><p>a</p>",
            "<p>Tere</p><p>a</p>",
        ),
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


def test_clean_knows_no_name_of_the_source_language() -> None:
    # The prompt holds no name of the source language before the text, so it is no label.
    builder = PromptBuilder().set_source_language("Russian").set_target_language("English")
    prompt = builder.build("Стальной стеллаж")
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
        ("Text", "German", "Text: Text", "Text"),
        ("<b>Steel</b> rack", "German", "Text: <b>Steel</b> rack", "<b>Steel</b> rack"),
        # The other labels go first.
        ("Original", "German", "Text: Original\n\nGerman:", "Original"),
        ("Original", "German", "Text: Original\n\nDeutsch:", "Original"),
        # Only the label that the prompt holds is a text label.
        ("None", "Latvian", "Teksts: Nav\n\nLatviski:", "Teksts: Nav"),
        ("Text: a", "English", "Text: a", "Text: a"),
        ("English", "English", "English:", "English"),
        ("Inglise: jah", "English", "English: yes", "English: yes"),
    ],
)
def test_clean_knows_the_other_words_of_the_prompt(
    text: str, target: str, answer: str, expected: str
) -> None:
    # MUTATION: the step before the other labels turns the rows "Text: Original" red.
    assert _prompt(text, target).clean(answer) == expected


@pytest.mark.parametrize("target", ["Estonian", "English"])
@pytest.mark.parametrize(
    "label", ["РУССКИЙ:", "Eesti keel:", "Lietuvių kalba :", "中文：", "हिन्दी अनुवाद:", "עברית: ."]
)
def test_clean_removes_a_label_of_each_language_at_the_end(target: str, label: str) -> None:
    assert _prompt("60", target).clean(f"60\n\n{label}\n") == "60"
    assert _prompt("60", target).clean(f"60\r\n\r\n{label}\r\n") == "60"


LINES = "Stahlregal mit Fachböden\nDaten"


@pytest.mark.parametrize(
    ("text", "target", "answer", "expected"),
    [
        ("Phone case", "Lithuanian", "Telefono dėklas\n\nLietuvių kalba:", "Telefono dėklas"),
        (
            "What is in the box:",
            "Lithuanian",
            "Kas yra dėžėje:\n\nLietuvių kalba:\n",
            "Kas yra dėžėje:",
        ),
        ("Note:", "Lithuanian", "Pastaba:\n\nLietuvių kalba:", "Pastaba:"),
        ("Note:", "Chinese", "注意：\n\n中文：", "注意："),
        # The scripts have different sizes: two characters are the full text.
        ("Translate", "Chinese", "翻译\n\n中文：\n", "翻译"),
        ("Language", "Arabic", "اللغة\n\nالعربية:", "اللغة"),
        (
            "<p>Phone case</p>",
            "Lithuanian",
            "<p>Telefono dėklas</p>\n\nLietuvių kalba:",
            "<p>Telefono dėklas</p>",
        ),
        # The source has a line of the target's name, so the exact label is not touched.
        (
            "Manual\nEnglish:\npage 4",
            "English",
            "Manual\nEnglish:\npage 4\n\nIn English:",
            "Manual\nEnglish:\npage 4",
        ),
        # The answer of one step is the input of the next step.
        (
            "Foot Warmer",
            "German",
            "Foot Warmer\n\nGerman:\nFußwärmer\n\nDeutsch:",
            "Fußwärmer",
        ),
        # Some scripts write no mark at the end of a sentence.
        (
            "The rack holds ten servers.",
            "Thai",
            "ชั้นวางนี้รองรับเซิร์ฟเวอร์สิบเครื่อง\n\nภาษาไทย:",
            "ชั้นวางนี้รองรับเซิร์ฟเวอร์สิบเครื่อง",
        ),
        # A vowel sign at the end is a part of a word.
        ("Language", "Hindi", "भाषा\n\nहिन्दी:", "भाषा"),
        # A known limit: a last sentence after a blank line that the source does not have.
        (
            "Fast shipping. See the list below.",
            "German",
            "Schneller Versand.\n\nSiehe folgende Liste:",
            "Schneller Versand.",
        ),
        # 40 characters and 4 words are a label.
        ("Phone case", "German", f"Handyhülle\n\n{'a' * 39}:", "Handyhülle"),
        ("Phone case", "German", "Handyhülle\n\nin die deutsche Sprache:", "Handyhülle"),
    ],
)
def test_clean_removes_an_unknown_label_at_the_end(
    text: str, target: str, answer: str, expected: str
) -> None:
    # MUTATION: a length in characters in `_is_full` turns the row "Translate" red.
    assert _prompt(text, target).clean(answer) == expected


@pytest.mark.parametrize(
    ("text", "target", "answer"),
    [
        # An answer with more colon lines: a colon can be the full stop of the script.
        ("Line one. Line two.", "Armenian", "Տող առաջին:\nՏող երկրորդ:"),
        (
            "Brackets for the rack, screws and wheels",
            "Lithuanian",
            "Laikikliai stovui:\nVaržtai:\nRatukai:",
        ),
        # The part above the line is too short for the source.
        (
            "Dear customer, see the details below",
            "Lithuanian",
            "Gerb. kliente,\nžr. informaciją žemiau:",
        ),
        ("Red case, red cable, red box", "English", "Red case, red cable\nRed box:"),
        # The letters in a tag are no text.
        (
            '<p class="title of the page">Dear customer, see the details below</p>',
            "Lithuanian",
            '<p class="title of the page">Gerb. kliente,</p>\nžr. informaciją žemiau:',
        ),
        # The part above the line does not end as the source ends: the last words are in the line.
        (
            "Thank you very much for your order of ten racks. Kind regards",
            "Lithuanian",
            "Labai ačiū, kad užsakėte dešimt stelažų.\nPagarbiai:",
        ),
        (
            "Thank you for your order of the new steel rack, see the details below",
            "Lithuanian",
            "Ačiū, kad užsakėte naują plieninį stelažą,\nžr. informaciją žemiau:",
        ),
        (
            "Steel racks for your home<br>Features",
            "Lithuanian",
            "Plieniniai stelažai jūsų namams<br>\nSavybės:",
        ),
        (
            "<b>Steel racks</b> for your home. <i>Features</i>",
            "Lithuanian",
            "<b>Plieniniai stelažai</b> jūsų namams.\nSavybės:",
        ),
        # The answer has no more lines than the source.
        ("A\nNote:", "Lithuanian", "B\nPastaba:"),
        ("Steel rack with shelves\nData", "German", f"{LINES}:"),
        ("Dear Ann,\nthank you.\nKind regards", "Lithuanian", "Gerb. Ana,\načiū.\nPagarbiai:"),
        # The line is no label: a tag, no letter, too long, too many words, text after the colon.
        (
            "<p>Steel rack</p><p>Price</p>",
            "Lithuanian",
            "<p>Plieninis stelažas</p>\n<p>Kaina:</p>",
        ),
        ("Steel rack 60", "Lithuanian", "Plieninis stelažas\n60:"),
        ("Phone case", "German", f"Handyhülle\n\n{'a' * 40}:"),
        ("Phone case", "German", "Handyhülle\n\nnun in die deutsche Sprache:"),
        ("Phone case", "German", "Handyhülle\n\nDeutsch: ja"),
        ("Phone case", "German", "Handyhülle\n\n> Farbe:"),
        ("Phone case", "German", "Handyhülle\n\nPreis < 5 Euro:"),
        # The label is not the last line and has no copy above it.
        ("Phone case, blue", "German", "Handyhülle\nFarbe:\nblau"),
    ],
)
def test_clean_keeps_a_last_line_that_can_be_text(text: str, target: str, answer: str) -> None:
    # MUTATION: each condition of the rule, one at a time without it, turns a row red. A label
    # stands after a blank line, so each row is tested with one too.
    above, last = answer.rsplit("\n", 1)
    for form in (answer, f"{above.rstrip()}\n\n{last}"):
        assert _prompt(text, target).clean(form) == form


@pytest.mark.parametrize(
    ("text", "target", "answer"),
    [
        ("Price", "Lithuanian", "Price\nKaina:"),
        ("Phone case", "Lithuanian", "Telefono dėklas\nLietuvių kalba:"),
        # The engine broke the line and ended the last sentence with a colon.
        (
            "Free delivery. Our advantages are listed below.",
            "Lithuanian",
            "Nemokamas pristatymas.\nMūsų privalumai:",
        ),
        (
            "The lamp has a long steel cable, a strong base and two bulbs. Technical data below.",
            "Lithuanian",
            "Lempa turi ilgą plieninį laidą, tvirtą pagrindą ir dvi lemputes.\r\nTechnika:",
        ),
        # Also after a blank line: a sentence of a script without spaces, and a second colon.
        (
            "Please read this manual before the first start. The parts are listed below.",
            "Chinese",
            "首次启动机器之前请阅读本手册，并把它放在机器旁边。\n\n包装盒内的零件和各个步骤的顺序如下所列：",
        ),
        ("Note", "German", "Hinweis\n\nAuf Deutsch: Hinweis:"),
    ],
)
def test_clean_keeps_a_last_line_that_is_no_echo(text: str, target: str, answer: str) -> None:
    # MUTATION: the rule without the blank line, a length in characters in `_is_label`, and a
    # label with a second colon each turn a row red.
    assert _prompt(text, target).clean(answer) == answer


@pytest.mark.parametrize(
    ("text", "target", "answer", "expected"),
    [
        (
            "Phone case, blue",
            "German",
            "Text: {q}\n\nGerman:\nHandyhülle, blau",
            "Handyhülle, blau",
        ),
        ("Phone case", "German", "text : {q}\nGerman:\nHandyhülle\n\nGerman:", "Handyhülle"),
        ("Phone case", "German", "Text: {q}\n\nGerman:\nHandyhülle\n\nDeutsch:", "Handyhülle"),
        ("One.\n\nTwo.", "German", "Text: {q}\n\nGerman:\nEins.\n\nZwei.", "Eins.\n\nZwei."),
        ("<p>Red</p>", "German", "Text: {q}\n\nGerman:\n<p>Rot</p>", "<p>Rot</p>"),
        ("你好，世界。", "English", "Text: {q}\n\nEnglish:\nHello, world.", "Hello, world."),
        ("Note:", "German", "Text: {q}\n\nGerman:\nHinweis:", "Hinweis:"),
        # The source starts with the label itself.
        ("Text:", "Russian", "Text: {q}\n\nRussian:\nТекст:", "Текст:"),
        ("Text: red", "German", "Text: {q}\n\nGerman:\nText: rot", "Text: rot"),
        ("Text: red", "German", "{q}\n\nGerman:\nText: rot", "Text: rot"),
        # The part under the label is too short, or the part above it is no copy: no text goes.
        (
            "Phone case, blue, with a long strap",
            "German",
            "Text: {q}\n\nGerman:\nBlau",
            "Text: {q}\nBlau",
        ),
        (
            "Phone case, blue",
            "German",
            "Text: Phone case\n\nGerman:\nHandyhülle, blau",
            "Text: Phone case\nHandyhülle, blau",
        ),
    ],
)
def test_clean_removes_an_echo_of_the_whole_request(
    text: str, target: str, answer: str, expected: str
) -> None:
    # MUTATION: only a copy without the label, or only a copy with it, turns a row red.
    assert _prompt(text, target).clean(answer.format(q=text)) == expected.format(q=text)


def test_clean_keeps_a_colon_that_stands_for_a_dash_under_a_copy() -> None:
    # MUTATION: no second count of the colons and dashes turns this red.
    text = "Steel rack with shelves - data"
    assert _prompt(text, "German").clean(f"{text}\n\nGerman:\n{LINES}:") == f"{LINES}:"


@pytest.mark.parametrize(
    ("text", "target", "answer", "expected"),
    [
        ("Answer only with the translated text.", "German", "Deutsch:", ""),
        ("Answer only with the translated text.", "Chinese", "\n中文：\n", ""),
        ("Price", "Lithuanian", "Kaina:", None),
        ("Price", "Chinese", "价格：", None),
        ("✓", "Lithuanian", "Taip:", None),
        ("The details are below", "Arabic", "التفاصيل أدناه:", None),
        # The source ends with a colon.
        ("Please read all of this:", "German", "a: b: c:", None),
        # The line is no label.
        ("Answer only with the translated text.", "German", "<b>Deutsch</b>:", None),
        ("Answer only with the translated text.", "German", "42:", None),
    ],
)
def test_clean_of_an_answer_that_is_one_line_with_a_colon(
    text: str, target: str, answer: str, expected: str | None
) -> None:
    # MUTATION: no `_is_full` or no look at the end of the source turns a row red.
    assert _prompt(text, target).clean(answer) == (answer if expected is None else expected)


COPY = "The rack holds ten servers and two switches."


@pytest.mark.parametrize(
    ("text", "target", "answer", "expected"),
    [
        ("Hello world", "Chinese", "Hello world\n\nChinese:\n你好世界\n\n中文：", "你好世界"),
        (
            "What is in the box:",
            "Lithuanian",
            "What is in the box:\n\nLithuanian:\nKas yra dėžėje:",
            "Kas yra dėžėje:",
        ),
        (
            "Colour:\nred",
            "Lithuanian",
            "Colour:\nred\n\nLithuanian:\nSpalva:\nraudona",
            "Spalva:\nraudona",
        ),
        # The scripts have different sizes.
        (
            COPY,
            "Chinese",
            f"{COPY}\n\nChinese:\n机架可容纳十台服务器和两台交换机。",
            "机架可容纳十台服务器和两台交换机。",
        ),
        (
            COPY,
            "Korean",
            f"{COPY}\n\nKorean:\n랙은 서버와 스위치를 수용합니다.",
            "랙은 서버와 스위치를 수용합니다.",
        ),
        (
            COPY,
            "Hindi",
            f"{COPY}\n\nHindi:\nरैक में दस सर्वर और दो स्विच हैं।",
            "रैक में दस सर्वर और दो स्विच हैं।",
        ),
    ],
)
def test_clean_removes_a_copy_of_the_source_and_its_label(
    text: str, target: str, answer: str, expected: str
) -> None:
    # MUTATION: a length in characters in `_is_full` turns the rows of Chinese and Hindi red.
    assert _prompt(text, target).clean(answer) == expected


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # The label is not the label of the prompt: the part under it can be a note.
        ("Samsung Galaxy S24", "Samsung Galaxy S24\n\nPastaba:\nPavadinimas nėra verčiamas."),
        ("Hello world", "Hello world\nVertimas:\nSveikas pasauli"),
        ("Hello world", "Hello world\nVertimas: Sveikas pasauli"),
        ("✓", "Kalba:\nTaip"),
    ],
)
def test_clean_keeps_a_copy_of_the_source_above_an_unknown_label(text: str, answer: str) -> None:
    assert _prompt(text, "Lithuanian").clean(answer) == answer


@pytest.mark.parametrize(
    "under", ["Stovas.", "Stovas.\n\nLietuvių kalba, visas tekstas:", "Lietuvių kalba, visas:"]
)
def test_clean_keeps_a_copy_of_the_source_above_a_short_part(under: str) -> None:
    # MUTATION: no `_is_translation`, or the words of a second label in its count, turns a row
    # red.
    out = _prompt(COPY, "Lithuanian").clean(f"{COPY}\n\nLithuanian:\n{under}")
    assert out.startswith(f"{COPY}")


def test_clean_reads_a_long_answer_fast() -> None:
    # MUTATION: `[^\S\n]*\.?[^\S\n]*$` as the end of a line with a colon turns this red.
    lines = [f"name{i}:" for i in range(12000)]
    text = "\n".join(lines)
    answer = f"{text}\n\nVertimas:{' ' * 50000}x\n{text}\n\nKalba:"
    start = time.perf_counter()
    _prompt(text, "Lithuanian").clean(answer)
    assert time.perf_counter() - start < 2


# --- Property: clean() removes labels and copies of the source, and no other word. ---

TARGET = "German"
LABELS = [
    "Deutsch:",
    "Lietuvių kalba:",
    "中文：",
    "عربي :",
    "Translation: .",
    "In deutscher Sprache:",
]


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", re.sub(r"<[^<>]*>", " ", text).casefold())


def _is_label_line(line: str) -> bool:
    """The form of a label, written without the regular expressions of the code."""
    line = line.strip()
    name = line.removesuffix(".").rstrip()
    return (
        name.endswith((":", "："))
        and len(line) <= 40
        and len(name[:-1].split()) <= 4
        and any(ch.isalpha() for ch in name)
        and not set("<>") & set(line)
    )


def _explains(lines: list[str], out: list[str], source: list[str]) -> bool:
    """True when ``out`` is ``lines`` without labels, or without a copy above ``German:``."""

    def walk(i: int, at: int) -> bool:
        if i == len(lines):
            return at == len(out)
        line = lines[i]
        words = _tokens(line)
        if out[at : at + len(words)] == words and walk(i + 1, at + len(words)):
            return True
        if line.lstrip().lower().startswith(f"{TARGET.lower()}:"):
            words = words[1:]
            return out[at : at + len(words)] == words and walk(i + 1, at + len(words))
        return _is_label_line(line) and walk(i + 1, at)

    if walk(0, 0):
        return True
    for i, line in enumerate(lines):
        # The copy can have the label "Text:" of the request in front.
        if _tokens("\n".join(lines[:i])) not in (source, ["text", *source]):
            continue
        if line.lstrip().lower().startswith(f"{TARGET.lower()}:"):
            return _explains([line.split(":", 1)[1], *lines[i + 1 :]], out, source)
    return False


def _made_up_line(rng: random.Random, letters: str) -> str:
    words = ["".join(rng.choices(letters, k=rng.randint(1, 8))) for _ in range(rng.randint(1, 6))]
    end = rng.choice(["", "", ".", ":", ":", " - x", ": 3", "?", "<br>", "</p>"])
    return rng.choice(["", "", "", "<p>", "- "]) + " ".join(words) + end


def test_clean_removes_no_word_of_a_random_answer() -> None:
    # MUTATION: each of these turns this red: the removal of a last line that is no label, of a
    # text above a label that is not the source, and of the first word of an answer.
    rng = random.Random(7)
    changed = empty = 0
    for case in range(6000):
        text = "\n".join(_made_up_line(rng, "abcde") for _ in range(rng.randint(1, 3)))
        parts = [_made_up_line(rng, "uvwxyz") for _ in range(rng.randint(0, 4))]
        for _ in range(rng.randint(0, 3)):
            label = rng.choice([*LABELS, f"{TARGET}:", f"{TARGET}: ", f"{TARGET.upper()}:"])
            parts.insert(rng.choice([0, len(parts), rng.randint(0, len(parts))]), label)
        if rng.random() < 0.5:
            parts.insert(0, text)
        prefix = rng.choice(["", "", "", f"{TEXT_LABEL} "])
        answer = prefix + rng.choice(["\n", "\n\n", "\r\n"]).join(parts)
        out = _prompt(text, TARGET).clean(answer)
        source = _tokens(text)
        # The label "Text:" goes only from a copy of the source.
        whole = answer.removeprefix(prefix) if _tokens(out) == source else answer
        assert _explains(whole.split("\n"), _tokens(out), source), (
            case,
            text,
            answer,
            out,
        )
        changed += _tokens(out) != _tokens(answer)
        empty += not out and bool(answer.strip())
    assert changed > 1000 and empty < 300
