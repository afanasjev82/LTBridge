"""An answer that mends malformed source HTML passes; the hidden-text guard stays.

A source is malformed (:func:`~ltbridge.core.html_tree.is_malformed`) when it holds stray
markup, a tag whose browser name is not its tokenizer name (``<tr">``, ``</i">``,
``<title_>``) or a ``</`` in text. An engine that writes ``<tr>`` for ``<tr">`` or closes a
``<td`` that has no ``>`` mends such a source; v0.2.1 failed every such answer. Texts are
generated here; none is client text.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from ltbridge.core import html_tree
from ltbridge.core.checks import CHECK_TAGS, CheckRules, check_answer, check_structure

from tests.unit.fake_engine import FakeEngine, Reply, run

HTML_RULES = CheckRules(structure=False, markup=True, cut=False, dense=False, html=True)
HTML_ONLY = CheckRules(structure=False, markup=False, cut=False, dense=False, html=True)

#: A malformed table: ``<tr">``/``<th">``/``</th">`` tags, a ``<td`` with no ``>``, a ``</``
#: in text, an ``<i">`` and ``</i">``; every ``<td>`` is good.
MALFORMED = (
    '<table><tr"><th">Name</th"><th">Size</th></tr>\n'
    '<tr"><td>Alpha one</td><td class="x"<b>Beta</b> two</td></tr>\n'
    '<tr"><td>Gamma and</or delta</td><td>Kappa <i">lambda</i"> mu</td></tr></table>'
)
#: The same table, translated and mended: every tag well-formed, every ``<td`` closed.
MENDED = (
    "<table><tr><th>Imya</th><th>Razmer</th></tr>\n"
    '<tr><td>Alfa odin</td><td class="x"><b>Beta</b> dva</td></tr>\n'
    "<tr><td>Gamma i ili delta</td><td>Kappa <i>lyambda</i> mu</td></tr></table>"
)


def _old_check_structure(
    source: str, answer: str, rules: CheckRules, *, joined: bool = False
) -> tuple[str, ...]:
    """The tags part of ``check_structure`` as tagged v0.2.1 (``git show v0.2.1:backend/src/
    ltbridge/core/checks.py``), copied for the equivalence test; ``rules.structure`` is False in
    every case here."""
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
    assert not html_tree.is_malformed(text)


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
    assert html_tree.is_malformed(text)


def test_mendable_tags_and_swallow_tags_are_disjoint() -> None:
    """MUTATION: add ``"title"`` to ``MENDABLE_TAGS`` -> observed red."""
    assert not html_tree.MENDABLE_TAGS & set(html_tree.SWALLOW_TAGS)
    banned = {"svg", "math", "select", "option", "details", "dialog", "object", "audio"}
    banned |= {"video", "canvas", "head", "template"}
    assert not html_tree.MENDABLE_TAGS & banned


# --- a mended answer passes -------------------------------------------------------------------


def test_malformed_fixture_has_every_defect() -> None:
    assert html_tree.stray_markup_count(MALFORMED) > 0
    assert html_tree.swallow_counts(MALFORMED)["</"] == 1
    assert html_tree.is_malformed(MALFORMED)
    assert not html_tree.is_malformed(MENDED)


@pytest.mark.parametrize("joined", [False, True])
@pytest.mark.parametrize("rules", [HTML_RULES, HTML_ONLY])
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
        ("<p>a <td x='1'<b>b</b></p>", "<p>a <td x='1'><b>b</b></td></p>"),
    ],
)
def test_small_mends_pass(source: str, answer: str) -> None:
    assert check_structure(source, answer, HTML_RULES) == ()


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
    assert html_tree.is_malformed(source)
    assert check_structure(source, answer, HTML_RULES, joined=joined) == (CHECK_TAGS,)
    assert check_structure(source, answer, HTML_ONLY, joined=joined) == (CHECK_TAGS,)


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
def test_well_formed_source_gives_the_v021_result(
    source: str, answer: str, joined: bool, rules: CheckRules
) -> None:
    """MUTATION: ``is_malformed`` returns True -> observed red (259 failed in the file; here,
    the cases that add a ``MENDABLE_TAGS`` start tag, drop a marker or add a bad tag)."""
    assert not html_tree.is_malformed(source)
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
