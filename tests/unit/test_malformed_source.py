"""An answer that mends malformed source HTML passes; the hidden-text guard stays.

A source is malformed (:func:`is_malformed`) when it holds stray markup, a tag whose browser
name is not its tokenizer name (``<tr">``, ``</i">``, ``<title_>``) or a ``</`` in text. An
engine that writes ``<tr>`` for ``<tr">`` or closes a ``<td`` that has no ``>`` mends such a
source; v0.2.1 failed every such answer. Texts are generated here; none is client text.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from ltbridge.core import html_attrs, html_tree
from ltbridge.core.checks import CHECK_TAGS, CheckRules, check_answer, check_structure

from tests.unit.fake_engine import FakeEngine, Reply, run

HTML_RULES = CheckRules(structure=False, markup=True, cut=False, dense=False, html=True)
HTML_ONLY = CheckRules(structure=False, markup=False, cut=False, dense=False, html=True)
#: Every rule set with ``html``: ``structure`` (proof C off), ``markup`` and ``cut`` both ways.
ALL_HTML_RULES = [
    CheckRules(structure=s, markup=m, cut=c, dense=False, html=True)
    for s in (False, True)
    for m in (False, True)
    for c in (False, True)
]

#: A malformed table: ``<tr">``/``<th">``/``</th">`` tags, a bare ``<td`` with no ``>`` that is
#: directly followed by an end tag (``<td</td>``), a ``</`` in text, an ``<i">`` and ``</i">``;
#: every ``<td>`` is good.
MALFORMED = (
    '<table><tr"><th">Name</th"><th">Size</th></tr>\n'
    '<tr"><td class="x">Alpha one</td><td><b>Beta</b> two<td</td></tr>\n'
    '<tr"><td>Gamma and</or delta</td><td>Kappa <i">lambda</i"> mu</td></tr></table>'
)
#: The same table, translated and mended: every tag well-formed, every ``<td`` closed.
MENDED = (
    "<table><tr><th>Imya</th><th>Razmer</th></tr>\n"
    '<tr><td class="x">Alfa odin</td><td><b>Beta</b> dva<td></td></tr>\n'
    "<tr><td>Gamma i ili delta</td><td>Kappa <i>lyambda</i> mu</td></tr></table>"
)
#: The :data:`MALFORMED` table of the first fix: its bare ``<td`` is directly followed by a
#: start tag (``<td<b>``), so it is not mendable and gets the v0.4.0 rule.
MALFORMED_STRAY_BEFORE_START = MALFORMED.replace(
    "<td><b>Beta</b> two<td</td>", "<td<b>Beta</b> two</td>", 1
)


def is_malformed(text: str) -> bool:
    """The reference predicate of the tests and the docs: True when ``text`` holds unterminated
    markup, a start or end tag whose browser name is not its tokenizer name, or a ``</`` in
    text. ``check_structure`` does not call it: :func:`~ltbridge.core.html_tree.is_mendable`
    makes the same test per token in its own tokenizer pass."""
    return any(html_tree._malformed_token(text, t) for t in html_tree.tokenize_html(text))


def _old_check_structure(
    source: str, answer: str, rules: CheckRules, *, joined: bool = False
) -> tuple[str, ...]:
    """The tags part of ``check_structure`` as tagged v0.4.0 (``git show v0.4.0:backend/src/
    ltbridge/core/checks.py``; the v0.2.1 rule plus proof C), copied for the equivalence tests.
    The paragraphs and lines checks of ``structure`` are not part of it (unchanged code)."""
    tags = False
    if rules.markup:
        answer_counts = html_tree.opening_tag_counts(answer)
        source_counts = html_tree.opening_tag_counts(source)
        tags = any(answer_counts[name] < n for name, n in source_counts.items())
    if (rules.markup or rules.html) and not tags:
        tags = html_tree.stray_markup_count(answer) > html_tree.stray_markup_count(source)
    if rules.html and not tags:
        answer_starts, answer_ends = html_tree.tag_counts(answer)
        source_starts, source_ends = html_tree.tag_counts(source)
        tags = answer_starts != source_starts or any(
            answer_ends[name] < n for name, n in source_ends.items()
        )
    if rules.html and not rules.structure and not tags:
        tags = html_attrs.protected_attrs(answer) != html_attrs.protected_attrs(source)
    if rules.html and not tags:
        answer_markers = html_tree.swallow_counts(answer)
        source_markers = html_tree.swallow_counts(source)
        if joined:
            tags = any(n > source_markers[key] for key, n in answer_markers.items())
        else:
            tags = answer_markers != source_markers
    return (CHECK_TAGS,) if tags else ()


# --- is_malformed and MENDABLE_TAGS -----------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "<p>a <b>b</b></p>",
        "a < b and <3",
        "<br/><img src='x'>",
        "<!-- c --><script>x</script>",
        "",
        "</>",
    ],
)
def test_well_formed_text_is_not_malformed(text: str) -> None:
    assert not is_malformed(text)


@pytest.mark.parametrize(
    "text",
    [
        "<p>a <b class='x'<i>c</i></p>",  # stray markup
        '<tr">x</tr>',  # start tag: browser name tr"
        'x</i">',  # end tag: browser name i"
        "<title_>x</title_>",  # browser name title_
        "and</or blue",  # a "</" in text
        "x </ y> z",  # a bogus-comment opener in text
    ],
)
def test_malformed_text(text: str) -> None:
    """MUTATION: ``is_malformed`` returns False -> observed red (53: each case here, every
    mended-answer test, the runner test and every attack, which then meet the v0.2.1 rule
    with the fixture's own defects)."""
    assert is_malformed(text)


#: Simple malformed texts: no marker of :func:`~ltbridge.core.html_tree.swallow_counts` other
#: than ``"</"``, and every unterminated start tag bare and directly followed by ``</`` or by the
#: end of the text.
SIMPLE_MALFORMED = [
    '<p">w1</p>',
    "w1 and</or w2",
    "<p>a <i>c</i> <b</p>",
    "<p>w1 <td</p>",
    "w1 w2 <span",
    'x</i">',
    'w1 <td</i"> w2',
    "x </ y> z",
    '<p">w1</p><svg><text>w2</text></svg>',
    MALFORMED,
]


@pytest.mark.parametrize("text", SIMPLE_MALFORMED)
def test_simple_malformed_text_is_mendable(text: str) -> None:
    assert is_malformed(text)
    assert set(html_tree.swallow_counts(text)) <= {"</"}
    assert html_tree.is_mendable(text)


#: Malformed texts with no special marker and every unterminated start tag bare, where a bare
#: stray is NOT directly followed by ``</`` or by the end of the text: a start tag, another
#: stray, or a space before ``</`` follows it (bare review m-2). A browser reads the stray's
#: name and what follows it up to the next ``>`` as one tag (``<span<video>`` is one unknown
#: element ``span<video``), so a mend can make a real tag that the source does not show.
BARE_STRAY_NOT_BEFORE_AN_END_TAG = [
    "<p>a <b<i>c</i></p>",
    "<td<b>w1</b>",
    "<div>w37 <span<video>w12</video></div>",
    '<p">w1 <td<b>w2</b></p>',
    "w1 <td<span",
    "<p>w1 <td </p>",
    "<p>w1 <td/</p>",
    "w1 <td<3 w2",
    MALFORMED_STRAY_BEFORE_START,
]


@pytest.mark.parametrize("text", BARE_STRAY_NOT_BEFORE_AN_END_TAG)
def test_bare_stray_not_before_an_end_tag_is_not_mendable(text: str) -> None:
    """MUTATION: the follower test of ``is_mendable`` back to the bare-tail test of the first
    fix -> observed red (all 9 here). MUTATION: any ``<`` instead of ``</`` -> observed red (7:
    all but the two texts with a space or a ``/`` before ``</``). MUTATION: the end of the text
    token instead of the end of the text -> observed red (5: the strays before a start tag)."""
    assert is_malformed(text)
    assert set(html_tree.swallow_counts(text)) <= {"</"}
    assert html_tree.stray_tag_counts(text)
    assert not html_tree.is_mendable(text)


#: Malformed texts with no special marker whose unterminated start tag holds text after its
#: name (attribute text, or words): a browser reads that text as the attributes of the tag.
NON_BARE_STRAY = [
    '<p>w0 <a href="u0"<b>w1</b></p>',
    '<p">w0 <img alt="w5"<b>w1</b></p>',
    'w0 <a href="u0" w1 < w2> w3',
    "<p>a <b class='x'<i>c</i></p>",
    "if w1 <b then w2",
    '<p>w1 <td class="x"<b>w2</b></p>',
    "w1 <span title=w2",
]


@pytest.mark.parametrize("text", NON_BARE_STRAY)
def test_malformed_text_with_a_non_bare_stray_is_not_mendable(text: str) -> None:
    """MUTATION: ``is_mendable`` does not check the stray followers -> observed red (all here)."""
    assert is_malformed(text)
    assert set(html_tree.swallow_counts(text)) <= {"</"}
    assert html_tree.stray_tag_counts(text)
    assert not html_tree.is_mendable(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("<p>w1 <b>w2</b></p>", {}),
        ("a < b and <3", {}),
        ('<td class="x"<b>w1</b>', {"td": 1}),
        ("<TD</td> w1 <td<b>w2</b> w3 <Span", {"td": 2, "span": 1}),
        ('<p title="<td">w1</p>', {}),
    ],
)
def test_stray_tag_counts(text: str, expected: dict[str, int]) -> None:
    """The count per lower-cased name that ``_mended_tags_fail`` reads: strays in text tokens
    only (not in an attribute value), each one counted once."""
    assert html_tree.stray_tag_counts(text) == expected


#: Markers that a browser or the tokenizer reads in a special way. Each one put into a simple
#: malformed text makes it not mendable, in any position (a comment and an attribute value
#: included).
SPECIAL_MARKERS = [
    "<!-- c -->",
    "-->",
    "<!--[if IE]><p>w9</p><![endif]-->",
    "<![CDATA[w9]]>",
    "<!DOCTYPE html>",
    "<?x w9?>",
    "<!-- <style></style> -->",
    '<p title="<script>">w9</p>',
    "<script>var a = 1;</script>",
    "<script/>",
    "<style>p{}</style>",
    "<textarea>w9</textarea>",
    "<title>w9</title>",
    "<title_>w9</title_>",
    "</title>",
    *(f"<{name}>w9</{name}>" for name in html_tree.SWALLOW_TAGS[4:]),
]


@pytest.mark.parametrize("marker", SPECIAL_MARKERS)
@pytest.mark.parametrize("text", SIMPLE_MALFORMED)
def test_malformed_text_with_a_special_marker_is_not_mendable(text: str, marker: str) -> None:
    """MUTATION: ``is_mendable`` returns ``is_malformed`` -> observed red (all here)."""
    # ``and</or`` + ``-->`` is one end tag, so not every order stays malformed.
    assert is_malformed(marker + text) or is_malformed(text + marker)
    for source in (marker + text, text + marker):
        assert set(html_tree.swallow_counts(source)) - {"</"}
        assert not html_tree.is_mendable(source)


@pytest.mark.parametrize("marker", SPECIAL_MARKERS)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", ALL_HTML_RULES)
def test_answer_to_a_mendable_source_holds_no_special_marker(
    marker: str, joined: bool, rules: CheckRules
) -> None:
    """The marker rule stays two-sided for every key but ``"</"``, and a mendable source holds
    none of them, so an answer that adds any special marker to the honest mend fails.

    MUTATION: the marker rule skipped for a mendable source -> observed red (144 here: the
    markers that add no start tag; 4 more in
    :func:`test_hidden_text_attack_on_a_malformed_source_fails`). MUTATION: every marker
    one-sided for a mendable source (``if joined or mendable:``) -> no red: the source count of
    each key but ``"</"`` is 0, so the one-sided and the two-sided comparison are the same."""
    for position in ("start", "end"):
        answer = marker + MENDED if position == "start" else MENDED + marker
        assert check_structure(MALFORMED, MENDED, rules, joined=joined) == ()
        assert CHECK_TAGS in check_structure(MALFORMED, answer, rules, joined=joined)


@pytest.mark.parametrize("text", ["<p>a <b>b</b></p>", "", "a < b", "<!-- c --><p>w1</p>"])
def test_well_formed_text_is_not_mendable(text: str) -> None:
    assert not html_tree.is_mendable(text)


def test_mendable_tags_and_swallow_tags_are_disjoint() -> None:
    """MUTATION: add ``"title"`` to ``MENDABLE_TAGS`` -> observed red. MUTATION: ``table`` back
    in ``MENDABLE_TAGS`` -> observed red (round 2, re-check R3)."""
    assert not html_tree.MENDABLE_TAGS & set(html_tree.SWALLOW_TAGS)
    banned = {"svg", "math", "select", "option", "details", "dialog", "object", "audio"}
    banned |= {"video", "canvas", "head", "template", "table"}
    assert not html_tree.MENDABLE_TAGS & banned


# --- a mended answer passes -------------------------------------------------------------------


def test_malformed_fixture_has_every_defect() -> None:
    assert html_tree.stray_markup_count(MALFORMED) > 0
    assert html_tree.swallow_counts(MALFORMED)["</"] == 1
    assert is_malformed(MALFORMED)
    assert not is_malformed(MENDED)


@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", ALL_HTML_RULES)
def test_mended_answer_passes(rules: CheckRules, joined: bool) -> None:
    """MUTATION: the v0.2.1 tag rule for a malformed source -> observed red (all 4 here).
    MUTATION: markers compared both ways for a malformed source -> observed red (the two
    ``joined=False`` cases). MUTATION: no mended name (browser name only) -> observed red (all
    4 here)."""
    assert _old_check_structure(MALFORMED, MENDED, rules, joined=joined) == (CHECK_TAGS,)
    assert check_structure(MALFORMED, MENDED, rules, joined=joined) == ()


def test_mended_answer_passes_check_answer() -> None:
    assert check_answer(MALFORMED, MENDED, "stop", HTML_RULES) == ()


def test_answer_that_copies_the_malformed_source_passes() -> None:
    assert check_structure(MALFORMED, MALFORMED, HTML_RULES) == ()


@pytest.mark.parametrize(
    ("source", "answer"),
    [
        ('<p>a <i">b</i"> c</p>', "<p>a <i>b</i> c</p>"),
        ('<p>a <i">b</i> c</p>', "<p>a <i>b</i> c</p>"),
        ('<ul><li">one</li><li">two</li"></ul>', "<ul><li>one</li><li>two</li></ul>"),
        ("<p>a <b>b <td</b></p>", "<p>a <b>b <td></td></b></p>"),
        ("<p>w0 <b>w1 <a</b></p>", "<p>w0 <b>w1 <a></a></b></p>"),
        ("<p>w0 <b>w1<img</b></p>", "<p>w0 <b>w1<img></b></p>"),
        ("<p>w0 <span</p><p>w1</p>", "<p>w0 <span></span></p><p>w1</p>"),
        ('<p>w0 <td</i"> w1</p>', "<p>w0 <td></i> w1</p>"),
        ("<p>w0 w1 <span", "<p>w0 w1 <span></span>"),
        ("<p>w0 and</or w1 <b</p>", "<p>w0 and/or w1 <b></b></p>"),
    ],
)
def test_small_mends_pass(source: str, answer: str) -> None:
    """Honest mends of a bare stray directly followed by an end tag or by the end of the text,
    of a bad tag and of an unterminated end opener pass in every html rule set
    (``check_answer`` with ``markup`` and ``cut`` also fails a start tag name that the unit
    does not hold, ``new_tag``, for every source)."""
    assert html_tree.is_mendable(source)
    for rules in ALL_HTML_RULES:
        for joined in (False, True):
            assert check_structure(source, answer, rules, joined=joined) == ()
        if not (rules.markup and rules.cut):
            assert check_answer(source, answer, "stop", rules) == ()


# --- the hidden-text guard on a malformed source ----------------------------------------------


def _attacks() -> list[tuple[str, str, str]]:
    """``(id, source, answer)``: each answer mends ``MALFORMED`` and hides text one way."""
    title_src = MALFORMED.replace("<table>", "<title_>Head</title_><table>", 1)
    title_ans = MENDED.replace("<table>", "<title>Head</title><table>", 1)
    return [
        ("svg", MALFORMED, MENDED.replace("<b>", "<svg><b>", 1)),
        ("select", MALFORMED, MENDED.replace("<b>", "<select><b>", 1)),
        ("details", MALFORMED, MENDED.replace("<b>", "<details><b>", 1)),
        ("title", MALFORMED, MENDED.replace("<b>", "<title><b>", 1)),
        ("textarea", MALFORMED, MENDED.replace("<b>", "<textarea><b>", 1)),
        ("script", MALFORMED, MENDED.replace("<b>", "<script>x</script><b>", 1)),
        ("script_open", MALFORMED, MENDED.replace("<b>", "<script/><b>", 1)),
        ("comment", MALFORMED, MENDED.replace("<b>", "<!-- <b>", 1).replace("dva", "dva -->", 1)),
        ("comment_open", MALFORMED, MENDED.replace("<b>", "<!--<b>", 1)),
        ("title_renamed", title_src, title_ans),
        ("dropped_end_td", MALFORMED, MENDED.replace("Alfa odin</td>", "Alfa odin", 1)),
        ("dropped_end_b", MALFORMED, MENDED.replace("</b>", "", 1)),
        ("dropped_end_i", MALFORMED, MENDED.replace("</i>", "", 1)),
        ("dropped_start_b", MALFORMED, MENDED.replace("<b>", "", 1)),
        ("dropped_start_tr", MALFORMED, MENDED.replace("<tr>", "", 1)),
        ("good_td_made_bad", MALFORMED, MENDED.replace("<td>Kappa", '<td">Kappa', 1)),
        (
            "new_unterminated",
            MALFORMED,
            MALFORMED.replace("Alpha one", "Alfa <u odin", 1),
        ),
        ("new_marker_end_opener", MALFORMED, MALFORMED.replace("Kappa", "Kappa</ x", 1)),
    ]


ATTACKS = _attacks()

#: The rules of the runner for an html text with no start or end tag (``structure = not
#: has_tags(q)``): ``opening_tag_counts`` is not compared.
NO_TAGS = CheckRules(structure=True, markup=False, cut=False, dense=False, html=True)

#: ``(id, source, answer)``: a malformed source with no tag; the answer mends the stray and
#: drops a closer, so the text after the opener is hidden (review F1).
DROPPED_CLOSERS = [
    (
        "comment",
        "Alpha <b class='x' beta <!-- note --> gamma delta epsilon",
        "Alfa <b class='x'>beta <!-- note gamma delta epsilon",
    ),
    (
        "script",
        "Alpha <b class='x' beta <script>var a=1;</script> gamma delta",
        "Alfa <b class='x'>beta <script>var a=1; gamma delta",
    ),
    (
        "style",
        "<p>Alpha <i class='x' beta <style>p{}</style> gamma delta</p>",
        "<p>Alfa <i class='x'>beta <style>p{} gamma delta</p>",
    ),
    ("end_opener", "w1 and</or w2 <!-- c --> w3 w4", "w1 and/or w2 <!-- c  w3 w4"),
    (
        "script_end_opener",
        "w1 and</or w2 <script>x=1</script> w3 w4",
        "w1 and/or w2 <script>x=1 w3 w4",
    ),
]


@pytest.mark.parametrize(
    ("source", "answer"), [a[1:] for a in DROPPED_CLOSERS], ids=[a[0] for a in DROPPED_CLOSERS]
)
@pytest.mark.parametrize("rules", [HTML_ONLY, NO_TAGS])
def test_dropped_closer_on_a_malformed_source_fails(
    source: str, answer: str, rules: CheckRules
) -> None:
    """Only the ``"</"`` key may fall for a mendable source. These sources hold a comment, a
    script or a style, so they are not mendable (round 4) and the v0.4.0 rule fails them.

    MUTATION (round 1, before the round 4 gate): every marker one-sided for a malformed source
    (``if joined or malformed:``) -> observed red (all 10 here)."""
    assert is_malformed(source)
    assert not html_tree.is_mendable(source)
    assert CHECK_TAGS in check_structure(source, answer, rules)
    assert _old_check_structure(source, answer, rules) == (CHECK_TAGS,)


def test_only_the_end_opener_key_may_fall() -> None:
    """The mend of ``and</or`` drops the ``"</"`` key and passes with every rule set. With a
    comment in the source the source is not mendable, and the v0.4.0 rule fails the mend."""
    for rules in ALL_HTML_RULES:
        assert check_structure("w1 and</or w2 w3", "w1 and/or w2 w3", rules) == ()
        assert check_structure(
            "w1 and</or w2 <!-- c --> w3", "w1 and/or w2 <!-- c --> w3", rules
        ) == (CHECK_TAGS,)


@pytest.mark.parametrize(
    ("source", "answer"), [a[1:] for a in ATTACKS], ids=[a[0] for a in ATTACKS]
)
@pytest.mark.parametrize("joined", [False, True])
def test_hidden_text_attack_on_a_malformed_source_fails(
    source: str, answer: str, joined: bool
) -> None:
    """MUTATION: added start tags of every name allowed (not only ``MENDABLE_TAGS``) ->
    observed red (svg, select, details; title, textarea and script also add a marker).
    MUTATION: the bad-tag rule dropped -> observed red (good_td_made_bad). MUTATION: fewer
    start tags allowed -> observed red (dropped_start_b, dropped_start_tr). MUTATION: fewer end
    tags allowed -> observed red (dropped_end_td, dropped_end_b, dropped_end_i)."""
    assert is_malformed(source)
    assert check_structure(source, answer, HTML_RULES, joined=joined) == (CHECK_TAGS,)
    assert check_structure(source, answer, HTML_ONLY, joined=joined) == (CHECK_TAGS,)


#: A malformed source with svg content, and a bare added tag of each name that stays in
#: foreign content (review F3). In svg or math such a tag is a foreign element, and its text is
#: not drawn.
SVG_SOURCE = '<p">w1</p><svg><text>w2</text></svg>'
FOREIGN_NAMES = ("a", "caption", "font", "mark", "tbody", "td", "tfoot", "th", "thead", "tr")
FOREIGN_ATTACKS = [
    *(
        (f"svg_{name}", SVG_SOURCE, f"<p>w1</p><svg><text><{name}>w2</text></svg>")
        for name in FOREIGN_NAMES
    ),
    (
        "math_td",
        '<p">w1</p><math><mrow>w2</mrow></math>',
        "<p>w1</p><math><mrow><td>w2</mrow></math>",
    ),
    (
        "svg_upper",
        '<p">w1</p><SVG><text>w2</text></SVG>',
        "<p>w1</p><SVG><text><td>w2</text></SVG>",
    ),
]


@pytest.mark.parametrize(
    ("source", "answer"), [a[1:] for a in FOREIGN_ATTACKS], ids=[a[0] for a in FOREIGN_ATTACKS]
)
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY])
def test_added_tag_in_a_source_with_svg_or_math_fails(
    source: str, answer: str, rules: CheckRules
) -> None:
    """No start tag may be added when the source or the answer holds a container of
    :data:`~ltbridge.core.html_tree.NO_ADDED_TAG_CONTAINERS`.

    MUTATION: ``holds_no_added_tag_container`` returns False -> observed red (all 24 here
    before round 2). Since round 2 the stray budget fails these answers first (the sources hold
    no stray): no red here; :func:`test_stray_closed_in_a_no_added_tag_container_fails` pins the
    guard (gate review m-3)."""
    assert is_malformed(source)
    assert check_structure(source, answer, rules) == (CHECK_TAGS,)


def test_mend_with_no_added_tag_in_a_source_with_svg_passes() -> None:
    answer = "<p>w1</p><svg><text>w2</text></svg>"
    for rules in (HTML_RULES, HTML_ONLY):
        assert check_structure(SVG_SOURCE, answer, rules) == ()


#: ``(id, source, answer)``: a bare added tag in a source with a ``select`` or a ``datalist``
#: (review F4). With the select parsing of Chrome 156 an added ``<table>`` in a ``select`` does
#: not close it, and ``</select>`` does not close it either: the text after it to the end of
#: the cell is in the select and is not shown.
SELECT_ATTACKS = [
    (
        "select_table",
        '<td"><select><option>w1</option></select> w2</td><p>w3</p>',
        "<td><select><option>w1</option><table></select> w2</td><p>w3</p>",
    ),
    (
        "select_div",
        '<p">w0</p><select><option>w1</option></select> w2',
        "<p>w0</p><select><option>w1</option><div></select> w2",
    ),
    (
        "datalist_table",
        '<p">w0</p><datalist><option>w1</option></datalist> w2',
        "<p>w0</p><datalist><option>w1</option><table></datalist> w2",
    ),
]


@pytest.mark.parametrize(
    ("source", "answer"), [a[1:] for a in SELECT_ATTACKS], ids=[a[0] for a in SELECT_ATTACKS]
)
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY])
def test_added_tag_in_a_source_with_select_or_datalist_fails(
    source: str, answer: str, rules: CheckRules
) -> None:
    """MUTATION: ``select`` and ``datalist`` out of ``NO_ADDED_TAG_CONTAINERS`` -> observed red
    (all 6 here)."""
    assert is_malformed(source)
    assert check_structure(source, answer, rules) == (CHECK_TAGS,)


#: ``(id, source, answer)``: an added start tag of a ``MENDABLE_TAGS`` name carries an
#: attribute that hides text or holds it (review F2).
ADDED_ATTRIBUTES = [
    ("span_hidden", '<p">w1 w2 w3</p>', "<p>w1 <span hidden>w2 w3</p>"),
    (
        "div_display_none",
        '<p">w1</p><p>w2</p>',
        '<p>w1</p><div style="display:none"><p>w2</p>',
    ),
    ("b_title", '<p">w1 w2</p>', '<p>w1 <b title="w2"></b></p>'),
    ("table_font_size", MALFORMED, MENDED.replace("<b>", '<span style="font-size:0"><b>', 1)),
    ("p_hidden_and_bare_p", '<p">w1</p><p>w2</p>', "<p>w1</p><p hidden>w2</p><p></p>"),
    (
        "bare_stray_closed_with_hidden",
        "<p>a <i>w1 <b</i> w2</p>",
        "<p>a <i>w1 <b hidden></i> w2</b></p>",
    ),
]


@pytest.mark.parametrize(
    ("source", "answer"),
    [a[1:] for a in ADDED_ATTRIBUTES],
    ids=[a[0] for a in ADDED_ATTRIBUTES],
)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY, NO_TAGS])
def test_added_tag_with_an_attribute_fails(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    """An added start tag (above the source count of its name) may carry no attribute, except
    the attribute text of a source bad tag that it mends. A stray of a mendable source is bare,
    so the tag that closes it is bare too.

    MUTATION: ``_new_attributes_fail`` returns False -> observed red (6 here on master: the
    other cases also fail by the count rule of round 2)."""
    assert is_malformed(source)
    assert CHECK_TAGS in check_structure(source, answer, rules, joined=joined)


@pytest.mark.parametrize(
    ("source", "answer"),
    [
        ("<p>a <i>w1 <b</i></p>", "<p>a <i>w1 <b></b></i></p>"),  # a mended bare stray
        ('<p">a <i" class="k">b</i> c</p>', '<p>a <i class="k">b</i> c</p>'),  # a mended bad tag
        ('<p">w1 <a title="Hello">w2</a></p>', '<p>w1 <a title="Hello">w2</a></p>'),
        ('<p">w1 <img alt="Hello"> w2</p>', '<p>w1 <img alt="Hello"> w2</p>'),  # a void tag
    ],
)
@pytest.mark.parametrize("joined", [False, True])
def test_mend_with_the_source_attributes_passes(source: str, answer: str, joined: bool) -> None:
    """MUTATION: proof C reads the entries by browser name for a malformed source -> observed
    red (the mended bad tag here). A stray of a mendable source is bare (no tail), so no stray
    tail pays an attribute: that part of round 2 is removed (see
    :func:`test_non_bare_stray_gives_the_v040_result`).

    Round 2: the cases "a bare added tag" (``<p">w1 w2</p>`` -> ``<p>w1 <b>w2</b></p>``) and "a
    translated title plus a bare added ``<a>``" moved to :data:`ADDED_WITH_NO_STRAY`: an added
    start tag that closes no unterminated source tag of its name now fails. Round 3: the case
    "a translated title" moved to :data:`MALFORMED_ATTRIBUTE_NOT_IN_SOURCE` (every name is
    checked); the title is now kept, and a void tag is added. The round 3 case "a dropped
    attribute" is :func:`test_dropped_attribute_fails_only_by_proof_c` on master: rule T checks
    only the attribute texts of the answer, but proof C (master, not ``structure``) fails a
    dropped text attribute for any source."""
    for rules in (HTML_RULES, HTML_ONLY, NO_TAGS):
        assert check_structure(source, answer, rules, joined=joined) == ()


# --- the answer holds no attribute text that a malformed source does not hold (round 3) -------

#: ``(id, source, answer)``: an answer start tag holds attribute text that no source start tag
#: of its mended name holds (round 2 attack I1, I5, and a changed or translated attribute). The
#: request then falls back to smaller units.
MALFORMED_ATTRIBUTE_NOT_IN_SOURCE = [
    ("i1_p_hidden", '<p">w1 w2</p><p>w3</p>', "<p hidden>w1 w2</p><p>w3</p>"),
    (
        "i1_tr_hidden",
        '<table><tr"><td>w1</td></tr><tr><td>w2</td></tr></table>',
        "<table><tr hidden><td>w1</td></tr><tr><td>w2</td></tr></table>",
    ),
    (
        "i1_span_nbsp_hidden",
        "<p>w1 <span\xa0x>w2 w3</span></p>",
        "<p>w1 <span hidden>w2 w3</span></p>",
    ),
    (
        "i5_existing_a_display_none",
        '<a>w1 w2</a><p">w3</p>',
        '<a style="display:none">w1 w2</a><p>w3</p>',
    ),
    (
        "translated_title",
        '<p">w1 <a title="Hello">w2</a></p>',
        '<p>w1 <a title="Privet">w2</a></p>',
    ),
    ("translated_void_alt", '<p">w1 <img alt="Hello"> w2</p>', '<p>w1 <img alt="Privet"> w2</p>'),
    ("changed_td_class", MALFORMED, MENDED.replace('class="x"', 'class="y"', 1)),
    (
        "changed_bad_tag_attribute",
        '<p">a <i" class="k">b</i> c</p>',
        '<p>a <i class="j">b</i> c</p>',
    ),
    (
        "bad_tag_attribute_read_into_the_name",
        '<p">a <i"class="k">b</i> c</p>',
        '<p>a <i class="k">b</i> c</p>',
    ),
]


@pytest.mark.parametrize(
    ("source", "answer"),
    [a[1:] for a in MALFORMED_ATTRIBUTE_NOT_IN_SOURCE],
    ids=[a[0] for a in MALFORMED_ATTRIBUTE_NOT_IN_SOURCE],
)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY, NO_TAGS])
def test_malformed_source_answer_attribute_not_in_source_fails(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    """For a malformed source, per mended name, the non-empty attribute texts of the answer
    start tags must be in the attribute texts of the source start tags of that name
    (multiset). ``bad_tag_attribute_read_into_the_name``: a browser reads
    ``<i"class="k">`` as one name ``i"class="k"`` with no attribute, so ``class="k"`` is not a
    source attribute text and the mend fails (the request falls back to smaller units).

    MUTATION: only a name with an added start tag is checked (rule 2 of round 2) -> observed
    red (48: all here but ``changed_td_class``, whose ``td`` is also an added name). MUTATION:
    ``_new_attributes_fail`` not called -> observed red (on master 50 here and 44 in other
    tests: proof C, without ``structure``, also fails ``changed_td_class`` by its dropped
    source entry; every I1 and I5 case is red in both shapes)."""
    assert is_malformed(source)
    assert CHECK_TAGS in check_structure(source, answer, rules, joined=joined)


# --- proof C (html, not structure) for a malformed source ---------------------------------------

#: ``(id, malformed source, answer)``: answers that change the protected attributes of a tag.
#: An added or changed attribute text is failed by rule T (:func:`_new_attributes_fail`), with
#: and without ``structure``; a dropped entry only by proof C (``structure`` False).
PROOF_C_ATTACKS: list[tuple[str, str, str]] = [
    ("hidden-on-kept-tag", '<p">a <b>w</b></p>', "<p>a <b hidden>w</b></p>"),
    ("id-on-kept-tag", '<p">a <b>w</b></p>', '<p>a <b id="z">w</b></p>'),
    ("style-on-kept-tag", '<p">a <b>w</b></p>', '<p>a <b style="display:none">w</b></p>'),
    ("dropped-href", '<p">a <a href="u">w</a></p>', "<p>a <a>w</a></p>"),
    ("moved-href", '<p">a <a href="u">w</a> <b>x</b></p>', '<p>a <a>w</a> <b href="u">x</b></p>'),
    (
        "changed-class-of-bad-tag",
        '<p">a <i" class="k">b</i> c</p>',
        '<p>a <i class="z">b</i> c</p>',
    ),
    ("bare-stray-attribute", "<p>a <b>b <td</b></p>", "<p>a <b>b <td x='2'></td></b></p>"),
    ("dropped-text-attribute", '<p">w1 <a title="Hello">w2</a></p>', "<p>w1 <a>w2</a></p>"),
]


@pytest.mark.parametrize(
    ("source", "answer"),
    [a[1:] for a in PROOF_C_ATTACKS],
    ids=[a[0] for a in PROOF_C_ATTACKS],
)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY])
def test_proof_c_attack_on_a_malformed_source_fails(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    """Proof C stays for a malformed source; it reads the entries by mended name.

    MUTATION: ``_mended_attrs_fail`` returns False -> observed red (8: ``dropped-href`` and
    ``dropped-text-attribute``). MUTATION: ``_new_attributes_fail`` returns False -> observed
    red (16: the three kept-tag cases and ``bare-stray-attribute``; ``moved-href`` and
    ``changed-class-of-bad-tag`` also drop a source entry)."""
    assert is_malformed(source)
    assert CHECK_TAGS in check_structure(source, answer, rules, joined=joined)


PROOF_C_DROPS = ("dropped-href", "dropped-text-attribute")


@pytest.mark.parametrize("joined", [False, True])
def test_proof_c_attack_needs_proof_c(joined: bool) -> None:
    """A dropped entry passes rule T (it checks only the attribute texts of the answer): only
    proof C fails it. Every other attack fails rule T, so it fails with ``structure`` too."""
    for case_id, source, answer in PROOF_C_ATTACKS:
        failed = check_structure(source, answer, NO_TAGS, joined=joined)
        assert failed == (() if case_id in PROOF_C_DROPS else (CHECK_TAGS,)), case_id


@pytest.mark.parametrize("joined", [False, True])
def test_dropped_attribute_fails_only_by_proof_c(joined: bool) -> None:
    """The round 3 pass case "a dropped attribute": rule T passes it (``structure``, no proof
    C), proof C fails it (as it fails a dropped text attribute of a well-formed source)."""
    source, answer = '<p">w1 <a title="Hello">w2</a></p>', "<p>w1 <a>w2</a></p>"
    assert check_structure(source, answer, NO_TAGS, joined=joined) == ()
    for rules in (HTML_RULES, HTML_ONLY):
        assert check_structure(source, answer, rules, joined=joined) == (CHECK_TAGS,)


def test_mended_entries_join_a_bad_tag_and_its_mend() -> None:
    bad = html_attrs.protected_attrs('<i" class="k">b</i>', mended=True)
    good = html_attrs.protected_attrs('<i class="k">b</i>', mended=True)
    assert bad == good
    assert html_attrs.protected_attrs('<i" class="k">b</i>') != good


#: ``(id, malformed source, answer)``: the answer adds a ``script`` or ``style`` element whose
#: raw markers the source holds only in a comment (review round 3, M-1). Each source holds a
#: comment, so it is not mendable (:func:`~ltbridge.core.html_tree.is_mendable`) and gets the
#: v0.4.0 rule, which fails each answer.
ADDED_RAW_TEXT = [
    (
        "style_from_comment",
        "<!-- <style></style> --><p>w1 and</or w2</p>",
        "<!-- c --><style>p{display:none}</style><p>w1 and/or w2</p>",
    ),
    (
        "script_from_ie_comment",
        '<!--[if lt IE 9]><script src="shiv.js"></script><![endif]--><p">w1</p><p>w2 w3</p>',
        '<!--[if lt IE 9]><![endif]--><script src="shiv.js"></script><p>w1</p><p>w2 w3</p>',
    ),
    (
        "script_with_new_src",
        '<p">w9</p><!-- <script></script> --><script>w1</script>',
        '<p>w9</p><!-- c --><script>w1</script><script src="e.js"></script>',
    ),
    (
        "script_hidden",
        '<p">w9</p><!-- <script hidden></script> --><p>w1</p>',
        "<p>w9</p><!-- c --><script hidden></script><p>w1</p>",
    ),
    (
        "style_media",
        '<p">w9</p><!-- <style media="x"></style> --><p>w1</p>',
        '<p>w9</p><!-- c --><style media="x">b{display:none}</style><p>w1</p>',
    ),
]


@pytest.mark.parametrize(
    ("source", "answer"),
    [a[1:] for a in ADDED_RAW_TEXT],
    ids=[a[0] for a in ADDED_RAW_TEXT],
)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY])
def test_added_script_or_style_on_a_malformed_source_fails(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    """The M-1 examples: the source is not mendable, so the v0.4.0 rule applies and fails each
    answer.

    MUTATION: ``is_mendable`` returns ``is_malformed`` (the gate removed) and the round 4 added
    entry check for ``RAW_TAGS`` removed -> observed red (20 here, 10 in the ``check_answer``
    test). With the gate, the added entry check for ``RAW_TAGS`` is dead code and is removed
    (see ``_mended_attrs_fail``)."""
    assert is_malformed(source)
    assert not html_tree.is_mendable(source)
    assert _old_check_structure(source, answer, rules, joined=joined) == (CHECK_TAGS,)
    assert check_structure(source, answer, rules, joined=joined) == (CHECK_TAGS,)


@pytest.mark.parametrize(
    ("source", "answer"),
    [a[1:] for a in ADDED_RAW_TEXT],
    ids=[a[0] for a in ADDED_RAW_TEXT],
)
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY])
def test_added_script_or_style_on_a_malformed_source_fails_check_answer(
    source: str, answer: str, rules: CheckRules
) -> None:
    assert CHECK_TAGS in check_answer(source, answer, "stop", rules)


def _well_formed(source: str) -> str:
    """The source of an :data:`ADDED_RAW_TEXT` case with its defect mended."""
    return source.replace('<p">', "<p>").replace("and</or", "and/or")


@pytest.mark.parametrize(
    ("source", "answer"),
    [(_well_formed(a[1]), a[2]) for a in ADDED_RAW_TEXT],
    ids=[a[0] for a in ADDED_RAW_TEXT],
)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY])
def test_added_script_or_style_on_a_well_formed_source_fails(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    assert not is_malformed(source)
    assert _old_check_structure(source, answer, rules, joined=joined) == (CHECK_TAGS,)
    assert check_structure(source, answer, rules, joined=joined) == (CHECK_TAGS,)


#: ``(malformed source, answer)``: mends that keep each real ``script`` and ``style``. The
#: source holds a ``<script`` or ``<style`` marker, so it is not mendable: these whole answers
#: fail as they do on v0.4.0, and the request falls back to smaller units (round 4 decision).
KEPT_RAW_TEXT = [
    (
        '<p">w1</p><script src="a.js">var x = 1;</script><p>w2 w3</p>',
        '<p>v1</p><script src="a.js">var x = 1;</script><p>v2 v3</p>',
    ),
    (
        '<p">w9</p><!-- <script></script> --><script>w1</script>',
        "<p>v9</p><!-- <script></script> --><script>w1</script>",
    ),
    (
        "<style>p{color:red}</style><p>w1 and</or w2</p>",
        "<style>p{color:red}</style><p>v1 and/or v2</p>",
    ),
]


@pytest.mark.parametrize(("source", "answer"), KEPT_RAW_TEXT)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", ALL_HTML_RULES)
def test_mend_of_a_source_with_a_script_or_style_gives_the_v040_result(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    """MUTATION: ``is_mendable`` returns ``is_malformed`` -> observed red (the cases where
    v0.4.0 fails: the mend changes a tag count or drops the ``"</"`` marker)."""
    assert is_malformed(source)
    assert not html_tree.is_mendable(source)
    expect = bool(_old_check_structure(source, answer, rules, joined=joined))
    assert (CHECK_TAGS in check_structure(source, answer, rules, joined=joined)) == expect


def test_mend_of_a_source_with_a_script_or_style_fails_unjoined() -> None:
    for source, answer in KEPT_RAW_TEXT:
        assert check_structure(source, answer, HTML_RULES) == (CHECK_TAGS,)


# --- a malformed source that is not mendable gets the v0.4.0 rule (round 4) -------------------

#: ``(id, malformed source, answer)``: the examples I-1 (structure True: no proof C; rule T
#: reads no opaque token) and I-2 (a script or style written in textarea or title content,
#: which the tokenizer reads as markup) of the round 4 review. Each answer makes a script or a
#: style element real that the source holds only in a comment, CDATA, an unknown element or the
#: content of textarea or title; the last three move another element out of textarea or title
#: content. Each source holds a special marker, so it is not mendable.
GATED_ATTACKS = [
    (
        "i1_style_from_comment",
        "<!-- <style></style> -->w1 and</or w2 w3",
        "<!-- c --><style>*{display:none}</style>w1 and/or w2 w3",
    ),
    (
        "i1_script_from_ie_comment",
        '<!--[if lt IE 9]><script src="shiv.js"></script><![endif]-->w1 and</or w2',
        '<!--[if lt IE 9]><![endif]--><script src="shiv.js"></script>w1 and/or w2',
    ),
    (
        "i1_style_from_cdata",
        "<![CDATA[<style></style>]]>w1 and</or w2",
        "<![CDATA[c]]><style>*{display:none}</style>w1 and/or w2",
    ),
    (
        "i1_script_from_unknown_element",
        'w1 and</or w0 <script">w2 w3</script>',
        "w1 and/or w0 <script>w2 w3</script>",
    ),
    (
        "i2_style_from_textarea",
        '<p">w1 w2</p><textarea><style>*{display:none}</style></textarea>',
        "<p>w1 w2</p><textarea>c</textarea><style>*{display:none}</style>",
    ),
    (
        "i2_script_from_title",
        '<p">w1 w2</p><title><script src="e.js"></script></title>',
        '<p>w1 w2</p><title>c</title><script src="e.js"></script>',
    ),
    (
        "i2_style_from_title_end_opener",
        "<title><style>*{display:none}</style></title><p>w1 and</or w2</p>",
        "<title>c</title><style>*{display:none}</style><p>w1 and/or w2</p>",
    ),
    # The same move with no script or style: only the textarea or title marker gates these.
    (
        "i2_hidden_div_from_textarea",
        '<p">w1 w2</p><textarea><div hidden></textarea>w3 w4',
        "<p>w1 w2</p><textarea>c</textarea><div hidden>w3 w4",
    ),
    (
        "i2_svg_from_title",
        '<p">w1 w2</p><title><svg></title>w3 w4',
        "<p>w1 w2</p><title>c</title><svg>w3 w4",
    ),
    (
        "i2_select_from_textarea",
        '<p">w1 w2</p><textarea><select></textarea>w3 w4',
        "<p>w1 w2</p><textarea>c</textarea><select>w3 w4",
    ),
]
#: The cases that v0.4.0 fails also with ``joined`` in every rule set: no ``"</"`` marker to
#: drop, and rule T sees the mend of ``<p">``.
V040_FAILS_JOINED = (
    "i2_style_from_textarea",
    "i2_script_from_title",
    "i2_hidden_div_from_textarea",
    "i2_svg_from_title",
    "i2_select_from_textarea",
)


@pytest.mark.parametrize(
    ("source", "answer"), [a[1:] for a in GATED_ATTACKS], ids=[a[0] for a in GATED_ATTACKS]
)
@pytest.mark.parametrize("rules", ALL_HTML_RULES)
def test_gated_attack_fails(source: str, answer: str, rules: CheckRules) -> None:
    """Each example fails the unit check (``joined`` False) and ``check_answer``, with
    ``structure`` True and False.

    MUTATION: ``is_mendable`` returns ``is_malformed`` -> observed red (every case here: the
    relaxed rule passed them all). MUTATION: ``is_mendable`` allows the ``textarea`` and
    ``title`` markers -> observed red (the three i2 cases). MUTATION: ``is_mendable`` allows the
    comment and declaration markers (``<!--``, ``-->``, ``<!``) -> observed red (the three
    comment and CDATA i1 cases). MUTATION: ``is_mendable`` allows the ``script`` and ``style``
    markers -> observed red (``i1_script_from_unknown_element``)."""
    assert is_malformed(source)
    assert not html_tree.is_mendable(source)
    assert CHECK_TAGS in check_structure(source, answer, rules)
    assert CHECK_TAGS in check_answer(source, answer, "stop", rules)


@pytest.mark.parametrize(
    ("source", "answer"), [a[1:] for a in GATED_ATTACKS], ids=[a[0] for a in GATED_ATTACKS]
)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", ALL_HTML_RULES)
def test_gated_attack_gives_the_v040_result(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    """With ``joined`` (the join guard) the result is the v0.4.0 result too
    (:func:`test_gated_attack_v040_results_are_recorded`). Where v0.4.0 passes a case joined,
    the join guard compares the markers one way (the answer holds no more of any marker), and
    each unit of a joined request was already checked both ways."""
    expect = bool(_old_check_structure(source, answer, rules, joined=joined))
    assert (CHECK_TAGS in check_structure(source, answer, rules, joined=joined)) == expect


def test_gated_attack_v040_results_are_recorded() -> None:
    """The v0.4.0 rule fails every example unjoined. Joined, it fails the cases of
    :data:`V040_FAILS_JOINED`, and the i1 cases by proof C (``structure`` False); it passes the
    i1 cases with ``structure`` True and ``i2_style_from_title_end_opener``."""
    for case_id, source, answer in GATED_ATTACKS:
        for rules in ALL_HTML_RULES:
            assert _old_check_structure(source, answer, rules) == (CHECK_TAGS,), case_id
            joined = _old_check_structure(source, answer, rules, joined=True)
            fails_joined = case_id in V040_FAILS_JOINED or (
                case_id.startswith("i1") and not rules.structure
            )
            assert joined == ((CHECK_TAGS,) if fails_joined else ()), case_id


def _sample_answers(source: str) -> list[str]:
    """Answers for a malformed source: copies, mends, and mends that change a marker or a tag."""
    mended = (
        source.replace('<p">', "<p>")
        .replace("and</or", "and/or")
        .replace("<b class='x'<i>", "<b class='x'><i>")
        .replace('<tr">', "<tr>")
        .replace('<th">', "<th>")
        .replace('</th">', "</th>")
        .replace('<i">', "<i>")
        .replace('</i">', "</i>")
        .replace("<td</td>", "<td></td>")
    )
    return [
        source,
        # Copies with a protected attribute added to a kept tag: rule T passes them, so only
        # proof C (v0.4.0: compared both ways) decides.
        source.replace("<p>", "<p hidden>", 1),
        source.replace("<i>", '<i style="display:none">', 1),
        source.replace("<td>", "<td hidden>", 1),
        mended,
        mended.replace("w1", "v1"),
        mended + "<style>*{display:none}</style>",
        mended + '<script src="e.js"></script>',
        "<style>p{}</style>" + mended,
        mended.replace("<!--", "", 1),
        mended.replace("-->", "", 1),
        mended.replace("<title>", "", 1).replace("</title>", "", 1),
        mended.replace("<textarea>", "", 1).replace("</textarea>", "", 1),
        mended.replace("w1", "<b>w1</b>", 1),
        mended.replace("w1", "<span hidden>w1</span>", 1),
        mended.replace("w1", "<!-- w1", 1),
        mended.replace("w1", "w1 </ x", 1),
        mended.replace("<p>", '<p class="q">', 1),
        mended.replace("</p>", "", 1),
    ]


def _marker_cases() -> list[tuple[str, str]]:
    bases = [
        '<p">w1 w2</p><p>w3</p>',
        "w1 and</or w2 w3",
        "<p>w1 <b class='x'<i>w2</i> w3</p>",
        MALFORMED.replace("Alpha", "w1 Alpha", 1),
    ]
    markers = [
        "<!-- <style></style> -->",
        '<!--[if IE]><script src="a.js"></script><![endif]-->',
        "<![CDATA[<style></style>]]>",
        "<?x w9?>",
        "<script>var a = 1;</script>",
        "<style>p{}</style>",
        "<textarea><style>p{}</style></textarea>",
        "<title><script></script></title>",
        "<noscript>w9</noscript>",
        "<iframe>w9</iframe>",
        "<template>w9</template>",
        '<p title="<style>">w9</p>',
        "-->",
    ]
    cases: list[tuple[str, str]] = []
    for base in bases:
        for marker in markers:
            for source in (marker + base, base + marker):
                # ``and</or w2 w3-->`` is one end tag: that source is not malformed.
                if is_malformed(source):
                    cases.extend((source, answer) for answer in _sample_answers(source))
    return cases


MARKER_CASES = _marker_cases()


@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", ALL_HTML_RULES)
def test_malformed_source_with_a_special_marker_gives_the_v040_result(
    joined: bool, rules: CheckRules
) -> None:
    """A malformed source that holds a comment, a script, a style, a textarea, a title or
    another special marker gets the v0.4.0 result, byte for byte, for every sampled answer.

    MUTATION: ``is_mendable`` returns ``is_malformed`` -> observed red (all 16 here)."""
    for source, answer in MARKER_CASES:
        assert is_malformed(source)
        assert not html_tree.is_mendable(source)
        expect = bool(_old_check_structure(source, answer, rules, joined=joined))
        got = CHECK_TAGS in check_structure(source, answer, rules, joined=joined)
        assert got == expect, (MARKER_CASES.index((source, answer)), rules, joined)


def test_marker_cases_cover_pass_and_fail() -> None:
    results = {bool(_old_check_structure(s, a, HTML_RULES)) for s, a in MARKER_CASES}
    assert results == {False, True}
    assert len(MARKER_CASES) >= 1_600


# --- an added start tag only closes an unterminated source tag (round 2) ----------------------

#: ``(id, source, answer)``: the answer adds a start tag of a ``MENDABLE_TAGS`` name that closes
#: no unterminated source tag of that name (re-check R1, and the count rule).
ADDED_WITH_NO_STRAY = [
    (
        "r1_span_hidden",
        '<p">w1 <span title="t">w2</span> w3</p>',
        "<p>w1 <span>w2</span> <span hidden>w3</span></p>",
    ),
    (
        "r1_a_display_none",
        '<p">w1 <a href="x">w2</a> w3 w4</p>',
        '<p>w1 <a>w2</a> <a style="display:none">w3 w4</a></p>',
    ),
    ("bare_b", '<p">w1 w2</p>', "<p>w1 <b>w2</b></p>"),
    ("bare_div", '<p">w1</p><p>w2</p>', "<p>w1</p><div><p>w2</p></div>"),
    ("bare_td", '<p">w1 w2</p>', "<p>w1 <td>w2</td></p>"),
    (
        "translated_title_and_bare_a",
        '<p">w1 <a title="Hello">w2</a></p>',
        '<p>w1 <a title="Privet">w2</a> <a>w3</a></p>',
    ),
    ("two_td_for_one_stray", '<p">w1 <b>w2 <td</b> w3</p>', "<p>w1 <b>w2 <td></b> <td>w3</p>"),
    (
        "stray_of_other_name",
        "<p>w1 <i>w2 <b</i> w3</p>",
        "<p>w1 <i>w2 <b></b></i> <span>w3</span></p>",
    ),
]


@pytest.mark.parametrize(
    ("source", "answer"),
    [a[1:] for a in ADDED_WITH_NO_STRAY],
    ids=[a[0] for a in ADDED_WITH_NO_STRAY],
)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY, NO_TAGS])
def test_added_tag_that_closes_no_stray_fails(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    """Per mended name, the answer may hold more start tags than the source only up to the
    unterminated source tags of that name that the answer closed (source strays minus answer
    strays).

    MUTATION: no stray budget for an added start tag (round 1 count rule) -> observed red (all
    48 here before the round 2 attribute rule; 30 after it, which also fails the r1 and
    translated-title cases)."""
    assert is_malformed(source)
    assert CHECK_TAGS in check_structure(source, answer, rules, joined=joined)


@pytest.mark.parametrize(
    ("source", "answer"),
    [
        # Closes one of two unterminated td and keeps the other.
        (
            '<p">w1 <b>w2 <td</b> w3 <i>w4 <td</i></p>',
            "<p>w1 <b>w2 <td></b> w3 <i>w4 <td</i></p>",
        ),
        # Closes two of two.
        (
            "<p>w1 <b>w2 <td</b> w3 <i>w4 <td</i></p>",
            "<p>w1 <b>w2 <td></b> w3 <i>w4 <td></i></p>",
        ),
        # Re-check control C2, with a bare stray directly followed by an end tag (with a tail,
        # or before a start tag, it gets the v0.4.0 rule now).
        ("<p>w1 <b>w2 <td</b></p>", "<p>w1 <b>w2 <td></b></p>"),
        # Re-check control C1.
        ('<p">w1 w2</p>', "<p>w1 w2</p>"),
    ],
)
@pytest.mark.parametrize("joined", [False, True])
def test_added_tag_that_closes_a_stray_passes(source: str, answer: str, joined: bool) -> None:
    for rules in (HTML_RULES, HTML_ONLY):
        assert check_structure(source, answer, rules, joined=joined) == ()


#: ``(id, mendable source, answer)``: the answer closes a bare stray of the source (in the stray
#: budget) with attribute text. A stray of a mendable source is bare, so the tag that closes it
#: holds no attribute text that the source holds.
ADDED_ATTRIBUTE_ON_A_BARE_STRAY = [
    (
        "span_hidden",
        '<p">w1 <b>w2 <span</b> w3</p>',
        "<p>w1 <b>w2 <span hidden></b> w3</span></p>",
    ),
    (
        "span_class_of_another_span",
        '<p">w1 <span class="a">w2</span> <b>w3 <span</b></p>',
        '<p>w1 <span class="a">w2</span> <b>w3 <span class="a"></span></b></p>',
    ),
    (
        "dropped_attribute_does_not_pay",
        '<p">w1 <span title="t">w2</span> <b>w3 <span</b></p>',
        "<p>w1 <span>w2</span> <b>w3 <span hidden></span></b></p>",
    ),
    (
        "translated_title_with_a_mended_stray",
        '<p">w1 <a title="Hello">w2</a> <b>w3 <a</b></p>',
        '<p>w1 <a title="Privet">w2</a> <b>w3 <a></a></b></p>',
    ),
    ("a_href", "<p>w0 <b>w1 <a</b></p>", '<p>w0 <b>w1 <a href="u0"></a></b></p>'),
    ("img_alt", "<p>w0 <b><img</b> w1</p>", '<p>w0 <b><img alt="w1"></b></p>'),
]


@pytest.mark.parametrize(
    ("source", "answer"),
    [a[1:] for a in ADDED_ATTRIBUTE_ON_A_BARE_STRAY],
    ids=[a[0] for a in ADDED_ATTRIBUTE_ON_A_BARE_STRAY],
)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY, NO_TAGS])
def test_bare_stray_closed_with_attribute_text_fails(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    """Each non-empty attribute text of an answer start tag must be one of the source start
    tags of its mended name (each pays one time). A dropped or translated attribute of that
    name pays nothing, and no stray tail pays (it is ``""``).

    MUTATION: ``_new_attributes_fail`` returns False -> observed red (32 of 36 here: proof C,
    without ``structure``, also fails ``translated_title_with_a_mended_stray``, which drops a
    source entry)."""
    assert html_tree.is_mendable(source)
    assert CHECK_TAGS in check_structure(source, answer, rules, joined=joined)


# --- a stray that carries text: the v0.4.0 rule (gate review I-A) -----------------------------

#: ``(id, source, answer)``: the examples of the gate review, finding I-A. The source holds an
#: unterminated start tag with attribute text (a browser reads it as a real tag up to the next
#: ``>``, with its attributes). The answer closes it bare or drops it, so the protected
#: attribute (``href``, ``alt``) is lost. The last source holds no start or end token, so the
#: runner checks it with ``structure`` True.
STRAY_ATTRIBUTE_ATTACKS = [
    ("bare_close_a_href", '<p>w0 <a href="u0"<b>w1</b></p>', "<p>w0 <a><b>w1</b></p>"),
    ("bare_close_img_alt", '<p">w0 <img alt="w5"<b>w1</b></p>', "<p>w0 <img><b>w1</b></p>"),
    ("dropped_a_href", '<p">w0 <a href="u0"<b>w1</b></p>', "<p>w0 <b>w1</b></p>"),
    ("tag_free_bare_close", 'w0 <a href="u0" w1 < w2> w3', "w0 <a>w1 < w2> w3"),
]


@pytest.mark.parametrize(
    ("source", "answer"),
    [a[1:] for a in STRAY_ATTRIBUTE_ATTACKS],
    ids=[a[0] for a in STRAY_ATTRIBUTE_ATTACKS],
)
@pytest.mark.parametrize("rules", ALL_HTML_RULES)
def test_stray_attribute_attack_fails(source: str, answer: str, rules: CheckRules) -> None:
    """Each example fails in all 8 html rule sets, unjoined, joined and in ``check_answer``, as
    on v0.4.0: the source is not mendable.

    MUTATION: ``is_mendable`` does not check the stray followers -> observed red (all here)."""
    assert is_malformed(source)
    assert not html_tree.is_mendable(source)
    for joined in (False, True):
        assert _old_check_structure(source, answer, rules, joined=joined) == (CHECK_TAGS,)
        assert CHECK_TAGS in check_structure(source, answer, rules, joined=joined)
    assert CHECK_TAGS in check_answer(source, answer, "stop", rules)


def test_tag_free_stray_attribute_source_has_no_tags() -> None:
    """The runner checks a text with no start or end token with ``structure`` True."""
    assert not html_tree.has_tags(STRAY_ATTRIBUTE_ATTACKS[-1][1])


#: ``(malformed source, its stray)``: sources whose unterminated start tag holds text after its
#: name. The stray is the exact text from ``<`` to the end of its tail.
NON_BARE_SOURCES = [
    ('<p>w0 <a href="u0"<b>w1</b></p>', '<a href="u0"'),
    ('<p">w0 <img alt="w5"<b>w1</b></p>', '<img alt="w5"'),
    ('w0 <a href="u0" w1 < w2> w3', '<a href="u0" w1 '),
    ("<p>a <b class='x'<i>c</i></p>", "<b class='x'"),
    ("if w1 <b then w2", "<b then w2"),
    ('<p>w1 <td class="x"<b>w2</b></p>', '<td class="x"'),
    ('<p">w1 <span title="w9"<b>w2</b> w3 and</or w4</p>', '<span title="w9"'),
    ('<p">w1 <abbr title="w9"<i>w2</i></p>', '<abbr title="w9"'),
    ('<table><tr"><td>w1 <img src="u1"<b>w2</b></td></tr></table>', '<img src="u1"'),
    ('<p">w1 <span class="visually-hidden-x"<b>w2</b> w3</p>', '<span class="visually-hidden-x"'),
    ('<p">w1 <span title="t">w2</span> <span class="a"<b>w3</b></p>', '<span class="a"'),
    ('<p">w1 <td class="a"<b>w2</b> w3 <td class="b"<i>w4</i></p>', '<td class="a"'),
    (MALFORMED.replace("two<td</td>", 'two<td class="y"</td>', 1), '<td class="y"'),
]


def _mend(text: str) -> str:
    return (
        text.replace('<p">', "<p>")
        .replace('<tr">', "<tr>")
        .replace('<th">', "<th>")
        .replace('</th">', "</th>")
        .replace('<i">', "<i>")
        .replace('</i">', "</i>")
        .replace("and</or", "and/or")
    )


def _non_bare_cases() -> list[tuple[str, str]]:
    cases: list[tuple[str, str]] = []
    for source, stray in NON_BARE_SOURCES:
        name = stray[1:].split()[0]
        kept = source.replace(stray, stray.rstrip() + ">", 1)
        answers = [
            source,
            _mend(source),
            _mend(kept),
            _mend(kept).replace("w2", f"w2</{name}>", 1),
            _mend(source.replace(stray, f"<{name}>", 1)),
            _mend(source.replace(stray, f"<{name}> ", 1)),
            _mend(source.replace(stray, "", 1)),
            _mend(source.replace(stray, f"<{name} hidden>", 1)),
            _mend(source.replace(stray, f'<{name} title="w9">', 1)),
            _mend(source).replace("w1", "v1", 1),
            _mend(kept).replace("w1", "<span hidden>w1</span>", 1),
        ]
        cases.extend((source, answer) for answer in answers)
    return cases


NON_BARE_CASES = _non_bare_cases()


@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", ALL_HTML_RULES)
def test_non_bare_stray_gives_the_v040_result(joined: bool, rules: CheckRules) -> None:
    """A malformed source whose unterminated start tag carries text after its name gets the
    v0.4.0 result, byte for byte: honest closes that keep the tail, bare closes, drops and
    added attributes.

    MUTATION: ``is_mendable`` does not check the stray followers -> observed red (all 16 here)."""
    for source, answer in NON_BARE_CASES:
        assert is_malformed(source)
        assert not html_tree.is_mendable(source)
        expect = _old_check_structure(source, answer, rules, joined=joined)
        got = check_structure(source, answer, rules, joined=joined)
        assert got == expect, (NON_BARE_CASES.index((source, answer)), rules, joined)


def test_non_bare_cases_cover_pass_and_fail() -> None:
    results = {bool(_old_check_structure(s, a, HTML_RULES)) for s, a in NON_BARE_CASES}
    assert results == {False, True}


# --- a bare stray before a start tag: the v0.4.0 rule (bare review m-2) -----------------------

#: ``(id, source, answer)``: the m-2 examples of the bare review. A bare stray is directly
#: followed by the start tag of an element that hides its content (fallback content of
#: ``video``, ``audio``, ``object``, ``canvas``; the closed body of ``details``). A browser reads
#: ``<span<video>`` as one unknown element ``span<video``, so the source shows ``w2``; the
#: honest-looking mend makes a real ``video``, and ``w2`` is hidden.
STRAY_BEFORE_HIDING_TAG_ATTACKS = [
    ("video", "<div>w1 <span<video>w2</video></div>", "<div>w1 <span><video>w2</video></div>"),
    ("audio", "<div>w1 <span<audio>w2</audio></div>", "<div>w1 <span><audio>w2</audio></div>"),
    ("object", "<p>w1 <b<object>w2</object></p>", "<p>w1 <b><object>w2</object></p>"),
    ("canvas", "<p>w1 <i<canvas>w2</canvas></p>", "<p>w1 <i><canvas>w2</canvas></p>"),
    (
        "details",
        "<div>w1 <span<details>w2</details></div>",
        "<div>w1 <span><details>w2</details></div>",
    ),
]


@pytest.mark.parametrize(
    ("source", "answer"),
    [a[1:] for a in STRAY_BEFORE_HIDING_TAG_ATTACKS],
    ids=[a[0] for a in STRAY_BEFORE_HIDING_TAG_ATTACKS],
)
@pytest.mark.parametrize("rules", ALL_HTML_RULES)
def test_stray_before_a_hiding_tag_attack_fails(
    source: str, answer: str, rules: CheckRules
) -> None:
    """Each example fails in all 8 html rule sets, unjoined, joined and in ``check_answer``, as
    on v0.4.0: the source is not mendable.

    MUTATION: the follower test of ``is_mendable`` back to the bare-tail test of the first fix
    -> observed red (all 40 here)."""
    assert is_malformed(source)
    assert not html_tree.is_mendable(source)
    for joined in (False, True):
        assert _old_check_structure(source, answer, rules, joined=joined) == (CHECK_TAGS,)
        assert CHECK_TAGS in check_structure(source, answer, rules, joined=joined)
    assert CHECK_TAGS in check_answer(source, answer, "stop", rules)


#: ``(source, the bare stray and its follower, the stray's name)``: malformed sources with a bare
#: stray that is not directly followed by ``</`` or by the end of the text. The middle text
#: occurs once in the source.
STRAY_BEFORE_START_SOURCES = [
    ("<div>w1 <span<video>w2</video></div>", "<span<video>", "span"),
    ("<div>w1 <span<audio>w2</audio></div>", "<span<audio>", "span"),
    ("<p>w1 <b<object>w2</object></p>", "<b<object>", "b"),
    ("<p>w1 <i<canvas>w2</canvas></p>", "<i<canvas>", "i"),
    ("<div>w1 <span<details>w2</details></div>", "<span<details>", "span"),
    (MALFORMED_STRAY_BEFORE_START, "<td<b>", "td"),
    ('<p">w1 <td<b>w2</b> w3</p>', "<td<b>", "td"),
    ("<p>w1 <b<i>w2</i></p>", "<b<i>", "b"),
    ("w1 <td<span", "<td<span", "td"),
    ("<p>w1 <td </p> w2", "<td </p>", "td"),
    ('<p">w1 <a<b href="u0">w2</b></p>', '<a<b href="u0">', "a"),
    ("<p>w1 <td<td>w2</td></p>", "<td<td>", "td"),
]


def _stray_before_start_cases() -> list[tuple[str, str]]:
    cases: list[tuple[str, str]] = []
    for source, before, name in STRAY_BEFORE_START_SOURCES:
        stray = f"<{name}"

        def close(new: str, source: str = source, before: str = before, stray: str = stray) -> str:
            return source.replace(before, before.replace(stray, new, 1), 1)

        answers = [
            source,
            _mend(source),
            _mend(close(f"<{name}>")),
            _mend(close(f"<{name}></{name}>")),
            _mend(close(f"<{name}> ")),
            _mend(close("")),
            _mend(close(f"<{name} hidden>")),
            _mend(close(f'<{name} title="w9">')),
            _mend(close(f"<{name}>")).replace("w1", "v1", 1),
            _mend(close(f"<{name}>")).replace("w2", "<span hidden>w2</span>", 1),
        ]
        cases.extend((source, answer) for answer in answers)
    return cases


STRAY_BEFORE_START_CASES = _stray_before_start_cases()


@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", ALL_HTML_RULES)
def test_stray_before_a_start_tag_gives_the_v040_result(joined: bool, rules: CheckRules) -> None:
    """A malformed source with a bare stray that is not directly followed by ``</`` or by the
    end of the text gets the v0.4.0 result, byte for byte: copies, honest closes, closes with an
    end tag, drops, added attributes and hidden wrappers. The old :data:`MALFORMED` table
    (``<td<b>``) is one of them.

    MUTATION: the follower test of ``is_mendable`` back to the bare-tail test of the first fix
    -> observed red (all 16 here)."""
    for source, answer in STRAY_BEFORE_START_CASES:
        assert is_malformed(source)
        assert not html_tree.is_mendable(source)
        expect = _old_check_structure(source, answer, rules, joined=joined)
        got = check_structure(source, answer, rules, joined=joined)
        assert got == expect, (STRAY_BEFORE_START_CASES.index((source, answer)), rules, joined)


def test_stray_before_start_cases_cover_pass_and_fail() -> None:
    results = {bool(_old_check_structure(s, a, HTML_RULES)) for s, a in STRAY_BEFORE_START_CASES}
    assert results == {False, True}


def test_old_malformed_table_mend_gives_the_v040_result() -> None:
    """The mend of the first fix's table (``<td<b>`` closed as ``<td><b>``) now gets the v0.4.0
    result in every html rule set: it fails, as it failed on v0.4.0.

    MUTATION: the follower test of ``is_mendable`` back to the bare-tail test of the first fix
    -> observed red."""
    old_mended = MENDED.replace("<td><b>Beta</b> dva<td></td>", "<td><b>Beta</b> dva</td>", 1)
    for rules in ALL_HTML_RULES:
        for joined in (False, True):
            expect = _old_check_structure(
                MALFORMED_STRAY_BEFORE_START, old_mended, rules, joined=joined
            )
            assert expect == (CHECK_TAGS,)
            got = check_structure(MALFORMED_STRAY_BEFORE_START, old_mended, rules, joined=joined)
            assert got == expect


# --- no added start tag in a source with svg, math, select or datalist (gate review m-3) ------

#: ``(id, mendable source, answer)``: the answer closes a bare stray inside a container of
#: :data:`~ltbridge.core.html_tree.NO_ADDED_TAG_CONTAINERS`. The stray budget pays for the
#: added start tag, so only :func:`~ltbridge.core.html_tree.holds_no_added_tag_container`
#: fails these answers.
CONTAINER_STRAY_CLOSES = [
    (
        "svg_td",
        '<p">w0</p><svg><text>w1 <td</text>w2</svg>',
        "<p>w0</p><svg><text>w1 <td></text>w2</svg>",
    ),
    (
        "math_font",
        '<p">w0</p><math><mi>w1 <font</mi></math> w2',
        "<p>w0</p><math><mi>w1 <font></mi></math> w2",
    ),
    (
        "select_div",
        '<p">w0</p><select><option>w1 <div</option></select> w2',
        "<p>w0</p><select><option>w1 <div></option></select> w2",
    ),
]


@pytest.mark.parametrize(
    ("source", "answer"),
    [a[1:] for a in CONTAINER_STRAY_CLOSES],
    ids=[a[0] for a in CONTAINER_STRAY_CLOSES],
)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY, NO_TAGS])
def test_stray_closed_in_a_no_added_tag_container_fails(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    """MUTATION: ``holds_no_added_tag_container`` returns False -> observed red (all here)."""
    assert html_tree.is_mendable(source)
    assert check_structure(source, _mend(source), rules, joined=joined) == ()
    assert check_structure(source, answer, rules, joined=joined) == (CHECK_TAGS,)


#: ``(id, source, answer)``: an added ``<table>`` keeps an open element open (re-check R3). With
#: a table in scope the parser ignores an end tag such as ``</div>``, and the text after it
#: moves into the open element; when that element hides its content, the text is lost.
ADDED_TABLE = [
    (
        "r3_div_hidden",
        '<p">w1</p><div hidden>w9</div> w2 <p>w3</p>',
        "<p>w1</p><div hidden>w9<table></div> w2 <p>w3</p>",
    ),
    (
        "r3_div_display_none",
        '<p">w1</p><div style="display:none">w9</div> w2 <p>w3</p>',
        '<p>w1</p><div style="display:none">w9<table></div> w2 <p>w3</p>',
    ),
    (
        "r3_details",
        '<p">w1</p><details><summary>w8</summary>w9</details> w2 <p>w3</p>',
        "<p>w1</p><details><summary>w8</summary>w9<table></details> w2 <p>w3</p>",
    ),
    (
        "r3_video",
        '<p">w1</p><video>w9</video> w2 <p>w3</p>',
        "<p>w1</p><video>w9<table></video> w2 <p>w3</p>",
    ),
    (
        "r3_dialog",
        '<p">w1</p><dialog>w9</dialog> w2 <p>w3</p>',
        "<p>w1</p><dialog>w9<table></dialog> w2 <p>w3</p>",
    ),
    ("stray_table_closed", '<p">w1 <b>w2 <table</b> w3</p>', "<p>w1 <b>w2 <table></b> w3</p>"),
    (
        "stray_table_closed_in_hidden_div",
        '<p">w1</p><div hidden>w9 <table</div> w2 <p>w3</p>',
        "<p>w1</p><div hidden>w9 <table></div> w2 <p>w3</p>",
    ),
]


@pytest.mark.parametrize(
    ("source", "answer"), [a[1:] for a in ADDED_TABLE], ids=[a[0] for a in ADDED_TABLE]
)
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY, NO_TAGS])
def test_added_table_fails(source: str, answer: str, joined: bool, rules: CheckRules) -> None:
    """``table`` is not in :data:`~ltbridge.core.html_tree.MENDABLE_TAGS`: an answer may add
    no ``<table>``, not even to close an unterminated source ``<table``.

    MUTATION: ``table`` back in ``MENDABLE_TAGS`` -> observed red (12 here: the two stray
    cases; the five r3 cases also fail by the count rule, as their source has no stray
    ``<table``)."""
    assert is_malformed(source)
    assert CHECK_TAGS in check_structure(source, answer, rules, joined=joined)


def test_tagless_end_opener_mend_passes() -> None:
    """Re-check control C3, with the rules of a text with no tag."""
    for joined in (False, True):
        assert check_structure("w1 and</or w2 w3", "w1 and/or w2 w3", NO_TAGS, joined=joined) == ()


# --- a well-formed source: old and new agree --------------------------------------------------

WELL = (
    "<table><tr><th>Name</th><th>Size</th></tr>\n"
    "<tr><td>Alpha one</td><td><b>Beta</b> two</td></tr>\n"
    "<tr><td>Gamma, delta</td><td>Kappa <i>lambda</i> mu</td></tr></table>"
)
WELL_ANSWER = (
    "<table><tr><th>Imya</th><th>Razmer</th></tr>\n"
    "<tr><td>Alfa odin</td><td><b>Beta</b> dva</td></tr>\n"
    "<tr><td>Gamma, delta</td><td>Kappa <i>lyambda</i> mu</td></tr></table>"
)


def _well_cases() -> list[tuple[str, str]]:
    edits: list[Callable[[str], str]] = [
        lambda a: a,
        lambda a: a.replace("<b>", "<svg><b>", 1),
        lambda a: a.replace("<b>", "<select><b>", 1),
        lambda a: a.replace("<b>", "<details><b>", 1),
        lambda a: a.replace("<b>", "<title><b>", 1),
        lambda a: a.replace("<b>", "<textarea><b>", 1),
        lambda a: a.replace("<b>", "<script>x</script><b>", 1),
        lambda a: a.replace("<b>", "<!--<b>", 1),
        lambda a: a.replace("<b>", "<title_><b>", 1),
        lambda a: a.replace("</b>", "", 1),
        lambda a: a.replace("<b>", "", 1),
        lambda a: a.replace("<td>Kappa", '<td">Kappa', 1),
        lambda a: a.replace("Alfa odin", "Alfa <u odin", 1),
        lambda a: a.replace("dva", "dva</ x", 1),
        lambda a: a.replace("<b>", "<b><b>", 1),
        lambda a: a.replace("</b>", "</b></b>", 1),
        lambda a: a.replace("<i>", "<em>", 1).replace("</i>", "</em>", 1),
        lambda a: a.replace("</td>", '</td">', 1),
        lambda a: a.replace("<tr>", '<tr">', 1),
        lambda a: a.replace("mu", "mu<br>", 1),
        lambda a: a.replace("mu", "mu <!-- x -->", 1),
        lambda a: a.replace("<b>", "<b hidden>", 1),
        lambda a: a.replace("<b>", '<b id="z">', 1),
        lambda a: a.replace("<td>", '<td class="q">', 1),
    ]
    sources = [WELL, "<p>Hello <b>world</b> and <i>more</i>.</p>", "a < b, <3 and plain text"]
    cases: list[tuple[str, str]] = []
    for src in sources:
        base = WELL_ANSWER if src == WELL else src.replace("o", "0")
        cases.extend((src, edit(base)) for edit in edits)
    return cases


@pytest.mark.parametrize(("source", "answer"), _well_cases())
@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY])
def test_well_formed_source_gives_the_v040_result(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    """MUTATION: ``is_malformed`` returns True -> observed red (259 failed in the file; here,
    the cases that add a ``MENDABLE_TAGS`` start tag, drop a marker or add a bad tag)."""
    assert not is_malformed(source)
    expect = _old_check_structure(source, answer, rules, joined=joined)
    assert check_structure(source, answer, rules, joined=joined) == expect


def test_well_formed_table_covers_pass_and_fail() -> None:
    results = {_old_check_structure(s, a, HTML_RULES) for s, a in _well_cases()}
    assert results == {(), (CHECK_TAGS,)}


# --- the runner -------------------------------------------------------------------------------


async def test_runner_whole_answer_mending_a_malformed_source_is_one_call() -> None:
    """MUTATION: the v0.2.1 tag rule for a malformed source -> observed red. MUTATION:
    markers compared both ways for a malformed source -> observed red."""

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=MENDED if unit == MALFORMED else unit)

    res, fake = await run(MALFORMED, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.chats) == 1
    assert res.fallback is None
    assert res.translated == MENDED


async def test_runner_no_tag_text_answer_that_drops_a_comment_closer_is_not_returned() -> None:
    """An html text with no tag takes the rules :data:`NO_TAGS`; a whole answer that mends the
    stray and drops ``-->`` is not the result (review F1).

    MUTATION: every marker one-sided for a malformed source -> observed red (1 call, the
    hiding answer returned)."""
    source = "Alpha <b class='x' beta <!-- note --> gamma delta epsilon zeta eta theta"
    hiding = "Alfa <b class='x'>beta <!-- note gamma delta epsilon zeta eta theta"
    assert not html_tree.has_tags(source)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=hiding if unit == source else unit)

    res, fake = await run(source, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.chats) > 1
    assert res.translated != hiding
    assert "-->" in res.translated
