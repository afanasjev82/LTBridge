import random

import pytest
from ltbridge.core import html_tree as h


def _kinds(text: str) -> list[str]:
    return [t.kind for t in h.tokenize_html(text)]


def _assert_covers(text: str, tokens: list[h.Token]) -> None:
    pos = 0
    for tok in tokens:
        assert tok.start == pos and tok.end > tok.start
        pos = tok.end
    assert pos == len(text)
    assert "".join(text[t.start : t.end] for t in tokens) == text


_PARTS = [
    "<p>",
    "</p>",
    "<b>",
    "</b>",
    "<br>",
    "<br/>",
    '<a href="x>y">',
    "<a title='q'>",
    "</a>",
    "<div class=x>",
    "</div>",
    "word",
    " ",
    "\n",
    "\r\n",
    "&amp;",
    "&lt;",
    "&#x41;",
    "<!-- c -->",
    "<!-->",
    "<!--->",
    "<!-- c --!>",
    "<!--",
    "<",
    "< ",
    "<3",
    "</",
    '"',
    "'",
    "=",
    ">",
    "<script>if(a<b){}</script>",
    "<style>",
    "<!DOCTYPE html>",
    "<?xml v?>",
    "<![CDATA[a>b]]>",
    "я",
    "\U0001f600",
]


def test_tokens_cover_text_exactly_on_seeded_corpus() -> None:
    rng = random.Random(20261208)
    for _ in range(300):
        text = "".join(rng.choice(_PARTS) for _ in range(rng.randint(0, 25)))
        tokens = h.tokenize_html(text)
        _assert_covers(text, tokens)
        for tok in tokens:
            assert tok.kind in {"text", "start", "end", "opaque", "broken"}
            assert tok.name == tok.name.lower()
        # The other readers are total as well.
        h.parse_html(text)
        h.has_markup(text)
        h.has_tags(text)
        h.opening_tag_counts(text)
        h.strip_markup(text)


def test_tag_names_lowercased_and_self_closing_flag() -> None:
    tokens = h.tokenize_html("<P Class=x>a</P><br/>")
    assert [(t.kind, t.name, t.self_closing) for t in tokens] == [
        ("start", "p", False),
        ("text", "", False),
        ("end", "p", False),
        ("start", "br", True),
    ]


def test_quoted_gt_in_attribute_does_not_end_tag() -> None:
    text = '<a title="x>y">t</a>'
    tokens = h.tokenize_html(text)
    assert [t.kind for t in tokens] == ["start", "text", "end"]
    assert tokens[0].end == text.index("t</a>")


@pytest.mark.parametrize(
    "open_tag",
    [
        pytest.param('<p it"s>', id="quote-in-attribute-name"),
        pytest.param('<p class=a"b>', id="quote-in-unquoted-value"),
        pytest.param("<p class=it's>", id="apostrophe-in-unquoted-value"),
        pytest.param('<p "x" y>', id="quote-at-attribute-name-start"),
        pytest.param('<p a=b=c"d>', id="quote-after-second-equals"),
        pytest.param('<p a=\xa0"x>', id="nbsp-is-not-html-whitespace"),
        pytest.param('<p a=\x0b"x>', id="vertical-tab-is-not-html-whitespace"),
    ],
)
def test_quote_not_after_equals_is_ordinary_character(open_tag: str) -> None:
    text = open_tag + "x</p>"
    tokens = h.tokenize_html(text)
    assert [t.kind for t in tokens] == ["start", "text", "end"]
    assert tokens[0].end == len(open_tag)


@pytest.mark.parametrize(
    "open_tag",
    [
        pytest.param('<p title = "a > b">', id="spaces-around-equals"),
        pytest.param("<p title=\n'a > b'>", id="newline-after-equals"),
        pytest.param('<p data-x="it\'s > ok">', id="apostrophe-inside-quoted"),
        pytest.param('<p a=\t"x>y">', id="tab-after-equals"),
    ],
)
def test_quoted_value_after_equals_hides_gt(open_tag: str) -> None:
    text = open_tag + "x</p>"
    tokens = h.tokenize_html(text)
    assert [t.kind for t in tokens] == ["start", "text", "end"]
    assert tokens[0].end == len(open_tag)


def test_comment_forms_are_opaque() -> None:
    for text in ("<!-->", "<!--->", "<!-- a -->", "<!-- a --!>"):
        tokens = h.tokenize_html(text)
        assert [(t.kind, t.start, t.end) for t in tokens] == [("opaque", 0, len(text))]
    text = "<!-- a --!> b -->"
    tokens = h.tokenize_html(text)
    assert [t.kind for t in tokens] == ["opaque", "text"]
    assert tokens[0].end == text.index(" b")


def test_script_and_style_are_one_opaque_token() -> None:
    for text in ("<script>if(a<b){x='</b>'}</script>", "<STYLE>p > b {}</Style >"):
        tokens = h.tokenize_html(text)
        assert [(t.kind, t.start, t.end) for t in tokens] == [("opaque", 0, len(text))]
        assert tokens[0].name in h.RAW_TAGS
    tokens = h.tokenize_html("a<script>x</script>b")
    assert [t.kind for t in tokens] == ["text", "opaque", "text"]


def test_cdata_doctype_and_processing_instruction_are_opaque() -> None:
    for text in ("<![CDATA[a > b]]>", "<!DOCTYPE html>", '<?xml version="1.0"?>'):
        tokens = h.tokenize_html(text)
        assert [(t.kind, t.start, t.end) for t in tokens] == [("opaque", 0, len(text))]


def test_unterminated_tag_and_comment_are_broken() -> None:
    for text in (
        '<p class="x',
        "<!-- a",
        "a<p",
        "<script>x",
        "<script>x</script",
        "<!DOCTYPE",
        "<![CDATA[x",
        "<p>a<b",
    ):
        tokens = h.tokenize_html(text)
        _assert_covers(text, tokens)
        assert tokens[-1].kind == "broken" and tokens[-1].end == len(text)


def test_literal_less_than_is_text() -> None:
    for text in ("a < b <3", "x </ y", "1<2"):
        assert [(t.kind, t.start, t.end) for t in h.tokenize_html(text)] == [("text", 0, len(text))]
        assert h.has_markup(text) is False


def test_parse_nested_tree() -> None:
    text = "<div><p>a<b>c</b></p>x</div>"
    nodes = h.parse_html(text)
    assert nodes is not None and len(nodes) == 1
    div = nodes[0]
    assert (div.kind, div.name, div.start, div.end) == ("element", "div", 0, len(text))
    assert (div.inner_start, div.inner_end) == (5, len(text) - 6)
    p, x = div.children
    assert (p.kind, p.name, p.start, p.end) == ("element", "p", 5, 21)
    assert (p.inner_start, p.inner_end) == (8, 17)
    assert (x.kind, text[x.start : x.end]) == ("text", "x")
    a, b = p.children
    assert (a.kind, text[a.start : a.end]) == ("text", "a")
    assert (b.kind, b.name, text[b.start : b.end]) == ("element", "b", "<b>c</b>")
    assert text[b.inner_start : b.inner_end] == "c"
    assert [text[n.start : n.end] for n in b.children] == ["c"]


def test_parse_void_elements_need_no_close() -> None:
    text = "<p>a<br>b<img src=x></p>"
    nodes = h.parse_html(text)
    assert nodes is not None and len(nodes) == 1
    kids = nodes[0].children
    assert [(n.kind, n.name) for n in kids] == [
        ("text", ""),
        ("void", "br"),
        ("text", ""),
        ("void", "img"),
    ]
    assert text[kids[3].start : kids[3].end] == "<img src=x>"
    top = h.parse_html("a<!-- c --><br/>b<script>x</script>")
    assert top is not None
    assert [n.kind for n in top] == ["text", "opaque", "void", "text", "opaque"]


@pytest.mark.parametrize(
    "text", ["<p>a", "a</p>", "<p><b>a</p></b>", "<div/>", '<p class="x', "<p>a</br></p>"]
)
def test_parse_returns_none_for_malformed(text: str) -> None:
    assert h.parse_html(text) is None


def test_has_markup() -> None:
    assert h.has_markup("a <b>x</b>") is True
    assert h.has_markup("<!-- c -->") is True
    assert h.has_markup("a < b") is False
    assert h.has_markup("") is False


def test_has_tags_ignores_opaque_only() -> None:
    assert h.has_tags("<!-- c --> Para one\n\nPara two") is False
    assert h.has_tags("<!DOCTYPE html>x") is False
    assert h.has_tags("a <b>x</b>") is True
    assert h.has_tags('<p class="x') is True
    assert h.has_tags("a < b") is False


def test_opening_tag_counts() -> None:
    assert h.opening_tag_counts("<P>a</P><br/><br><IMG src=x>") == {"p": 1, "br": 2, "img": 1}
    assert h.opening_tag_counts("<!--<b>--><script>'<i>'</script>") == {}
    assert h.opening_tag_counts("a</b><p") == {}


def test_strip_markup_decodes_entities() -> None:
    assert h.strip_markup("a&amp;b<b>c</b>") == "a&b c "
    assert h.strip_markup("a < b &lt; c") == "a < b < c"
    assert h.strip_markup("x<!-- c -->y") == "x y"
