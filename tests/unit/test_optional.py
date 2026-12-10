"""The optional pieces of an HTML request: attribute and script slots, batches, lines and
rendering.

:mod:`ltbridge.pipeline.optional` is pure: it reads the text attributes of a copied segment and
the body of a copied script (:func:`defer`), groups the values into requests (:func:`batches`), splits an answer into its
lines (:func:`split_lines`, :func:`answer_lines`) and writes the accepted answers back (:meth:`Deferred.render`,
:func:`rendered`, :func:`as_source`). Every text is synthetic.
"""

from __future__ import annotations

from ltbridge.pipeline.optional import (
    AttrSlot,
    Deferred,
    ScriptSlot,
    answer_lines,
    as_source,
    batches,
    defer,
    rendered,
    split_lines,
)

# --- defer ------------------------------------------------------------------------------------


def test_render_puts_an_answer_back_with_markup_and_quotes_escaped() -> None:
    """MUTATION: quote=True -> quote=False in Deferred.render -> observed red."""
    d = defer('<div class="c" title="5 &gt; 3 &quot;x&quot;">')
    assert d is not None and [s.value for s in d.attrs] == ['5 > 3 "x"']
    d.values['5 > 3 "x"'] = 'viis > kolm "x" <b>'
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
    assert answer_lines(["One", "Two"], "Üks\nKaks") == ["Üks", "Kaks"]
    assert answer_lines(["One"], "Üks\nKaks") is None
    assert answer_lines(["One", "Two"], "Üks") is None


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
    d = defer(src)
    assert d is not None and d.attrs == ()
    assert d.script == ScriptSlot(start=len("<script>"), end=src.index("</script>"), kind="js")


def test_defer_gives_a_json_slot_for_a_json_ld_script_and_reads_its_type_decoded() -> None:
    d = defer('<script type="application/ld&plus;json">{"name": "Blue drill"}</script>')
    assert d is not None and d.script is not None and d.script.kind == "json"
    d = defer("<script TYPE=' Module '>alert('Saved.');</script>")
    assert d is not None and d.script is not None and d.script.kind == "js"


def test_defer_gives_no_slot_for_a_script_of_another_type() -> None:
    """MUTATION: _script_slot takes a script of any type as "js" -> observed red."""
    assert defer('<script type="text/template"><p>Hello there</p></script>') is None
    assert defer('<script type="importmap">{"imports": {"app": "/app.js"}}</script>') is None


def test_defer_gives_no_slot_for_a_script_body_without_a_letter() -> None:
    assert defer("<script>1 + 2;</script>") is None
    assert defer("<script></script>") is None


def test_defer_gives_no_slot_unless_the_copy_is_exactly_one_script() -> None:
    assert defer("<script>alert('Saved.');</script>\n") is None
    assert defer("<script>alert('A.');</script><script>alert('B.');</script>") is None
    assert defer("<style>p { color: red; }</style>") is None
    assert defer("<!-- alert('Saved.') -->") is None


def test_render_puts_the_merged_body_of_a_script_in_place() -> None:
    src = '<script>\n  alert("Item removed.");\n</script>'
    d = defer(src)
    assert d is not None and d.script is not None
    assert d.render() == src
    d.body = '\n  alert("Element eemaldati.");\n'
    assert d.render() == '<script>\n  alert("Element eemaldati.");\n</script>'
