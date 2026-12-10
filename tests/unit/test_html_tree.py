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
            assert tok.kind in {"text", "start", "end", "opaque"}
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


@pytest.mark.parametrize(
    ("text", "kinds"),
    [
        ('<p class="x', ["text"]),
        ("<!-- a", ["text"]),
        ("a<p", ["text"]),
        ("<script>x", ["text"]),
        ("<script>x</script", ["text"]),
        ("<!DOCTYPE", ["text"]),
        ("<![CDATA[x", ["text"]),
        ("<p>a<b", ["start", "text"]),
        ("<p title='x <b>y</b>", ["text", "start", "text", "end"]),
    ],
)
def test_unterminated_markup_is_text(text: str, kinds: list[str]) -> None:
    tokens = h.tokenize_html(text)
    _assert_covers(text, tokens)
    assert [t.kind for t in tokens] == kinds


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            "if a <b then <i>x</i> end",
            [("text", "if a <b then "), ("start", "<i>"), ("text", "x"), ("end", "</i>")]
            + [("text", " end")],
            id="stray-lt-letter-before-a-tag",
        ),
        pytest.param(
            "<p>First line<br Second line goes here.</p>",
            [("start", "<p>"), ("text", "First line<br Second line goes here."), ("end", "</p>")],
            id="br-missing-its-gt",
        ),
        pytest.param(
            "a </b then <p>x</p>",
            [("text", "a </b then "), ("start", "<p>"), ("text", "x"), ("end", "</p>")],
            id="end-tag-missing-its-gt",
        ),
    ],
)
def test_stray_lt_does_not_swallow_the_rest(text: str, expected: list[tuple[str, str]]) -> None:
    tokens = h.tokenize_html(text)
    _assert_covers(text, tokens)
    assert [(t.kind, text[t.start : t.end]) for t in tokens] == expected


def test_stray_lt_text_is_seen_by_every_reader() -> None:
    text = "<p>if a <b then stop.</p><p>More words.</p>"
    assert h.strip_markup(text) == " if a <b then stop.  More words. "
    assert h.opening_tag_counts(text) == {"p": 2}
    assert h.has_tags("Paragraph one if x <y holds\n\nParagraph two") is False
    assert h.has_markup("Paragraph one if x <y holds") is False
    nodes = h.parse_html(text)
    assert nodes is not None and [n.name for n in nodes] == ["p", "p"]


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


@pytest.mark.parametrize("text", ["<p>a", "a</p>", "<p><b>a</p></b>", "<div/>", "<p>a</br></p>"])
def test_parse_returns_none_for_malformed(text: str) -> None:
    assert h.parse_html(text) is None


def test_parse_reads_unterminated_tag_as_text() -> None:
    text = '<p class="x'
    nodes = h.parse_html(text)
    assert nodes is not None and [(n.kind, n.start, n.end) for n in nodes] == [("text", 0, 11)]


def test_has_markup() -> None:
    assert h.has_markup("a <b>x</b>") is True
    assert h.has_markup("<!-- c -->") is True
    assert h.has_markup("a < b") is False
    assert h.has_markup("") is False


def test_has_tags_ignores_opaque_only() -> None:
    assert h.has_tags("<!-- c --> Para one\n\nPara two") is False
    assert h.has_tags("<!DOCTYPE html>x") is False
    assert h.has_tags("a <b>x</b>") is True
    assert h.has_tags("a</b>") is True
    assert h.has_tags('<p class="x') is False
    assert h.has_tags("a < b") is False


def test_opening_tag_counts() -> None:
    assert h.opening_tag_counts("<P>a</P><br/><br><IMG src=x>") == {"p": 1, "br": 2, "img": 1}
    assert h.opening_tag_counts("a</b><p") == {}


def test_opening_tag_counts_count_opaque_elements() -> None:
    text = (
        "<!DOCTYPE html><!--<b>--><script>'<i>'</script><STYLE>p{}</STYLE>"
        "<![CDATA[x]]><!-- c --><p>a</p><?xml v?><!x>"
    )
    assert h.opening_tag_counts(text) == {
        "!doctype": 1,
        "!--": 2,
        "script": 1,
        "style": 1,
        "![cdata[": 1,
        "p": 1,
    }
    assert h.opening_tag_counts("<p>a</p>", opaque=False) == {"p": 1}
    assert h.opening_tag_counts("<!-- c --><script>x</script>", opaque=False) == {}


def test_raw_element_closes_only_on_its_exact_name() -> None:
    text = "<script>a</script-x>b</scripts>c</script >d"
    tokens = h.tokenize_html(text)
    assert [(t.kind, text[t.start : t.end]) for t in tokens] == [
        ("opaque", "<script>a</script-x>b</scripts>c</script >"),
        ("text", "d"),
    ]


def test_raw_bounds_give_the_body_of_a_script_whose_attribute_holds_a_closer() -> None:
    text = '<script a="</script>">x</script>'
    (tok,) = h.tokenize_html(text)
    bounds = h.raw_bounds(text, tok)
    assert bounds is not None
    assert text[bounds[0] : bounds[1]] == "x"
    assert text[tok.start : bounds[0]] == '<script a="</script>">'


def test_raw_bounds_skip_a_closer_that_does_not_close_and_read_an_empty_body() -> None:
    text = "<STYLE>a</style-x>b</style >c<style></style>"
    tokens = h.tokenize_html(text)
    assert [h.raw_bounds(text, t) for t in tokens] == [(7, 19), None, (36, 36)]


def test_raw_bounds_pass_a_closer_whose_tag_meets_a_lt_before_its_gt() -> None:
    """MUTATION: raw_bounds takes the first closer without the _tag_end test -> observed red."""
    text = "<style>a</style <b>c</style>"
    (tok,) = h.tokenize_html(text)
    bounds = h.raw_bounds(text, tok)
    assert bounds is not None
    assert text[bounds[0] : bounds[1]] == "a</style <b>c"


def test_raw_bounds_are_none_for_every_token_that_is_not_a_raw_element() -> None:
    """MUTATION: raw_bounds gives a body for every token that is not text -> observed red."""
    text = "<p a=1>x</p><!-- c --><br/><!DOCTYPE html>"
    assert [h.raw_bounds(text, t) for t in h.tokenize_html(text)] == [None] * 6


def test_browser_name_is_public_and_reads_up_to_whitespace_slash_or_gt() -> None:
    text = "<Details_ a=1></P ><br/>"
    assert [h.browser_name(text, t) for t in h.tokenize_html(text)] == [
        "details_",
        "p ",
        "br",
    ]


@pytest.mark.parametrize(
    ("tag", "self_closing"),
    [
        ("<a href=/>", False),
        ("<a href=x/>", False),
        ("<a href=/ >", False),
        ("<br/>", True),
        ('<a href="x"/>', True),
        ("<a b/>", True),
        ("<a / >", False),
    ],
)
def test_self_closing_only_outside_an_unquoted_value(tag: str, self_closing: bool) -> None:
    tokens = h.tokenize_html(tag)
    assert [(t.kind, t.self_closing) for t in tokens] == [("start", self_closing)]


def test_unquoted_slash_value_is_a_start_tag_needing_its_end() -> None:
    nodes = h.parse_html("<a href=/>x</a>")
    assert nodes is not None and [(n.kind, n.name) for n in nodes] == [("element", "a")]


def test_strip_markup_decodes_entities() -> None:
    assert h.strip_markup("a&amp;b<b>c</b>") == "a&b c "
    assert h.strip_markup("a < b &lt; c") == "a < b < c"
    assert h.strip_markup("x<!-- c -->y") == "x y"


# --- K2: stray markup count ------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,count",
    [
        ("", 0),
        ("a < b", 0),
        ("<3 and <= and < /x and <-", 0),
        ("if a <b then", 1),
        ("x <!-- y", 1),
        ("x <script> y", 1),
        ('x <a title="y', 1),
        ("x </b y", 1),
        ("x <? y <!z", 2),
        ("<p>closed</p><!-- c --><b>x</b>", 0),
        ("<p>a <b c</p>", 1),
    ],
)
def test_stray_markup_count(text: str, count: int) -> None:
    assert h.stray_markup_count(text) == count


# --- K3: the raw-element closer search is linear ----------------------------------------------


def _reference_raw_close(self: h._Finder, name: str, pos: int) -> int | None:
    """The first closer of ``name`` at or after ``pos`` that closes; no memo."""
    pattern = h._RAW_CLOSE[name]
    at = pos
    while (m := pattern.search(self.text, at)) is not None:
        gt, _ = h._tag_end(self.text, m.end())
        if gt != -1:
            return gt + 1
        at = m.start() + 1
    return None


_SOUP = [
    "<script>",
    "<SCRIPT>",
    "<style>",
    "<Style >",
    "</script>",
    "</SCRIPT >",
    "</script",
    "</script x",
    "</style>",
    "</STYLE",
    "</style q",
    "</script-x>",
    "</style/>",
    "<script/>",
    "<b>",
    "</b>",
    "<",
    ">",
    "x",
    " ",
    '"',
    "=",
    "a=",
    "<!--",
    "-->",
]


def _soup(rng: random.Random) -> str:
    return "".join(rng.choice(_SOUP) for _ in range(rng.randint(1, 40)))


def test_raw_close_memo_matches_a_plain_search(monkeypatch: pytest.MonkeyPatch) -> None:
    rng = random.Random(7)
    texts = [_soup(rng) for _ in range(300)]
    fast = [h.tokenize_html(t) for t in texts]
    monkeypatch.setattr(h._Finder, "raw_close", _reference_raw_close)
    plain = [h.tokenize_html(t) for t in texts]
    for text, a, b in zip(texts, fast, plain, strict=True):
        assert a == b, text


@pytest.mark.parametrize(
    "text",
    [
        "<script>" * 2000 + "</script x" * 1600,
        ("Use <script> and close it with </script then go on. " * 700)[:32000],
    ],
)
def test_tokenize_with_many_unclosed_raw_openers_is_fast(text: str) -> None:
    import time

    t0 = time.perf_counter()
    h.tokenize_html(text)
    assert time.perf_counter() - t0 < 0.1


# --- swallow_counts, tag_counts and visible_alnum (the hidden-text guard) --------------------


@pytest.mark.parametrize(
    ("text", "counts"),
    [
        # Comments: the opener and the closer are counted apart, "<!--" never as "<!".
        ("a <!-- note --> b", {"<!--": 1, "-->": 1}),
        ("a <!-- x", {"<!--": 1}),
        ("a --> b", {"-->": 1}),
        ("<!-- c --> a <!-- c -->", {"<!--": 2, "-->": 2}),
        ("<!-->", {"<!--": 1}),
        # Any other declaration, and a processing instruction.
        ("<!DOCTYPE html><p>x</p>", {"<!": 1}),
        ("<!doctype html>", {"<!": 1}),
        ("a <![CDATA[ x ]]> b", {"<!": 1}),
        ("a <!x y> b", {"<!": 1}),
        ("a <?x y ?> b", {"<?": 1}),
        # "</" counts in text tokens only: a bogus-comment opener ("</" and a character that is
        # not an ASCII letter and not ">", at the end included) or an end-tag opener with no
        # ">" after it. A real end tag ("</" and an ASCII letter, ended by ">") is an end token,
        # rule T's (tag_counts), not counted here unless its name is listed.
        ("a </ b> c", {"</": 1}),
        ("a </П b", {"</": 1}),
        ("a </П> c", {"</": 1}),
        ("a </1>", {"</": 1}),
        ("a </1> c", {"</": 1}),
        ("a </", {"</": 1}),
        ("a </ſ b", {"</": 1}),  # not an ASCII letter, though it folds to "s"
        ("a </> b", {}),
        ("a </> c", {}),
        ("a </b> c", {}),
        ("a </B> c", {}),
        ("Choose red and</or blue.", {"</": 1}),
        ("Выберите красный и</или синий.", {"</": 1}),
        ("a </б> c", {"</": 1}),  # a Cyrillic letter, ended by ">": a bogus comment
        # A "</" inside an opaque token (a script) is not in a text token.
        ('<script>var a = "</ x>";</script>', {"<script": 1, "</script": 1}),
        # A listed end tag needs what ends a tag name in a browser after its name; "</title_>"
        # and "</noscript->" are end tags of other names, so not counted here.
        ("</title_>", {}),
        ("</noscript->", {}),
        ("</title>", {"</title": 1}),
        ("</title\t>", {"</title": 1}),
        ("</title/>", {"</title": 1}),
        # No ">" after it: also an end-tag opener in a text token.
        ("a </script", {"</script": 1, "</": 1}),
        # Elements whose content is not shown, their end tags, any letter case.
        ("<script>x()</script>", {"<script": 1, "</script": 1}),
        ("<SCRIPT>x()</Script >", {"<script": 1, "</script": 1}),
        ("a <script/> b", {"<script": 1}),
        ("a <STYLE/> b", {"<style": 1}),
        ("<style>p{}</style>", {"<style": 1, "</style": 1}),
        ("<textarea>a</textarea>", {"<textarea": 1, "</textarea": 1}),
        ("<title>a</title>", {"<title": 1, "</title": 1}),
        ("<xmp>a</xmp>", {"<xmp": 1, "</xmp": 1}),
        ("<iframe src=x>a</iframe>", {"<iframe": 1, "</iframe": 1}),
        ("<noembed>a", {"<noembed": 1}),
        ("<noframes>a", {"<noframes": 1}),
        ("<noscript>a", {"<noscript": 1}),
        ("<plaintext>a", {"<plaintext": 1}),
        ("<template>a</template>", {"<template": 1, "</template": 1}),
        # A longer name is another element; a letter or digit must not follow.
        ("<scripts> <titles> <style1> </scriptx>", {}),
        ("<ſcript>", {}),
        # Text that opens nothing, and ordinary tags.
        ("5 < 10 and 20 > 15", {}),
        ("I <3 you", {}),
        ("x<y", {}),
        ("< Back", {}),
        ("Back <", {}),
        ("<p>a <b>b</b></p>", {}),
        ("<p>a <br> b</p>", {}),
        ("", {}),
    ],
)
def test_swallow_counts(text: str, counts: dict[str, int]) -> None:
    assert h.swallow_counts(text) == counts


def test_swallow_counts_reads_raw_text() -> None:
    # Inside a script or a comment the markers count too: the reading does not depend on how
    # the tokenizer splits the text.
    loader = "<script>document.write('<script src=a.js><\\/script>')</script>"
    assert h.swallow_counts(loader) == {"<script": 2, "</script": 1}
    block = "<!--\n<div>Sale</div>\n<!-- end -->"
    assert h.swallow_counts(block) == {"<!--": 2, "-->": 1}


@pytest.mark.parametrize(
    ("after", "closer"),
    [
        pytest.param("\t", True, id="tab"),
        pytest.param("\n", True, id="line-feed"),
        pytest.param("\f", True, id="form-feed"),
        pytest.param("\r", True, id="carriage-return"),
        pytest.param(" ", True, id="space"),
        pytest.param("/", True, id="slash"),
        pytest.param(">", True, id="gt"),
        pytest.param("", True, id="end-of-text"),
        pytest.param("_", False, id="underscore"),
        pytest.param("-", False, id="dash"),
    ],
)
def test_swallow_counts_listed_closer_lookahead(after: str, closer: bool) -> None:
    # "</title" is the listed closer only when what follows ends a tag name in a browser.
    # Otherwise it is the end tag of another name: an ASCII letter follows "</", so it is not
    # counted under a listed key (rule T counts it, under its browser name). With no ">" after
    # it, the tokenizer reads the "</" as text, so the key "</" counts it too.
    expected = {"</title": 1} if closer else {}
    opener = {} if after == ">" else {"</": 1}
    assert h.swallow_counts("a </title" + after) == {**expected, **opener}
    assert h.swallow_counts("a </title" + after + ">") == expected


@pytest.mark.parametrize(
    ("text", "starts", "ends"),
    [
        ("<p>a <b>b</b></p>", {"p": 1, "b": 1}, {"p": 1, "b": 1}),
        ("<details><summary>x</summary>", {"details": 1, "summary": 1}, {"summary": 1}),
        ("a </svg> b", {}, {"svg": 1}),
        ("<P>a</P>", {"p": 1}, {"p": 1}),
        # The browser name: up to whitespace, "/" or ">", ASCII letters lower-cased.
        ("</noscript->", {}, {"noscript-": 1}),
        ("</title_>", {}, {"title_": 1}),
        ("</details.x>", {}, {"details.x": 1}),
        ("</details\x0b>", {}, {"details\x0b": 1}),
        ("</p\xa0>", {}, {"p\xa0": 1}),
        ("<title_>x</title_>", {"title_": 1}, {"title_": 1}),
        ("<DIV class=a>x</DIV >", {"div": 1}, {"div": 1}),
        ("<Ä>x</Ä>", {}, {}),
        ("<aÄ>x</AÄ>", {"aÄ": 1}, {"aÄ": 1}),
        ("<svg><path/></svg>", {"svg": 1, "path": 1}, {"svg": 1}),
        ("<br_>", {"br_": 1}, {}),
        # Void elements are not counted: they hold no content, so they cannot hide text.
        ("a<br>b<br/><img src=x><hr></br>", {}, {}),
        ("<p>a<br>b</p>", {"p": 1}, {"p": 1}),
        # Opaque tokens and unterminated markup are not tags.
        ("<!-- <p> --><script>x()</script><style>p{}</style>", {}, {}),
        ("5 < 10 and 20 > 15", {}, {}),
        ("a <b", {}, {}),
        ("5 <zehn und 20> 15", {"zehn": 1}, {}),
        ("", {}, {}),
    ],
)
def test_tag_counts(text: str, starts: dict[str, int], ends: dict[str, int]) -> None:
    assert h.tag_counts(text) == (starts, ends)


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("ab 12", 4),
        ("<p>ab</p> <b>c</b>", 3),
        ('<a href="xyz">a</a>', 1),
        ("a <!-- hidden --> b", 2),
        ("<script>var x;</script>z", 1),
        ("&amp;", 3),
        ("a &amp; b", 5),
        ("5 <zehn und 20> 15", 3),
        ("a <!-- x", 2),
        ("", 0),
    ],
)
def test_visible_alnum(text: str, count: int) -> None:
    assert h.visible_alnum(text) == count
