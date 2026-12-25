"""The optional pieces of an HTML request: attribute and script slots, batches, lines and
rendering.

:mod:`ltbridge.pipeline.optional` is pure: it reads the text attributes of a copied segment and
the body of a copied script (:func:`defer`), groups the values into requests (:func:`batches`,
:func:`batch_text`), splits an answer into its lines and checks each one (:func:`split_lines`,
:func:`answer_lines`, :func:`value_ok`) and writes the accepted answers back
(:meth:`Deferred.render`, :func:`rendered`, :func:`as_source`). Every text is synthetic. The
finding ids (RN-n, LS-n, CT-n, F-n) are those of the final review reports.
"""

from __future__ import annotations

import pytest
from ltbridge.pipeline.optional import (
    AttrSlot,
    Deferred,
    ScriptSlot,
    answer_lines,
    as_source,
    batch_text,
    batches,
    defer,
    rendered,
    split_lines,
    value_ok,
)

# --- defer ------------------------------------------------------------------------------------


def test_render_puts_an_answer_back_with_markup_and_quotes_escaped() -> None:
    """The source value holds no tag character (ruling 19); render escapes any answer.

    MUTATION: quote=True -> quote=False in Deferred.render -> observed red.
    """
    d = defer('<div class="c" title="5 &amp; 3 &quot;x&quot;">')
    assert d is not None and [s.value for s in d.attrs] == ['5 & 3 "x"']
    d.values['5 & 3 "x"'] = 'viis > kolm "x" <b>'
    assert d.render() == '<div class="c" title="viis &gt; kolm &quot;x&quot; &lt;b&gt;">'


def test_defer_reads_every_tag_of_a_copy_and_skips_values_without_letters() -> None:
    d = defer('<td title="42">7</td> <img src="a.png" alt="Blue drill" title=\'Side view\'>')
    assert d is not None and [s.value for s in d.attrs] == ["Blue drill", "Side view"]


def test_defer_gives_none_for_a_copy_without_a_text_attribute() -> None:
    assert defer('<div class="Blue drill" id="x">') is None
    assert defer("plain text with no tag") is None
    assert defer("") is None


def test_defer_skips_an_unquoted_value() -> None:
    assert defer("<img alt=Blue>") is None


def test_defer_keeps_the_edge_whitespace_out_of_the_sent_value() -> None:
    src = '<img alt="  Blue drill&nbsp;">'
    d = defer(src)
    assert d is not None
    assert d.attrs == (
        AttrSlot(
            start=src.index("  Blue"),
            end=src.rindex('"'),
            lead="  ",
            value="Blue drill",
            trail="\xa0",
        ),
    )
    d.values["Blue drill"] = "Sinine puur"
    assert d.render() == '<img alt="  Sinine puur\xa0">'


def test_defer_reads_the_text_of_a_meta_and_of_a_button() -> None:
    d = defer(
        '<meta name="description" content="A page about drills">'
        '<input type="submit" value="Send the form"><input type="text" value="Typed text">'
    )
    assert d is not None and [s.value for s in d.attrs] == ["A page about drills", "Send the form"]


def test_render_with_nothing_accepted_gives_the_source() -> None:
    src = '<img src="a.png" alt="Blue drill" title="Side view">'
    d = defer(src)
    assert d is not None
    assert d.render() == src
    d.values["Side view"] = "Külgvaade"
    assert d.render() == '<img src="a.png" alt="Blue drill" title="Külgvaade">'


def test_render_replaces_every_slot_with_an_equal_value() -> None:
    d = defer('<img alt="Blue drill"><img alt="Blue drill">')
    assert d is not None
    d.values["Blue drill"] = "Sinine puur"
    assert d.render() == '<img alt="Sinine puur"><img alt="Sinine puur">'


# --- batches --------------------------------------------------------------------------------------


def test_batches_send_equal_values_once_and_a_multiline_value_alone() -> None:
    assert batches(["A b", "C d", "A b", "E\nf", "G h"]) == [["A b", "C d"], ["E\nf"], ["G h"]]


def test_a_batch_ends_before_it_passes_the_value_limit() -> None:
    values = [f"Value {i}" for i in range(45)]
    assert [len(b) for b in batches(values)] == [20, 20, 5]
    assert [v for b in batches(values) for v in b] == values


def test_a_batch_ends_before_it_passes_the_character_limit() -> None:
    a, b, c = "a" * 900, "b" * 900, "c" * 900
    assert batches([a, b, c]) == [[a, b], [c]]
    assert batches(["x" * 3000, "y z"]) == [["x" * 3000], ["y z"]]
    assert batches(["A b", "C d", "E f"], max_values=2, max_chars=2000) == [["A b", "C d"], ["E f"]]


def test_batches_of_no_value_are_empty() -> None:
    assert batches([]) == []


# --- split_lines ----------------------------------------------------------------------------------


def test_split_lines_gives_the_stripped_lines_of_an_answer() -> None:
    assert split_lines("  Üks \n Kaks\n\n", 2) == ["Üks", "Kaks"]
    assert split_lines("Üks\r\nKaks", 2) == ["Üks", "Kaks"]


def test_split_lines_gives_none_for_a_lost_or_an_empty_line() -> None:
    assert split_lines("Üks", 2) is None
    assert split_lines("Üks\nKaks\nKolm", 2) is None
    assert split_lines("Üks\n\nKolm", 3) is None
    assert split_lines("", 1) is None


def test_answer_lines_takes_the_whole_answer_of_a_lone_value_with_a_line_break() -> None:
    """MUTATION: answer_lines uses split_lines(answer, len(batch)) for every batch -> observed
    red."""
    assert answer_lines(["First line\nSecond line"], " Esimene\n Teine \n") == ["Esimene\n Teine"]
    assert answer_lines(["First line\nSecond line"], "Esimene") == ["Esimene"]
    assert answer_lines(["First line\nSecond line"], " \n ") is None


def test_answer_lines_needs_one_line_for_each_value_of_any_other_batch() -> None:
    """A batch of two or more values takes numbered lines only (ruling 18)."""
    assert answer_lines(["One", "Two"], "[1] Üks\n[2] Kaks") == ["Üks", "Kaks"]
    assert answer_lines(["One", "Two"], "Üks\nKaks") is None
    assert answer_lines(["One"], "Üks\nKaks") is None
    assert answer_lines(["One", "Two"], "[1] Üks") is None


# --- rendered and as_source ----------------------------------------------------------------------


def test_rendered_puts_the_accepted_answers_into_each_deferred_part() -> None:
    d = defer('<div title="Click here">')
    assert d is not None
    d.values["Click here"] = "Klõpsa siin"
    assert rendered(["a", d, "b"]) == ["a", '<div title="Klõpsa siin">', "b"]


def test_as_source_gives_every_deferred_part_as_its_source() -> None:
    d = defer('<div title="Click here">')
    assert d is not None
    d.values["Click here"] = "<b>"
    assert as_source(["a", d, "b"]) == ["a", '<div title="Click here">', "b"]
    assert as_source([]) == []


def test_a_deferred_without_values_renders_as_its_source() -> None:
    assert Deferred("<p>").render() == "<p>"


# --- script slots ---------------------------------------------------------------------------------


def test_defer_gives_the_body_of_a_javascript_copy_as_its_script_slot() -> None:
    src = '<script>\n  alert("Item removed.");\n</script>'
    d = defer(src, scripts=True)
    assert d is not None and d.attrs == ()
    assert d.script == ScriptSlot(start=len("<script>"), end=src.index("</script>"), kind="js")


def test_defer_gives_a_json_slot_for_a_json_ld_script_and_reads_its_type_decoded() -> None:
    d = defer(
        '<script type="application/ld&plus;json">{"name": "Blue drill for wood."}</script>',
        scripts=True,
    )
    assert d is not None and d.script is not None and d.script.kind == "json"
    d = defer("<script TYPE=' Module '>alert('Saved the file.');</script>", scripts=True)
    assert d is not None and d.script is not None and d.script.kind == "js"


def test_defer_gives_no_slot_for_a_script_of_another_type() -> None:
    """MUTATION: _script_slot takes a script of any type as "js" -> observed red."""
    assert defer('<script type="text/template"><p>Hello there</p></script>', scripts=True) is None
    importmap = '<script type="importmap">{"imports": {"app": "/app.js"}}</script>'
    assert defer(importmap, scripts=True) is None


def test_defer_gives_no_slot_for_a_script_body_without_a_letter() -> None:
    assert defer("<script>1 + 2;</script>", scripts=True) is None
    assert defer("<script></script>", scripts=True) is None


def test_defer_gives_no_slot_unless_the_copy_is_exactly_one_script() -> None:
    assert defer("<script>alert('Saved.');</script>\n") is None
    assert defer("<script>alert('A.');</script><script>alert('B.');</script>") is None
    assert defer("<style>p { color: red; }</style>") is None
    assert defer("<!-- alert('Saved.') -->") is None


def test_render_puts_the_merged_body_of_a_script_in_place() -> None:
    src = '<script>\n  alert("Item removed.");\n</script>'
    d = defer(src, scripts=True)
    assert d is not None and d.script is not None
    assert d.render() == src
    d.body = '\n  alert("Element eemaldati.");\n'
    assert d.render() == '<script>\n  alert("Element eemaldati.");\n</script>'


# --- fix wave B: what is sent (rulings 17, 19, 21) -------------------------------------------------


def test_defer_sends_the_value_that_a_browser_reads_in_an_attribute() -> None:
    """RN-1: a legacy name with no ";" before "=" or a letter stays as written.

    MUTATION: defer decodes with html.unescape in place of attr_value -> observed red.
    """
    src = (
        '<main title="Open /s?a=1&region=us now" aria-label="Price 5&cent, R&D&copy=2 &notify me">'
    )
    d = defer(src)
    assert d is not None
    assert [s.value for s in d.attrs] == [
        "Open /s?a=1&region=us now",
        "Price 5\xa2, R&D&copy=2 &notify me",
    ]


@pytest.mark.parametrize(
    "value",
    [
        "{shop_name}",
        "{{ product.title }}",
        "Hello %s and you",
        "Cost $price here",
        "See https://example.com now",
        "Path C:\\dir here",
        "[[i18n.hint]]",
        "Bell\x07 here",
        "Tab\there",
        "Tab&#9;here",
        "a &lt;b&gt; tag",
    ],
)
def test_defer_does_not_send_a_value_that_is_not_plain_text(value: str) -> None:
    """LS-05, tags M4 part 3: template code, a format mark, an address, a backslash, a control
    character (R-3: also a tab, written or as a reference) or a tag character keeps its source
    bytes and is not a piece.

    MUTATION: defer does not call plain_text -> observed red.
    MUTATION: the tab allowed again in _NOT_PLAIN -> observed red (the two tab rows).
    """
    src = f'<img src="a.png" alt="{value}" title="Side view of the tool">'
    d = defer(src)
    assert d is not None and [s.value for s in d.attrs] == ["Side view of the tool"]


def test_defer_gives_no_script_slot_unless_script_texts_are_on() -> None:
    """B1: a script gets a slot only with ``scripts`` (html_script_texts).

    MUTATION: defer reads the script slot when scripts is False -> observed red.
    """
    src = '<script>alert("Item removed from the list.");</script>'
    assert defer(src) is None
    assert defer(src, scripts=False) is None
    d = defer(src, scripts=True)
    assert d is not None and d.script is not None


@pytest.mark.parametrize(
    "body",
    [
        "var w0 = window; track('view', 0); init(w0);",
        "gtag('config', 'G-ABC123'); gtag('event', 'page_view');",
        "if (a) { b(); }",
        'var re = (a) / "Not found in the list." / 2;',
    ],
)
def test_defer_gives_no_slot_for_a_script_with_no_string_that_can_be_taken(body: str) -> None:
    """CT-7, F6: a script whose reader finds no string that can be taken is not sent.

    MUTATION: _script_slot does not call takeable -> observed red.
    """
    assert defer(f"<script>{body}</script>", scripts=True) is None


def test_defer_gives_no_slot_for_an_application_json_script() -> None:
    """Ruling 13: application/json is never read and never sent."""
    src = '<script type="application/json">{"title": "Blue drill for wood."}</script>'
    assert defer(src, scripts=True) is None


# --- fix wave B: numbered batches (ruling 18) ------------------------------------------------------


def test_batch_text_numbers_two_or_more_values_and_sends_one_value_alone() -> None:
    assert batch_text(["Blue drill"]) == "Blue drill"
    assert batch_text(["Blue drill", "Red saw", "Green hammer"]) == (
        "[1] Blue drill\n[2] Red saw\n[3] Green hammer"
    )


def test_batches_count_the_numbers_and_the_bytes_and_never_drop_a_value_that_fits_alone() -> None:
    """RN-5: a batch is built by the byte test of the call, numbers counted; a value that does
    not fit alone is in no batch.

    MUTATION: batches ignores fits for a batch of two or more values -> observed red.
    """
    values = ["Ä" * 30, "Ö" * 30, "Ü" * 30, "x" * 200]

    def fits(text: str) -> bool:
        return len(text.encode()) <= 130

    out = batches(values, fits)
    assert out == [["Ä" * 30, "Ö" * 30], ["Ü" * 30]]
    assert all(fits(batch_text(b)) for b in out)
    assert len(batch_text([values[0], values[1]]).encode()) == 129


def test_batches_keep_the_limit_of_twenty_values_with_a_byte_test() -> None:
    values = [f"Value {i}" for i in range(45)]
    assert [len(b) for b in batches(values, lambda text: True)] == [20, 20, 5]


# --- fix wave B: value rules (B3) ------------------------------------------------------------------


@pytest.mark.parametrize(
    "source,answer,ok",
    [
        ("A red apple on the table", "Punane õun laual", True),
        ("A red apple on the table", "x", False),
        ("A red apple on the table", "-", False),
        ("A red apple on the table", "1234", False),
        ("A red apple", "Punane " * 20, False),
        ("A red apple", "Punane <b>õun</b>", False),
        ("A red apple", "Punane > õun", False),
        ("A red apple", "Punane õun\x00\x1b[0m", False),
        ("A red apple", "Punane\tõun", False),
        ("A red apple", "Punane õun\x7f", False),
        ("A red apple", "Punane\u2028õun", False),
        ("A red apple", "Punane\u2029õun", False),
        ("A red\napple", "Punane\nõun\u2029x", False),
        ("A red apple", "Punane\nõun", False),
        ("A red\napple", "Punane\nõun", True),
        ("A red apple", "Punane &amp; õun", False),
        ("A red &amp; apple", "Punane &amp; õun", True),
        ("A red apple", "Punane &#60;õun", False),
        ("A red apple", "Punane & õun", True),
        ("Go", "Mine", True),
        ("Go", "M", True),
        # The lower limit is one fifth of the text amount: white space and marks are no text.
        ("Search results for you", "搜索结果", True),
        ("Search results for you and for all of your friends", "搜索结果", True),
        ("Search results for you and for all of your friends", "搜", False),
        ("搜索结果", "Results", True),
        ("搜索结果搜索结果搜索结果", "Found it", True),
        ("搜索结果搜索结果搜索结果", "Found", False),
        ("Red apple " * 20, "x" + " " * 500, False),
        ("Red apple " * 20, "x" + "." * 500, False),
        ("Red apple " * 20, "\u0915\u093f" * 16, True),
        ("Red apple " * 20, "\u0915\u093f" * 15, False),
    ],
)
def test_value_ok_takes_an_answer_only_by_the_value_rules(
    source: str, answer: str, ok: bool
) -> None:
    """RN-7, RN-2 (c) and (d), B3. R-2, R-7 (re-review): rows for U+2028 and U+2029 (the
    source writes them as escapes), so that the loss of one code point makes a row red.

    MUTATION: value_ok does not test the characters of _BAD_CHARS (tag and control
    characters) -> observed red.
    MUTATION: U+2029 removed from _BAD_CHARS -> observed red (the two U+2029 rows).
    MUTATION: value_ok does not test the lower length bound -> observed red.
    MUTATION: the lower length bound reads ``len`` -> observed red (the rows with 500 spaces
    and 500 full stops, and a row with four Han characters).
    MUTATION: value_ok does not test the character references -> observed red.
    """
    assert value_ok(source, answer) is ok


RN2_VALUES = ["A red apple on the table", "A green pear in the bowl", "Type your name here"]


@pytest.mark.parametrize(
    "answer",
    [
        # (a) the lines in another order, with and without the numbers
        "Typë your nämë hërë\nA grëën pëär in thë bowl\nA rëd äpplë on thë täblë",
        "[3] Typë your nämë hërë\n[2] A grëën pëär in thë bowl\n[1] A rëd äpplë on thë täblë",
        # (b) two lines joined and one line split, without the numbers and with a gap in them
        "A rëd äpplë on thë täblë A grëën pëär in thë bowl\nTypë your\nnämë hërë",
        "[1] A rëd äpplë on thë täblë A grëën pëär in thë bowl\n[3] Typë your\n[4] nämë hërë",
        # (c) one junk line
        "[1] A rëd äpplë on thë täblë\n[2] -\n[3] Typë your nämë hërë",
        # (d) one letter for each line
        "[1] x\n[2] x\n[3] x",
        # no space after the number, and a number in the wrong form
        "[1]A rëd äpplë on thë täblë\n[2] A grëën pëär in thë bowl\n[3] Typë your nämë hërë",
        "1. A rëd äpplë on thë täblë\n2. A grëën pëär in thë bowl\n3. Typë your nämë hërë",
    ],
)
def test_answer_lines_refuse_a_batch_whose_lines_do_not_keep_their_numbers_or_rules(
    answer: str,
) -> None:
    """RN-2 (a) to (d), LS-07, F2, CT-8: if one line fails, the whole batch keeps its source.

    MUTATION: _numbered_lines does not test the number of each line -> observed red.
    MUTATION: value_ok does not test the lower length bound -> observed red (d).
    """
    assert answer_lines(RN2_VALUES, answer) is None


@pytest.mark.parametrize(
    "answer",
    [
        # all_lines_first: one translation on every line
        "[1] A rëd äpplë on thë täblë\n[2] A rëd äpplë on thë täblë\n[3] A rëd äpplë on thë täblë",
        # last_equals_first
        "[1] A rëd äpplë on thë täblë\n[2] A grëën pëär in thë bowl\n[3] A rëd äpplë on thë täblë",
        # equal after the strip
        "[1] A rëd äpplë on thë täblë\n[2] A grëën pëär in thë bowl\n[3]   A rëd äpplë on thë täblë  ",
        # check D, M-c: equal after casefold
        "[1] A rëd äpplë on thë täblë\n[2] A grëën pëär in thë bowl\n[3] a RËD äpplë on thë täblë",
        # check D, M-c: equal after the inner whitespace runs are collapsed
        "[1] A rëd äpplë on thë täblë\n[2] A grëën pëär in thë bowl\n[3] A rëd  äpplë on thë   täblë",
    ],
    ids=["all_lines_first", "last_equals_first", "equal_after_strip", "casefold", "inner_space"],
)
def test_answer_lines_refuse_a_numbered_batch_that_gives_two_values_the_same_text(
    answer: str,
) -> None:
    """R-1 (re-review): the values of a batch are different, so an answer that gives two of them
    the same text put a text on a line of another value. The whole batch keeps its source.
    Check D, M-c: the texts are compared with whitespace runs collapsed and casefolded.

    MUTATION: answer_lines does not test for equal answer texts -> observed red.
    MUTATION: _same_text gives line.strip() only -> observed red (casefold, inner_space).
    """
    assert answer_lines(RN2_VALUES, answer) is None


def test_answer_lines_take_each_numbered_line_in_order() -> None:
    answer = "\n[1] A rëd äpplë on thë täblë\n\n[2]   A grëën pëär in thë bowl  \n[3] Typë your nämë hërë\n"
    assert answer_lines(RN2_VALUES, answer) == [
        "A rëd äpplë on thë täblë",
        "A grëën pëär in thë bowl",
        "Typë your nämë hërë",
    ]


def test_answer_lines_apply_the_value_rules_to_a_lone_value() -> None:
    """B3: the lone value of a batch of one passes the same rules.

    MUTATION: value_ok does not test the characters of _BAD_CHARS (tag and control
    characters) -> observed red.
    MUTATION: value_ok does not test the lower length bound -> observed red.
    """
    assert answer_lines(["A red apple on the table"], "x") is None
    assert answer_lines(["A red apple on the table"], "Punane õun <b>") is None
    assert answer_lines(["A red\napple"], "Punane\nõun\x00") is None
    assert answer_lines(["A red apple on the table"], "Punane õun laual") == ["Punane õun laual"]
