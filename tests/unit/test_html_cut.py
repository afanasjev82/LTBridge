"""Tests for HTML cutting (``ltbridge.core.html_cut``).

Texts are synthetic: generated words, lorem-style sentences and ``"x" * n``.
"""

from __future__ import annotations

import html
import random
import re

from ltbridge.core.html_cut import (
    cut_html,
    halve_html,
    html_text_runs,
    repair_html,
    split_opaque,
)
from ltbridge.core.html_tree import parse_html
from ltbridge.core.segments import KIND_HTML, KIND_RUN, KIND_TEXT, Segment, copy, sent_text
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
    assert repair_html(q) is None or _join(repair_html(q) or []) == q
    halved = halve_html(q)
    assert halved is None or _join(halved) == q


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
