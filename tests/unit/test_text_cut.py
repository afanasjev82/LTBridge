"""Tests for plain-text cutting (``ltbridge.core.text_cut``).

The first cut is a port of the smartech-translate proxy's ``text_split`` (plain-text path); most
tests below are ported from the proxy's ``tests/test_text_split.py`` and renamed to the new API.
Texts are synthetic lorem-style sentences, generated words or ``"x" * n``.
"""

from __future__ import annotations

import itertools
import random
import re

import pytest
from ltbridge.core.segments import (
    KIND_HTML,
    KIND_RUN,
    KIND_TEXT,
    PARAGRAPH_BREAK,
    Segment,
    copy,
    has_letters,
)
from ltbridge.core.text_cut import (
    HEADING_MAX_CHARS,
    MAX_REPAIR_PARTS,
    cut_text,
    halve_text,
    is_one_sentence,
    repair_text,
)

_SENTENCE = "Lorem ipsum dolor sit amet, consectetur adipiscing elit sed do eiusmod tempor."
_BIG = "Lorem ipsum dolor sit amet " * 296  # 7992 characters with letters


def _paragraph(i: int, sentences: int = 3) -> str:
    return " ".join(f"{i}.{k} {_SENTENCE}" for k in range(sentences))


def _check(q: str, max_chars: int, kind: str = KIND_TEXT) -> list[Segment]:
    """``cut_text`` plus every structural property its result must have."""
    segs = cut_text(q, max_chars, kind)
    assert "".join(s.text for s in segs) == q
    for i, seg in enumerate(segs):
        assert seg.text, i
        if seg.send:
            assert len(seg.text) <= max(1, max_chars), (i, len(seg.text))
            assert seg.text == seg.text.strip(), i
            assert has_letters(seg.text, kind), i
    return segs


def _texts(segs: list[Segment]) -> list[str]:
    """The pieces: every segment that is not whitespace only (sent or content-free)."""
    return [s.text for s in segs if s.text.strip()]


def _leads(segs: list[Segment]) -> list[str]:
    """The whitespace before each piece (``""`` when there is none)."""
    leads: list[str] = []
    pending = ""
    for seg in segs:
        if seg.text.strip():
            leads.append(pending)
            pending = ""
        else:
            pending += seg.text
    return leads


def _sends(segs: list[Segment]) -> list[str]:
    return [s.text for s in segs if s.send]


# --- the invariant over awkward inputs (ported) ----------------------------------------------

AWKWARD = [
    "",
    " ",
    "\n\n\n",
    " \t\r\n ",
    "x",
    "  padded  ",
    "\n\nleading and trailing blank lines\n\n",
    "a\r\n\r\nb\r\n\r\nc",
    "a\r\rb\r\rc",
    "a\n \t\nb",
    "one giant paragraph " * 50,
    "no-whitespace-at-all-" * 40,
    "。".join(["汉字文本" * 6] * 12),
    "<p>a</p>\n\n<p>b</p>",
    "<p>unclosed <b>bold</p>",
    "<!-- open comment <p>x</p>",
    "<p title='a > b'>x</p><p>y</p>",
    "&amp;&nbsp;&#x20AC;" * 30,
    "a < b and c > d " * 20,
    "é́ combining " * 30,
    "\U0001f600 emoji " * 30,
]


@pytest.mark.parametrize("q", AWKWARD)
@pytest.mark.parametrize("max_chars", [1, 5, 40, 100, 10_000])
def test_invariant_on_awkward_inputs(q: str, max_chars: int) -> None:
    _check(q, max_chars)


def _random_text(rng: random.Random) -> str:
    alphabet = [
        "a",
        "b",
        " ",
        " ",
        "\n",
        "\r\n",
        "\n\n",
        ". ",
        "! ",
        "。",
        "\t",
        "<p>",
        "</p>",
        "<br>",
        "&amp;",
        "é",
    ]
    return "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 400)))


def test_invariant_on_seeded_random_corpus() -> None:
    rng = random.Random(20261207)
    for _ in range(600):
        q = _random_text(rng)
        max_chars = rng.choice([1, 3, 10, 30, 80, 500])
        _check(q, max_chars)


# --- plain-text cut rules (ported) -----------------------------------------------------------


def test_text_that_fits_is_one_piece_with_whitespace_kept_outside() -> None:
    segs = _check("  short text\n", 100)
    assert segs == [copy("  "), Segment("short text", True), copy("\n")]


def test_paragraphs_are_cut_at_blank_lines_and_separators_kept() -> None:
    paragraphs = [_paragraph(i) for i in range(6)]
    q = "\n\n".join(paragraphs)
    segs = _check(q, len(paragraphs[0]) * 2 + 2)
    assert _texts(segs) == [
        "\n\n".join(paragraphs[0:2]),
        "\n\n".join(paragraphs[2:4]),
        "\n\n".join(paragraphs[4:6]),
    ]
    assert _leads(segs) == ["", "\n\n", "\n\n"]


def test_crlf_and_whitespace_only_lines_are_paragraph_breaks() -> None:
    paragraphs = [_paragraph(i) for i in range(4)]
    q = "\r\n\r\n".join(paragraphs[:2]) + "\n  \t\n" + "\r\n\r\n".join(paragraphs[2:])
    segs = _check(q, len(paragraphs[0]) * 2 + 4)
    assert len(_texts(segs)) == 2
    assert _leads(segs)[1] == "\n  \t\n"


def test_single_line_breaks_are_not_used_while_paragraph_breaks_suffice() -> None:
    lines = [_paragraph(i, 1) for i in range(8)]
    paragraphs = ["\n".join(lines[0:4]), "\n".join(lines[4:8])]
    q = "\n\n".join(paragraphs)
    segs = _check(q, len(paragraphs[0]) + 5)
    assert _texts(segs) == paragraphs


def test_a_paragraph_too_long_alone_is_cut_at_line_breaks() -> None:
    lines = [_paragraph(i, 1) for i in range(6)]
    q = "\n".join(lines)
    segs = _check(q, len(lines[0]) * 2 + 1)
    texts = _texts(segs)
    assert len(texts) == 3
    assert all(lead in ("", "\n") for lead in _leads(segs))
    assert texts[1] == "\n".join(lines[2:4])


def test_a_line_too_long_alone_is_cut_at_sentence_ends() -> None:
    sentences = [f"Sentence {i} of the line, lorem ipsum dolor sit amet." for i in range(6)]
    q = " ".join(sentences[:2]) + " " + "! ".join(s[:-1] for s in sentences[2:4]) + "! "
    q += "? ".join(s[:-1] for s in sentences[4:]) + "?"
    segs = _check(q, len(sentences[0]) * 2 + 2)
    texts = _texts(segs)
    assert len(texts) == 3
    for text in texts[:-1]:
        assert text[-1] in ".!?"


def test_sentence_ends_beat_plain_whitespace() -> None:
    q = "Alpha beta gamma delta. Epsilon zeta eta theta. Iota kappa lambda mu."
    segs = _check(q, 50)
    assert all(text.endswith(".") for text in _texts(segs))


def test_cjk_full_stop_is_a_sentence_end_without_a_space() -> None:
    sentence = "这是一个测试句子" * 3 + "。"
    q = sentence * 6
    segs = _check(q, len(sentence) * 2)
    texts = _texts(segs)
    assert len(texts) == 3
    assert all(text.endswith("。") for text in texts)
    assert all(lead == "" for lead in _leads(segs))


def test_last_resort_is_whitespace() -> None:
    q = " ".join(f"word{i}" for i in range(40))
    segs = _check(q, 60)
    assert len(_texts(segs)) >= 4
    assert all(lead in ("", " ") for lead in _leads(segs))


def test_one_giant_paragraph_among_small_ones() -> None:
    small = [_paragraph(i, 1) for i in range(3)]
    giant = "\n".join(_paragraph(10 + i, 2) for i in range(10))
    q = "\n\n".join([small[0], giant, small[1], small[2]])
    max_chars = len(_paragraph(10, 2)) * 3 + 2
    texts = _texts(_check(q, max_chars))
    # Paragraph breaks are still pieces' edges; only the giant paragraph is cut inside.
    assert texts[0].startswith(small[0])
    assert texts[-1].endswith(small[2])


# --- balance (ported) ------------------------------------------------------------------------


def test_balanced_not_greedy_last_piece_is_not_a_tiny_remainder() -> None:
    # 7 equal paragraphs, room for 3 per piece: greedy would give 3+3+1.
    paragraphs = [_paragraph(i) for i in range(7)]
    q = "\n\n".join(paragraphs)
    unit = len(paragraphs[0]) + 2
    texts = _texts(_check(q, unit * 3))
    assert len(texts) == 3
    sizes = [len(t) for t in texts]
    assert max(sizes) - min(sizes) <= unit + 2, sizes


def test_fewest_pieces() -> None:
    paragraphs = [_paragraph(i) for i in range(10)]
    q = "\n\n".join(paragraphs)
    for per_piece in range(1, 11):
        max_chars = len(paragraphs[0]) * per_piece + 2 * (per_piece - 1)
        texts = _texts(_check(q, max_chars))
        assert len(texts) == -(-10 // per_piece), per_piece


def test_measured_case_15k_text_at_8000_gives_two_even_pieces() -> None:
    paragraphs: list[str] = []
    while len("\n\n".join(paragraphs)) < 15_000:
        paragraphs.append(_paragraph(len(paragraphs), 4))
    q = "\n\n".join(paragraphs)
    assert 15_000 <= len(q) < 15_000 + len(paragraphs[-1]) + 2
    texts = _texts(_check(q, 8000))
    assert len(texts) == 2
    sizes = [len(t) for t in texts]
    assert max(sizes) - min(sizes) < len(paragraphs[0]) * 2, sizes


# --- content-free units ride with a neighbour (ported) ---------------------------------------


def test_content_free_paragraph_rides_with_a_neighbour_in_text_mode() -> None:
    paragraphs = [_paragraph(i) for i in range(4)]
    numbers = "1 2 3 4 5 6 7 8 9 10"
    q = "\n\n".join([paragraphs[0], paragraphs[1], numbers, paragraphs[2], paragraphs[3]])
    texts = _texts(_check(q, len(paragraphs[0]) * 2 + len(numbers) + 4))
    assert len(texts) == 2
    assert all(t != numbers for t in texts)


# --- heading-aware cuts and min-max balance (ported) -----------------------------------------


def _brute_best(sizes: list[int], gap: int, limit: int) -> tuple[int, int] | None:
    """(fewest pieces, smallest largest piece) over every partition of the units."""
    n = len(sizes)
    for k in range(1, n + 1):
        best: int | None = None
        for cuts in itertools.combinations(range(1, n), k - 1):
            bounds = [0, *cuts, n]
            lens = [sum(sizes[a:b]) + gap * (b - a - 1) for a, b in itertools.pairwise(bounds)]
            if max(lens) <= limit and (best is None or max(lens) < best):
                best = max(lens)
        if best is not None:
            return k, best
    return None


def test_heading_constant_is_80() -> None:
    assert HEADING_MAX_CHARS == 80
    assert MAX_REPAIR_PARTS == 4


def test_a_piece_does_not_end_on_a_heading_when_another_cut_fits() -> None:
    body = [_paragraph(i) for i in range(5)]
    heading = "Chapter two"
    q = "\n\n".join([body[0], body[1], heading, body[2], body[3], body[4]])
    p = len(body[0])
    max_chars = 3 * p + len(heading) + 10
    texts = _texts(_check(q, max_chars))
    assert len(texts) == 2
    assert not any(t.endswith(heading) for t in texts)
    assert heading + "\n\n" + body[2] in texts[0] + texts[1]


def test_a_cut_after_a_heading_is_used_when_it_is_the_only_one_that_fits() -> None:
    first = _paragraph(0)
    second = _paragraph(1) + " " + "x" * 50
    heading = "Chapter two"
    q = f"{first}\n\n{heading}\n\n{second}"
    texts = _texts(_check(q, len(second) + 1))
    assert texts == [first + "\n\n" + heading, second]


@pytest.mark.parametrize(("length", "is_heading"), [(79, True), (80, False)])
def test_heading_is_a_paragraph_shorter_than_80_characters(length: int, is_heading: bool) -> None:
    body = [_paragraph(i) for i in range(5)]
    heading = "H" * length
    q = "\n\n".join([body[0], body[1], heading, body[2], body[3], body[4]])
    texts = _texts(_check(q, 3 * len(body[0]) + length + 10))
    assert len(texts) == 2
    assert texts[0].endswith(heading) is not is_heading


def test_a_heading_inside_crlf_text_stays_with_its_paragraph() -> None:
    body = [_paragraph(i) for i in range(5)]
    heading = "Chapter two"
    q = "\r\n\r\n".join([body[0], body[1], heading, body[2], body[3], body[4]])
    texts = _texts(_check(q, 3 * len(body[0]) + len(heading) + 20))
    assert len(texts) == 2
    assert not any(t.endswith(heading) for t in texts)


def test_balance_minimises_the_largest_piece() -> None:
    sizes = [24, 37, 52, 20, 28, 33, 44]
    q = "\n".join("a" * s for s in sizes)
    lens = [len(t) for t in _texts(_check(q, 97))]
    assert (len(lens), max(lens)) == _brute_best(sizes, 1, 97) == (4, 73), lens


def test_balance_matches_brute_force_on_a_seeded_corpus() -> None:
    rng = random.Random(7)
    checked = 0
    for _ in range(400):
        sizes = [rng.randint(1, 60) for _ in range(rng.randint(2, 8))]
        limit = rng.randint(max(sizes), 160)
        q = "\n".join("b" * s for s in sizes)  # line units: never headings
        lens = [len(t) for t in _texts(_check(q, limit))]
        expected = _brute_best(sizes, 1, limit)
        if expected is None or expected[0] == 1:
            continue
        assert (len(lens), max(lens)) == expected, (sizes, limit, lens)
        checked += 1
    assert checked > 100


def test_no_tiny_middle_piece_when_an_even_partition_exists() -> None:
    sizes = [50, 50, 50, 50, 50, 50]
    q = "\n".join("c" * s for s in sizes)
    assert [len(t) for t in _texts(_check(q, 110))] == [101, 101, 101]


# --- fewest heading cuts, content-free lines (ported) ----------------------------------------


def _para(n: int, tag: str) -> str:
    """A plain-text paragraph of exactly ``n`` characters (letters and spaces, no blank line)."""
    word = (tag + "abcdefgh")[:8]
    return (" ".join([word] * (n // 9 + 1)))[: n - 1].rstrip().ljust(n - 1, "x") + "."


def _heading_ends(texts: list[str]) -> int:
    """How many pieces (all but the last) end on a heading-like paragraph: shorter than
    ``HEADING_MAX_CHARS``, or without letters whatever its length."""
    count = 0
    for text in texts[:-1]:
        last = PARAGRAPH_BREAK.split(text)[-1]
        if len(last) < HEADING_MAX_CHARS or not has_letters(last, KIND_TEXT):
            count += 1
    return count


def _brute_heading_best(sizes: list[int], limit: int) -> tuple[int, int, int] | None:
    """(fewest pieces, then fewest heading ends, then smallest largest piece) over every
    partition of paragraphs of ``sizes`` joined by blank lines."""
    n = len(sizes)
    for k in range(1, n + 1):
        best: tuple[int, int] | None = None
        for cuts in itertools.combinations(range(1, n), k - 1):
            bounds = [0, *cuts, n]
            lens = [sum(sizes[a:b]) + 2 * (b - a - 1) for a, b in itertools.pairwise(bounds)]
            if max(lens) > limit:
                continue
            heads = sum(1 for c in cuts if sizes[c - 1] < HEADING_MAX_CHARS)
            if best is None or (heads, max(lens)) < best:
                best = (heads, max(lens))
        if best is not None:
            return k, best[0], best[1]
    return None


def test_an_unavoidable_heading_cut_does_not_allow_every_other_heading_cut() -> None:
    sizes = [1762, 23, 1650, 53, 58, 1002, 911, 62]
    q = "\n\n".join(_para(s, str(i)) for i, s in enumerate(sizes))
    texts = _texts(_check(q, 2000))
    lens = [len(t) for t in texts]
    assert (len(texts), _heading_ends(texts), max(lens)) == _brute_heading_best(sizes, 2000)
    assert _heading_ends(texts) == 1, lens


def test_heading_cuts_match_brute_force_on_a_seeded_corpus() -> None:
    rng = random.Random(11)
    checked = 0
    for _ in range(300):
        sizes = [
            rng.randint(5, 79) if rng.random() < 0.4 else rng.randint(80, 400)
            for _ in range(rng.randint(2, 9))
        ]
        limit = rng.randint(max(sizes), 900)
        q = "\n\n".join(_para(s, str(i)) for i, s in enumerate(sizes))
        expected = _brute_heading_best(sizes, limit)
        texts = _texts(_check(q, limit))
        if expected is None or expected[0] == 1:
            continue
        got = (len(texts), _heading_ends(texts), max(len(t) for t in texts))
        assert got == expected, (sizes, limit, [len(t) for t in texts])
        checked += 1
    assert checked > 100


@pytest.mark.parametrize("line", ["* * *", "2024", "---"])
def test_a_content_free_line_heads_the_next_piece_instead_of_ending_one(line: str) -> None:
    q = f"{_BIG[:5000].rstrip()}\n\n{line}\n\n{_BIG[:5000].rstrip()}"
    texts = _texts(_check(q, 8000))
    assert len(texts) == 2
    assert not texts[0].endswith(line)
    assert texts[1].startswith(line + "\n\n")


def test_a_content_free_line_ends_a_piece_only_when_the_next_has_no_room() -> None:
    first, last = _BIG[:5000].rstrip(), _BIG.rstrip() + " tail"  # 7996: no room for 7 more
    q = f"{first}\n\n* * *\n\n{last}"
    assert _texts(_check(q, 8000)) == [f"{first}\n\n* * *", last]


def _free(n: int) -> str:
    """A content-free paragraph of exactly ``n`` characters (digits and dots, no letter)."""
    return ("1." * n)[:n]


def _brute_free_best(sizes: list[int], free: list[bool], limit: int) -> tuple[int, int, int] | None:
    """(fewest pieces, fewest heading ends, smallest largest piece) over every partition of
    paragraphs of ``sizes`` joined by blank lines in which every piece holds a content
    paragraph (``free[i]`` marks a content-free one)."""
    n = len(sizes)
    for k in range(1, n + 1):
        best: tuple[int, int] | None = None
        for cuts in itertools.combinations(range(1, n), k - 1):
            bounds = [0, *cuts, n]
            if any(all(free[a:b]) for a, b in itertools.pairwise(bounds)):
                continue
            lens = [sum(sizes[a:b]) + 2 * (b - a - 1) for a, b in itertools.pairwise(bounds)]
            if max(lens) > limit:
                continue
            heads = sum(1 for c in cuts if sizes[c - 1] < HEADING_MAX_CHARS or free[c - 1])
            if best is None or (heads, max(lens)) < best:
                best = (heads, max(lens))
        if best is not None:
            return k, best[0], best[1]
    return None


def test_a_content_free_line_never_raises_the_piece_count() -> None:
    q = "\n\n".join(
        [_para(3000, "a"), _para(2990, "b"), "* * *", _para(7000, "c"), _para(995, "d")]
    )
    assert len(q) == 13998
    assert [len(t) for t in _texts(_check(q, 8000))] == [5999, 7997]


def test_content_free_lines_match_brute_force_on_a_seeded_corpus() -> None:
    rng = random.Random(23)
    checked = 0
    for _ in range(400):
        n = rng.randint(2, 9)
        free = [rng.random() < 0.3 for _ in range(n)]
        if all(free):
            free[rng.randrange(n)] = False
        sizes = [
            rng.randint(3, 120)
            if f
            else (rng.randint(5, 79) if rng.random() < 0.3 else rng.randint(80, 400))
            for f in free
        ]
        limit = rng.randint(max(sizes), 900)
        q = "\n\n".join(
            _free(s) if f else _para(s, str(i)) for i, (s, f) in enumerate(zip(sizes, free))
        )
        expected = _brute_free_best(sizes, free, limit)
        texts = _texts(_check(q, limit))  # never None: the proxy's "cannot cut" is gone
        if expected is None or expected[0] == 1:
            continue
        got = (len(texts), _heading_ends(texts), max(len(t) for t in texts))
        assert got == expected, (sizes, free, limit, [len(t) for t in texts])
        checked += 1
    assert checked > 100


def test_a_cut_after_a_long_content_free_paragraph_is_a_heading_cut() -> None:
    first, rule, last = _para(100, "a"), "=" * 100, _para(180, "b")
    q = f"{first}\n\n{rule}\n\n{last}"
    assert _texts(_check(q, 300)) == [first, f"{rule}\n\n{last}"]


def test_a_long_content_free_paragraph_still_ends_a_piece_when_that_is_the_only_cut() -> None:
    first, rule, last = _para(150, "a"), "=" * 100, _para(250, "b")
    q = f"{first}\n\n{rule}\n\n{last}"
    assert _texts(_check(q, 260)) == [f"{first}\n\n{rule}", last]


# --- new in LTBridge: cut_text is total --------------------------------------------------------

_WORDS = ["lorem", "ipsum", "Dolor", "sit", "amet", "consectetur", "x" * 23, "adipiscing"]
_GLUE = ["\n", "\r\n", "\n \n", ". ", "。", "\t", " ", " ", " ", " "]
_EDGES = ["", " ", "\n", "\t ", "\r\n", "\n\n"]


def _corpus_text(rng: random.Random) -> str:
    parts = [rng.choice(_EDGES)]
    for _ in range(rng.randint(1, 90)):
        r = rng.random()
        if r < 0.5:
            parts.append(rng.choice(_WORDS))
        elif r < 0.6:
            digits = "".join(rng.choice("0123456789") for _ in range(rng.randint(1, 8)))
            parts.append("\n" + digits + "\n")
        else:
            parts.append(rng.choice(_GLUE))
    parts.append(rng.choice(_EDGES))
    return "".join(parts)


def test_cut_text_join_invariant_on_seeded_corpus() -> None:
    rng = random.Random(7)
    for _ in range(300):
        q = _corpus_text(rng)
        for target in (5, 17, 60, 300):
            segs = cut_text(q, target)
            assert "".join(s.text for s in segs) == q, (len(q), target)
            for seg in segs:
                if seg.send:
                    assert len(seg.text) <= target, (len(q), target, len(seg.text))
                    assert has_letters(seg.text, KIND_TEXT)
                    assert seg.text == seg.text.strip()


def test_cut_text_fits_returns_edges_and_one_unit() -> None:
    assert cut_text("  Hello.\n", 100) == [copy("  "), Segment("Hello.", True), copy("\n")]


def test_cut_text_run_without_whitespace_cut_at_character_boundary() -> None:
    segs = cut_text("x" * 1000, 300)
    sends = [s for s in segs if s.send]
    assert len(sends) == 4 and all(len(s.text) <= 300 for s in sends)
    assert "".join(s.text for s in segs) == "x" * 1000


def test_cut_text_never_returns_none_for_content_free_blocks() -> None:
    q = "1\n\n" * 200 + "word"
    segs = _check(q, 10)
    sends = _sends(segs)
    assert len(sends) == 1 and sends[0].endswith("word")
    assert len(_texts(segs)) > 1


# --- repair_text ------------------------------------------------------------------------------


def test_repair_text_uses_paragraphs_first() -> None:
    paragraphs = [_paragraph(i, 1 + i % 3) for i in range(6)]
    text = "\n\n".join(paragraphs)
    segs = repair_text(text)
    assert segs is not None
    assert "".join(s.text for s in segs) == text
    sends = _sends(segs)
    assert 2 <= len(sends) <= 4
    for send in sends:
        assert all(part in paragraphs for part in send.split("\n\n")), send[:20]


def test_repair_text_falls_back_to_lines_then_sentences() -> None:
    lines = [_paragraph(i, 1) for i in range(10)]
    text = "\n".join(lines)
    segs = repair_text(text)
    assert segs is not None and "".join(s.text for s in segs) == text
    sends = _sends(segs)
    assert len(sends) == 4
    for send in sends:
        assert all(part in lines for part in send.split("\n"))
    assert all(s.text == "\n" for s in segs if not s.send)

    sentences = [f"Sentence {i} lorem ipsum dolor sit amet." for i in range(5)]
    line = " ".join(sentences)
    segs = repair_text(line)
    assert segs is not None and "".join(s.text for s in segs) == line
    sends = _sends(segs)
    assert len(sends) == 4
    assert all(send.endswith(".") for send in sends)
    assert all(s.text == " " for s in segs if not s.send)


def test_repair_text_four_balanced_parts_of_twelve_paragraphs() -> None:
    paragraphs = [_paragraph(i, 2) for i in range(12)]
    text = "\n\n".join(paragraphs)
    segs = repair_text(text)
    assert segs is not None and "".join(s.text for s in segs) == text
    assert _sends(segs) == ["\n\n".join(paragraphs[i : i + 3]) for i in (0, 3, 6, 9)]


def test_repair_text_two_paragraphs_two_parts() -> None:
    text = f"  {_paragraph(0)}\n\n{_paragraph(1)}\n"
    segs = repair_text(text)
    assert segs == [
        copy("  "),
        Segment(_paragraph(0), True),
        copy("\n\n"),
        Segment(_paragraph(1), True),
        copy("\n"),
    ]


def test_repair_text_uncuttable_returns_none() -> None:
    assert repair_text("One long sentence without an end") is None
    assert repair_text("x" * 500) is None
    assert repair_text("  One long sentence without an end \n") is None
    assert repair_text("~ 12 ~ One long sentence without an end") is None  # one line
    # A sentence end is no line end: what is before or after it stays in the unit.
    assert repair_text("12. Choose it today") is None
    assert repair_text("Choose it today. ~") is None
    assert repair_text("~\n\n12345") is None  # no line with letters
    assert repair_text("One sentence.\n\n~", max_parts=1) is None


@pytest.mark.parametrize("kind", [KIND_TEXT, KIND_RUN, KIND_HTML])
@pytest.mark.parametrize(
    ("lead", "trail"),
    [
        ("", "\n\n~"),
        ("", "\n~"),
        ("~\n\n", ""),
        ("* * *\n", "\n---"),
        ("", "\n\n    \n  \n\n~"),
        ("", "\n\n~\n\n~\n~"),
        ("1.\n\n---\n", "\n\n~\n12"),
        ("", "\n\n12345"),
        ("", "\r\n\r\n~\r\n"),
        ("", "\r~"),
        (" \n~\n  ", "  \n ~ \n"),
    ],
)
def test_repair_text_copies_the_lines_without_letters_around_one_sentence(
    kind: str, lead: str, trail: str
) -> None:
    text = f"{lead}Choose it today.{trail}"
    segs = repair_text(text, kind)
    assert segs is not None
    assert "".join(s.text for s in segs) == text
    assert _sends(segs) == ["Choose it today."]
    assert [s.kind for s in segs if s.send] == [kind]
    assert all(s.text for s in segs)


def test_repair_text_reads_letters_as_the_kind_does() -> None:
    """A reference is a character in a text run and in html, and letters in a plain text; a
    tag has no letters in html."""
    text = "Choose it today.\n&nbsp;"
    for kind in (KIND_RUN, KIND_HTML):
        assert repair_text(text, kind) == [
            Segment("Choose it today.", True, kind),
            copy("\n&nbsp;"),
        ]
    segs = repair_text(text, KIND_TEXT)
    assert segs is not None and _sends(segs) == ["Choose it today.", "&nbsp;"]
    assert repair_text("Choose it today.\n<hr>", KIND_HTML) == [
        Segment("Choose it today.", True, KIND_HTML),
        copy("\n<hr>"),
    ]


def test_repair_text_keeps_a_line_without_letters_in_a_text_of_two_sentences() -> None:
    """Two spans with letters: the line without letters rides with a span, as before."""
    segs = repair_text("Choose it today. Pay it later.\n\n~")
    assert segs is not None and _sends(segs) == ["Choose it today.", "Pay it later.\n\n~"]
    segs = repair_text("~\nChoose it today.\n\nPay it later.")
    assert segs is not None and _sends(segs) == ["~\nChoose it today.", "Pay it later."]


def test_repair_text_join_invariant_on_lines_without_letters() -> None:
    rng = random.Random(23)
    lines = ["~", "---", "12", "", "  ", "One word", "Two words. And more.", " Three ", "\u5b57"]
    cut = 0
    for case in range(3000):
        kind = rng.choice([KIND_TEXT, KIND_RUN, KIND_HTML])
        seps = ["\n", "\n\n", "\r\n", "\r", " "]
        text = "".join(rng.choice(lines) + rng.choice(seps) for _ in range(rng.randint(1, 6)))
        segs = repair_text(text, kind)
        if segs is None:
            continue
        cut += 1
        assert "".join(s.text for s in segs) == text, case
        for seg in segs:
            assert seg.send == has_letters(seg.text, seg.kind), case
            assert not seg.send or (seg.kind == kind and seg.text == seg.text.strip()), case
            assert len(seg.text) < len(text), case
    assert cut > 1500


def test_repair_text_max_parts() -> None:
    paragraphs = [_paragraph(i) for i in range(6)]
    segs = repair_text("\n\n".join(paragraphs), max_parts=2)
    assert segs is not None and len(_sends(segs)) == 2


# --- halve_text -------------------------------------------------------------------------------


def test_halve_text_near_middle_and_char_fallback() -> None:
    segs = halve_text("aaa bbb. ccc ddd")
    assert segs is not None and _sends(segs) == ["aaa bbb.", "ccc ddd"]
    assert "".join(s.text for s in segs) == "aaa bbb. ccc ddd"
    segs = halve_text("x" * 10)
    assert segs is not None and _sends(segs) == ["x" * 5, "x" * 5]
    assert halve_text("x") is None
    assert halve_text("  x \n") is None


# --- entity rule ------------------------------------------------------------------------------

_ENTITY_Q = "&amp;" * 200 + "x&amp;" * 200
_WHOLE = re.compile(r"(x|&amp;)+")


@pytest.mark.parametrize("kind", [KIND_RUN, KIND_HTML])
def test_char_boundary_cuts_never_split_an_entity(kind: str) -> None:
    segs = cut_text(_ENTITY_Q, 7, kind)
    assert "".join(s.text for s in segs) == _ENTITY_Q
    pieces = [s.text for s in segs]
    assert pieces and all(_WHOLE.fullmatch(p) for p in pieces), [p for p in pieces][:5]
    assert all(len(s.text) <= 7 for s in segs if s.send)
    halves = halve_text(_ENTITY_Q, kind)
    assert halves is not None and "".join(s.text for s in halves) == _ENTITY_Q
    assert all(_WHOLE.fullmatch(s.text) for s in halves)


def test_char_boundary_cuts_split_entities_in_plain_text() -> None:
    segs = cut_text(_ENTITY_Q, 7, KIND_TEXT)
    assert "".join(s.text for s in segs) == _ENTITY_Q
    assert any(not _WHOLE.fullmatch(s.text) for s in segs if s.send)


@pytest.mark.parametrize("target", [7, 13, 100, 333, 600])
def test_html_flag_keeps_references_whole_in_text_kind(target: int) -> None:
    q = "abcd&amp;" * 333
    segs = cut_text(q, target, KIND_TEXT, html=True)
    assert "".join(s.text for s in segs) == q
    assert all(s.text.count("&") == s.text.count("&amp;") == s.text.count("amp;") for s in segs)
    assert all(s.kind == KIND_TEXT for s in segs)
    halves = halve_text(q, KIND_TEXT, html=True)
    assert halves is not None
    assert all(s.text.count("&") == s.text.count("&amp;") for s in halves)
    halves = halve_text("ab&amp;cd", KIND_TEXT, html=True)
    assert halves is not None and all(s.text.count("&") == s.text.count("&amp;") for s in halves)


# --- code points: combining marks, joiners, variation selectors -------------------------------

_ZWJ = chr(0x200D)
_ACUTE = chr(0x301)  # combining acute accent
_VS16 = chr(0xFE0F)  # variation selector 16
_FAMILY = chr(0x1F468) + _ZWJ + chr(0x1F469) + _ZWJ + chr(0x1F467)  # five code points


def _bad_boundary(text: str, pos: int) -> bool:
    """True when a cut at ``pos`` falls before a combining mark, a joiner or a variation
    selector, or right after a joiner."""
    import unicodedata

    nxt = text[pos]
    prev = text[pos - 1]
    selector = 0xFE00 <= ord(nxt) <= 0xFE0F or 0xE0100 <= ord(nxt) <= 0xE01EF
    return unicodedata.category(nxt).startswith("M") or nxt == _ZWJ or selector or prev == _ZWJ


def _cut_points(segs: list[Segment]) -> list[int]:
    points, at = [], 0
    for seg in segs[:-1]:
        at += len(seg.text)
        points.append(at)
    return points


@pytest.mark.parametrize(
    "q",
    [
        ("e" + _ACUTE) * 400,
        _FAMILY * 120,
        (chr(0x2764) + _VS16 + "x") * 200,
        "a" + _ACUTE * 3 + "b" * 50 + (("e" + _ACUTE) * 3 + _FAMILY) * 60,
    ],
    ids=["combining", "zwj-family", "variation-selector", "mixed"],
)
@pytest.mark.parametrize("target", [7, 11, 20, 64, 333])
def test_char_boundary_cuts_keep_clusters_whole(q: str, target: int) -> None:
    for segs in (cut_text(q, target), halve_text(q)):
        assert segs is not None
        assert "".join(s.text for s in segs) == q
        bad = [p for p in _cut_points(segs) if _bad_boundary(q, p)]
        assert bad == [], bad[:5]
    assert all(len(s.text) <= target for s in cut_text(q, target) if s.send)


# --- sentence ends: other scripts, ellipsis, closing quotes -----------------------------------


@pytest.mark.parametrize(
    ("q", "parts"),
    [
        (
            "你今天去哪里了？我去了公园！天气很好啊！我们明天再去吧？好的！",
            ["你今天去哪里了？", "我去了公园！", "天气很好啊！", "我们明天再去吧？", "好的！"],
        ),
        (
            "मैं घर जा रहा हूँ। वह स्कूल जा रही है। हम कल मिलेंगे।",
            ["मैं घर जा रहा हूँ।", "वह स्कूल जा रही है।", "हम कल मिलेंगे।"],
        ),
        (
            "هل أنت بخير؟ نعم أنا بخير؟ شكرا لك؟",
            ["هل أنت بخير؟", "نعم أنا بخير؟", "شكرا لك؟"],
        ),
        (
            'He said "Stop now." She said "No way." They left "at once."',
            ['He said "Stop now."', 'She said "No way."', 'They left "at once."'],
        ),
        (
            "Wait for it… Then it came… And it went…",
            ["Wait for it…", "Then it came…", "And it went…"],
        ),
        (
            "He left (for good.) She stayed [in town!] They saw «it?» Done.",
            ["He left (for good.)", "She stayed [in town!]", "They saw «it?»", "Done."],
        ),
    ],
    ids=["zh", "hi", "ar", "quoted", "ellipsis", "brackets"],
)
def test_repair_text_cuts_at_sentence_ends_of_other_scripts(q: str, parts: list[str]) -> None:
    segs = repair_text(q, max_parts=len(parts))
    assert segs is not None
    assert "".join(s.text for s in segs) == q
    assert _sends(segs) == parts


def test_cjk_quotation_is_never_cut_between_stop_and_closing_quote() -> None:
    q = "彼は「行きます。」と言った。私は「待って。」と答えた。"
    # From 10 characters up (finding 9 used 10); below the longest sentence (14) a sentence
    # is cut at character boundaries.
    for segs in [repair_text(q), *(cut_text(q, t) for t in range(10, len(q) + 1))]:
        assert segs is not None
        assert "".join(s.text for s in segs) == q
        for p in _cut_points(segs):
            assert not (q[p - 1] == "。" and q[p] == "」"), p
    segs = repair_text(q)
    # The quotation ends its sentence: the cut falls after the closing quote.
    assert segs is not None
    assert _sends(segs) == ["彼は「行きます。」", "と言った。", "私は「待って。」", "と答えた。"]


def test_cjk_question_and_exclamation_are_zero_width_sentence_ends() -> None:
    # Sentences of 13, 21, 9 and 13 characters: equal character slices would not land on
    # their ends.
    q = "这是测试" * 3 + "？" + "那是句子" * 5 + "！" + "好的" * 4 + "？" + "再见" * 6 + "！"
    segs = _check(q, 30)
    texts = _texts(segs)
    assert len(texts) == 3
    assert all(text[-1] in "？！" for text in texts)


def test_a_run_of_terminators_is_not_split() -> None:
    q = "你在说什么？！我不知道！！好吧。。。再见"
    for t in range(8, len(q) + 1):  # every sentence fits: no character-boundary cut
        segs = cut_text(q, t)
        for p in _cut_points(segs):
            assert not (q[p - 1] in "。！？" and q[p] in "。！？"), (t, p)


def test_existing_sentence_rules_unchanged() -> None:
    q = "Alpha beta. Gamma delta! Epsilon zeta? Eta theta"
    segs = repair_text(q)
    assert segs is not None
    assert _sends(segs) == ["Alpha beta.", "Gamma delta!", "Epsilon zeta?", "Eta theta"]
    # A closing quote that does not follow a terminator is no sentence end.
    assert repair_text('He said "stop" and "go" then left') is None


# --- time: the exact heading search and the gap scan stay cheap -------------------------------


def _best_ms(fn: object, repeat: int = 3) -> float:
    import time

    best = float("inf")
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()  # type: ignore[operator]
        best = min(best, time.perf_counter() - t0)
    return best * 1000


@pytest.mark.parametrize("target", [300, 500, 800, 1000, 1500, 2000, 3000])
def test_cut_text_on_32k_short_paragraphs_is_fast(target: int) -> None:
    rng = random.Random(5)
    paras: list[str] = []
    while sum(len(p) + 2 for p in paras) < 32000:
        paras.append(" ".join(rng.choice(["alpha", "beta", "gamma"]) for _ in range(8)) + ".")
    q = "\n\n".join(paras)[:32000]
    # Generous bound for a loaded CI host; the measured figures are in the fix report.
    assert _best_ms(lambda: cut_text(q, target)) < 150


def test_cut_text_on_32k_lines_at_small_target_is_fast() -> None:
    rng = random.Random(6)
    q = "\n".join(
        " ".join(rng.choice(["alpha", "beta", "gamma", "delta"]) for _ in range(6))
        for _ in range(1100)
    )[:32000]
    assert _best_ms(lambda: cut_text(q, 40)) < 150


# --- K5: no cut between a CJK stop and its closing quote ---------------------------------------

_STOP, _CLOSE_Q, _OPEN_Q = chr(0x3002), chr(0x300D), chr(0x300C)
_SAYS = chr(0x5F7C) + chr(0x306F) + _OPEN_Q + chr(0x884C) + chr(0x304D) + chr(0x307E)
_SAYS += chr(0x3059) + _STOP + _CLOSE_Q  # "he said 'I will go.'"
_TAIL = chr(0x3068) + chr(0x8A00) + chr(0x3063) + chr(0x305F) + _STOP


@pytest.mark.parametrize("text", [_SAYS + " " + _TAIL, _SAYS + "\n" + _TAIL, _SAYS])
def test_no_gap_between_a_cjk_stop_and_its_closing_quote(text: str) -> None:
    from ltbridge.core import text_cut

    gaps = text_cut._text_gaps(text, 0, len(text))
    assert all(text[s - 1 : s + 1] != _STOP + _CLOSE_Q for s, _e, _l in gaps)


def test_cjk_closing_quote_without_whitespace_keeps_its_gap_after_the_quote() -> None:
    from ltbridge.core import text_cut

    text = _SAYS + _TAIL
    gaps = text_cut._text_gaps(text, 0, len(text))
    assert (len(_SAYS), len(_SAYS), 3) in gaps
    assert all(text[s - 1 : s + 1] != _STOP + _CLOSE_Q for s, _e, _l in gaps)


def test_cut_text_never_starts_a_piece_with_a_closing_quote() -> None:
    text = (_SAYS + " ") * 30
    for target in range(20, 198, 3):
        pieces = cut_text(text, target)
        assert "".join(s.text for s in pieces) == text
        assert not any(s.text.startswith(_CLOSE_Q) for s in pieces), target


# --- K6: the character-reference rule has the last word ---------------------------------------

_ZWJ_CH = chr(0x200D)
_VS16 = chr(0xFE0F)
_ACUTE = chr(0x0301)
_REF = re.compile(r"&(?:#[0-9]+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);")


def _inside_reference(text: str, pos: int) -> bool:
    return any(m.start() < pos < m.end() for m in _REF.finditer(text))


def _boundaries(pieces: list[Segment]) -> list[int]:
    out, pos = [], 0
    for s in pieces:
        out.append(pos)
        pos += len(s.text)
    return [*out, pos]


def test_cut_text_html_prefers_a_position_outside_both_a_reference_and_a_cluster() -> None:
    q = "&#160;" + _ZWJ_CH + "a" + _VS16 + "&#160;&#160;ba" + chr(0x1F468)
    pieces = cut_text(q, 11, html=True)
    assert "".join(s.text for s in pieces) == q
    assert not any(_inside_reference(q, b) for b in _boundaries(pieces))
    assert pieces[0].text == "&#160;" + _ZWJ_CH + "a" + _VS16


def test_halve_text_html_never_splits_a_reference() -> None:
    q = "&#160;" + _VS16
    halves = halve_text(q, html=True)
    assert halves is not None
    assert "".join(s.text for s in halves) == q
    assert not any(_inside_reference(q, b) for b in _boundaries(halves))
    assert halve_text("&#160;", html=True) is None


def test_html_character_cuts_never_split_a_reference_sweep() -> None:
    rng = random.Random(11)
    alphabet = ["a", "b", "&#160;", "&amp;", _ZWJ_CH, _VS16, _ACUTE]
    for _ in range(2000):
        q = "".join(rng.choice(alphabet) for _ in range(rng.randint(2, 8)))
        target = rng.randint(2, 14)
        pieces = cut_text(q, target, html=True)
        assert "".join(s.text for s in pieces) == q
        bad = [b for b in _boundaries(pieces) if _inside_reference(q, b)]
        assert not bad, (q, target, [s.text for s in pieces])
        halves = halve_text(q, html=True)
        if halves is not None:
            assert "".join(s.text for s in halves) == q
            assert not any(_inside_reference(q, b) for b in _boundaries(halves)), q


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Connector: HDMI female u003c-u003e USB-C male Color: Black", True),
        ("  Length 1.8 m, black.  ", True),
        ("Battery", True),
        ("", True),
        ("Long life battery. 15,99", False),
        ("Small size! Fits any bag", False),
        ("Small size.\nBlack", False),
        ("Small size\rBlack", False),
        ("Small size\n~", False),
        ("Small size\n\nBlack", False),
        ("\u5c0f\u3002\u9ed2", False),
    ],
)
def test_is_one_sentence(text: str, expected: bool) -> None:
    assert is_one_sentence(text) is expected


# --- sentence ends for each script -------------------------------------------------------------

_SELECTOR = chr(0xFE0F)
_BRAHMI = chr(0x11013) * 3 + chr(0x11047)  # three letters and a stop beyond U+FFFF
_THAI_TEXT = "ร้านของเราเปิดทุกวัน มีที่จอดรถฟรี สินค้าส่งถึงบ้าน โทรหาเราได้เลย"
_LAO_TEXT = "ຮ້ານຂອງພວກເຮົາເປີດທຸກມື້ ມີບ່ອນຈອດລົດ ສົ່ງເຖິງເຮືອນ"


@pytest.mark.parametrize(
    ("q", "parts"),
    [
        ("他走了。“你好吗？”她问。", ["他走了。", "“你好吗？”", "她问。"]),
        ("Er sagte: „Hallo.“ Dann ging er.", ["Er sagte: „Hallo.“", "Dann ging er."]),
        ("Er rief »Halt!« Dann ging er.", ["Er rief »Halt!«", "Dann ging er."]),
        ("Սա մեր տունն է։ Նա գնաց այգի։", ["Սա մեր տունն է։", "Նա գնաց այգի։"]),
        ("یہ ہمارا گھر ہے۔ وہ باغ گیا۔", ["یہ ہمارا گھر ہے۔", "وہ باغ گیا۔"]),
        ("یہ ہمارا گھر ہے۔وہ باغ گیا۔", ["یہ ہمارا گھر ہے۔", "وہ باغ گیا۔"]),
        ("ይህ ቤታችን ነው።እሱ ሄደ።", ["ይህ ቤታችን ነው።", "እሱ ሄደ።"]),
        ("នេះជាផ្ទះ។គាត់ទៅ។", ["នេះជាផ្ទះ។", "គាត់ទៅ។"]),
        ("ဒါအိမ်ပါ။သူသွားတယ်။", ["ဒါအိမ်ပါ။", "သူသွားတယ်။"]),
        ("今日は晴れ｡明日は雨｡", ["今日は晴れ｡", "明日は雨｡"]),
        ("他说（真的！）然后走了。", ["他说（真的！）", "然后走了。"]),
        ("他问【真的吗？】然后走了。", ["他问【真的吗？】", "然后走了。"]),
        ("真的吗？!他不信。", ["真的吗？!", "他不信。"]),
        (f"太好了‼{_SELECTOR}快来看。", [f"太好了‼{_SELECTOR}", "快来看。"]),
        (f"So good‼{_SELECTOR} Come and see", [f"So good‼{_SELECTOR}", "Come and see"]),
        ("Really‽“ Then he left", ["Really‽“", "Then he left"]),
        (_BRAHMI * 2, [_BRAHMI, _BRAHMI]),
        ("Dr. Smith is here", ["Dr.", "Smith is here"]),
        (_THAI_TEXT, _THAI_TEXT.split(" ")),
        (_LAO_TEXT, _LAO_TEXT.split(" ")),
    ],
    ids=[
        "zh-quote",
        "de-quote",
        "de-angle-quote",
        "hy",
        "ur",
        "ur-no-space",
        "am-no-space",
        "km-no-space",
        "my-no-space",
        "ja-half-width",
        "zh-bracket",
        "zh-black-bracket",
        "mixed-run",
        "emoji-stop-no-space",
        "emoji-stop",
        "initial-quote-after-other-stop",
        "stop-above-ffff",
        "abbreviation-as-before",
        "th",
        "lo",
    ],
)
def test_sentence_ends_of_each_script(q: str, parts: list[str]) -> None:
    segs = repair_text(q, max_parts=len(parts) + 1)
    assert segs is not None
    assert "".join(s.text for s in segs) == q
    assert _sends(segs) == parts
    assert not is_one_sentence(q)


@pytest.mark.parametrize(
    "q",
    [
        "长度是３．５米",  # a full-width decimal number
        "长度是３．5米",
        "ｗｗｗ．ｅｘａｍｐｌｅ．ｃｏｍ",  # full-width dots inside a name
        "访问www．example．com获取信息",
        "Version 3.5 is here",
        "See example.com/page?id",  # an ASCII stop needs white space after it
        "他走了。",
        "他说“好。”",
        f"太好了‼{_SELECTOR}",
        "他等了…然后走了",  # the ellipsis is no Sentence_Terminal character
        "Er nannte es „gut“ und ging",
        "ราคา ๑๐๐ บาท",  # a number between two spaces
        "ใช้ iPhone ได้",  # another script beside each space
        "เด็ก ๆ",  # the repetition mark belongs to the word before it
        "ร้านของเราเปิดทุกวัน",
    ],
)
def test_no_sentence_end_in_one_sentence(q: str) -> None:
    assert is_one_sentence(q)
    assert repair_text(q) is None


@pytest.mark.parametrize(
    "parts",
    [
        ["他搬家了。", "2021年他回来了。"],  # the next sentence starts with a year
        ["房间号是100。", "2021年开始用。"],  # a digit on both sides of a real stop
        ["房间号是１００｡", "２０２１年开始用｡"],
        ["长度是３．５米。", "３．５米够了。"],  # only the decimal points are no stop
        ["本文提出方法．", "结果良好．"],  # a full-width dot is the stop of the text
        ["使用了DNA．", "结果良好．"],
        ["见图３．", "结果良好．"],
    ],
)
def test_a_stop_before_a_number_ends_a_sentence(parts: list[str]) -> None:
    # MUTATION: no gap before a digit, no gap between two digits, or no gap at a full-width dot
    # after a letter or a digit, turns a row red.
    q = "".join(parts)
    segs = repair_text(q)
    assert segs is not None and _sends(segs) == parts
    assert not is_one_sentence(q)


def test_a_repetition_mark_stays_with_its_word_and_can_end_a_phrase() -> None:
    segs = repair_text("เด็ก ๆ ไปโรงเรียน")
    assert segs is not None and _sends(segs) == ["เด็ก ๆ", "ไปโรงเรียน"]


def test_a_run_of_mixed_terminators_is_not_split() -> None:
    stop = "‼" + _SELECTOR
    for run in (stop * 2, "？!", "。" + stop, "？…！"):
        q = f"太好了{run}快来看。"
        for target in range(len(q) - 4, len(q)):  # one cut, and both sentences fit
            assert _texts(cut_text(q, target)) == [f"太好了{run}", "快来看。"], (run, target)


def test_an_initial_quote_closes_only_before_white_space() -> None:
    segs = repair_text("他走了。“你好”")
    assert segs is not None and _sends(segs) == ["他走了。", "“你好”"]
    segs = repair_text("他走了。«你好»")
    assert segs is not None and _sends(segs) == ["他走了。", "«你好»"]
    segs = repair_text("他走了。“ 你好")
    assert segs is not None and _sends(segs) == ["他走了。“", "你好"]


def test_closing_characters_are_the_ascii_quotes_and_the_closing_categories() -> None:
    import sys
    import unicodedata

    from ltbridge.core import text_cut

    of: dict[str, set[str]] = {}
    for ch in map(chr, range(sys.maxunicode + 1)):
        of.setdefault(unicodedata.category(ch), set()).add(ch)
    assert text_cut._CLOSERS == of["Pe"] | of["Pf"] | {'"', "'"}
    assert text_cut._INITIAL_QUOTES == of["Pi"]


@pytest.mark.parametrize("target", [300, 1500])
@pytest.mark.parametrize("word", [6, 36])
def test_a_long_thai_text_is_cut_into_few_balanced_parts(target: int, word: int) -> None:
    rng = random.Random(target + word)
    q = " ".join("ก" * rng.randint(word // 2, word * 3 // 2) for _ in range(12_000 // word))
    segs = _check(q, target)
    sizes = [len(s) for s in _sends(segs)]
    assert -(-len(q) // target) <= len(sizes) <= len(q) // (target - word * 3 // 2) + 1
    assert max(sizes) - min(sizes) <= word * 3
    assert all(s.text == " " for s in segs if not s.send)


def test_cut_text_prefers_a_space_between_two_thai_words() -> None:
    q = "กขคง กขคง abc abc abc"
    assert _sends(cut_text(q, 17)) == ["กขคง", "กขคง abc abc abc"]


_SCRIPT_PIECES = [
    "word",
    "größe",
    "слово",
    "你好",
    "ひらがな",
    "カタカナ",
    "한국어",
    "ไทย",
    "ที่",
    "ๆ",
    "ລາວ",
    "ខ្មែរ",
    "မြန်မာ",
    "हिन्दी",
    "اردو",
    "عربي",
    "Հայ",
    "አማርኛ",
    chr(0x20000),
    "e" + _ACUTE,
    _FAMILY,
    "3",
    "５",
    "๓",
    "&amp;",
    *".!?…。！？．｡।۔؟։።။‼⁉‽\"'”’»“‘«„»)]」』】（「",
    chr(0x11047),  # a stop beyond U+FFFF
    _SELECTOR,
]
_SCRIPT_GAPS = ["", "", "", "", " ", " ", " ", "\n", "\r\n", "\n\n", "\u3000", "\u00a0", "\u200b"]


def _script_text(rng: random.Random) -> str:
    n = rng.randint(1, 60)
    return "".join(rng.choice(_SCRIPT_PIECES) + rng.choice(_SCRIPT_GAPS) for _ in range(n))


def test_random_texts_of_many_scripts_keep_the_invariants() -> None:
    rng = random.Random(70)
    closing, stops = "」』】)]”’»\"'" + _SELECTOR, "。！？．｡।۔؟։።။‼⁉‽"
    repaired = 0
    for case in range(1500):
        q = _script_text(rng)
        for target in (1, 7, 40, 200):
            _check(q, target)
        for kind in (KIND_RUN, KIND_HTML):  # a target that holds a character reference
            _check(q, 40, kind)
        repair, halves = repair_text(q), halve_text(q)
        for segs in (repair, halves):
            for seg in segs or []:
                assert seg.text and seg.send == has_letters(seg.text, seg.kind), case
                assert not seg.send or seg.text == seg.text.strip(), case
            assert segs is None or "".join(s.text for s in segs) == q, case
        if repair is None or len(_sends(repair)) < 2:
            continue
        repaired += 1
        assert not is_one_sentence(q), case
        for p in _cut_points(repair):  # a closing mark or a selector stays with its stop
            assert not (q[p - 1] in stops and q[p] in closing), (case, p)
    assert repaired > 1000


@pytest.mark.parametrize(
    "q",
    [
        "。" * 200_000 + " x",
        "。" * 200_000 + "5",
        "‽" + "“" * 200_000 + " x",
        "‽“" * 100_000 + " x",
        "x." + "”" * 200_000 + " x",
        "ก " * 200_000 + "ก",
    ],
    ids=["stops", "stops-digit", "initial-quotes", "stop-quote", "closers", "thai"],
)
def test_long_runs_of_stops_and_quotes_are_read_one_time(q: str) -> None:
    assert _best_ms(lambda: is_one_sentence(q), repeat=1) < 1500
