"""Answer checks: cut, empty, short, fence, paragraphs, lines, tags, new tag, and the join check."""

import pytest
from ltbridge.core import html_tree
from ltbridge.core.checks import (
    CHECK_CUT,
    CHECK_EMPTY,
    CHECK_FENCE,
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
)

PLAIN = CheckRules(structure=True, markup=False, cut=False)
HTML = CheckRules(structure=False, markup=True, cut=False)
HTML_CUT = CheckRules(structure=False, markup=True, cut=True)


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


@pytest.mark.parametrize(
    ("source", "answer", "short"),
    [
        ("a" * 1320, "水" * 420, False),
        ("a" * 1320, "水" * 110, False),  # 330 is one quarter of 1,320
        ("a" * 1320, "水" * 109, True),
        ("a" * 1320, "水" * 60, True),
        ("a" * 1320, "み" * 165, False),
        ("a" * 1320, "ミ" * 164, True),
        ("a" * 1320, "물" * 165, False),
        ("a" * 1320, "물" * 164, True),
        ("a" * 1320, "ก" * 330, False),  # Thai has no word spaces, but it is no dense script
        ("a" * 1320, "ก" * 329, True),
        ("물" * 500, "a" * 1100, False),
        ("물" * 500, "a" * 249, True),
        ("水" * 400, "a" * 300, False),
        ("水" * 400, "a" * 299, True),
        ("水" * 400, "물" * 150, False),
        ("水" * 400, "み" * 149, True),
        ("水ab" * 100, "ñ" * 125, False),  # a mixed source: 300 and 200
        ("水ab" * 100, "ñ" * 124, True),
    ],
)
def test_short_check_measures_the_text_of_each_script(
    source: str, answer: str, short: bool
) -> None:
    """One quarter of the text amount of the source, for each language pair.

    MUTATION: the letters of the answer are counted one by one -> observed red."""
    assert check_answer(source, answer, None, PLAIN) == ((CHECK_SHORT,) if short else ())


def test_short_check_counts_the_vowel_signs() -> None:
    word = "\u0915\u093f\u0924\u093e\u092c"  # Hindi: three letters and two vowel signs
    assert check_answer("a" * 400, " ".join([word] * 20), None, PLAIN) == ()
    assert check_answer("a" * 400, " ".join([word] * 19), None, PLAIN) == (CHECK_SHORT,)


@pytest.mark.parametrize(
    ("source", "short"),
    [
        ("水" * 66, False),  # 198
        ("水" * 67, True),  # 201
        ("물" * 99, False),
        ("물" * 100, True),
        ("水" * 66 + "。", False),  # 199: a mark counts one, as in len()
        ("水" * 66 + "。。", True),
        ("ก" * 199, False),
        ("ก" * 200, True),
    ],
)
def test_short_check_starts_at_200_by_the_same_measure(source: str, short: bool) -> None:
    """MUTATION: the limit reads ``len(unit)`` -> observed red."""
    assert check_answer(source, "b", None, PLAIN) == ((CHECK_SHORT,) if short else ())


def test_short_check_and_white_space() -> None:
    # White space counts for the limit of 200, but it is no text of the answer.
    source = "a " * 100
    assert len(source) == 200
    assert check_answer(source, "b" * 25, None, PLAIN) == ()
    assert check_answer(source, "b" * 24 + " " * 500, None, PLAIN) == (CHECK_SHORT,)
    assert check_answer(source[:-1], "b", None, PLAIN) == ()


def test_empty_check_needs_a_letter_or_a_digit() -> None:
    # A combining mark alone has a text amount, but it is no answer.
    assert check_answer("Hello", "\u0301", None, PLAIN) == (CHECK_EMPTY,)
    assert check_answer("Hello", "。", None, PLAIN) == (CHECK_EMPTY,)
    assert check_answer("Hello", "水", None, PLAIN) == ()


def test_short_check_html_counts_without_tags() -> None:
    unit = "<p>" + "a" * 300 + "</p>"
    assert check_answer(unit, "<p>" + "b" * 80 + "</p>", None, HTML) == ()
    assert check_answer(unit, "<p>" + "b" * 70 + "</p>", None, HTML) == (CHECK_SHORT,)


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


_FENCE = "`" * 3


@pytest.mark.parametrize("rules", [PLAIN, HTML, HTML_CUT])
@pytest.mark.parametrize(
    "answer", [f"Hallo\n{_FENCE}", f"{_FENCE}\nHallo", f"a {_FENCE} b", f"Hallo{_FENCE}`"]
)
def test_fence_check(answer: str, rules: CheckRules) -> None:
    """The answer has a code fence and the unit has none.

    MUTATION: the test of the answer removed -> observed red."""
    assert check_answer("Hello", answer, None, rules) == (CHECK_FENCE,)


def test_fence_check_passes_the_fences_of_a_unit_that_has_one() -> None:
    """MUTATION: the test of the unit removed -> observed red."""
    unit = f"{_FENCE}\nstart\n{_FENCE}"
    assert check_answer(unit, unit, None, PLAIN) == ()
    assert check_answer(f"Hello {_FENCE}", f"{_FENCE}\nHallo\n{_FENCE}", None, PLAIN) == ()
    assert check_answer(unit, "a\nb\nc", None, PLAIN) == ()  # a dropped fence is not seen
    assert check_answer("Hello", "`Hallo` ``x``", None, PLAIN) == ()


def test_fence_check_comes_after_short_and_before_paragraphs() -> None:
    unit = "\n\n".join(["Para " + "a" * 120] * 2)
    assert check_answer(unit, _FENCE, "length", PLAIN) == (
        CHECK_CUT,
        CHECK_EMPTY,
        CHECK_SHORT,
        CHECK_FENCE,
        CHECK_PARAGRAPHS,
        CHECK_LINES,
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
    """MUTATION: proof C off (tags = False in place of the protected_attrs compare) ->
    observed red."""
    assert check_answer("<p>a</p><p>b</p>", "<p>a b</p>", None, HTML) == (CHECK_TAGS,)
    assert check_answer("<p>a</p>", "<p><b>a</b></p>", None, HTML) == ()
    assert check_answer("<P>a</P>", "<p>a</p>", None, HTML) == ()
    assert check_answer("a<br/>b", "a b", None, HTML) == (CHECK_TAGS,)
    assert check_answer("a<br/>b", "a<br>b", None, HTML) == ()
    # A dropped class is a changed protected attribute (proof C): html rules only.
    assert check_answer('<p class="x">a</p>', "<p>a</p>", None, HTML_HTML) == (CHECK_TAGS,)
    assert check_answer('<p class="x">a</p>', "<p>a</p>", None, HTML) == ()


def test_new_tag_only_for_cut_units() -> None:
    assert check_answer("<b>x</b>", "<p><b>x</b></p>", None, HTML_CUT) == (CHECK_NEW_TAG,)
    assert check_answer("<b>x</b>", "<p><b>x</b></p>", None, HTML) == ()


def test_rules_scope() -> None:
    no_structure = CheckRules(structure=False, markup=False, cut=False)
    assert check_answer("A\n\nB", "A B", None, no_structure) == ()
    assert check_answer("A\nB", "A B", None, no_structure) == ()
    no_markup = CheckRules(structure=False, markup=False, cut=True)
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
        need_han = -(-25 * unit_alnum // 300)  # one Han character counts three
        assert check_answer(unit, "水" * need_han, None, PLAIN) == ()
        assert check_answer(unit, "水" * (need_han - 1), None, PLAIN) == (CHECK_SHORT,)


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


# --- the hidden-text guard: html rules (R-A swallow markers, G4 visible text, G2 the join) ----

#: A unit of an html request cut as text (no markup rules), the same with a cut, and a unit of
#: an html request read with markup rules.
PLAIN_HTML = CheckRules(structure=True, markup=False, cut=False, html=True)
PLAIN_HTML_CUT = CheckRules(structure=True, markup=False, cut=True, html=True)
HTML_HTML = CheckRules(structure=False, markup=True, cut=False, html=True)
HTML_CUT_HTML = CheckRules(structure=False, markup=True, cut=True, html=True)


def test_check_rules_html_defaults_to_false() -> None:
    assert PLAIN.html is False
    assert CheckRules(True, False, False, False) == PLAIN


_NOTE_SRC = "Hello world. <!-- note -->"
_TWO_COMMENTS = "A. <!-- c1 --> B words. <!-- c2 --> C."

#: (source, answer): the answer adds or drops a marker after which a browser hides text.
_STOPPED = [
    pytest.param(_NOTE_SRC, "<!-- Tere maailm. <!-- note -->", id="c-comment-swallows-text"),
    pytest.param(_TWO_COMMENTS, "A. <!-- c1 B words. <!-- c2 --> C.", id="dropped-closer"),
    pytest.param(_NOTE_SRC, "Tere maailm. <!-- note --> <!-- extra -->", id="added-comment"),
    pytest.param(_NOTE_SRC, "Tere maailm.", id="dropped-comment"),
    pytest.param("a <!-- c -->", "a <script>c</script>", id="comment-to-script"),
    pytest.param("Hello world.", "Tere </ maailm.", id="bogus-comment-space"),
    pytest.param("Hello world.", "Привет </мир.", id="bogus-comment-cyrillic"),
    pytest.param("Hello world.", "Tere maailm. </", id="bogus-comment-at-end"),
    pytest.param("Hello world.", "Tere <script/> maailm.", id="self-closed-script"),
    pytest.param("Hello world.", "Tere <STYLE/> maailm.", id="self-closed-style"),
    pytest.param("Hello world.", "Tere <noembed>maailm.", id="noembed"),
    pytest.param("Hello world.", "Tere <template>maailm.</template>", id="template"),
    pytest.param("Hello world.", "Tere <textarea>maailm.</textarea>", id="textarea"),
    pytest.param("Hello world.", "Tere <title>maailm.</title>", id="title"),
    pytest.param("Hello world.", "<!-- Tere maailm.", id="unterminated-comment-first"),
    pytest.param("Hello world.", "<script> Tere maailm.", id="unterminated-script-first"),
    pytest.param("Hi <!x y> there", "Tere <!x y> <!x z> seal", id="added-declaration"),
    pytest.param("Hi there", "Tere <?x y ?> seal", id="added-processing-instruction"),
    pytest.param("Hi <script>x()</script>", "Tere <script>x() seal", id="dropped-script-end-tag"),
]


@pytest.mark.parametrize(("source", "answer"), _STOPPED)
def test_html_answer_adding_or_dropping_a_swallow_marker_fails_tags(
    source: str, answer: str
) -> None:
    assert check_structure(source, answer, PLAIN_HTML) == (CHECK_TAGS,)
    assert CHECK_TAGS in check_answer(source, answer, "stop", PLAIN_HTML)
    assert CHECK_TAGS in check_answer(source, answer, "stop", PLAIN_HTML_CUT)
    # Not an html request: no marker rule.
    assert check_structure(source, answer, PLAIN) == ()
    assert CHECK_TAGS not in check_answer(source, answer, "stop", PLAIN)


def test_swallow_markers_decide_where_nothing_else_fires() -> None:
    # Each of these is text to the tokenizer, or keeps every count the other rules read: only
    # the marker counts (R-A) tell them apart from the source.
    for answer in ("Tere </ maailm.", "Tere <script/> maailm.", "Tere <noembed>maailm."):
        assert check_structure("Hello world.", answer, PLAIN_HTML) == (CHECK_TAGS,)
    swallowed = "<!-- Tere maailm. <!-- note -->"
    assert check_structure(_NOTE_SRC, swallowed, PLAIN_HTML) == (CHECK_TAGS,)


#: (source, answer): honest answers that keep every marker of their source.
_HONEST = [
    pytest.param(
        "Hello world. <!-- checked daily -->", "Tere maailm. <!-- iga paev -->", id="comment"
    ),
    pytest.param(
        'Hi <script>var t="Hello";</script>', 'Tere <script>var t="Tere";</script>', id="script"
    ),
    pytest.param(
        "<style>p { color: red }</style> a", "<style>p { color: blue }</style> A", id="style"
    ),
    pytest.param(
        "Sale today.\n<!--\n<div>Sale</div>\n<!-- end -->",
        "Myyk tana.\n<!--\n<div>Myyk</div>\n<!-- end -->",
        id="commented-out-block-with-inner-comment",
    ),
    pytest.param(
        "Hi <script>document.write('<script src=a.js><\\/script>'); var t=\"Hello\";</script>",
        "Tere <script>document.write('<script src=a.js><\\/script>'); var t=\"Tere\";</script>",
        id="script-loader",
    ),
    pytest.param("<!DOCTYPE html><p>Hello</p>", "<!doctype html><p>Tere</p>", id="doctype-case"),
    pytest.param("< Back", "Tagasi <", id="back-link-rtl"),
    pytest.param("a b ;", "A <", id="answer-ends-in-less-than"),
    pytest.param("5 < 10 and 20 > 15", "5 < 10 ja 20 > 15", id="comparison"),
    pytest.param("I <3 you", "Ma <3 sind", id="heart"),
    pytest.param("x<y", "x<y", id="x-less-than-y"),
    pytest.param("Hello world.", "Tere maailm.", id="no-markup"),
]


@pytest.mark.parametrize(("source", "answer"), _HONEST)
def test_honest_html_answer_passes(source: str, answer: str) -> None:
    for rules in (PLAIN_HTML, PLAIN_HTML_CUT, HTML_HTML):
        assert check_structure(source, answer, rules) == ()
        assert check_answer(source, answer, "stop", rules) == ()


def test_back_to_top_entity_answered_with_a_less_than_the_stray_rule_decides() -> None:
    # The unit's "&lt;" comes back as a literal "<": no marker on either side (R-A passes),
    # and a "<" at the very end opens nothing, so the stray rule passes too.
    unit = "Back to top &lt;"
    assert check_answer(unit, "BACK TO TOP <", "stop", PLAIN_HTML_CUT) == ()
    assert check_structure(unit, "BACK TO TOP <", PLAIN_HTML) == ()
    # A "<" that opens an unterminated tag passes R-A too; the stray rule fails it (a browser
    # drops a tag the end of the document cuts off, and the text in it).
    assert check_structure(unit, "BACK TO TOP <b", PLAIN_HTML) == (CHECK_TAGS,)
    assert check_answer(unit, "BACK TO TOP <b", "stop", PLAIN_HTML_CUT) == (CHECK_TAGS,)
    assert check_structure(unit, "BACK TO TOP <b", PLAIN) == ()


def test_html_rules_report_tags_once_with_markup() -> None:
    # A dropped <p>, a stray "<!--" and an added comment: one tags entry.
    source = "<p>a</p><p>b</p> <!-- c -->"
    answer = "<p>a <!-- b</p> <!-- c --> <!-- d -->"
    assert check_structure(source, answer, HTML_CUT_HTML) == (CHECK_TAGS,)
    # A marker failure alone is reported before new_tag, once.
    assert check_answer("<b>a</b> b", "<b>a</b><i>x</i> </ y", "stop", HTML_CUT_HTML) == (
        CHECK_TAGS,
        CHECK_NEW_TAG,
    )


def test_html_empty_and_short_count_visible_text_only() -> None:
    # G4: text the answer moved into a comment counts as missing.
    words = " ".join(["abcd"] * 75)  # 300 letters
    unit = words + " <!-- note -->"
    ten_outside = "abcdefghij <!-- " + words + " -->"
    none_outside = "<!-- " + words + " -->"
    # Same markers as the unit: only the empty and short checks can fail these.
    assert check_structure(unit, ten_outside, PLAIN_HTML) == ()
    assert check_structure(unit, none_outside, PLAIN_HTML) == ()
    assert check_answer(unit, ten_outside, "stop", PLAIN_HTML) == (CHECK_SHORT,)
    assert check_answer(unit, none_outside, "stop", PLAIN_HTML) == (CHECK_EMPTY, CHECK_SHORT)
    for answer in (ten_outside, none_outside):
        assert check_answer(unit, answer, "stop", PLAIN) == ()


@pytest.mark.parametrize(
    ("unit", "answer"),
    [
        (
            "Hello there. <!-- " + "abcdefghij" * 25 + " -->",
            "Tere seal. <!-- " + "abcdefghij" * 25 + " -->",
        ),
        (
            "Hello there. <script>var s = '" + "abcdefghij" * 25 + "';</script>",
            "Tere seal. <script>var s = '" + "abcdefghij" * 25 + "';</script>",
        ),
    ],
    ids=["comment", "script"],
)
def test_html_short_denominator_counts_visible_text_only(unit: str, answer: str) -> None:
    # G4 denominator: a long comment or script and a short visible text, fully translated.
    # Counting the letters in the markup would make the translated text look 25 times short.
    assert len(unit) >= 250
    assert check_answer(unit, answer, "stop", PLAIN_HTML) == ()
    assert check_answer(unit, answer, "stop", PLAIN_HTML_CUT) == ()


def test_html_empty_check_reads_the_units_visible_text() -> None:
    # G4, unit side: a unit that is markup only shows no text, so an answer that is markup only
    # is not empty. Read raw, the unit's "note" would be letters that did not come back.
    unit = "<!-- note -->"
    answer = "<!-- märkus -->"
    assert check_answer(unit, answer, "stop", PLAIN_HTML) == ()
    assert check_answer(unit, answer, "stop", PLAIN_HTML_CUT) == ()
    assert check_answer(unit, answer, "stop", PLAIN) == ()


# --- rule T: an html answer keeps every start tag and end tag count (tag_counts) -------------

_REST = " Rest of the page."
_REST_DE = " Rest der Seite."
_DETAILS = "<details><summary>More</summary>Hidden part.</details> Rest."

#: (source, answer): the answer adds or drops a start tag, drops or renames an end tag, or adds
#: a bogus comment; rule T (or the marker rule) stops it.
_TAG_STOPPED = [
    pytest.param(
        "<details><summary>More</summary>Hidden part.</details>" + _REST,
        "<details><summary>Mehr</summary>Versteckt." + _REST_DE,
        id="dropped-details-end",
    ),
    pytest.param(
        "<svg><text>Logo</text></svg>" + _REST,
        "<svg><text>Logo</text>" + _REST_DE,
        id="dropped-svg-end",
    ),
    pytest.param(
        "<select><option>One</option></select>" + _REST,
        "<select><option>Eins</option>" + _REST_DE,
        id="dropped-select-end",
    ),
    pytest.param(
        "<p>First part.</p><p>Second part.</p>",
        "<p>Erster Teil.<p>Zweiter Teil.</p>",
        id="dropped-p-end",
    ),
    *(
        pytest.param("Hello world." + _REST, f"Hallo Welt. <{name}>" + _REST_DE, id=f"added-{name}")
        for name in ("details", "dialog", "svg", "select", "datalist")
    ),
    pytest.param(
        "<p>Hello world.</p><p>Rest.</p>",
        "<p>Hallo Welt.</p><details><p>Rest.</p>",
        id="added-details-tagged-source",
    ),
    pytest.param(
        "<noscript>Enable scripts.</noscript>" + _REST,
        "<noscript>Skripte an.</noscript->" + _REST_DE,
        id="noscript-end-with-dash",
    ),
    pytest.param("5 < 10 and 20 > 15", "5 <zehn und 20> 15", id="comparison-made-a-tag"),
    pytest.param("<p><b>Red</b> car</p>", "<p><b>Rot</i> Auto</p>", id="end-tag-renamed"),
    pytest.param("<b>x</b>", "<b>x</i>", id="end-tag-renamed-bare"),
    # By browser name: the name ends at whitespace, "/" or ">" only, so these close nothing.
    *(
        pytest.param(
            _DETAILS,
            f"<details><summary>Mehr</summary>Versteckt.{end} Rest.",
            id=f"details-end-{label}",
        )
        for end, label in (
            ("</details_>", "underscore"),
            ("</details.x>", "dot"),
            ("</details\x0b>", "vertical-tab"),
        )
    ),
    pytest.param("<p>Text</p> more", "<p>Text</p\xa0> more", id="p-end-no-break-space"),
    pytest.param(
        "<p>Name <title_>x</title_> and the rest.</p>",
        "<p>Nimi <title>x</title_> ja ülejäänud.</p>",
        id="title-underscore-made-a-real-title",
    ),
    # A bogus comment added, and a real end tag turned into one.
    pytest.param("<p>Hello world.</p>", "<p>Tere </ secret> maailm.</p>", id="added-bogus-comment"),
    pytest.param("<p><b>Red</b> car</p>", "<p><b>Rot</ b> Auto</p>", id="end-tag-made-bogus"),
]


@pytest.mark.parametrize(("source", "answer"), _TAG_STOPPED)
def test_html_answer_adding_or_dropping_a_tag_fails_tags(source: str, answer: str) -> None:
    rule_sets = [PLAIN_HTML, PLAIN_HTML_CUT]
    if html_tree.has_tags(source) or html_tree.has_tags(answer):
        rule_sets.append(HTML_HTML)
    for rules in rule_sets:
        assert check_structure(source, answer, rules) == (CHECK_TAGS,)
        # Rule T is the same at the join: a dropped end tag is stopped there.
        assert check_structure(source, answer, rules, joined=True) == (CHECK_TAGS,)
        assert CHECK_TAGS in check_answer(source, answer, "stop", rules)
    # Not an html request: no tag-count rule.
    for rules in (PLAIN, HTML):
        assert check_structure(source, answer, rules) == ()
        assert check_answer(source, answer, "stop", rules) == ()


def test_title_end_tag_with_a_trailing_underscore_is_stopped_by_the_marker_rule() -> None:
    # A browser does not close the title on "</title_>": the listed closer "</title" needs
    # whitespace, "/" or ">" after its name, so the answer drops the source's "</title" marker.
    # Rule T sees it too: by browser name the answer's end tag is "title_", not "title".
    source = "<title>Home page</title>" + _REST
    answer = "<title>Kodu leht</title_>" + _REST_DE
    assert html_tree.tag_counts(answer) != html_tree.tag_counts(source)
    assert html_tree.swallow_counts(answer) != html_tree.swallow_counts(source)
    for rules in (PLAIN_HTML, PLAIN_HTML_CUT, HTML_HTML):
        assert check_structure(source, answer, rules) == (CHECK_TAGS,)
        assert check_structure(source, answer, rules, joined=True) == (CHECK_TAGS,)
    for rules in (PLAIN, HTML):
        assert check_structure(source, answer, rules) == ()


#: (source, answer): honest answers that keep every start and end tag that can hide text.
_TAG_HONEST = [
    pytest.param("<p>Hello world and more.</p>", "<p>Hallo<br> Welt und mehr.</p>", id="added-br"),
    pytest.param(
        "<b>Red</b> <i>car</i>", "<i>Машина</i> <b>красная</b>", id="inline-tags-reordered"
    ),
    # An added end tag can only close an element early: optional closers, an expanded
    # self-closed foreign element.
    pytest.param(
        "<ul><li>One<li>Two</ul>", "<ul><li>Üks</li><li>Kaks</li></ul>", id="added-li-closers"
    ),
    pytest.param("<p>One<p>Two", "<p>Üks</p><p>Kaks</p>", id="added-p-closers"),
    pytest.param(
        "<svg><path/></svg> text", "<svg><path></path></svg> tekst", id="path-self-closed-expanded"
    ),
    # "</" and a letter with no ">" after it is text, whatever the letter: "</or" and "</или"
    # hide the same text in a browser, so the marker key "</" counts one on each side.
    pytest.param(
        "Choose red and</or blue.",
        "Выберите красный и</или синий.",
        id="and-or-ascii-to-cyrillic",
    ),
]


@pytest.mark.parametrize(("source", "answer"), _TAG_HONEST)
def test_honest_html_answer_keeping_its_tags_passes(source: str, answer: str) -> None:
    for rules in (PLAIN_HTML, PLAIN_HTML_CUT, HTML_HTML):
        assert check_structure(source, answer, rules) == ()
        assert check_structure(source, answer, rules, joined=True) == ()
        assert check_answer(source, answer, "stop", rules) == ()


def test_and_or_from_ascii_to_cyrillic_keeps_the_marker_count() -> None:
    # Was a failing row in pass 3b ("</" counted "</и" only). The key "</" now counts a "</" in a
    # text token: "</or blue." has no ">", so it is text, as "</или" is. One on each side.
    source = "Choose red and</or blue."
    answer = "Выберите красный и</или синий."
    assert html_tree.swallow_counts(source) == {"</": 1}
    assert html_tree.swallow_counts(answer) == {"</": 1}
    for rules in (PLAIN_HTML, PLAIN_HTML_CUT, HTML_HTML):
        assert check_structure(source, answer, rules) == ()
        assert check_structure(source, answer, rules, joined=True) == ()


def test_and_or_from_cyrillic_to_ascii_fails_the_stray_rule() -> None:
    # The reverse direction: "</и" opens a bogus comment, "</or blue." is unterminated markup.
    # The stray rule fails it (accepted; the stray rule is unchanged). The marker counts are
    # equal: both "</" are in text tokens.
    source = "Выберите красный и</или синий."
    answer = "Choose red and</or blue."
    assert html_tree.swallow_counts(answer) == html_tree.swallow_counts(source) == {"</": 1}
    assert check_structure(source, answer, PLAIN_HTML) == (CHECK_TAGS,)


def test_dropped_br_passes_without_markup_rules() -> None:
    # A void element holds no content: rule T does not count it. With markup rules the
    # opening-tag count still fails a dropped one.
    source = "<p>Hello<br>world.</p>"
    answer = "<p>Hallo Welt.</p>"
    for rules in (PLAIN_HTML, PLAIN_HTML_CUT):
        assert check_structure(source, answer, rules) == ()
        assert check_answer(source, answer, "stop", rules) == ()
    assert check_structure(source, answer, HTML_HTML) == (CHECK_TAGS,)


# --- proof C: an html answer keeps each start tag of its source with its attributes ---------

#: A piece of an html request that holds a tag, cut as text (no markup rules).
TEXT_HTML = CheckRules(structure=False, markup=False, cut=False, html=True)

#: (source, answer): the answer changes, drops, adds or moves a protected attribute, or
#: changes a start tag in another way that a browser reads.
_ATTR_STOPPED = [
    pytest.param('<a href="/a">Open</a> it.', '<a href="/b">Avä</a> së.', id="changed-href"),
    pytest.param(
        '<p class="note">Read this.</p>', '<p class="märkus">Lugë sëda.</p>', id="changed-class"
    ),
    pytest.param('<p id="top">Read this.</p>', "<p>Lugë sëda.</p>", id="dropped-id"),
    pytest.param(
        '<a href="/a">Open</a> it.',
        '<a href="/a" onclick="go()">Avä</a> së.',
        id="added-onclick",
    ),
    pytest.param(
        '<p>Read this.</p><script src="/a.js"></script>',
        '<p>Lugë sëda.</p><script src="/b.js"></script>',
        id="changed-script-src",
    ),
    pytest.param(
        '<span data-title="Hint">Word</span> here.',
        '<span data-title="Vihje">Sõna</span> siin.',
        id="translated-data-title",
    ),
    # Tags F1: an attribute moves to a sibling tag of the same name.
    pytest.param(
        '<a href="1" id="a">x y</a><a href="2" id="b">x y</a>',
        '<a href="2" id="a">x y</a><a href="1" id="b">x y</a>',
        id="F1-values-change-places",
    ),
    pytest.param(
        '<li><a href="/shoes" class="nav">Shoes</a></li>'
        '<li><a href="/delete" class="nav" onclick="return ask()">Delete</a></li>',
        '<li><a href="/shoes" class="nav" onclick="return ask()">Kingad</a></li>'
        '<li><a href="/delete" class="nav">Kustuta</a></li>',
        id="F1-handler-moves-to-a-sibling",
    ),
    pytest.param(
        '<p>A <input type="checkbox" name="news" checked> B <input type="checkbox" name="ads"></p>',
        '<p>A <input type="checkbox" name="news"> B <input type="checkbox" name="ads" checked></p>',
        id="F1-checked-moves",
    ),
    pytest.param(
        '<a href="/good" href="/evil">x y</a>',
        '<a href="/evil" href="/good">x y</a>',
        id="F1-two-copies-change-order",
    ),
    # Tags F2: the answer changes the value that a browser reads.
    pytest.param(
        '<a href="?a&amp;b">x</a>', '<a href="?a&ampb">x</a>', id="F2-amp-without-semicolon"
    ),
    pytest.param(
        '<a href="?a&region">x</a>', '<a href="?a®ion">x</a>', id="F2-legacy-name-decoded"
    ),
    # Tags F3: a script or style start tag gets another name for a browser.
    pytest.param(
        "<p>Read this.</p><script>a()</script>",
        "<p>Lugë sëda.</p><script_>a()</script>",
        id="F3-script-renamed",
    ),
    pytest.param(
        "<p>Read this.</p><style>p{}</style>",
        "<p>Lugë sëda.</p><style >p{}</style>",
        id="F3-style-renamed",
    ),
    # Tags F4: a text attribute is dropped or emptied.
    pytest.param(
        '<p><img src="a" alt="Red bike">x</p>', '<p><img src="a">x</p>', id="F4-dropped-alt"
    ),
    pytest.param(
        '<p><img src="a" alt="Red bike">x</p>',
        '<p><img src="a" alt="">x</p>',
        id="F4-emptied-alt",
    ),
]


@pytest.mark.parametrize(("source", "answer"), _ATTR_STOPPED)
def test_html_answer_changing_a_protected_attribute_fails_tags(source: str, answer: str) -> None:
    """Proof C: a changed, dropped, added or moved protected attribute, a renamed script or
    style start tag and a dropped or emptied text attribute fail the tags check.

    MUTATION: proof C off (tags = False in place of the protected_attrs compare) -> observed
    red (all rows).
    MUTATION: protected_attrs counts (tag name, attribute name, value) over all tags together
    (the rule of 7f785b7) -> observed red (rows F1, F2, F3, F4).
    MUTATION: attr_value is html.unescape -> observed red (rows F2).
    MUTATION: a script or style start tag with no attribute gives no entry -> observed red
    (rows F3).
    MUTATION: the protected attributes sorted by name and value -> observed red (row
    F1-two-copies-change-order).
    """
    for rules in (TEXT_HTML, HTML_HTML):
        assert check_structure(source, answer, rules) == (CHECK_TAGS,)
        assert check_structure(source, answer, rules, joined=True) == (CHECK_TAGS,)
        assert check_answer(source, answer, "stop", rules) == (CHECK_TAGS,)
    # Not an html request: no attribute rule.
    for rules in (PLAIN, HTML):
        assert check_structure(source, answer, rules) == ()


#: (source, answer): honest answers that keep every protected attribute of their source.
_ATTR_HONEST = [
    pytest.param(
        '<a href="/a" title="Help">Open</a> it.',
        '<a href="/a" title="Abi">Avä</a> së.',
        id="translated-title",
    ),
    pytest.param(
        '<img src="/i.png" alt="Logo"> Read this.',
        '<img src="/i.png" alt="Logotüüp"> Lugë sëda.',
        id="translated-alt",
    ),
    pytest.param(
        '<input name="q" placeholder="Search"> Find it.',
        '<input name="q" placeholder="Otsi"> Leia së.',
        id="translated-placeholder",
    ),
    pytest.param(
        '<html lang="en"><body><p>Read this.</p></body></html>',
        '<html lang="et"><body><p>Lugë sëda.</p></body></html>',
        id="changed-lang",
    ),
    pytest.param(
        '<b class="x">Red</b> <i id="y">car</i>',
        '<i id="y">auto</i> <b class="x">punane</b>',
        id="two-tags-change-places",
    ),
    pytest.param(
        '<a href="1" id="a">x y</a><a href="2" id="b">x y</a>',
        '<a id="b" href="2">x y</a><a href="1" id="a">x y</a>',
        id="two-whole-tags-of-one-name-change-places",
    ),
    pytest.param(
        '<a href="/a" class="c" id="i">Open</a> it.',
        '<a id="i" class="c" href="/a">Avä</a> së.',
        id="attribute-order-inside-a-tag",
    ),
    pytest.param(
        '<a href="?a&amp;b">Open</a> it.',
        '<a href="?a&#38;b">Avä</a> së.',
        id="same-value-other-entity",
    ),
    # Tags F2, LS-08: a browser reads the same value.
    pytest.param(
        '<a href="?a&copy=1">Open</a> it.',
        '<a href="?a&amp;copy=1">Avä</a> së.',
        id="F2-legacy-name-before-equals",
    ),
    pytest.param(
        '<a href="?a&amp;region=eu">Open</a> it.',
        '<a href="?a&region=eu">Avä</a> së.',
        id="F2-bare-amp-before-a-legacy-name",
    ),
    # Tags F2, R1: CRLF in a value answered as LF.
    pytest.param(
        '<p style="a:b;\r\nc:d">Read this.</p>',
        '<p style="a:b;\nc:d">Lugë sëda.</p>',
        id="F2-crlf-as-lf",
    ),
]


@pytest.mark.parametrize(("source", "answer"), _ATTR_HONEST)
def test_html_answer_keeping_its_protected_attributes_passes(source: str, answer: str) -> None:
    """MUTATION: attr_value is html.unescape -> observed red (rows F2).
    MUTATION: CRLF and CR are not changed to LF -> observed red (row F2-crlf-as-lf).
    MUTATION: protected_attrs counts over all tags together (the rule of 7f785b7) -> observed
    red (rows F2).
    MUTATION: the protected attributes of a tag keep their text order (no sort by name) ->
    observed red (rows attribute-order-inside-a-tag, two-whole-tags-of-one-name-change-places).
    """
    for rules in (TEXT_HTML, HTML_HTML, PLAIN_HTML):
        assert check_structure(source, answer, rules) == ()
        assert check_structure(source, answer, rules, joined=True) == ()
        assert check_answer(source, answer, "stop", rules) == ()


def test_proof_c_does_not_run_on_an_html_text_with_scripts_and_no_tag() -> None:
    """F11, design 10.26: a text with scripts and no tag stays as v0.2.1 (``structure`` is
    True for such a request); the same answer fails where the request holds a tag.

    MUTATION: proof C runs also when ``structure`` is True -> observed red."""
    source = '<script src="/a.js"></script> Read this.'
    answer = '<script src="/b.js"></script> Lugë sëda.'
    for rules in (PLAIN_HTML, PLAIN_HTML_CUT):
        assert check_structure(source, answer, rules) == ()
        assert check_answer(source, answer, "stop", rules) == ()
    assert check_structure(source, answer, TEXT_HTML) == (CHECK_TAGS,)


# --- joined: the marker rule is one-sided at the join --------------------------------------


def test_joined_marker_rule_passes_a_marker_a_text_run_repair_escaped() -> None:
    # A text run's answer is escaped: the source's raw "-->" comes back as "--&gt;". Each unit
    # was compared both ways; at the join a missing marker hides nothing.
    source = "<p>Home --> Shoes</p>"
    answer = "<p>Главная --&gt; Обувь</p>"
    for rules in (PLAIN_HTML, HTML_HTML):
        assert check_structure(source, answer, rules, joined=True) == ()
        assert check_structure(source, answer, rules) == (CHECK_TAGS,)
        assert check_structure(source, answer, rules, joined=False) == (CHECK_TAGS,)


def test_joined_marker_rule_fails_an_added_marker() -> None:
    assert check_structure("Text.", "Text. -->", PLAIN_HTML, joined=True) == (CHECK_TAGS,)
    assert check_structure("Text.", "Text. -->", PLAIN_HTML) == (CHECK_TAGS,)
    assert check_structure("Text.", "Text. -->", PLAIN, joined=True) == ()


def test_hidden_at_join() -> None:
    assert hidden_at_join(["5 <", "zehn und 20> 15"], "5 <zehn und 20> 15") is True
    assert hidden_at_join(["a &am", "p; b"], "a &amp; b") is False
    assert hidden_at_join(["a b", " c"], "a b c") is False
    assert hidden_at_join([], "") is False
    assert hidden_at_join(["x <!", "-- y", " <!-- z -->"], "x <!-- y <!-- z -->") is True
