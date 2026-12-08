"""Answer checks: cut, empty, short, paragraphs, lines, tags, new tag, and the join check."""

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
    is_dense_pair,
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
