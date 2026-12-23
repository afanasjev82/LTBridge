"""Tests for ``ltbridge.core.added_tags``: formatting tags that an answer added to a text
without markup.

Texts are written or generated here; none is client text.
"""

from __future__ import annotations

import random
import time
from html.parser import HTMLParser

import pytest
from ltbridge.core import added_tags
from ltbridge.core.added_tags import drop_added_tags
from ltbridge.core.html_tree import has_markup, stray_markup_count

INLINE = ["b", "strong", "i", "em", "u", "span"]
BLOCK = ["p", "div", "br", "ul", "li", "h1", "h2", "h3", "h4", "h5", "h6"]
#: A source with no markup and no ``<``.
PLAIN = "One two three."


# --- the two answers of the engine that were refused ------------------------------------------


def test_inline_tags_of_a_one_line_text_are_removed() -> None:
    source = "Connector: HDMI female u003c-u003e USB-C male Color: Black"
    answer = "Pistik: HDMI-pesa <u>USB-C-pistik</u>\nVarv: must"
    assert drop_added_tags(source, answer) == "Pistik: HDMI-pesa USB-C-pistik\nVarv: must"


def test_a_list_made_of_a_text_that_lost_its_brackets_becomes_lines() -> None:
    source = "pFeatures: /p ul liSmall size, fits any bag; liLong life battery; /ul"
    answer = (
        "<b>Omadused:</b>\n<ul>\n  <li>Vaike suurus, mahub igasse kotti;</li>\n"
        "  <li>Pika elueaga aku;</li>\n</ul>"
    )
    assert drop_added_tags(source, answer) == (
        "Omadused:\nVaike suurus, mahub igasse kotti;\nPika elueaga aku;"
    )


# --- allowed names ----------------------------------------------------------------------------


def test_only_these_names_are_allowed() -> None:
    assert frozenset(INLINE) == added_tags.INLINE_TAGS
    assert frozenset(BLOCK) == added_tags.BLOCK_TAGS


@pytest.mark.parametrize("name", INLINE)
def test_an_inline_tag_leaves_nothing_in_its_place(name: str) -> None:
    assert drop_added_tags(PLAIN, f"one<{name}>two</{name}>three") == "onetwothree"
    assert drop_added_tags(PLAIN, f"one <{name}>two</{name}>, three") == "one two, three"


@pytest.mark.parametrize("name", BLOCK)
def test_a_block_tag_between_two_words_leaves_one_line_break(name: str) -> None:
    assert drop_added_tags(PLAIN, f"one<{name}>two") == "one\ntwo"
    assert drop_added_tags(PLAIN, f"one</{name}>two") == "one\ntwo"
    assert drop_added_tags(PLAIN, f"one</{name}><{name}>two") == "one\ntwo"


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("<B>one</B> two", "one two"),
        ("one<BR>two", "one\ntwo"),
        ("one<Li>two</lI>", "one\ntwo"),
        ("one<br/>two", "one\ntwo"),
        ("one<br />two", "one\ntwo"),
        ("one<br / >two", "one\ntwo"),
        ("<b >one</b\t> two", "one two"),
        ("<b\n>one</b\n> two", "one two"),
        ("<b/>one two", "one two"),
        ("one</br>two", "one\ntwo"),
    ],
)
def test_case_slash_and_white_space_inside_a_tag(answer: str, expected: str) -> None:
    assert drop_added_tags(PLAIN, answer) == expected


# --- white space ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        # A block tag beside white space puts nothing in its place.
        ("one<br> two", "one two"),
        ("one <br>two", "one two"),
        ("one <br> two", "one  two"),
        ("one<br>\ntwo", "one\ntwo"),
        # Tags side by side are one place, whatever their order.
        ("one<br><br>two", "one\ntwo"),
        ("one</b></p><p><i>two", "one\ntwo"),
        ("one<br></b>two", "one\ntwo"),
        ("one<b><i>two</i></b>", "onetwo"),
        ("one <i><br>two", "one two"),
        ("<p>one<br></p>", "one"),
        # A line that held only removed tags goes with its line break.
        ("<ul>\none\n</ul>", "one"),
        ("<ul>\none\n</ul>\n", "one\n"),
        ("one\n  <ul> <li>\ntwo", "one\ntwo"),
        ("one\n<br>\n<br>\ntwo", "one\ntwo"),
        ("one\r\n<ul>\r\n  <li>two</li>\r\n</ul>", "one\r\ntwo"),
        ("one\r<ul>\rtwo", "one\rtwo"),
        ("<b></b>", ""),
        # The indentation before a removed tag goes, every other one stays.
        ("  <li>one</li>\n\t<li>two</li>", "one\ntwo"),
        ("  one\n    two <b>three</b>", "  one\n    two three"),
        ("  <li> one", " one"),
        # A blank line of the answer stays.
        ("<p>one</p>\n\n<p>two</p>", "one\n\ntwo"),
        ("<p>one</p>\n  \n<p>two</p>", "one\n  \ntwo"),
        ("one\n\n<ul>\n<li>two</li>\n</ul>", "one\n\ntwo"),
        ("one <b>two</b>  \n", "one two  \n"),
    ],
)
def test_white_space_after_the_removal(answer: str, expected: str) -> None:
    assert drop_added_tags(PLAIN, answer) == expected


# --- refused ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [
        "Use the &lt;b&gt; tag",
        "Use the &LT;b&GT; tag",
        "Use the &#60;b&#62; tag",
        "Use the &#x3C;b&#x3e; tag",
        "Use the &lt b tag",
        "Use the <b> tag",
        "5 < 10",
    ],
)
def test_a_source_that_can_show_a_bracket_is_refused(source: str) -> None:
    """The ``<b>`` of the answer can be visible text of the source: its removal would lose it."""
    assert drop_added_tags(source, "Kasuta <b> silti") is None


@pytest.mark.parametrize("answer", ["", "one two", "one &lt;b&gt; two", "one > two"])
def test_an_answer_without_a_removed_tag_is_refused(answer: str) -> None:
    assert drop_added_tags(PLAIN, answer) is None


@pytest.mark.parametrize(
    "bad",
    [
        # Attribute text, on a start tag or an end tag.
        '<b class="x">two</b>',
        "<b hidden>two</b>",
        "<b/hidden>two</b>",
        "<b / />two</b>",
        "<b =>two</b>",
        "<b>two</b hidden>",
        '<br clear="all">',
        # Names that are not allowed.
        *("<ol>", "</ol>", "<ol><li>two</li></ol>", "10<sup>6</sup>", "H<sub>2</sub>O"),
        *('<a href="/x">two</a>', "<a>two</a>", '<img src="x">', "<img>", "<hr>"),
        *("<table>", "<tr>", "<td>two</td>", "<th>", "<tbody>", "<s>two</s>", "<del>two</del>"),
        *("<code>two</code>", "<pre>two</pre>", "<h7>two</h7>", "<h>", "<section>", "<svg>"),
        *("<title>two</title>", "<textarea>", "<template>", "<plaintext>", "<select>", "<font>"),
        # Names that only start as an allowed one.
        *("<b_>two", "<b:x>two", "<b-x>two", '<b">two', "<b.>two", "</b_>two", "<li\u00a0>two"),
        # Opaque markup.
        *("<!-- two -->", "<!-->", "<!doctype html>", "<![CDATA[two]]>", "<?two?>", "<!two>"),
        *("<script>two</script>", "<script/>", "<style>two</style>"),
        # A "<" that is text for the tokenizer.
        *("< Back", "5 < 10", "<3", "two <", "two <b", "two </", "two </b", "<!-- two", "</ two>"),
        *("<script>two", "<>", "</>", "<b<i>two</i>", "<\u017fpan>two"),
        # Brackets that the removal of a tag would join to new markup.
        *("<<b>script>", "<<b></b>script>two<<b></b>/script>", "<scr<b>ipt>two", "<<b>!-- two"),
    ],
)
def test_one_token_that_is_not_allowed_refuses_the_answer(bad: str) -> None:
    assert drop_added_tags(PLAIN, bad) is None
    assert drop_added_tags(PLAIN, f"<b>one</b> {bad}") is None
    assert drop_added_tags(PLAIN, f"{bad} <b>one</b>") is None


def test_a_long_run_of_white_space_in_a_tag_takes_linear_time() -> None:
    """MUTATION: the end of a tag without possessive quantifiers -> observed red (seconds)."""
    spaces = " " * 100_000
    t0 = time.perf_counter()
    assert drop_added_tags(PLAIN, f"<b{spaces}x>two</b>") is None
    assert drop_added_tags(PLAIN, f"<b{spaces}/{spaces}>two</b>") == "two"
    assert time.perf_counter() - t0 < 1.0


@pytest.mark.parametrize("bad", ["< Back", "5 < 10", "two <", "two <b", "<<b>script>", "</ two>"])
def test_a_bracket_outside_a_tag_is_refused_by_its_own_rule(
    bad: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The comparison of the visible text refuses these answers too; here it is off."""
    monkeypatch.setattr(added_tags, "_visible", lambda text: "")
    assert drop_added_tags(PLAIN, f"<b>one</b> {bad}") is None
    assert drop_added_tags(PLAIN, "<b>one</b> two") == "one two"


@pytest.mark.parametrize(
    "answer",
    ["&<b>lt;</b>b&<b>gt;</b>", "&am<i>p;</i> two", "&#6<b>5;</b>", "&not<b>in;</b>", "&<b>nbsp;"],
)
def test_a_removal_that_would_join_a_character_reference_is_refused(answer: str) -> None:
    """A browser shows ``&<b>lt;</b>`` as ``&lt;`` and ``&lt;`` as ``<``."""
    assert drop_added_tags(PLAIN, answer) is None


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("<b>one &amp; two</b>", "one &amp; two"),
        ("&amp;<b>lt;</b>", "&amp;lt;"),
        ("&<br>lt;", "&\nlt;"),
        ("R&<b>D</b>", "R&D"),
    ],
)
def test_whole_character_references_stay_as_they_are(answer: str, expected: str) -> None:
    assert drop_added_tags(PLAIN, answer) == expected


# --- property: the visible text stays, no markup comes out ------------------------------------

SEED = 7
CASES = 6000

_TEXTS = [
    *("one", "two", "a", "B", "5", "10", "~", "-", "\u00e4\u00f5", "\u0434\u0430", "\u5b57"),
    *("&amp;", "&nbsp;", "&", "lt;", "amp;", "#65;", "&#", "&l", "t;", "&lt;", "&gt", "not", "in;"),
    *(">", "/", "!--", "script", '"', "=", "b"),
]
_SPACES = [" ", " ", "  ", "\n", "\n", "\n\n", "\r\n", "\t", "\n  ", "\u00a0", "\n \n"]
_FORMS = ["<{0}>", "</{0}>", "<{0}/>", "<{0} />", "</{0}\n>"]
_INLINE_TAGS = [form.format(name) for name in [*INLINE, "B"] for form in _FORMS]
_BLOCK_TAGS = [form.format(name) for name in [*BLOCK, "Li", "BR"] for form in _FORMS]
_OTHER = ["<", "<", "<ol>", "<sup>", '<b x="1">', "<!-- c -->", "<script>x</script>", "<b", "< "]


class _Browser(HTMLParser):
    """The text of a document, read by the parser of the standard library: a reading that
    shares no code with ``html_tree``."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.data: list[str] = []

    def handle_data(self, data: str) -> None:
        self.data.append(data)


def _visible(text: str) -> str:
    """What a browser shows of ``text``, without its white space."""
    browser = _Browser()
    browser.feed(text)
    browser.close()
    return "".join("".join(browser.data).split())


def _answer(rng: random.Random) -> str:
    other = 0.03 if rng.random() < 0.4 else 0.0
    out: list[str] = []
    for _ in range(rng.randint(1, 14)):
        roll = rng.random()
        if roll < other:
            out.append(rng.choice(_OTHER))
        elif roll < 0.4:
            out.append(rng.choice(rng.choice([_INLINE_TAGS, _BLOCK_TAGS])))
        elif roll < 0.65:
            out.append(rng.choice(_SPACES))
        else:
            out.append(rng.choice(_TEXTS))
    return "".join(out)


def _words(answer: str) -> list[str]:
    """The words of ``answer`` with nothing for an inline tag and a space for a block tag."""
    for tag in _INLINE_TAGS:
        answer = answer.replace(tag, "")
    for tag in _BLOCK_TAGS:
        answer = answer.replace(tag, " ")
    return answer.split()


def test_the_visible_text_stays_and_no_markup_comes_out() -> None:
    rng = random.Random(SEED)
    cleaned_count = refused = 0
    for case in range(CASES):
        answer = _answer(rng)
        cleaned = drop_added_tags(PLAIN, answer)
        if cleaned is None:
            refused += 1
            continue
        cleaned_count += 1
        assert "<" in answer, case
        assert "<" not in cleaned, (case, answer)
        assert not has_markup(cleaned), (case, answer)
        assert stray_markup_count(cleaned) == 0, (case, answer)
        assert _visible(cleaned) == _visible(answer), (case, answer)
        # Two words with a block tag or white space between them never become one word.
        assert cleaned.split() == _words(answer), (case, answer)
    assert cleaned_count > CASES // 3
    assert refused > CASES // 20
