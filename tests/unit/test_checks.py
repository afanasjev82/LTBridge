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
    assert check_answer("123", "", None, PLAIN) == ()
    assert check_answer("<p>Hi</p>", "<p></p>", None, HTML) == (CHECK_EMPTY,)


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


def test_check_structure_subset() -> None:
    assert check_structure("Hello", "", PLAIN) == ()
    assert check_structure("a" * 1000, "b", PLAIN) == ()
    assert check_structure("A\n\nB", "A B", PLAIN) == (CHECK_PARAGRAPHS, CHECK_LINES)
    assert check_structure("<p>a</p><p>b</p>", "<p>a b</p>", HTML) == (CHECK_TAGS,)
    assert check_structure("<b>x</b>", "<p><b>x</b></p>", HTML_CUT) == ()
