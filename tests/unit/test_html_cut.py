"""Tests for HTML cutting (``ltbridge.core.html_cut``).

Texts are synthetic: generated words, lorem-style sentences and ``"x" * n``.
"""

from __future__ import annotations

import html
import random
import re

import pytest
from ltbridge.core import html_cut
from ltbridge.core.html_cut import (
    cut_html,
    halve_html,
    html_text_runs,
    repair_html,
    split_opaque,
)
from ltbridge.core.html_tree import parse_html, tokenize_html
from ltbridge.core.segments import (
    KIND_HTML,
    KIND_RUN,
    KIND_TEXT,
    Segment,
    copy,
    sent_text,
    unit,
)
from ltbridge.core.text_cut import cut_text

_SENTENCE = "Lorem ipsum dolor sit amet, consectetur adipiscing elit sed do eiusmod tempor."


def _join(segs: list[Segment]) -> str:
    return "".join(s.text for s in segs)


def _sends(segs: list[Segment]) -> list[str]:
    return [s.text for s in segs if s.send]


def _copies(segs: list[Segment]) -> list[str]:
    return [s.text for s in segs if not s.send]


def _no_opaque_sent(segs: list[Segment]) -> None:
    for text in _sends(segs):
        assert "<script" not in text and "<style" not in text, len(text)
        assert "<!--" not in text and "<!DOCTYPE" not in text, len(text)


def _is_leaf(text: str) -> bool:
    """One void element or one element without children."""
    nodes = parse_html(text)
    return (
        nodes is not None
        and len(nodes) == 1
        and (nodes[0].kind == "void" or (nodes[0].kind == "element" and not nodes[0].children))
    )


# --- cut_html ---------------------------------------------------------------------------------

_INLINE = ["b", "i", "span", "a", "em"]
_BLOCK = ["p", "div", "li", "td", "section", "blockquote"]


def _random_doc(rng: random.Random, depth: int = 0) -> str:
    parts: list[str] = []
    for _ in range(rng.randint(1, 5)):
        r = rng.random()
        if r < 0.3 or depth >= 4:
            words = " ".join(f"w{rng.randint(0, 999)}" for _ in range(rng.randint(1, 30)))
            parts.append(words + rng.choice(["", ".", ". ", "\n", "\n\n", " &amp; "]))
        elif r < 0.6:
            tag = rng.choice(_BLOCK)
            parts.append(f"<{tag}>{_random_doc(rng, depth + 1)}</{tag}>")
        elif r < 0.75:
            tag = rng.choice(_INLINE)
            parts.append(
                f'<{tag} class="c{rng.randint(0, 9)}">{_random_doc(rng, depth + 1)}</{tag}>'
            )
        elif r < 0.82:
            parts.append(rng.choice(["<br>", "<hr/>", '<img src="i.png">']))
        elif r < 0.9:
            parts.append(rng.choice(["<!-- c\n\nc -->", "<script>s = '<b>';\n</script>", "<!x>"]))
        else:
            parts.append(rng.choice([" ", "\n", "\r\n\r\n", "\t"]))
    return "".join(parts)


def _malform(rng: random.Random, doc: str) -> str:
    choice = rng.random()
    if choice < 0.33:
        return "<p>" + doc  # left open
    if choice < 0.66:
        return doc + "</div>"  # stray end tag
    return doc + "<b class='x"  # unterminated tag


def test_cut_html_join_invariant_on_seeded_corpus() -> None:
    rng = random.Random(20261208)
    malformed = 0
    for _ in range(200):
        q = _random_doc(rng)
        if rng.random() < 0.3:
            q = _malform(rng, q)
        malformed += parse_html(q) is None
        target = rng.choice([1, 5, 20, 60, 150, 400, 2000])
        segs = cut_html(q, target)
        assert _join(segs) == q
        assert all(s.text for s in segs)
        _no_opaque_sent(segs)
        for s in segs:
            if s.send:
                assert s.kind == KIND_HTML
                assert len(s.text) <= target or _is_leaf(s.text), (target, len(s.text))
    assert malformed >= 30


def test_cut_html_groups_top_level_neighbours() -> None:
    q = "\n".join("<p>" + "w" * 90 + "</p>" for _ in range(10))
    segs = cut_html(q, 350)
    assert _join(segs) == q
    sends = _sends(segs)
    sizes = [s.count("<p>") for s in sends]
    assert sorted(sizes, reverse=True) == [3, 3, 2, 2]
    assert all(len(s) <= 350 for s in sends)
    assert _copies(segs) == ["\n"] * 3


def test_cut_html_opens_only_the_oversized_element() -> None:
    small = "<p>Small words here.</p>"
    inner = "\n".join("<p>" + ("word " * 40).strip() + "</p>" for _ in range(5))
    q = small + "\n<div>" + inner + "</div>\n" + small
    segs = cut_html(q, 450)
    assert _join(segs) == q
    assert copy("<div>") in segs and copy("</div>") in segs
    sends = _sends(segs)
    assert sends[0] == small and sends[-1] == small
    assert all(len(s) <= 450 for s in sends)
    assert len(sends) == 2 + 3  # five 200-character paragraphs in three balanced groups


def test_cut_html_oversized_text_run_cut_like_plain_text() -> None:
    body = " ".join(_SENTENCE for _ in range(25))[:2000].rstrip()
    q = "<p>" + body + "</p>"
    segs = cut_html(q, 500)
    assert _join(segs) == q
    assert segs[0] == copy("<p>") and segs[-1] == copy("</p>")
    assert segs[1:-1] == cut_text(body, 500, KIND_HTML)
    assert all(len(s) <= 500 for s in _sends(segs))


def test_cut_html_script_block_copied_never_sent() -> None:
    para = "<p>" + _SENTENCE + "</p>"
    script = "<script>\nvar s = '<p>x</p>';\n\nvar t = 1;\n</script>"
    q = para + "\n" + script + "\n<div>" + para + script + para + "</div>\n" + para
    for target in (40, 100, 200, 10_000):
        segs = cut_html(q, target)
        assert _join(segs) == q
        _no_opaque_sent(segs)
        assert script in _copies(segs)


def test_cut_html_malformed_cut_flat() -> None:
    sentences = [f"{i} {_SENTENCE}" for i in range(30)]
    q = "<p>" + "<br>".join(sentences)
    assert parse_html(q) is None
    target = 300
    segs = cut_html(q, target)
    assert _join(segs) == q
    sends = _sends(segs)
    assert len(sends) > 1
    assert all(len(s) <= target for s in sends)


def test_cut_html_deep_nesting_does_not_recurse_without_bound() -> None:
    depth = 3000
    q = "<b>" * depth + "word " * 50 + "</b>" * depth
    segs = cut_html(q, 30)
    assert _join(segs) == q
    assert repair_html(q) is None  # inline only, read flat: no block boundary
    halved = halve_html(q)
    assert halved is not None and _join(halved) == q
    sends = _sends(halved)
    assert len(sends) == 2 and all(len(s) < len(q) for s in sends)


def test_nested_elements_holding_opaque_spans_are_walked_once() -> None:
    # Every level is an element holding an opaque span and nothing to send: a walk that builds
    # a level twice after finding nothing would take 2**60 steps here.
    depth = 60
    empty = "<b>" * depth + "<!-- c -->" + "</b>" * depth
    assert halve_html(empty) is None
    assert repair_html(empty) is None
    segs = cut_html(empty, 5)
    assert _join(segs) == empty and not _sends(segs)
    text = "<b>" * depth + "<!-- c --> two words" + "</b>" * depth
    segs = halve_html(text)
    assert segs is not None and _join(segs) == text and _sends(segs) == ["two", "words"]


# --- repair_html ------------------------------------------------------------------------------

_ROW = "<tr><td>a</td><td>b</td><td>c</td></tr>"


def test_repair_html_rows_before_cells() -> None:
    text = _ROW * 6
    segs = repair_html(text)
    assert segs is not None
    assert _join(segs) == text
    sends = _sends(segs)
    assert 2 <= len(sends) <= 4
    for s in sends:
        assert s.startswith("<tr") and s.endswith("</tr>")


def test_repair_html_descends_through_single_wrapper() -> None:
    text = "<table><tbody>" + _ROW * 6 + "</tbody></table>"
    segs = repair_html(text)
    assert segs is not None
    assert _join(segs) == text
    assert segs[0] == copy("<table>") and segs[1] == copy("<tbody>")
    assert segs[-2] == copy("</tbody>") and segs[-1] == copy("</table>")
    sends = _sends(segs)
    assert 2 <= len(sends) <= 4
    assert all(s.startswith("<tr") and s.endswith("</tr>") for s in sends)


def test_repair_html_inline_only_returns_none() -> None:
    assert repair_html("Hello <b>bold</b> and <i>it</i> here.") is None


def test_repair_html_inline_level_is_cut_at_an_opaque_span() -> None:
    text = "Hello <b>x</b> <!-- c --> world"
    segs = repair_html(text)
    assert segs is not None and _join(segs) == text
    assert _sends(segs) == ["Hello <b>x</b>", "world"]
    assert "<!-- c -->" in _copies(segs)


def test_repair_and_halve_may_exceed_their_part_count_at_opaque_spans() -> None:
    text = "<p>a b.</p><!-- 1 --><p>c d.</p><!-- 2 --><p>e f.</p>"
    segs = repair_html(text, max_parts=2)
    assert segs is not None and _join(segs) == text and len(_sends(segs)) == 3
    halved = halve_html(text)
    assert halved is not None and _join(halved) == text and len(_sends(halved)) == 3


def test_run_segments_refuses_a_missing_cut_list() -> None:
    with pytest.raises(AssertionError):
        html_cut._run_segments("ab", [(0, 1, 1), (1, 2, 1)], None)


def test_repair_html_max_parts_and_malformed() -> None:
    text = "".join(f"<p>{i} {_SENTENCE}</p>" for i in range(12))
    segs = repair_html(text, max_parts=3)
    assert segs is not None and len(_sends(segs)) == 3 and _join(segs) == text
    assert repair_html(text, max_parts=1) is None
    broken = "<p>" + "<br>".join(f"{i} {_SENTENCE}" for i in range(6))
    segs = repair_html(broken)
    assert segs is not None and _join(segs) == broken and 2 <= len(_sends(segs)) <= 4
    assert repair_html("<p>only one span") is None


# --- html_text_runs ---------------------------------------------------------------------------


def test_html_text_runs_copy_tags_and_spaces() -> None:
    text = "Hello <b>bold</b> and <i>it</i> here."
    segs = html_text_runs(text)
    assert _join(segs) == text
    assert _sends(segs) == ["Hello", "bold", "and", "it", "here."]
    assert all(s.kind == KIND_RUN for s in segs if s.send)
    assert _copies(segs) == [" ", "<b>", "</b>", " ", " ", "<i>", "</i>", " "]


def test_html_text_runs_on_malformed_markup() -> None:
    text = "<p>a <b>b"
    segs = html_text_runs(text)
    assert _join(segs) == text
    assert _sends(segs) == ["a", "b"]


# --- halve_html -------------------------------------------------------------------------------


def test_halve_html_cases() -> None:
    two = "<p>" + _SENTENCE + "</p>\n<p>" + _SENTENCE + "</p>\n<p>Short.</p>"
    segs = halve_html(two)
    assert segs is not None and _join(segs) == two
    assert len(_sends(segs)) == 2

    single = "<div>" + "<p>One words here.</p><p>Two words here.</p>" + "</div>"
    segs = halve_html(single)
    assert segs is not None and _join(segs) == single
    assert segs[0] == copy("<div>") and segs[-1] == copy("</div>")
    assert _sends(segs) == ["<p>One words here.</p>", "<p>Two words here.</p>"]

    text_only = "<p>" + _SENTENCE + "</p>"
    segs = halve_html(text_only)
    assert segs is not None and _join(segs) == text_only
    assert len(_sends(segs)) == 2 and all(s.kind == KIND_HTML for s in segs if s.send)

    plain = _SENTENCE
    segs = halve_html(plain)
    assert segs is not None and _join(segs) == plain and len(_sends(segs)) == 2

    assert halve_html('<img src="i.png">') is None
    assert halve_html("<p></p>") is None
    assert halve_html("<!-- comment -->") is None
    assert halve_html("<p>a</p>") is None


# --- markup that only looks like markup -------------------------------------------------------


def test_literal_less_than_and_quoted_gt_survive_cut_and_runs() -> None:
    q = (
        "<p>We know a < b and <3 everything here.</p>\n"
        '<p><a title="x>y">t</a> and x &amp; y together.</p>\n'
        "<!-- c --!>\n"
        '<div>Before <script>s="</b>"</script> after the script.</div>\n'
        "Tail x &amp; y text."
    )
    for target in (1, 3, 8, 20, 50, 120, 10_000):
        segs = cut_html(q, target)
        assert _join(segs) == q
        _no_opaque_sent(segs)
    runs = html_text_runs(q)
    assert _join(runs) == q
    _no_opaque_sent(runs)
    for seg in runs:
        if seg.send:
            assert seg.kind == KIND_RUN
            assert sent_text(seg) == html.unescape(seg.text)
    assert "We know a < b and <3 everything here." in _sends(runs)
    assert "and x & y together." in [sent_text(s) for s in runs if s.send]
    assert '<a title="x>y">' in _copies(runs)
    assert 's="</b>"' not in "".join(_sends(runs))

    entities = "<p>" + "x&amp;" * 200 + "</p>"
    shape = re.compile(r"(<p>|</p>|x|&amp;)+")
    segs = cut_html(entities, 7)
    assert _join(segs) == entities
    sends = _sends(segs)
    assert sends and all(shape.fullmatch(s) for s in sends)
    unit = next(s for s in sends if len(s) >= 2)
    for derived in (html_text_runs(unit), halve_html(unit) or []):
        assert _join(derived) == unit
        assert all(shape.fullmatch(s) for s in _sends(derived))
    halved = halve_html(entities)
    assert halved is not None and all(shape.fullmatch(s) for s in _sends(halved))


def test_repair_and_halve_copy_opaque_spans() -> None:
    para = "<p>a. b.</p>"
    script = "<script>s</script>"
    comment = "<!-- c -->"
    flat = para + script + para + comment + para + script + para
    wrapped = "<div>" + flat + "</div>"
    for text in (flat, wrapped):
        for segs in (repair_html(text), halve_html(text)):
            assert segs is not None
            assert _join(segs) == text
            _no_opaque_sent(segs)
            copies = _copies(segs)
            assert script in copies and comment in copies
            assert len(_sends(segs)) >= 2
            if text is wrapped:
                assert segs[0] == copy("<div>") and segs[-1] == copy("</div>")
    inline = "<p>one <!-- c --> two</p>"
    segs = halve_html(inline)
    assert segs is not None and _join(segs) == inline
    _no_opaque_sent(segs)


# --- split_opaque -----------------------------------------------------------------------------


def test_split_opaque() -> None:
    seg = Segment("a <!-- c --> b", True, KIND_TEXT)
    out = split_opaque([seg])
    assert out == [
        Segment("a", True, KIND_TEXT),
        copy(" "),
        copy("<!-- c -->"),
        copy(" "),
        Segment("b", True, KIND_TEXT),
    ]
    plain = [copy("  "), Segment("no markup here", True, KIND_TEXT), copy("<!-- kept -->")]
    assert split_opaque(plain) == plain
    assert _join(split_opaque([seg, *plain])) == seg.text + _join(plain)


def test_split_opaque_whole_text_with_blank_lines_inside_opaque_spans() -> None:
    text = (
        "Intro words here.\n\n<!-- note\n\nstill the note -->\n\nBody text follows.\n\n"
        "<script>\nvar a = 1;\n\nvar b = 2;\n</script>\n\nEnd words."
    )
    out = split_opaque([Segment(text, True, KIND_TEXT)])
    assert _join(out) == text
    for seg in out:
        if seg.send:
            assert "<!--" not in seg.text and "<script" not in seg.text
    assert "<!-- note\n\nstill the note -->" in _copies(out)
    assert "<script>\nvar a = 1;\n\nvar b = 2;\n</script>" in _copies(out)
    assert _sends(out) == ["Intro words here.", "Body text follows.", "End words."]


# --- a stray "<" plus letter hides no text (H1) ------------------------------------------------

#: A real tag of the test documents below: their attribute values hold no "<" or ">".
_REAL_TAG = re.compile(r"</?[A-Za-z][^<>]*>")


def _sent_mask(text: str, segs: list[Segment]) -> list[bool]:
    mask = [False] * len(text)
    pos = 0
    for seg in segs:
        if seg.send:
            mask[pos : pos + len(seg.text)] = [True] * len(seg.text)
        pos += len(seg.text)
    return mask


def _assert_letters_sent(text: str, segs: list[Segment] | None) -> None:
    """Every letter outside a real tag lies in a send segment (an oracle that does not use the
    tokenizer under test)."""
    if segs is None:
        return
    assert _join(segs) == text
    in_tag = [False] * len(text)
    for m in _REAL_TAG.finditer(text):
        in_tag[m.start() : m.end()] = [True] * (m.end() - m.start())
    sent = _sent_mask(text, segs)
    lost = [i for i, ch in enumerate(text) if ch.isalpha() and not in_tag[i] and not sent[i]]
    assert not lost, repr(text[lost[0] : lost[0] + 40])


_BODY = " ".join(f"w{j}ord" for j in range(300))
_STRAY_SHAPES = [
    pytest.param(
        "<p>" + _BODY + " if a <b then " + _BODY + "</p><p>" + _BODY + "</p>",
        id="if-a-lt-b-inside-a-paragraph",
    ),
    pytest.param(
        "<p>First line<br Second line goes here and is long enough to matter.</p>",
        id="br-missing-its-gt",
    ),
    pytest.param(
        "".join(
            "<p>"
            + " ".join(f"p{i}w{j}" for j in range(30))
            + (" if x <b holds" if i == 4 else "")
            + "</p>\n"
            for i in range(10)
        ),
        id="300-word-document-with-one-stray-b",
    ),
    pytest.param(
        "Compare <i>both</i> values: if a <b then the loop stops early and the <b>result</b> is "
        "kept for later use.",
        id="inline-unit",
    ),
]


@pytest.mark.parametrize("doc", _STRAY_SHAPES)
def test_stray_lt_letter_text_is_always_sent(doc: str) -> None:
    for target in (1, 7, 40, 200, 1162, 10_000):
        _assert_letters_sent(doc, cut_html(doc, target))
    _assert_letters_sent(doc, repair_html(doc))
    _assert_letters_sent(doc, halve_html(doc))
    _assert_letters_sent(doc, html_text_runs(doc))
    for target in (40, 300):
        for piece in _sends(cut_html(doc, target)):
            _assert_letters_sent(piece, repair_html(piece))
            _assert_letters_sent(piece, halve_html(piece))
            _assert_letters_sent(piece, html_text_runs(piece))


# --- no cut inside a tag (H3) -----------------------------------------------------------------

_LINK_A = (
    '<a href="/page" title="read the full article here">see the article</a> and more words follow '
)
_LINK_B = '<a href="https://example.test/a b" title="see the page">read more</a>, and '
_TAG_DOCS = [
    pytest.param("<p>" + _LINK_A * 40 + "</p></div>", id="stray-end-div"),
    pytest.param("<p>Intro.<p>" + ("words and " + _LINK_B) * 200 + "end.<p>Tail.", id="omitted-p"),
    pytest.param("<b>" + _LINK_A * 40, id="one-open-inline-span"),
]


def _assert_no_cut_inside_a_tag(text: str, segs: list[Segment] | None) -> None:
    if segs is None:
        return
    assert _join(segs) == text
    inside = [False] * (len(text) + 1)
    for tok in tokenize_html(text):
        if tok.kind != "text":
            inside[tok.start + 1 : tok.end] = [True] * (tok.end - tok.start - 1)
    pos = 0
    for seg in segs:
        assert not inside[pos], repr(text[max(0, pos - 30) : pos + 30])
        pos += len(seg.text)
    for s in _sends(segs):
        assert s.count("<") == s.count(">"), repr(s[-60:])


@pytest.mark.parametrize("doc", _TAG_DOCS)
def test_html_span_is_never_cut_inside_a_tag(doc: str) -> None:
    longest_tag = max(len(m.group()) for m in _REAL_TAG.finditer(doc))
    for target in (1, 7, 40, 100, 200, 300, 700, 1000, 1500, 3000):
        segs = cut_html(doc, target)
        _assert_no_cut_inside_a_tag(doc, segs)
        for piece in _sends(segs):
            assert len(piece) <= target + longest_tag
            _assert_no_cut_inside_a_tag(piece, halve_html(piece))
    _assert_no_cut_inside_a_tag(doc, halve_html(doc))


def test_html_span_cut_keeps_an_oversized_tag_whole() -> None:
    tag = '<a title="' + "x" * 300 + '">'
    doc = "<b>" + "word " * 40 + tag + "link</a> " + "word " * 40
    assert parse_html(doc) is None
    for target in (10, 50, 120):
        segs = cut_html(doc, target)
        _assert_no_cut_inside_a_tag(doc, segs)
        assert all(len(s) <= target for s in _sends(segs))
    assert halve_html(tag) is None
    halved = halve_html("<b>" + tag + "link")
    _assert_no_cut_inside_a_tag("<b>" + tag + "link", halved)


def test_html_span_character_cut_falls_outside_a_reference() -> None:
    doc = "<b>" + "x&amp;" * 60 + "<i>y</i>"
    shape = re.compile(r"(<b>|<i>|</i>|x|y|&amp;)+")
    for target in (5, 6, 7, 20):  # a reference fits in every piece
        segs = cut_html(doc, target)
        _assert_no_cut_inside_a_tag(doc, segs)
        assert all(shape.fullmatch(s) for s in _sends(segs))


# --- properties over generated HTML (H5) ------------------------------------------------------

_P_WORDS = ["alpha", "beta", "gamma", "delta", "kappa", "omega", "x", "Zeta"]
_P_ATTRS = [
    "",
    ' class="c1"',
    ' title="a > b c"',
    " title='x \"y\" > z'",
    " href=/",
    ' data-x="1 2"',
]
_P_TEXT_TAILS = ["", ".", ". ", "\n", "\n\n", " &amp; ", " &eacute;t&#169; ", "! ", " "]
_P_OPAQUE = [
    "<!-- note\n\nstill <b>the</b> note -->",
    "<script>\nif (a < b) { s = '</p>'; }\n\nx();\n</script>",
    "<style>\np > b { color: red; }\n\n</style>",
    "<!DOCTYPE html>",
]
_P_STRAY = ["if a <b then ", "<br Second line ", "x <y z ", "a < b ", "</div>", "</b>", "<p"]


def _prop_text(rng: random.Random) -> str:
    words = " ".join(
        rng.choice(_P_WORDS) + str(rng.randint(0, 99)) for _ in range(rng.randint(1, 12))
    )
    return words + rng.choice(_P_TEXT_TAILS)


def _prop_doc(rng: random.Random, depth: int = 0) -> str:
    parts: list[str] = []
    for _ in range(rng.randint(1, 4)):
        r = rng.random()
        if r < 0.25 or depth >= 3:
            parts.append(_prop_text(rng))
        elif r < 0.38:
            tag = rng.choice(["p", "div", "section", "blockquote", "li"])
            end = "" if rng.random() < 0.15 else f"</{tag}>"
            parts.append(f"<{tag}{rng.choice(_P_ATTRS)}>{_prop_doc(rng, depth + 1)}{end}")
        elif r < 0.45:
            rows = []
            for _ in range(rng.randint(1, 3)):
                cells = "".join(
                    f"<td>{_prop_text(rng)}" + ("" if rng.random() < 0.2 else "</td>")
                    for _ in range(rng.randint(1, 3))
                )
                rows.append(f"<tr>{cells}</tr>")
            parts.append("<table>" + "".join(rows) + "</table>")
        elif r < 0.52:
            items = "".join(f"<li>{_prop_text(rng)}" for _ in range(rng.randint(1, 4)))
            parts.append(f"<ul>{items}</ul>")
        elif r < 0.66:
            tag = rng.choice(["b", "i", "a", "span", "em"])
            parts.append(f"<{tag}{rng.choice(_P_ATTRS)}>{_prop_doc(rng, depth + 1)}</{tag}>")
        elif r < 0.73:
            parts.append(rng.choice(["<br>", "<hr/>", '<img src="a b.png" alt="x > y">', "<wbr>"]))
        elif r < 0.82:
            parts.append(rng.choice(_P_OPAQUE))
        elif r < 0.92:
            parts.append(rng.choice(_P_STRAY) + _prop_text(rng))
        else:
            parts.append(rng.choice([" ", "\n", "\r\n\r\n", "\t"]))
    return "".join(parts)


_ENTITY_RE = re.compile(r"&(?:#[0-9]+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);")


def _check_properties(text: str, segs: list[Segment] | None, smaller: bool = False) -> None:
    if segs is None:
        return
    assert _join(segs) == text  # (a)
    tokens = tokenize_html(text)
    sent = _sent_mask(text, segs)
    # (b) every letter of a text token (outside a character reference) is sent
    for tok in tokens:
        if tok.kind != "text":
            continue
        refs = [m.span() for m in _ENTITY_RE.finditer(text, tok.start, tok.end)]
        for i in range(tok.start, tok.end):
            if text[i].isalpha() and not sent[i] and not any(s <= i < e for s, e in refs):
                raise AssertionError(repr(text[i : i + 40]))
    # (c) no opaque span is sent; (d) no segment boundary inside a tag or opaque span
    bounds = set()
    pos = 0
    for seg in segs:
        bounds.add(pos)
        pos += len(seg.text)
    for tok in tokens:
        if tok.kind == "opaque":
            assert not any(sent[tok.start : tok.end]), repr(text[tok.start : tok.end])
        if tok.kind != "text":
            assert not any(tok.start < b < tok.end for b in bounds), repr(text[tok.start : tok.end])
    # (e) every sent part of a repair or a halving is strictly shorter than its input
    if smaller:
        assert all(len(s) < len(text) for s in _sends(segs))


def test_properties_on_generated_html() -> None:
    rng = random.Random(20261208)
    for _ in range(300):
        doc = _prop_doc(rng)
        for size in (1, 7, 40, 200, 1000):
            _check_properties(doc, cut_html(doc, size))
        _check_properties(doc, repair_html(doc), smaller=True)
        _check_properties(doc, halve_html(doc), smaller=True)
        _check_properties(doc, html_text_runs(doc))
        _check_properties(doc, split_opaque([unit(doc, KIND_HTML)]))
