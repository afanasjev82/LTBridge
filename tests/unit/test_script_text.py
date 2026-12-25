"""The script reader of :mod:`ltbridge.core.script_text` and the merge of a translated script.

``merge_script`` builds a script from its source and takes from the answer only the strings
that are proven safe: the two frames (the text with the content of each string and comment
replaced by a marker) must be equal, and each taken string must be sentence-like in the source,
free of markup in the answer, and not a key. ``fix_scripts`` pairs the scripts of an HTML
answer with the source scripts by the proof C key of their start tags, then by proof only: a
unique frame, the one script left, or equal multisets of bodies (ruling 11 and fix E1, not by
position), and applies the merge to each JavaScript or JSON
script when script texts are on.
All texts are synthetic.
"""

import json
import random
import re

import pytest
from ltbridge.core.script_text import (
    _LINE_ENDS,
    fix_scripts,
    frame,
    merge_script,
    script_kind,
    sentence_like,
    takeable,
)

ROWS = [
    # a sentence is taken, a selector and a one-word string are kept
    ('var m = "Item removed from the list."; $("#cart .row").hide("fast");',
     'var m = "Kirje eemaldati loendist."; $("#korv .rida").hide("kiire");',
     'var m = "Kirje eemaldati loendist."; $("#cart .row").hide("fast");'),
    # changed code: the source comes back
    ('if (a < 2) { alert("Please try again."); }',
     'if (a < 3) { alert("Palun proovi uuesti."); }',
     'if (a < 2) { alert("Please try again."); }'),
    # an added line: the source comes back
    ('alert("Please try again.");',
     'alert("Palun proovi uuesti.");\nTõlge: valmis',
     'alert("Please try again.");'),
    # a class list is two words with a space, but it is not sentence-like
    ('el.className = "btn btn-primary";', 'el.className = "nupp nupp-peamine";',
     'el.className = "btn btn-primary";'),
    # an answer string with markup is not taken
    ('t.innerHTML = "Please try again.";', 't.innerHTML = "Palun <b>proovi</b> uuesti.";',
     't.innerHTML = "Please try again.";'),
    # a regular expression with a quote, then a sentence
    ("var r = /it's/g; var m = 'Please try again.';", "var r = /it's/g; var m = 'Palun proovi uuesti.';",
     "var r = /it's/g; var m = 'Palun proovi uuesti.';"),
    # a division is not a regular expression
    ('var x = a / b; say("Please try again."); var y = c / d;',
     'var x = a / b; say("Palun proovi uuesti."); var y = c / d;',
     'var x = a / b; say("Palun proovi uuesti."); var y = c / d;'),
    # a template string with ${} keeps its source; one without is a string
    ('a(`Hello ${name}, welcome back.`); b(`Please try again.`);',
     'a(`Tere ${name}, tere tulemast.`); b(`Palun proovi uuesti.`);',
     'a(`Hello ${name}, welcome back.`); b(`Palun proovi uuesti.`);'),
    # a comment keeps its source text
    ('// Show the note\nsay("Please try again.");', '// Näita märkust\nsay("Palun proovi uuesti.");',
     '// Show the note\nsay("Palun proovi uuesti.");'),
    # a key is never taken; a ternary is not a key
    ('var o = {"First name": 1}; var m = ok ? "Item was added." : "Item was not added.";',
     'var o = {"Eesnimi siin": 1}; var m = ok ? "Kirje lisati." : "Kirjet ei lisatud.";',
     'var o = {"First name": 1}; var m = ok ? "Kirje lisati." : "Kirjet ei lisatud.";'),
    # edge whitespace of the source is kept
    ('\n  say("Please try again.");\n', 'say("Palun proovi uuesti.");',
     '\n  say("Palun proovi uuesti.");\n'),
]  # fmt: skip


@pytest.mark.parametrize(("source", "answer", "expected"), ROWS)
def test_merge_script_takes_only_the_proven_strings_of_a_javascript_answer(
    source: str, answer: str, expected: str
) -> None:
    """MUTATION: no frame comparison (only the slot counts compared) -> observed red (rows 2
    and 3).
    MUTATION: ``/`` after ``=`` read as a division -> observed red (row 6).
    MUTATION: ``/`` always starts a regular expression -> observed red (row 7).
    MUTATION: the text parts of a template string with ``${`` are taken as template strings
    -> observed red (row 8).
    MUTATION: a comment takes the answer text -> observed red (row 9).
    MUTATION: no key-position rule -> observed red (row 10).
    MUTATION: the answer string may hold ``<`` and ``>`` -> observed red (row 5).
    MUTATION: the upper-case-or-end-mark rule of ``sentence_like`` removed -> observed red
    (row 4).
    MUTATION: the edge whitespace of the source is not put back -> observed red (row 11).

    Note: a template string with ``${`` is kept also by ``sentence_like`` (``{`` is a code
    character), so the mutation "take it as one template string" stays green."""
    assert merge_script(source, answer, "js") == expected


def test_an_answer_string_with_a_line_break_is_taken_only_in_a_template_string() -> None:
    """MUTATION: no line-break rule for quoted strings -> observed red."""
    source = 'a("Please try again."); b(`Please try again.`);'
    answer = 'a("Palun proovi\\\nuuesti."); b(`Palun proovi\nuuesti.`);'
    assert merge_script(source, answer, "js") == (
        'a("Please try again."); b(`Palun proovi\nuuesti.`);'
    )


def test_an_empty_answer_string_is_not_taken() -> None:
    """An empty answer string keeps the source string."""
    source = 'say("Please try again.");'
    assert merge_script(source, 'say("");', "js") == source


def test_an_unterminated_string_or_comment_gives_the_source() -> None:
    """A frame of None is never equal to a frame: an unterminated part gives the source."""
    source = 'say("Please try again.");'
    assert frame('say("Please try again.);') is None
    assert frame("x = 1; /* note") is None
    assert frame("t(`Hello ${name}, welcome.);") is None
    assert merge_script(source, 'say("Palun proovi uuesti.);', "js") == source
    assert merge_script('say("Please try again.);', 'say("Palun proovi uuesti.);', "js") == (
        'say("Please try again.);'
    )


def test_template_strings_nested_too_deep_for_the_reader_give_the_source() -> None:
    """The reader recurses once per ``${`` level; too many levels make the frame None.

    MUTATION: ``RecursionError`` not caught in the reader -> observed red."""
    depth = 5000
    source = "a(" + "`${" * depth + "1" + "}`" * depth + "); say('Please try again.');"
    answer = "a(" + "`${" * depth + "1" + "}`" * depth + "); say('Palun proovi uuesti.');"
    assert frame(source) is None
    assert merge_script(source, answer, "js") == source


def test_a_regular_expression_after_return_or_typeof_is_read_as_a_literal() -> None:
    """``return /"/`` holds no string: the quote is inside the literal."""
    source = 'function f() { return /"/; } say("Please try again.");'
    answer = 'function f() { return /"/; } say("Palun proovi uuesti.");'
    assert merge_script(source, answer, "js") == answer
    assert frame("x = typeof /'/;") == "x = typeof /'/;"


def test_a_slash_inside_a_class_of_a_regular_expression_does_not_end_it() -> None:
    """``/[/"]/`` is one literal; the quote in the class is not a string."""
    source = 'var r = /[/"]x/g; say("Please try again.");'
    answer = 'var r = /[/"]x/g; say("Palun proovi uuesti.");'
    assert merge_script(source, answer, "js") == answer


JSON_SOURCE = (
    '{"@type": "Product", "name": "Blue drill", '
    '"description": "A strong drill for home use.", "url": "https://x.example/p/1"}'
)
JSON_ANSWER = (
    '{"@type": "Toode", "name": "Sinine trell", '
    '"description": "Tugev trell koduseks kasutuseks.", "url": "https://x.example/et/p/1"}'
)


def test_merge_script_takes_the_sentence_like_values_of_a_json_answer() -> None:
    """``@type`` (one word) and ``url`` (``/``) keep their source; the keys are never taken.

    NOTE: the brief says "only ``description`` is taken". ``"Blue drill"`` is sentence-like
    by the brief's own rule (two letter runs, a space, upper-case first letter; compare
    ``"Item removed"``), so ``name`` is taken too. Recorded as a concern in the task report."""
    got = merge_script(JSON_SOURCE, JSON_ANSWER, "json")
    assert json.loads(got) == {
        "@type": "Product",
        "name": "Sinine trell",
        "description": "Tugev trell koduseks kasutuseks.",
        "url": "https://x.example/p/1",
    }


def test_a_json_answer_whose_keys_are_translated_keeps_the_source_keys() -> None:
    """A string in key position is never taken; a value under a listed key is.

    MUTATION: the JSON-LD key list rule removed (each sentence-like value taken) -> observed
    red."""
    source = '{"Full name": {"name": "Blue drill."}, "Short note": {"description": "A drill."}}'
    answer = (
        '{"Täisnimi siin": {"name": "Sinine trell."}, '
        '"Lühike märkus": {"description": "Tugev trell."}}'
    )
    assert json.loads(merge_script(source, answer, "json")) == {
        "Full name": {"name": "Sinine trell."},
        "Short note": {"description": "Tugev trell."},
    }


def test_a_key_followed_by_a_comment_and_a_colon_is_still_a_key() -> None:
    """Comments between a key and its ``:`` are skipped.

    MUTATION: comments not skipped after a key -> observed red.
    MUTATION: no key-position rule -> observed red."""
    source = 'var o = {a: 1, "First name" /* note */ : "Please try again."};'
    answer = 'var o = {a: 1, "Eesnimi siin" /* märkus */ : "Palun proovi uuesti."};'
    assert merge_script(source, answer, "js") == (
        'var o = {a: 1, "First name" /* note */ : "Palun proovi uuesti."};'
    )


def test_a_json_result_that_does_not_parse_gives_the_source() -> None:
    """A comment is valid JavaScript and invalid JSON.

    MUTATION: no ``json.loads`` check -> observed red."""
    source = '{"name": "Blue drill set." /* note */}'
    answer = '{"name": "Sinine trellikomplekt." /* märkus */}'
    assert merge_script(source, answer, "json") == source
    assert merge_script(source, answer, "js") == '{"name": "Sinine trellikomplekt." /* note */}'


def test_a_json_answer_with_a_different_frame_gives_the_source() -> None:
    """A changed key order or an added member is a changed frame."""
    answer = '{"name": "Sinine trell", "@type": "Toode"}'
    assert merge_script(JSON_SOURCE, answer, "json") == JSON_SOURCE


def test_a_json_ld_value_is_taken_only_under_a_listed_key() -> None:
    """Scripts F5, F10, ruling 13: a sentence-like value under ``openingHours``,
    ``streetAddress`` or ``@type`` keeps its source; a value in an array keeps its source;
    ``name`` and ``description`` are taken, also in a nested object.

    MUTATION: the JSON-LD key list rule removed (each sentence-like value taken) -> observed
    red."""
    source = (
        '{"@type": "Local Business", "name": "North Example Shop", '
        '"openingHours": "Mo-Fr 09:00-17:00", "streetAddress": "Example Street 5", '
        '"description": "A small shop by the sea.", "text": ["Open every day."], '
        '"brand": {"name": "North Example"}}'
    )
    answer = (
        '{"@type": "Kohalik Ettevote", "name": "Pohja Naite Pood", '
        '"openingHours": "Es-Re 09:00-17:00", "streetAddress": "Naite Tanav 5", '
        '"description": "Vaike pood mere aares.", "text": ["Avatud iga paev."], '
        '"brand": {"name": "Pohja Naide"}}'
    )
    assert json.loads(merge_script(source, answer, "json")) == {
        "@type": "Local Business",
        "name": "Pohja Naite Pood",
        "openingHours": "Mo-Fr 09:00-17:00",
        "streetAddress": "Example Street 5",
        "description": "Vaike pood mere aares.",
        "text": ["Open every day."],
        "brand": {"name": "Pohja Naide"},
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Add to cart.", True),
        ("Item removed", True),
        ("Remove", False),
        ("btn btn-primary", False),
        ("ul li", False),
        ("click touchstart", False),
        ("a/b c", False),
        ("added to cart", False),
        ("added to cart!", True),
        ("A b_c", False),
        ("Ab-cd", False),
        ("12 34.", False),
        (".Modal .Close", False),
        ("3 Items left", False),
        ("(Item removed", False),
    ],
)
def test_sentence_like_accepts_only_plain_sentences(text: str, expected: bool) -> None:
    """Design F4: the first character of the stripped text is tested, not the first letter
    run, so a class selector with upper-case names is not a sentence.

    MUTATION: the upper-case-or-end-mark rule removed -> observed red.
    MUTATION: the whitespace rule removed -> observed red.
    MUTATION: the first letter run is tested in place of the first character -> observed
    red."""
    assert sentence_like(text) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "js"),
        ("", "js"),
        ("text/javascript", "js"),
        (" Text/JavaScript ", "js"),
        ("\tTEXT/JAVASCRIPT\n", "js"),
        ("application/javascript", "js"),
        ("module", "js"),
        ("MODULE", "js"),
        ("text/javascript; charset=utf-8", "js"),
        ("text/ecmascript", "js"),
        ("application/ecmascript", "js"),
        ("application/x-javascript", "js"),
        ("application/x-ecmascript", "js"),
        ("text/x-javascript", "js"),
        ("text/x-ecmascript", "js"),
        ("text/jscript", "js"),
        ("text/livescript", "js"),
        ("text/javascript1.0", "js"),
        ("text/javascript1.5", "js"),
        ("text/javascript1.6", None),
        ("\u00a0module", None),
        ("application/ld+json", "json"),
        ("application/ld+json; charset=utf-8", "json"),
        ("application/json", None),
        ("application/json; charset=utf-8", None),
        ("text/template", None),
        ("importmap", None),
        ("text/babel", None),
    ],
)
def test_script_kind_names_javascript_and_json_and_nothing_else(
    value: str | None, expected: str | None
) -> None:
    """Scripts F8, ruling 13: the value is read before ``;``, with ASCII whitespace stripped
    and in ASCII lower case; ``application/json`` is never read.

    MUTATION: the value is not cut at ``;`` -> observed red.
    MUTATION: ``application/json`` is a JSON kind -> observed red.
    MUTATION: the value is stripped with ``str.strip()`` (U+00A0 too) -> observed red."""
    assert script_kind(value) == expected


# --- the reader never guesses (scripts F3, F7, RN-3) -----------------------------------------

_SENTENCE = "Not found in the list."
_TRANSLATED = "Ei leitud loendist."


@pytest.mark.parametrize(
    "source",
    [
        'var f = s => /"Not found in the list."/.test(s);',
        'if (ok) /"Not found in the list."/.test(s);',
        'if (a) b(); else /"Not found in the list."/.test(s);',
        'switch (m) { case /"Not found in the list."/.test(m): stop(); }',
        'function f(m) { throw /"Not found in the list."/.exec(m); }',
        'var re = prefix + /"Not found in the list."/.source;',
        'var bad = rows.filter(s => /"Not found in the list."/.test(s));',
        'if (m) {} /"Not found in the list."/.test(m) && stop();',
        'n = i++ / 2; say("Not found in the list.");',
        'n = i-- / 2; say("Not found in the list.");',
        'x = (a + b) / 2; say("Not found in the list.");',
        '<!-- say "Not found in the list." here\nstart();',
        "var f = u => /\\//.test(u), o = { id: 1,\n 'Not found in the list.': 2 };",
        "var f = u => /`/.test(u); m = `${ t('Not found in the list.') } now`; g = /`/;",
    ],
)
def test_a_script_the_reader_cannot_read_or_a_regular_expression_keeps_its_source(
    source: str,
) -> None:
    """Scripts F3, F7, RN-3: a quoted sentence in a regular expression after ``=>``,
    ``else``, ``case``, ``throw`` or ``+`` is code; after ``)``, ``}``, ``++`` and ``--`` and
    with ``<!--`` the script is not read. The source comes back in each case.

    MUTATION: only the characters of 7f785b7 (and return, typeof) start a regular expression
    -> observed red.
    MUTATION: after ``)``, ``}``, ``++`` and ``--`` a ``/`` is a division -> observed red.
    MUTATION: a body with ``<!--`` is read -> observed red."""
    answer = source.replace(_SENTENCE, _TRANSLATED)
    assert answer != source
    assert merge_script(source, answer, "js") == source


def test_a_body_that_holds_the_html_close_comment_is_not_read() -> None:
    """Core I-1 (re-review): in a classic script a line that starts with ``-->`` is a comment
    (Annex B). The reader read it as ``--`` and ``>`` and the rest of the line as code, so a
    backtick there opened a template string over real code, and an answer could change a call.
    A body that holds ``-->`` is not read, as a body that holds ``<!--``.

    MUTATION: a body with ``-->`` is read -> observed red.
    """
    src = '-->see `\nalert("Please wait now", ".`") // "\n'
    ans = '-->see `\nlocation.assign("//evil.example"), alert("Hi", ".`") // "\n'
    assert frame(src) is None and frame(ans) is None
    assert takeable(src, "js") is False
    assert merge_script(src, ans, "js") == src
    plain = '--> a note\nalert("Please wait now.");'
    assert merge_script(plain, plain.replace("Please wait now.", "Palun oota nüüd."), "js") == plain


def test_a_slash_after_the_word_default_starts_a_regular_expression() -> None:
    """Core M-1 (re-review): ``export default /.../`` is a regular expression, which is code;
    a quoted sentence inside it is never taken.

    MUTATION: ``default`` removed from _REGEX_WORDS -> observed red.
    """
    src = 'export default /"Please wait now."/;'
    assert frame(src) == src
    assert merge_script(src, src.replace("Please wait now.", "Bitte jetzt warten."), "js") == src


def test_a_division_after_the_property_default_keeps_the_code_of_the_source() -> None:
    """Check D, D2-R4: in ``cfg.default / 2`` the word ``default`` stands after a dot, so it is
    a property name and the ``/`` is a division. A hostile answer that changes code between two
    strings keeps the source.

    MUTATION: _starts_regex ignores the token before the word -> observed red.
    """
    src = "f(cfg.default / 2, 'a/', ok(Hello, World) ? 'Go on now.' : 'Wait here.') // it's"
    ans = "f(cfg.default / 2, 'a/', evil(document.cookie) ? 'Go on now.' : 'Wait here.') // it's"
    assert merge_script(src, ans, "js") == src


@pytest.mark.parametrize(
    "code", ["x.default / 2", "o.of / 2", "x.return / 2", "o.in / 2", "a?.delete / 2"]
)
def test_a_slash_after_a_word_of_the_list_that_follows_a_dot_is_a_division(code: str) -> None:
    """Check D, D2-R4: a word of _REGEX_WORDS directly after ``.`` or ``?.`` is a property name,
    so the ``/`` after it is a division and the string after it is read as a string."""
    src = f"y = {code}; say('Please wait now.');"
    assert frame(src) == f"y = {code}; say('\x00');"


@pytest.mark.parametrize(
    "src", ['export default /"Please wait now."/;', 'function f() { return /"Go on now."/; }']
)
def test_a_slash_after_a_word_of_the_list_with_no_dot_still_starts_a_regular_expression(
    src: str,
) -> None:
    """Check D, D2-R4: ``export default /re/`` and ``return /re/`` still read a regular
    expression, which is code."""
    assert frame(src) == src


@pytest.mark.parametrize(
    ("source", "read"),
    [
        ('x = a[0] / 2; say("Not found in the list.");', True),
        ('x = 10 / 2; say("Not found in the list.");', True),
        ('x = "a" / 2; say("Not found in the list.");', True),
        ('x = a / 2; say("Not found in the list.");', True),
        ('x = typeof /"/; say("Not found in the list.");', True),
        ('x = (a) / 2; say("Not found in the list.");', False),
        ('x = i++ / 2; say("Not found in the list.");', False),
        ('<!-- x\nsay("Not found in the list.");', False),
    ],
)
def test_a_division_after_a_word_a_number_or_a_bracket_is_read(source: str, read: bool) -> None:
    """Ruling 14: a ``/`` after ``]``, a number, a string or a word that is not a keyword of
    the list is a division; the sentence after it is taken. The controls are not read."""
    answer = source.replace(_SENTENCE, _TRANSLATED)
    assert (frame(source) is not None) is read
    assert merge_script(source, answer, "js") == (answer if read else source)


# --- which string is taken (scripts F2, F4, F6, RN-4, LS-06, LS-12, CT-5, CT-6) ------------


@pytest.mark.parametrize(
    ("source", "answer"),
    [
        ('init(); alert("Open the user folder.");', 'init(); alert("Abra C:\\usuarios ahora.");'),
        (
            'el.innerHTML = "Item was removed.";',
            'el.innerHTML = "\\x3cimg src=x onerror=alert(1)\\x3e Eliminado.";',
        ),
        ('alert("Item removed from the list.");', 'alert("\\u12 Element eemaldati.");'),
        ("say('Please try again.');", "say('Palun \\\\ proovi uuesti.');"),
        ('say("Please try again.");', 'say("Palun \\\' proovi.");'),
        ("say(`Please try again.`);", "say(`Palun \\x3c proovi.`);"),
    ],
)
def test_an_answer_string_with_a_backslash_not_before_its_quote_is_not_taken(
    source: str, answer: str
) -> None:
    """Scripts F2, RN-4, LS-06, CT-5, design F5: a backslash stands only before the quote of
    its own string.

    MUTATION: the backslash rule removed -> observed red."""
    assert merge_script(source, answer, "js") == source


def test_an_escaped_quote_of_the_string_itself_is_taken() -> None:
    """A French answer in single quotes needs ``\\'``; JSON allows only ``\\"``.

    MUTATION: the backslash rule removed -> observed red."""
    source = "say('Please try again.');"
    answer = "say('L\\'article est prêt.');"
    assert merge_script(source, answer, "js") == answer
    js = '{"name": "The Blue drill."}'
    assert merge_script(js, '{"name": "Le \\"Bleu\\" foret."}', "json") == (
        '{"name": "Le \\"Bleu\\" foret."}'
    )
    assert merge_script(js, '{"name": "\\u003cimg\\u003e Le foret."}', "json") == js
    assert merge_script(js, '{"name": "Le foret \\/ bleu."}', "json") == js


@pytest.mark.parametrize(
    "reply",
    [" ", ".", "\u00a0", "x", "x.", "Ok ja", "Palun\tproovi.", "Palun\x7fproovi.",
     "Palun\u2028proovi.", "Palun\u2029proovi."],
)  # fmt: skip
def test_a_blank_short_or_control_answer_string_is_not_taken(reply: str) -> None:
    """Scripts F6, LS-12, ruling 15: two letters or more, one fifth of the source length or
    more, no control character. R-2, R-7 (re-review): one row for U+2028 and one for U+2029,
    so that the loss of one code point from the set of _answer_ok makes a row red.

    MUTATION: the one-fifth rule removed -> observed red (row "Ok ja").
    MUTATION: the control character rule (below U+0020) removed -> observed red (row with a
    tab).
    MUTATION: U+2029 removed from the set of _answer_ok -> observed red (the U+2029 row)."""
    source = "alert('Are you sure you want to delete all items?');"
    assert merge_script(source, f"alert('{reply}');", "js") == source


@pytest.mark.parametrize("reply", ["     ", "1 2 3", "x - 1", "...."])
def test_an_answer_string_with_fewer_than_two_letters_is_not_taken(reply: str) -> None:
    """Scripts F6, LS-12: the answer is long enough for the one-fifth rule but holds fewer
    than two letters.

    MUTATION: the two-letter rule removed -> observed red."""
    source = "alert('Item removed.');"
    assert merge_script(source, f"alert('{reply}');", "js") == source


def test_an_answer_string_of_one_fifth_of_the_source_length_is_taken() -> None:
    source = "alert('Are you sure you want to delete all items?');"  # 42 characters
    answer = "alert('Kas oled kindel?');"  # 16 characters
    assert merge_script(source, answer, "js") == answer
    assert merge_script(source, "alert('Kas, ok?');", "js") == source  # 8 characters


def test_one_fifth_is_a_part_of_the_text_amount() -> None:
    """MUTATION: the one-fifth rule reads ``len`` -> observed red."""
    source = "alert('Are you sure you want to delete all items?');"
    answer = "alert('全部删除？');"  # 5 characters, but as much text as 12 letters
    assert merge_script(source, answer, "js") == answer
    assert merge_script(source, "alert('ok!!!!!!!!');", "js") == source  # 10 characters


def test_a_line_break_is_allowed_in_a_template_string_only() -> None:
    """MUTATION: the control character rule (below U+0020) removed -> observed red."""
    source = "a(`Please try again.`); b('Please try again.');"
    answer = "a(`Palun proovi\r\nuuesti.`); b('Palun proovi\tuuesti.');"
    assert merge_script(source, answer, "js") == (
        "a(`Palun proovi\r\nuuesti.`); b('Please try again.');"
    )


@pytest.mark.parametrize(
    "source",
    [
        'if (state == "Item removed") { undo(); }',
        'if (e.data === "Close Dialog") close();',
        'if ("Item removed" != state) { undo(); }',
        'if ("Item removed" !== state) { undo(); }',
        'switch (s) { case "Out of stock": hide(); break; }',
        'var t = { ["Add to cart"]: 1 };',
        'var n = prices["Add to cart"];',
        'm.get("Add to cart");',
        'localStorage.getItem("User Settings");',
        'el.dispatchEvent(new Event("Cart Updated"));',
        'document.querySelectorAll("H1, H2");',
        'var end = new Date("March 7, 2027 GMT");',
        'x = list.includes("Add to cart");',
        'el.addEventListener("Cart Updated", f);',
        'el.className = "Button Button--primary";',
        'location.href = "Thank You.html";',
        'el.style.cssText = "Color Red";',
        '$(".Modal .Close").hide();',
        "x = `Add to cart` === y;",
        'x = y /* note */ === "Add to cart";',
    ],
)
def test_a_string_that_page_code_reads_is_never_taken(source: str) -> None:
    """Scripts F4, design F3 and F4, CT-6, ruling 15: a compared value, a ``case`` label, a
    bracket key, the first argument of a lookup call and a value assigned to a listed property
    keep their source.

    MUTATION: the comparison rule removed -> observed red.
    MUTATION: the bracket key rule removed -> observed red.
    MUTATION: the ``case`` rule removed -> observed red.
    MUTATION: the lookup call rule removed -> observed red.
    MUTATION: the listed property rule removed -> observed red."""
    strings = re.findall(r"[\"'`]([^\"'`]*)[\"'`]", source)
    answer = source
    for s in strings:
        if " " in s:
            answer = answer.replace(s, "Tolgitud tekst siin.")
    assert answer != source
    assert merge_script(source, answer, "js") == source


@pytest.mark.parametrize(
    "source",
    [
        'alert("Item removed from the list.");',
        'var o = { label: "Add to cart." };',
        'el.textContent = "Item removed from the list.";',
        'show(a, "Item removed from the list.");',
        'var t = "Item removed from the list." + n;',
    ],
)
def test_a_message_string_is_still_taken(source: str) -> None:
    """The controls of the rules above: a message keeps its translation."""
    answer = source.replace("Item removed from the list.", "Kirje eemaldati.").replace(
        "Add to cart.", "Lisa korvi."
    )
    assert merge_script(source, answer, "js") == answer


# --- takeable ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "kind", "expected"),
    [
        ('\n alert("Item removed from the list.");\n', "js", True),
        ('var n = "Remove"; $("#cart").hide();', "js", False),
        ('if (state === "Item removed") undo();', "js", False),
        ('if (ok) /x/.test(s); alert("Please try again.");', "js", False),
        ('<!-- x\nalert("Please try again.");', "js", False),
        ('say("Please try again.);', "js", False),
        ('{"description": "A strong drill."}', "json", True),
        ('{"sku": "Blue drill one."}', "json", False),
        ('{"name": ["Blue drill one."]}', "json", False),
        ("", "js", False),
    ],
)
def test_takeable_is_true_only_for_a_read_body_with_a_string_that_can_be_taken(
    body: str, kind: str, expected: bool
) -> None:
    """MUTATION: takeable gives True for a body that is not read -> observed red."""
    assert takeable(body, kind) is expected


PAGE_SOURCE = (
    '<p>Hi there.</p><script>var m = "Please try again."; $("#cart").hide();</script>'
    '<script type="text/template"><b>Hello there.</b></script>'
)
PAGE_ANSWER = (
    '<p>Tere seal.</p><script>var m = "Palun proovi uuesti."; $("#korv").hide();</SCRIPT>'
    '<script type="text/template"><b>Tere seal.</b></script>'
)


def test_fix_scripts_merges_the_javascript_body_and_keeps_the_template_body() -> None:
    """MUTATION: a script of kind None keeps the answer body -> observed red."""
    assert fix_scripts(PAGE_SOURCE, PAGE_ANSWER, texts=True) == (
        '<p>Tere seal.</p><script>var m = "Palun proovi uuesti."; $("#cart").hide();</SCRIPT>'
        '<script type="text/template"><b>Hello there.</b></script>'
    )


def test_fix_scripts_with_script_texts_off_gives_each_script_its_source_body() -> None:
    """A8: with ``texts`` off a translated string in a script keeps its source text.

    MUTATION: fix_scripts merges with texts off -> observed red.
    MUTATION: a script of kind None keeps the answer body -> observed red."""
    assert fix_scripts(PAGE_SOURCE, PAGE_ANSWER, texts=False) == (
        '<p>Tere seal.</p><script>var m = "Please try again."; $("#cart").hide();</SCRIPT>'
        '<script type="text/template"><b>Hello there.</b></script>'
    )


def test_fix_scripts_reads_the_kind_from_the_start_tag_of_the_pair() -> None:
    """A JSON-LD script is merged with the JSON rules.

    MUTATION: the edge whitespace of the source is not put back -> observed red."""
    source = f'<div>A</div><script type="application/ld+json">\n{JSON_SOURCE}\n</script>'
    answer = f'<div>B</div><script type="application/ld+json">{JSON_ANSWER}</script>'
    got = fix_scripts(source, answer, texts=True)
    assert got is not None
    assert got.startswith('<div>B</div><script type="application/ld+json">\n')
    assert got.endswith("\n</script>")
    body = got[len('<div>B</div><script type="application/ld+json">') : -len("</script>")]
    assert json.loads(body)["url"] == "https://x.example/p/1"
    assert json.loads(body)["description"] == "Tugev trell koduseks kasutuseks."


def test_fix_scripts_gives_none_when_the_start_tag_of_a_script_changed() -> None:
    """Ruling 11: a changed ``type`` is another key; the counts of the keys differ.

    MUTATION: the key of a script is its browser name only -> observed red."""
    source = f'<div>A</div><script type="application/ld+json">{JSON_SOURCE}</script>'
    answer = f'<div>B</div><script type="application/json">{JSON_SOURCE}</script>'
    assert fix_scripts(source, answer, texts=True) is None


def test_fix_scripts_gives_none_when_the_numbers_of_scripts_differ() -> None:
    """The answer drops the template script: the counts of the keys differ."""
    answer = '<p>Tere seal.</p><script>var m = "Palun proovi uuesti."; $("#korv").hide();</script>'
    assert fix_scripts(PAGE_SOURCE, answer, texts=True) is None


def test_fix_scripts_puts_the_source_body_back_when_the_answer_code_changed() -> None:
    """A changed call outside a string is a changed frame: the one script of its key pairs as
    the last pair, and the source body comes back."""
    source = '<p>A.</p><script>$("#cart").hide(); go(1);</script>'
    answer = '<p>B.</p><script>$("#cart").hide(); go(2);</script>'
    assert fix_scripts(source, answer, texts=True) == (
        '<p>B.</p><script>$("#cart").hide(); go(1);</script>'
    )


_F1_ROWS = [
    (
        (
            "<p>Write to <script>mail('sales')</script> or call "
            "<script>phone('office')</script> today.</p>"
        ),
        (
            "<p>Llame hoy al <script>phone('office')</script> o escriba a "
            "<script>mail('sales')</script>.</p>"
        ),
    ),
    (
        (
            '<p>Hello there.</p><script type="application/json">[1, 2]</script>'
            '<script type="text/template"><li>{{name}}</li></script>'
        ),
        (
            '<p>Hola.</p><script type="text/template"><li>{{name}}</li></script>'
            '<script type="application/json">[1, 2]</script>'
        ),
    ),
    (
        (
            '<p>Hello there.</p><script type="application/ld+json">{"name": "Red shoe"}</script>'
            "<script>start();</script>"
        ),
        (
            '<p>Hola.</p><script>start();</script><script type="application/ld+json">'
            '{"name": "Red shoe"}</script>'
        ),
    ),
]


@pytest.mark.parametrize("texts", [True, False])
@pytest.mark.parametrize(("source", "answer"), _F1_ROWS)
def test_fix_scripts_pairs_moved_scripts_by_proof_and_not_by_position(
    source: str, answer: str, texts: bool
) -> None:
    """Scripts F1, LS-01, CT-1, design F1: an answer that moves its scripts keeps each script
    with its own body; a JSON block is never written under a JavaScript start tag.

    MUTATION: fix_scripts pairs by position -> observed red."""
    assert fix_scripts(source, answer, texts=texts) == answer


def test_fix_scripts_pairs_by_frame_when_the_strings_were_translated() -> None:
    """Two scripts of one key change places and translate their strings: each pairs with the
    source script of equal frame.

    MUTATION: the pairing by equal frame is skipped -> observed red.
    MUTATION: fix_scripts pairs by position -> observed red.
    MUTATION: fix_scripts merges with texts off -> observed red."""
    source = (
        "<p>A.</p><script>show('Item was added to the cart.');</script>"
        "<p>B.</p><script>warn('Please try again.', 2);</script>"
    )
    answer = (
        "<p>Bee.</p><script>warn('Palun proovi uuesti.', 2);</script>"
        "<p>Aa.</p><script>show('Kirje lisati korvi.');</script>"
    )
    assert fix_scripts(source, answer, texts=True) == answer
    assert fix_scripts(source, answer, texts=False) == (
        "<p>Bee.</p><script>warn('Please try again.', 2);</script>"
        "<p>Aa.</p><script>show('Item was added to the cart.');</script>"
    )


C1_SOURCE = (
    '<p>Save: <button onclick="x()">S</button><script>note("The file was saved.")</script>'
    ' Delete: <script>note("The file was deleted.")</script></p>'
)
C1_ANSWER = (
    '<p>Borrar: <button onclick="x()">S</button><script>note("El archivo fue borrado.")</script>'
    ' Guardar: <script>note("El archivo fue guardado.")</script></p>'
)


@pytest.mark.parametrize("texts", [True, False])
def test_fix_scripts_gives_none_when_two_moved_scripts_of_one_key_share_one_frame(
    texts: bool,
) -> None:
    """Core C-1 (re-review): two scripts of one start tag with the same code and other strings
    change places and translate their strings. No body is equal and the two frames are equal,
    so no proof tells which answer script is which: the result is None (the answer fails the
    tags check and the text is cut), never the body of the other script.

    MUTATION: the frame step pairs a frame that is not unique (in order) -> observed red.
    """
    frames = {frame('note("The file was saved.")'), frame('note("El archivo fue borrado.")')}
    assert len(frames) == 1 and None not in frames
    assert fix_scripts(C1_SOURCE, C1_ANSWER, texts=texts) is None


@pytest.mark.parametrize("texts", [True, False])
def test_fix_scripts_gives_none_when_a_shared_frame_is_left_after_the_unique_frames(
    texts: bool,
) -> None:
    """Fix E1 (check D, B1): no step pairs by equal body before the unique frames. Two source
    scripts share a frame; the script of different code pairs by its unique frame. The two
    left have different bodies on the two sides, so no proof tells them apart: None. (Before
    E1 the body step paired the untouched script and the other took the shared frame.)"""
    source = (
        '<p>A.</p><script>note("The file was saved.")</script>'
        '<p>B.</p><script>note("The file was deleted.")</script>'
        "<p>C.</p><script>warn('Please try again.', 2);</script>"
    )
    answer = (
        '<p>Aa.</p><script>note("The file was saved.")</script>'
        "<p>Cc.</p><script>warn('Palun proovi uuesti.', 2);</script>"
        '<p>Bb.</p><script>note("Fail kustutati.")</script>'
    )
    assert fix_scripts(source, answer, texts=texts) is None


B1_SOURCE = (
    '<p>Language: <script>label("Spanish")</script> or <script>label("Español")</script></p>'
)
B1_ANSWER = '<p>Idioma: <script>label("Español")</script> o <script>label("Español")</script></p>'
B1_SENTENCE_SOURCE = (
    '<p>Save: <script>note("It was saved now.")</script>'
    ' Done: <script>note("Fue guardado ahora.")</script></p>'
)
B1_SENTENCE_ANSWER = (
    '<p>Guardar: <script>note("Fue guardado ahora.")</script>'
    ' Hecho: <script>note("Fue guardado ahora.")</script></p>'
)
B2_SOURCE = '<p>A <script>note("Please wait now.")</script> B <script>note("Order sent today.")</script></p>'
B2_ANSWER = '<p>A <script>note("Order sent today.")</script> B <script>note("Order sent today.")</script></p>'


@pytest.mark.parametrize("texts", [True, False])
@pytest.mark.parametrize(
    ("source", "answer"),
    [(B1_SOURCE, B1_ANSWER), (B1_SENTENCE_SOURCE, B1_SENTENCE_ANSWER), (B2_SOURCE, B2_ANSWER)],
    ids=["b1_label", "b1_sentence", "b2_copy"],
)
def test_fix_scripts_gives_none_when_a_translation_equals_the_body_of_another_script(
    source: str, answer: str, texts: bool
) -> None:
    """Check D, B1 (Critical) and B2: the translation of one script is equal to the source body
    of another script of the same start tag (a mixed-language page), or a hostile answer copies
    one script over the other. Equal body is no proof: the bodies of the two sides differ as
    multisets, so the result is None and the scripts are never exchanged.

    MUTATION: step 4 pairs each remaining answer script with a source script of equal body,
    else in order, with no Counter test -> observed red.
    """
    assert fix_scripts(source, answer, texts=texts) is None


@pytest.mark.parametrize("texts", [True, False])
def test_fix_scripts_pairs_three_equal_untouched_scripts_of_one_start_tag(texts: bool) -> None:
    """Fix E1, step 4: three equal scripts that the answer did not touch pair by equal body
    (the multisets of bodies are equal, so each choice gives the same output)."""
    source = "".join(
        f'<p>P{k} here.</p><script>note("Please wait now.")</script>' for k in range(3)
    )
    answer = "".join(
        f'<p>Q{k} aqui.</p><script>note("Please wait now.")</script>' for k in range(3)
    )
    assert fix_scripts(source, answer, texts=texts) == answer


@pytest.mark.parametrize("texts", [True, False])
def test_fix_scripts_pairs_by_unique_frame_only_when_the_answer_side_is_unique_too(
    texts: bool,
) -> None:
    """Fix E1, step 2: a frame pairs only when exactly one source script AND exactly one
    answer script of the group have it. Here one source script has the frame of ``warn``, but
    a hostile answer has two ``warn`` scripts (the ``note`` script became a second ``warn``):
    no proof tells which one is the source ``warn``, so the result is None.

    MUTATION: step 2 does not ask that exactly one answer script has the frame ->
    observed red.
    """
    source = (
        "<p>A.</p><script>warn('Please try again.', 2);</script>"
        '<p>B.</p><script>note("The file was saved.")</script>'
    )
    answer = (
        "<p>Bb.</p><script>warn('Kirje lisati korvi.', 2);</script>"
        "<p>Aa.</p><script>warn('Palun proovi uuesti.', 2);</script>"
    )
    assert fix_scripts(source, answer, texts=texts) is None


@pytest.mark.parametrize("texts", [True, False])
def test_fix_scripts_pairs_an_unread_script_with_the_one_left_after_a_unique_frame(
    texts: bool,
) -> None:
    """Fix E1, steps 2 and 3: a group of one unread JavaScript script (``-->`` in it, frame
    None) and one JavaScript script with a unique frame. The answer moves them and translates
    the string; the unique frame pairs, and the unread script is the one left."""
    unread = "a = 1;\n--> b\nnote('Please wait now.');"
    source = (
        f"<p>A.</p><script>{unread}</script><p>B.</p><script>warn('Please try again.', 2);</script>"
    )
    answer = (
        "<p>Bb.</p><script>warn('Palun proovi uuesti.', 2);</script>"
        f"<p>Aa.</p><script>{unread}</script>"
    )
    assert frame(unread) is None
    expected = answer if texts else answer.replace("Palun proovi uuesti.", "Please try again.")
    assert fix_scripts(source, answer, texts=texts) == expected


def test_fix_scripts_gives_none_when_a_key_group_leaves_two_scripts_without_a_pair() -> None:
    """Ruling 11: two scripts of one key whose answer code both changed cannot be paired by
    proof.

    MUTATION: the leftovers of a group pair by position -> observed red."""
    source = "<p>A.</p><script>mail('sales');</script><p>B.</p><script>phone('office');</script>"
    answer = "<p>A.</p><script>post('sales');</script><p>B.</p><script>call('office');</script>"
    assert fix_scripts(source, answer, texts=True) is None


def test_fix_scripts_never_serves_changed_code_under_a_type_with_parameters() -> None:
    """Scripts F8: ``type="text/javascript; charset=utf-8"`` is JavaScript; changed code in
    such a script is not served. A script of no known kind also keeps its source body.

    MUTATION: a script of kind None keeps the answer body -> observed red."""
    tag = '<script type="text/javascript; charset=utf-8">'
    source = f"<p>A.</p>{tag}go(1); say('Please try again.');</script>"
    answer = f"<p>B.</p>{tag}go(2); say('Palun proovi uuesti.');</script>"
    assert fix_scripts(source, answer, texts=True) == (
        f"<p>B.</p>{tag}go(1); say('Please try again.');</script>"
    )
    other = '<script type="text/x-unknown">'
    source = f"<p>A.</p>{other}go(1);</script>"
    answer = f"<p>B.</p>{other}go(2);</script>"
    assert fix_scripts(source, answer, texts=True) == f"<p>B.</p>{other}go(1);</script>"


def test_fix_scripts_never_merges_a_script_of_no_known_kind() -> None:
    """A script of an unknown type keeps its source body, also when its body reads as
    JavaScript with a sentence in it.

    MUTATION: each script is merged, with kind None read as JavaScript -> observed red."""
    tag = '<script type="text/x-unknown">'
    source = f"<p>A.</p>{tag}say('Please try again.');</script>"
    answer = f"<p>B.</p>{tag}say('Palun proovi uuesti.');</script>"
    assert fix_scripts(source, answer, texts=True) == (
        f"<p>B.</p>{tag}say('Please try again.');</script>"
    )


def test_fix_scripts_pairs_two_moved_scripts_of_no_known_kind_by_equal_body() -> None:
    """Two templates of one start tag change places: only their bodies can pair them.

    MUTATION: the pairing by equal body is skipped -> observed red."""
    tag = '<script type="text/template">'
    source = f"<p>A.</p>{tag}<li>{{{{a}}}}</li></script><p>B.</p>{tag}<b>{{{{b}}}}</b></script>"
    answer = f"<p>Bb.</p>{tag}<b>{{{{b}}}}</b></script><p>Aa.</p>{tag}<li>{{{{a}}}}</li></script>"
    assert fix_scripts(source, answer, texts=True) == answer


def test_fix_scripts_gives_none_when_the_answer_adds_a_script_of_a_new_start_tag() -> None:
    """MUTATION: the key counts are not compared -> observed red (an answer script of a key
    with no source script)."""
    source = "<p>A.</p><script>go(1);</script>"
    answer = '<p>B.</p><script>go(1);</script><script type="module">go(2);</script>'
    assert fix_scripts(source, answer, texts=True) is None


# --- property test --------------------------------------------------------------------------

_CODE = [
    "var a = 1;",
    "f(x, y);",
    "if (a) { b(); }",
    "x = a / b;",
    "y = c[1] / 2 / d;",
    "obj.go();",
    "n = 7 / 4;",
]
#: Code whose ``/`` the reader cannot read (after ``)`` and ``++``, ruling 14): the script that
#: holds it keeps its source.
_UNREAD_CODE = ["y = (c + 1) / 2 / d;", "n = i++ / 4;"]
_REGEX = [
    "var r = /a[/]b\\/c/g;",
    "ok = /x'y\"z/.test(s);",
    "if (/^[a-z]+$/i.test(v)) { go(); }",
    "s = s.replace(/`/g, '');",
]
_SOURCE_TEXTS = [
    "Please try again.",
    "Item was added to the cart.",
    "Your order is ready",
    "btn btn-primary",
    "#main .row",
    "Remove",
    "click touchstart",
    "",
]
_ANSWER_TEXTS = [
    "Palun proovi uuesti.",
    "Kirje lisati korvi.",
    "Teie tellimus on valmis",
    "nupp nupp-peamine",
    "Eemalda",
    "x",
]
_COMMENTS = [("// note here\n", "// märkus siin\n"), ("/* block note */", "/* ploki märkus */")]


def _piece(rng: random.Random) -> tuple[str, str, str, str]:
    """``(kind, source, answer, expected)`` of one random piece of a script."""
    kind = rng.choice(["code", "regex", "string", "template", "comment"])
    if kind == "code":
        code = rng.choice(_CODE)
        return kind, code, code, code
    if kind == "regex":
        code = rng.choice(_REGEX)
        return kind, code, code, code
    if kind == "comment":
        src, ans = rng.choice(_COMMENTS)
        return kind, src, ans, src
    if kind == "template":
        return (
            kind,
            "t(`Hello ${name}, welcome.`);",
            "t(`Tere ${name}, tere.`);",
            "t(`Hello ${name}, welcome.`);",
        )
    q = rng.choice(["'", '"', "`"])
    src, ans = rng.choice(_SOURCE_TEXTS), rng.choice(_ANSWER_TEXTS)
    # The answer rules: two letters or more and one fifth of the source length or more.
    letters = sum(1 for ch in ans if ch.isalpha())
    got = ans if sentence_like(src) and letters >= 2 and 5 * len(ans) >= len(src) else src
    return kind, f"say({q}{src}{q});", f"say({q}{ans}{q});", f"say({q}{got}{q});"


def _script(rng: random.Random) -> list[tuple[str, str, str, str]]:
    """A random script: a code piece first, then up to eight random pieces."""
    code = rng.choice(_CODE)
    return [("code", code, code, code)] + [_piece(rng) for _ in range(rng.randint(0, 8))]


def test_a_merged_script_keeps_the_source_frame_and_changes_only_strings() -> None:
    """300 random scripts; every string and comment of the answer holds other text.

    The expected result is built piece by piece: code, regular expressions, comments and
    templates with ``${`` keep their source, and a string takes the answer exactly when its
    source is sentence-like and the answer has two letters or more and one fifth of the source
    length or more. So the result differs from the source only inside strings.

    MUTATION: a comment takes the answer text -> observed red.
    MUTATION: ``/`` always starts a regular expression -> observed red.
    MUTATION: ``/`` after ``=`` read as a division -> observed red.
    MUTATION: the edge whitespace of the source is not put back -> observed red."""
    rng = random.Random(20261210)
    for _ in range(300):
        pieces = _script(rng)
        sep = rng.choice([" ", "\n", "  "])
        source = sep.join(p[1] for p in pieces)
        answer = sep.join(p[2] for p in pieces)
        expected = sep.join(p[3] for p in pieces)
        got = merge_script(source, answer, "js")
        assert frame(source) is not None, source
        assert frame(got) == frame(source), source
        assert got == expected, source


def test_a_random_script_with_a_slash_the_reader_cannot_read_is_its_source() -> None:
    """300 random scripts with one piece of :data:`_UNREAD_CODE` put in: the result is the
    source each time (ruling 14).

    MUTATION: after ``)`` and ``++`` a ``/`` is a division -> observed red."""
    rng = random.Random(20261211)
    for _ in range(300):
        pieces = _script(rng)
        code = rng.choice(_UNREAD_CODE)
        pieces.insert(rng.randint(0, len(pieces)), ("code", code, code, code))
        source = " ".join(p[1] for p in pieces)
        answer = " ".join(p[2] for p in pieces)
        assert frame(source) is None, source
        assert merge_script(source, answer, "js") == source, source


def test_a_merged_script_whose_answer_changed_one_code_character_is_the_source() -> None:
    """300 random scripts; the answer also changes one character of a code piece.

    MUTATION: no frame comparison (only the slot counts compared) -> observed red."""
    rng = random.Random(20261210)
    for _ in range(300):
        pieces = _script(rng)
        code_at = [i for i, p in enumerate(pieces) if p[0] == "code"]
        k = rng.choice(code_at)
        code = pieces[k][2]
        spots = [i for i, ch in enumerate(code) if not ch.isspace()]
        at = rng.choice(spots)
        changed = code[:at] + ("Q" if code[at] != "Q" else "R") + code[at + 1 :]
        answers = [p[2] for p in pieces]
        answers[k] = changed
        source = " ".join(p[1] for p in pieces)
        answer = " ".join(answers)
        assert merge_script(source, answer, "js") == source, (source, answer)


def test_the_frame_replaces_string_and_comment_contents_by_one_marker() -> None:
    """Quotes and comment delimiters stay; only the content is replaced."""
    got = frame("a('x'); // c\nb(\"y\"); /* d */ c(`z`);")
    assert got is not None
    assert re.fullmatch(r"a\('(.)'\); //(.)\nb\(\"(.)\"\); /\*(.)\*/ c\(`(.)`\);", got)
    assert len(set(got) - set("a('); //\nb(\"); /**/ c(`);")) == 1


@pytest.mark.parametrize(
    "line_end", ["\n", "\r", "\u2028", "\u2029"], ids=["LF", "CR", "U+2028", "U+2029"]
)
def test_a_line_comment_and_a_regular_expression_end_at_u2028_and_u2029(line_end: str) -> None:
    """CT-15: JavaScript ends a line at LF, CR, U+2028 (LINE SEPARATOR) and U+2029 (PARAGRAPH
    SEPARATOR). The source file writes the two code points as escapes, so an editor cannot drop
    them with no visible change; this test fails when one of them is missing.

    MUTATION: U+2028 removed from _LINE_ENDS -> observed red (the U+2028 row).
    """
    src = f'// a note{line_end}alert("Please try again now.");'
    ans = f'// a note{line_end}alert("Palun proovi uuesti kohe.");'
    assert frame(src) == f'//\x00{line_end}alert("\x00");'
    assert merge_script(src, ans, "js") == ans
    assert frame(f'x = /a/{line_end}alert("Please try again now.");') == (
        f'x = /a/{line_end}alert("\x00");'
    )


def test_the_line_ends_of_the_reader_are_lf_cr_u2028_and_u2029() -> None:
    """CT-15: the value of ``_LINE_ENDS`` holds U+2028 and U+2029, named by their code points.

    MUTATION: U+2028 removed from _LINE_ENDS -> observed red.
    """
    assert [hex(ord(ch)) for ch in _LINE_ENDS] == ["0xa", "0xd", "0x2028", "0x2029"]
