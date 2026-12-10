"""The attribute reader of :mod:`ltbridge.core.html_attrs` and the protected-attribute count.

``tag_attrs`` reads the attributes of one start tag with the rules of the tokenizer;
``protected_attrs`` counts every attribute that is not a text attribute and not a free
attribute, for all start tags of a text and the start tags of ``script``/``style`` elements.
All texts are synthetic.
"""

import random
from collections import Counter

import pytest
from ltbridge.core import html_tree as h
from ltbridge.core.html_attrs import (
    BUTTON_TYPES,
    FREE_ATTRS,
    META_TEXT,
    TEXT_ATTRS,
    Attr,
    protected_attrs,
    start_tags,
    tag_attrs,
    text_attrs,
)

from tests.unit.test_html_tree import _PARTS


def _read(text: str) -> list[tuple[str, str, str]]:
    """``(name, value as written, quote)`` of each attribute of the one tag ``text``."""
    return [(a.name, text[a.start : a.end], a.quote) for a in tag_attrs(text, 0, len(text))]


def test_tag_attrs_reads_quoted_unquoted_and_valueless_attributes() -> None:
    """MUTATION: a quote after ``=`` does not open a quoted value -> observed red.
    MUTATION: an unquoted value does not end at whitespace -> observed red."""
    t = "<a href=\"/x?a=1&amp;b=2\" class=btn disabled title='5 > 3'>"
    got = [(a.name, t[a.start : a.end], a.quote) for a in tag_attrs(t, 0, len(t))]
    assert got == [
        ("href", "/x?a=1&amp;b=2", '"'),
        ("class", "btn", ""),
        ("disabled", "", ""),
        ("title", "5 > 3", "'"),
    ]


@pytest.mark.parametrize(
    ("tag", "attrs"),
    [
        ("<p>", []),
        ("<br/>", []),
        ("<A HREF = 'x' Data-X=Y>", [("href", "x", "'"), ("data-x", "Y", "")]),
        ("<a href=/>", [("href", "/", "")]),
        ('<a b="x"/>', [("b", "x", '"')]),
        ("<a b/>", [("b", "", "")]),
        ("<a b=>", [("b", "", "")]),
        ('<a b="">', [("b", "", '"')]),
        ("<a x\"y='z'>", [('x"y', "z", "'")]),
        ('<a b="1"c=2>', [("b", "1", '"'), ("c", "2", "")]),
        ("<a =x>", [("=x", "", "")]),
        ("<a b\nc>", [("b", "", ""), ("c", "", "")]),
        ("<a b='x\"y'>", [("b", 'x"y', "'")]),
        # The browser reads "details_" and "a.b" as the tag name, not as an attribute.
        ("<details_ b=1>", [("b", "1", "")]),
        ("<a.b c>", [("c", "", "")]),
    ],
)
def test_tag_attrs_follow_the_rules_of_the_tokenizer(
    tag: str, attrs: list[tuple[str, str, str]]
) -> None:
    """MUTATION: the tail of the tag name (``_`` in ``<details_>``) is not dropped -> observed
    red. MUTATION: attribute names are not lower-cased -> observed red."""
    (tok,) = h.tokenize_html(tag)
    assert tok.kind == "start"
    assert _read(tag) == attrs


def test_tag_attrs_read_a_tag_in_the_middle_of_a_text() -> None:
    text = 'ab<img src="a.png" alt=A>cd'
    (_, tok, _) = h.tokenize_html(text)
    got = [(a.name, text[a.start : a.end]) for a in tag_attrs(text, tok.start, tok.end)]
    assert got == [("src", "a.png"), ("alt", "A")]


def test_the_attribute_name_sets_hold_the_names_of_the_design() -> None:
    assert TEXT_ATTRS == {
        "title",
        "alt",
        "placeholder",
        "label",
        "summary",
        "abbr",
        "aria-label",
        "aria-description",
        "aria-placeholder",
        "aria-roledescription",
        "aria-valuetext",
    }
    assert FREE_ATTRS == {"lang", "xml:lang", "dir"}
    assert META_TEXT == {
        "description",
        "keywords",
        "og:title",
        "og:description",
        "og:site_name",
        "twitter:title",
        "twitter:description",
    }
    assert BUTTON_TYPES == {"button", "submit", "reset"}


def test_protected_attrs_leaves_out_text_and_free_attributes() -> None:
    """MUTATION: protected_attrs keeps text attributes -> observed red.
    MUTATION: protected_attrs keeps free attributes -> observed red."""
    t = '<html lang="en"><a href="/x" title="Go"><img src="a.png" alt="A b"></a>'
    assert protected_attrs(t) == Counter({("a", "href", "/x"): 1, ("img", "src", "a.png"): 1})


def test_protected_attrs_counts_the_start_tag_of_a_script() -> None:
    """MUTATION: start_tags leaves out the start tags of script and style -> observed red."""
    t = '<p>x</p><script src="/a.js" nonce="n1">var a = "<b>";</script>'
    assert protected_attrs(t) == Counter(
        {("script", "src", "/a.js"): 1, ("script", "nonce", "n1"): 1}
    )


def test_protected_attrs_counts_the_start_tag_of_a_style_and_not_its_body() -> None:
    t = '<style media="print">a[href="x"] { color: red }</style>'
    assert protected_attrs(t) == Counter({("style", "media", "print"): 1})


def test_the_value_of_a_button_input_is_text_and_of_a_text_input_is_protected() -> None:
    """MUTATION: no rule for ``value`` of a button input -> observed red.
    MUTATION: the ``type`` value is not stripped -> observed red."""
    t = (
        '<input type="submit" value="Send">'
        "<input type=' RESET ' value=Clear>"
        "<input TYPE=button value='Go'>"
        '<input type="text" value="Name">'
        '<input value="Plain">'
    )
    assert protected_attrs(t) == Counter(
        {
            ("input", "type", "submit"): 1,
            ("input", "type", " RESET "): 1,
            ("input", "type", "button"): 1,
            ("input", "type", "text"): 1,
            ("input", "value", "Name"): 1,
            ("input", "value", "Plain"): 1,
        }
    )


def test_the_content_of_a_described_meta_is_text_and_of_a_viewport_meta_is_protected() -> None:
    """MUTATION: no rule for ``content`` of a described meta -> observed red."""
    t = (
        '<meta name="description" content="A page">'
        "<meta property=og:title content='Title'>"
        '<meta name="viewport" content="width=device-width">'
        '<meta charset="utf-8">'
    )
    assert protected_attrs(t) == Counter(
        {
            ("meta", "name", "description"): 1,
            ("meta", "property", "og:title"): 1,
            ("meta", "name", "viewport"): 1,
            ("meta", "content", "width=device-width"): 1,
            ("meta", "charset", "utf-8"): 1,
        }
    )


def test_text_attrs_returns_the_text_attributes_of_one_tag_in_any_quote_form() -> None:
    t = '<img title=T alt=\'A\' src="s" ARIA-LABEL="L">'
    got = text_attrs(t, "img", tag_attrs(t, 0, len(t)))
    assert [(a.name, t[a.start : a.end], a.quote) for a in got] == [
        ("title", "T", ""),
        ("alt", "A", "'"),
        ("aria-label", "L", '"'),
    ]


def test_text_attrs_of_an_input_without_a_button_type_hold_no_value() -> None:
    t = '<input value="x" title="t">'
    assert [a.name for a in text_attrs(t, "input", tag_attrs(t, 0, len(t)))] == ["title"]
    assert text_attrs(t, "button", tag_attrs(t, 0, len(t)))[0].name == "title"


def test_a_value_counts_decoded() -> None:
    """MUTATION: protected_attrs does not decode values -> observed red."""
    t = "<a href=\"a&amp;b\" class=x&lt;y data-q='&quot;'>"
    assert protected_attrs(t) == Counter(
        {("a", "href", "a&b"): 1, ("a", "class", "x<y"): 1, ("a", "data-q", '"'): 1}
    )


def test_an_attribute_with_no_value_counts_with_an_empty_value_and_repeats_count() -> None:
    t = "<input disabled><input disabled><a b=>"
    assert protected_attrs(t) == Counter({("input", "disabled", ""): 2, ("a", "b", ""): 1})


def test_end_tags_comments_and_unterminated_tags_hold_no_counted_attribute() -> None:
    t = '</a href="x"><!-- <a href="y"> --><![CDATA[<a href="z">]]> x <a href="w"'
    assert protected_attrs(t) == Counter()


def test_start_tags_give_browser_names_in_text_order_with_raw_start_tags() -> None:
    """MUTATION: start_tags leaves out the start tags of script and style -> observed red."""
    t = "<P a=1><script src=x>if (a<b) {}</script><Details_ b><style>s</style><br/>"
    got = [(name, t[s:e]) for name, s, e in start_tags(t)]
    assert got == [
        ("p", "<P a=1>"),
        ("script", "<script src=x>"),
        ("details_", "<Details_ b>"),
        ("style", "<style>"),
        ("br", "<br/>"),
    ]


def test_every_attribute_span_lies_inside_its_tag_on_the_seeded_corpus() -> None:
    rng = random.Random(20261208)
    seen = 0
    for _ in range(300):
        text = "".join(rng.choice(_PARTS) for _ in range(rng.randint(0, 25)))
        for _name, start, end in start_tags(text):
            assert text[start] == "<" and text[end - 1] == ">"
            for a in tag_attrs(text, start, end):
                seen += 1
                assert isinstance(a, Attr)
                assert start < a.start <= a.end < end
                assert a.name == a.name.lower() and a.name
                if a.quote:
                    assert text[a.start - 1] == a.quote
                    assert text[a.end] == a.quote
                else:
                    assert a.quote == ""
        protected_attrs(text)
    assert seen > 100
