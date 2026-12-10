"""The attribute reader of :mod:`ltbridge.core.html_attrs` and the protected-attribute count.

``tag_attrs`` reads the attributes of one start tag with the rules of the tokenizer;
``protected_attrs`` gives one entry for each start tag (the start tags of ``script``/``style``
elements included): its protected attributes, decoded as a browser reads them
(``attr_value``), and the names of its text attributes that have a value.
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
    TagEntry,
    attr_value,
    plain_text,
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


def _entry(name: str, protected: list[tuple[str, str]], texts: list[str]) -> TagEntry:
    return name, tuple(protected), tuple(texts)


def test_protected_attrs_leaves_out_text_and_free_attributes() -> None:
    """Each start tag gives one entry: its protected attributes, and the names of its text
    attributes that have a value; a tag with neither gives none.

    MUTATION: protected_attrs keeps text attributes -> observed red.
    MUTATION: protected_attrs keeps free attributes -> observed red."""
    t = '<html lang="en"><a href="/x" title="Go"><img src="a.png" alt="A b"></a>'
    assert protected_attrs(t) == Counter(
        {
            _entry("a", [("href", "/x")], ["title"]): 1,
            _entry("img", [("src", "a.png")], ["alt"]): 1,
        }
    )


def test_protected_attrs_counts_the_start_tag_of_a_script() -> None:
    """MUTATION: start_tags leaves out the start tags of script and style -> observed red."""
    t = '<p>x</p><script src="/a.js" nonce="n1">var a = "<b>";</script>'
    assert protected_attrs(t) == Counter(
        {_entry("script", [("nonce", "n1"), ("src", "/a.js")], []): 1}
    )


def test_protected_attrs_counts_the_start_tag_of_a_style_and_not_its_body() -> None:
    t = '<style media="print">a[href="x"] { color: red }</style>'
    assert protected_attrs(t) == Counter({_entry("style", [("media", "print")], []): 1})


def test_a_script_or_style_start_tag_with_no_attribute_gives_an_entry_by_its_browser_name() -> None:
    """Tags F3: ``<script_>`` is not a script for a browser, so it gives no entry.

    MUTATION: a script or style start tag with no attribute gives no entry -> observed red."""
    assert protected_attrs("<p>x</p><script>a()</script><style>p{}</style>") == Counter(
        {_entry("script", [], []): 1, _entry("style", [], []): 1}
    )
    assert protected_attrs("<p>x</p><script_>a()</script>") == Counter()
    assert protected_attrs("<p>x</p><style\u00a0>p{}</style>") == Counter()


def test_the_value_of_a_button_input_is_text_and_of_a_text_input_is_protected() -> None:
    """Tags M4: a browser does not strip the ``type`` value, so ``' RESET '`` is not a
    button.

    MUTATION: no rule for ``value`` of a button input -> observed red.
    MUTATION: the ``type`` value is stripped -> observed red."""
    t = (
        '<input type="submit" value="Send">'
        "<input type=' RESET ' value=Clear>"
        "<input TYPE=button value='Go'>"
        '<input type="text" value="Name">'
        '<input value="Plain">'
    )
    assert protected_attrs(t) == Counter(
        {
            _entry("input", [("type", "submit")], ["value"]): 1,
            _entry("input", [("type", " RESET "), ("value", "Clear")], []): 1,
            _entry("input", [("type", "button")], ["value"]): 1,
            _entry("input", [("type", "text"), ("value", "Name")], []): 1,
            _entry("input", [("value", "Plain")], []): 1,
        }
    )


def test_the_value_of_a_button_input_with_a_name_is_form_data() -> None:
    """CT-18, tags M4: with a ``name`` the value of a submit button is sent to the server.

    MUTATION: the ``name`` rule of a button input removed -> observed red."""
    t = '<input type="submit" name="act" value="Send it">'
    assert text_attrs(t, "input", tag_attrs(t, 0, len(t))) == []
    t = '<input type="submit" value="Send it">'
    assert [a.name for a in text_attrs(t, "input", tag_attrs(t, 0, len(t)))] == ["value"]


@pytest.mark.parametrize(
    "tag",
    [
        '<style title="Main sheet">',
        '<link rel="alternate stylesheet" href="d.css" title="High contrast">',
        '<LINK TITLE="Dark Mode">',
    ],
)
def test_the_title_of_a_style_or_a_link_is_not_a_text_attribute(tag: str) -> None:
    """F13, tags M4: the title names a style sheet set that a script can select.

    MUTATION: the style and link rule for ``title`` removed -> observed red."""
    name = tag[1:].split()[0].lower()
    assert text_attrs(tag, name, tag_attrs(tag, 0, len(tag))) == []
    assert any(a.name == "title" for a in tag_attrs(tag, 0, len(tag)))
    p = '<p title="Main sheet">'
    assert [a.name for a in text_attrs(p, "p", tag_attrs(p, 0, len(p)))] == ["title"]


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
            _entry("meta", [("name", "description")], ["content"]): 1,
            _entry("meta", [("property", "og:title")], ["content"]): 1,
            _entry("meta", [("content", "width=device-width"), ("name", "viewport")], []): 1,
            _entry("meta", [("charset", "utf-8")], []): 1,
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
        {_entry("a", [("class", "x<y"), ("data-q", '"'), ("href", "a&b")], []): 1}
    )


def test_an_attribute_with_no_value_counts_with_an_empty_value_and_repeats_count() -> None:
    t = "<input disabled><input disabled><a b=>"
    assert protected_attrs(t) == Counter(
        {_entry("input", [("disabled", "")], []): 2, _entry("a", [("b", "")], []): 1}
    )


def test_two_attributes_of_one_name_keep_their_order_in_the_entry() -> None:
    """Tags F1: a browser keeps the first of two attributes of one name.

    MUTATION: the protected attributes sorted by name and value -> observed red."""
    first = protected_attrs('<a href="/good" href="/evil">x</a>')
    second = protected_attrs('<a href="/evil" href="/good">x</a>')
    assert first != second
    assert protected_attrs('<a id="i" href="/x">x</a>') == protected_attrs(
        '<a href="/x" id="i">x</a>'
    )


def test_a_text_attribute_with_only_whitespace_gives_no_name() -> None:
    assert protected_attrs('<img alt=" ">') == Counter()
    assert protected_attrs('<img alt="">') == Counter()
    assert protected_attrs('<img alt=" a ">') == Counter({_entry("img", [], ["alt"]): 1})


# --- attr_value: the attribute decoder of a browser ------------------------------------------


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("?a&amp;b", "?a&b"),
        ("?a&#38;b", "?a&b"),
        ("?a&ampb", "?a&ampb"),
        ("?a&region=us", "?a&region=us"),
        ("?a&copy=1", "?a&copy=1"),
        ("R&D&copy=2", "R&D&copy=2"),
        ("&notify me", "&notify me"),
        ("&notit;", "&notit;"),
        ("Price 5&cent, now", "Price 5\u00a2, now"),
        ("a &copy b", "a \u00a9 b"),
        ("a &copy. b", "a \u00a9. b"),
        ("&copy", "\u00a9"),
        ("&amp", "&"),
        ("&notin;", "\u2209"),
        ("&reg9", "&reg9"),
        ("&reg_", "\u00ae_"),
        ("a&b", "a&b"),
        ("&#x26;", "&"),
        ("&quot;", '"'),
        ("a:b;\r\nc:d", "a:b;\nc:d"),
        ("a\rb", "a\nb"),
        ("a&#13;b", "a\rb"),
    ],
)
def test_attr_value_decodes_a_value_as_a_browser_reads_an_attribute(raw: str, value: str) -> None:
    """Tags F2, tags R1, RN-1, LS-08: a named reference with no ``;`` stays as written before
    ``=`` or an ASCII letter or digit; CRLF and CR become LF.

    MUTATION: attr_value is html.unescape -> observed red.
    MUTATION: CRLF and CR are not changed to LF -> observed red."""
    assert attr_value(raw) == value


def test_attr_value_of_a_value_with_no_reference_is_the_value() -> None:
    assert attr_value("plain value") == "plain value"
    assert attr_value("") == ""


# --- plain_text ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Side view of the blue tool", True),
        ("Price: 5 % off, 3 $ each", True),
        ("Line one\nline two", True),
        ("Line one\r\nline two", True),
        ("Line one\ttab", False),
        ("{{ user.name }}", False),
        ("[[i18n.hint]]", False),
        ("a < b", False),
        ("a > b", False),
        ("C:\\path", False),
        ("say `x`", False),
        ("see https://example.test", False),
        ("Hello %s", False),
        ("Hello %1", False),
        ("Hello %{name}", False),
        ("Hello $name", False),
        ("Hello ${name}", False),
        ("a\x00b", False),
        ("a\x1fb", False),
        ("a\x7fb", False),
        ("a\u2028b", False),
        ("a\u2029b", False),
    ],
)
def test_plain_text_refuses_template_code_address_and_control_marks(
    value: str, expected: bool
) -> None:
    """Tags M4, LS-05, CT-19. R-3 (re-review): a tab is a control character that the value
    rules refuse in an answer (``value_ok``), so a value with a tab is not plain text and is
    not sent; LF and CR stay allowed. R-7: the rows for U+2028 and U+2029 guard the escapes
    of _NOT_PLAIN.

    MUTATION: the ``%`` and ``$`` rule removed -> observed red.
    MUTATION: the tab allowed again in _NOT_PLAIN -> observed red (the tab row).
    MUTATION: U+2029 removed from _NOT_PLAIN -> observed red (the U+2029 row)."""
    assert plain_text(value) is expected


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
