"""Answer checks: cut, empty, short, paragraphs, lines, tags, new tag, and the join check."""

import pytest
from ltbridge.core.checks import (
    CHECK_CUT,
    CHECK_EMPTY,
    CHECK_LINES,
    CHECK_NEW_TAG,
    CHECK_PARAGRAPHS,
    CHECK_SHORT,
    CHECK_TAGS,
    CheckRules,
    check_answer,
    check_structure,
    count_lines,
    count_paragraphs,
    hidden_at_join,
    is_dense_pair,
    opaque_kept,
)

PLAIN = CheckRules(structure=True, markup=False, cut=False, dense=False)
HTML = CheckRules(structure=False, markup=True, cut=False, dense=False)
DENSE = CheckRules(structure=True, markup=False, cut=False, dense=True)
HTML_CUT = CheckRules(structure=False, markup=True, cut=True, dense=False)


def test_cut_check() -> None:
    assert check_answer("Hello", "Hallo", None, PLAIN) == ()
    assert check_answer("Hello", "Hallo", "stop", PLAIN) == ()
    assert check_answer("Hello", "Hallo", "length", PLAIN) == (CHECK_CUT,)
    assert check_answer("Hello", "Hallo", "abort", PLAIN) == (CHECK_CUT,)


def test_empty_check() -> None:
    assert check_answer("Hello", "  ... ", None, PLAIN) == (CHECK_EMPTY,)
    assert check_answer("Hello", "123", None, PLAIN) == ()
    assert check_answer("<p>Hi</p>", "<p></p>", None, HTML) == (CHECK_EMPTY,)


def test_empty_check_covers_text_without_letters() -> None:
    # A unit of digits or punctuation only must not come back as nothing.
    assert check_answer("123", "", None, PLAIN) == (CHECK_EMPTY,)
    assert check_answer("1.", " ", None, PLAIN) == (CHECK_EMPTY,)
    assert check_answer("1.", ".", None, PLAIN) == (CHECK_EMPTY,)
    assert check_answer("***", "", None, PLAIN) == (CHECK_EMPTY,)
    assert check_answer("<p>2024</p>", "<p></p>", None, HTML) == (CHECK_EMPTY,)
    assert check_answer("<p>***</p>", "<p></p>", None, HTML) == (CHECK_EMPTY,)
    # Kept as they are: digits answered by digits or words, punctuation by punctuation.
    assert check_answer("123", "123", None, PLAIN) == ()
    assert check_answer("5", "five", None, PLAIN) == ()
    assert check_answer("***", "***", None, PLAIN) == ()
    assert check_answer("***", "-", None, PLAIN) == ()
    assert check_answer("   ", "", None, PLAIN) == ()
    assert check_answer("<br>", "<br>", None, HTML) == ()


def test_short_check_threshold() -> None:
    assert check_answer("a" * 200, "b" * 49, None, PLAIN) == (CHECK_SHORT,)
    assert check_answer("a" * 200, "b" * 50, None, PLAIN) == ()
    assert check_answer("a" * 199, "b", None, PLAIN) == ()


def test_short_check_dense_ratio() -> None:
    assert check_answer("a" * 1000, "b" * 79, None, DENSE) == (CHECK_SHORT,)
    assert check_answer("a" * 1000, "b" * 80, None, DENSE) == ()
    assert check_answer("a" * 1000, "b" * 80, None, PLAIN) == (CHECK_SHORT,)


def test_short_check_html_counts_without_tags() -> None:
    unit = "<p>" + "a" * 300 + "</p>"
    assert check_answer(unit, "<p>" + "b" * 80 + "</p>", None, HTML) == ()
    assert check_answer(unit, "<p>" + "b" * 70 + "</p>", None, HTML) == (CHECK_SHORT,)


def test_is_dense_pair() -> None:
    assert is_dense_pair("zh", "en") is True
    assert is_dense_pair("zh-Hant", "en") is True
    assert is_dense_pair("zt", "en") is True
    assert is_dense_pair("ja", "ko") is False
    assert is_dense_pair("en", "zh") is False


def test_is_dense_pair_underscore_and_upper_case_codes() -> None:
    assert is_dense_pair("ZH_TW", "en") is True
    assert is_dense_pair("Ja", "EN") is True
    assert is_dense_pair("en", "ZH_TW") is False


def test_combined_failures_keep_the_check_order() -> None:
    unit = "\n\n".join(["Para " + "a" * 120] * 2)
    assert check_answer(unit, "", "length", PLAIN) == (
        CHECK_CUT,
        CHECK_EMPTY,
        CHECK_SHORT,
        CHECK_PARAGRAPHS,
        CHECK_LINES,
    )
    html_unit = "<p>" + "a" * 250 + "</p><p>b</p>"
    assert check_answer(html_unit, "<i>x</i>", "length", HTML_CUT) == (
        CHECK_CUT,
        CHECK_SHORT,
        CHECK_TAGS,
        CHECK_NEW_TAG,
    )


def test_paragraphs_check_with_line_ending_normalisation() -> None:
    assert check_answer("A\r\n\r\nB", "A B", None, PLAIN) == (CHECK_PARAGRAPHS, CHECK_LINES)
    assert count_paragraphs("A\n \nB\n\nC") == 3
    assert count_paragraphs("A\r\rB") == 2


def test_lines_check() -> None:
    assert check_answer("A\nB", "A B", None, PLAIN) == (CHECK_LINES,)
    assert count_lines("A\n\n\nB") == 2
    assert count_lines("A\r\nB\rC") == 3


def test_tags_check() -> None:
    assert check_answer("<p>a</p><p>b</p>", "<p>a b</p>", None, HTML) == (CHECK_TAGS,)
    assert check_answer("<p>a</p>", "<p><b>a</b></p>", None, HTML) == ()
    assert check_answer("<P>a</P>", "<p>a</p>", None, HTML) == ()
    assert check_answer("a<br/>b", "a b", None, HTML) == (CHECK_TAGS,)
    assert check_answer("a<br/>b", "a<br>b", None, HTML) == ()
    assert check_answer('<p class="x">a</p>', "<p>a</p>", None, HTML) == ()


def test_new_tag_only_for_cut_units() -> None:
    assert check_answer("<b>x</b>", "<p><b>x</b></p>", None, HTML_CUT) == (CHECK_NEW_TAG,)
    assert check_answer("<b>x</b>", "<p><b>x</b></p>", None, HTML) == ()


def test_rules_scope() -> None:
    no_structure = CheckRules(structure=False, markup=False, cut=False, dense=False)
    assert check_answer("A\n\nB", "A B", None, no_structure) == ()
    assert check_answer("A\nB", "A B", None, no_structure) == ()
    no_markup = CheckRules(structure=False, markup=False, cut=True, dense=False)
    assert check_answer("<p>a</p><p>b</p>", "<p>a b</p>", None, no_markup) == ()
    assert check_answer("<b>x</b>", "<p><b>x</b></p>", None, no_markup) == ()


def _para(i: int, n: int = 40) -> str:
    return "<p>" + " ".join(f"word{i}x{j} alpha." for j in range(n)) + "</p>\n"


def test_answer_cut_off_before_a_stray_lt_fails() -> None:
    doc = (
        "".join(_para(i) for i in range(3))
        + "<p>if a <b then stop. And more words here.</p>\n"
        + "".join(_para(i) for i in range(3, 12))
    )
    unit = doc[:2000]
    answer = unit[: unit.index("<b then")]
    assert check_answer(unit, answer, "stop", HTML) == (CHECK_TAGS,)
    assert check_structure(unit, answer, HTML) == (CHECK_TAGS,)
    tail = "<p>if a <b then " + "word " * 100 + "</p>"
    assert check_answer(tail, "<p>wenn a</p>", "stop", HTML) == (CHECK_SHORT,)


def test_tags_check_sees_script_style_and_comment() -> None:
    src = (
        "<p>Hello world, this is text.</p><script>track();</script><style>p{x:1}</style>"
        "<!-- keep --><p>Bye now.</p>"
    )
    dropped = "<p>Hallo Welt, das ist Text.</p><p>Tschuess.</p>"
    assert check_answer(src, dropped, "stop", HTML) == (CHECK_TAGS,)
    assert check_structure(src, dropped, HTML) == (CHECK_TAGS,)
    kept = (
        "<p>Hallo Welt, das ist Text.</p><script>track();</script><style>p{x:1}</style>"
        "<!-- keep --><p>Tschuess.</p>"
    )
    assert check_answer(src, kept, "stop", HTML) == ()
    for lost in ("<script>track();</script>", "<style>p{x:1}</style>", "<!-- keep -->"):
        assert check_answer(src, kept.replace(lost, ""), "stop", HTML) == (CHECK_TAGS,)
    doctype = "<!DOCTYPE html><p>Hello there.</p>"
    assert check_answer(doctype, "<p>Hallo.</p>", "stop", HTML) == (CHECK_TAGS,)


def test_new_tag_ignores_opaque_pseudo_names() -> None:
    assert check_answer("<b>x</b>", "<b>y</b>", None, HTML_CUT) == ()
    assert check_answer("<b>x</b>", "<b>y</b><!-- note -->", None, HTML_CUT) == ()
    assert check_answer("<b>x</b>", "<i><b>y</b></i>", None, HTML_CUT) == (CHECK_NEW_TAG,)


def test_short_check_boundary_in_integer_arithmetic() -> None:
    for unit_alnum in range(200, 1200, 7):
        unit = "a" * unit_alnum
        need = -(-25 * unit_alnum // 100)  # the fewest letters that are not below 25 %
        assert check_answer(unit, "b" * need, None, PLAIN) == ()
        assert check_answer(unit, "b" * (need - 1), None, PLAIN) == (CHECK_SHORT,)
        need_dense = -(-8 * unit_alnum // 100)
        assert check_answer(unit, "b" * need_dense, None, DENSE) == ()
        assert check_answer(unit, "b" * (need_dense - 1), None, DENSE) == (CHECK_SHORT,)


def test_check_structure_subset() -> None:
    assert check_structure("Hello", "", PLAIN) == ()
    assert check_structure("a" * 1000, "b", PLAIN) == ()
    assert check_structure("A\n\nB", "A B", PLAIN) == (CHECK_PARAGRAPHS, CHECK_LINES)
    assert check_structure("<p>a</p><p>b</p>", "<p>a b</p>", HTML) == (CHECK_TAGS,)
    assert check_structure("<b>x</b>", "<p><b>x</b></p>", HTML_CUT) == ()


# --- K2: an answer may not add unterminated markup ------------------------------------------

_PARA = "<p>" + " ".join(["Alpha word"] * 30) + ".</p>"
_GAMMA = " ".join(["Gamma term"] * 30)


def test_answer_adding_an_unclosed_comment_fails_tags() -> None:
    answer = "<p>Gamma <!-- " + _GAMMA + ".</p>"
    assert CHECK_TAGS in check_answer(_PARA, answer, "stop", HTML_CUT)
    assert check_structure(_PARA, answer, HTML) == (CHECK_TAGS,)


def test_answer_adding_an_unclosed_script_fails_tags() -> None:
    answer = "<p>Gamma <script> " + _GAMMA + ".</p>"
    assert CHECK_TAGS in check_answer(_PARA, answer, "stop", HTML_CUT)


def test_answer_adding_an_unclosed_attribute_and_closing_tag_fails_tags_once() -> None:
    answer = '<p>Gamma <a title="x ' + _GAMMA + " </b .</p>"
    assert check_structure(_PARA, answer, HTML) == (CHECK_TAGS,)
    # A dropped tag and an added stray still give one tags entry.
    assert check_structure("<p>a</p><p>b</p>", "<p>a <!-- b</p>", HTML) == (CHECK_TAGS,)


def test_answer_keeping_or_dropping_the_units_own_stray_passes() -> None:
    assert check_answer("<p>if a <b then c</p>", "<p>si a <b alors c</p>", "stop", HTML_CUT) == ()
    assert check_answer("<p>x <y and <!-- z</p>", "<p>x and z</p>", "stop", HTML_CUT) == ()


def test_stray_markup_ignores_a_less_than_that_opens_nothing() -> None:
    assert check_answer("<p>a b</p>", "<p>a < b <3 <= 2 < /x</p>", "stop", HTML_CUT) == ()


def test_stray_markup_is_not_checked_without_markup_rules() -> None:
    assert check_structure("a b", "a <!-- b", PLAIN) == ()


# --- the hidden-text guard: html rules (G1 opaque spans, G3 a trailing "<", G2 the join) ------

#: A unit of an html request cut as text (no markup rules), and the same with a cut.
PLAIN_HTML = CheckRules(structure=True, markup=False, cut=False, dense=False, html=True)
PLAIN_HTML_CUT = CheckRules(structure=True, markup=False, cut=True, dense=False, html=True)
HTML_CUT_HTML = CheckRules(structure=False, markup=True, cut=True, dense=False, html=True)


def test_check_rules_html_defaults_to_false() -> None:
    assert PLAIN.html is False
    assert CheckRules(True, False, False, False) == PLAIN


def test_answer_ending_in_a_lone_less_than_fails_tags_with_html() -> None:
    assert check_answer("a b", "a <", "stop", PLAIN_HTML_CUT) == (CHECK_TAGS,)
    assert check_answer("a b", "a <\n", "stop", PLAIN_HTML_CUT) == (CHECK_TAGS,)
    assert check_answer("a b", "a < b", "stop", PLAIN_HTML_CUT) == ()
    assert check_answer("a <", "x <", "stop", PLAIN_HTML_CUT) == ()
    assert check_answer("a <", "x <", "stop", PLAIN_HTML) == ()
    for rules in (PLAIN, HTML_CUT):
        assert check_answer("a b", "a <", "stop", rules) == ()
        assert check_answer("a b", "a <\n", "stop", rules) == ()
        assert check_answer("a b", "a < b", "stop", rules) == ()
        assert check_answer("a <", "x <", "stop", rules) == ()


def test_trailing_less_than_is_reported_once_and_before_new_tag() -> None:
    # The answer adds an <i> (new_tag) and ends in "<" (tags).
    answer = "<b>a</b><i>x</i> <"
    assert check_answer("<b>a</b> b", answer, "stop", HTML_CUT_HTML) == (CHECK_TAGS, CHECK_NEW_TAG)
    # Already failing tags (a dropped <b>): still one entry.
    assert check_answer("<b>a</b> b", "a <", "stop", HTML_CUT_HTML) == (CHECK_TAGS,)


def test_join_guard_does_not_hold_a_trailing_less_than() -> None:
    assert check_structure("a b ;", "A <", PLAIN_HTML) == ()


_SRC = "Hello world. <!-- note -->"
_SCRIPT = "Hello world <script>x()</script>"
_DOCTYPE = "<!DOCTYPE html><p>a</p>"


@pytest.mark.parametrize(
    ("source", "answer", "kept"),
    [
        # The engine may rewrite the inside of a span: a string in a script, a comment's text.
        ('Hi <script>var t="Hello";</script>', 'Tere <script>var t="Tere";</script>', True),
        ("Hi <!-- checked daily -->", "Tere <!-- iga paev -->", True),
        ("<style>p { color: red }</style> a", "<style>p { color: blue }</style> A", True),
        ("a <![CDATA[ x ]]>", "A <![CDATA[ X ]]>", True),
        (
            "<script>a('x')</script> b <script>c('y')</script>",
            "<script>a('X')</script> B <script>c('Y')</script>",
            True,
        ),
        # Exact copies, and no opaque span on either side.
        (_SRC, "Tere maailm. <!-- note -->", True),
        (_DOCTYPE, "<!DOCTYPE html><p>A</p>", True),
        ("a <?x y ?>", "A <?x y ?>", True),
        ("Hello world.", "Tere maailm.", True),
        # A span that swallows another opener of its kind (shape c).
        (_SRC, "<!-- Tere maailm. <!-- note -->", False),
        (_SCRIPT, "<script> Tere maailm <script>x()</script>", False),
        (_SCRIPT, "<SCRIPT> Tere <Script>x()</script>", False),
        ("a <style>p{}</style>", "<style> A <style>p{}</style>", False),
        ("a <![CDATA[ x ]]>", "<![CDATA[ A <![CDATA[ x ]]>", False),
        # Added, dropped, or replaced by another kind.
        (_SRC, "Tere maailm. <!-- note --> <!-- extra -->", False),
        (_SRC, "Tere maailm.", False),
        ("a <!-- c -->", "a <script>c</script>", False),
        ("Hello <script>x()</script>", "Tere <script>x()</script><script>y()</script>", False),
        ("Hello <script>x()</script>", "Tere <script>z()</script><script>y()</script>", False),
        # Kinds that must be exact copies.
        (_DOCTYPE, "<!DOCTYPE html5><p>A</p>", False),
        ("a <?x y ?>", "A <?x z ?>", False),
        ("a <!x y> b", "A <!x z> B", False),
    ],
)
def test_opaque_kept(source: str, answer: str, kept: bool) -> None:
    assert opaque_kept(source, answer) is kept
    assert check_structure(source, answer, PLAIN_HTML) == (() if kept else (CHECK_TAGS,))
    assert check_structure(source, answer, PLAIN) == ()


def test_html_rules_in_check_structure() -> None:
    # Shape (c): opening counts are unchanged and nothing is stray, but the result is one
    # comment, so the translated text is hidden.
    swallowed = "<!-- Tere maailm. <!-- note -->"
    assert check_structure(_SRC, swallowed, PLAIN_HTML) == (CHECK_TAGS,)
    assert CHECK_TAGS in check_answer(_SRC, swallowed, "stop", PLAIN_HTML)
    # An unterminated "<!--" the source does not hold is stray markup.
    assert check_structure("Hello world.", "<!-- Tere maailm.", PLAIN_HTML) == (CHECK_TAGS,)
    # A translated comment passes.
    assert check_structure(_SRC, "Tere maailm. <!-- markus -->", PLAIN_HTML) == ()
    for answer in (swallowed, "Tere maailm. <!-- markus -->"):
        assert check_structure(_SRC, answer, PLAIN) == ()
    assert check_structure("Hello world.", "<!-- Tere maailm.", PLAIN) == ()


def test_html_rules_report_tags_once_with_markup() -> None:
    # A dropped <p>, a stray "<!--" and an added comment: one tags entry.
    source = "<p>a</p><p>b</p> <!-- c -->"
    answer = "<p>a <!-- b</p> <!-- c --> <!-- d -->"
    assert check_structure(source, answer, HTML_CUT_HTML) == (CHECK_TAGS,)


def test_html_rules_let_a_script_be_rewritten_through_check_answer() -> None:
    source = 'Hi <script>var t="Hello";</script>'
    answer = 'Tere <script>var t="Tere";</script>'
    assert check_answer(source, answer, "stop", PLAIN_HTML) == ()


def test_html_empty_and_short_count_visible_text_only() -> None:
    # G4: text the answer moved into a comment counts as missing.
    words = " ".join(["abcd"] * 75)  # 300 letters
    unit = words + " <!-- note -->"
    ten_outside = "abcdefghij <!-- " + words + " -->"
    none_outside = "<!-- " + words + " -->"
    assert opaque_kept(unit, ten_outside) and opaque_kept(unit, none_outside)
    assert check_answer(unit, ten_outside, "stop", PLAIN_HTML) == (CHECK_SHORT,)
    assert check_answer(unit, none_outside, "stop", PLAIN_HTML) == (CHECK_EMPTY, CHECK_SHORT)
    for answer in (ten_outside, none_outside):
        assert check_answer(unit, answer, "stop", PLAIN) == ()


def test_hidden_at_join() -> None:
    assert hidden_at_join(["5 <", "zehn und 20> 15"], "5 <zehn und 20> 15") is True
    assert hidden_at_join(["a &am", "p; b"], "a &amp; b") is False
    assert hidden_at_join(["a b", " c"], "a b c") is False
    assert hidden_at_join([], "") is False
    assert hidden_at_join(["x <!", "-- y", " <!-- z -->"], "x <!-- y <!-- z -->") is True
