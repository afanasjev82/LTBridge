"""The plan of a long text: its pieces with UTF-16 offsets, and how their size is chosen.

A client cuts the text with the offsets of the plan, so a wrong offset loses text. The helper
:func:`slice16` cuts as JavaScript does, and it raises when a cut splits a surrogate pair.
"""

from __future__ import annotations

import math
import random
from itertools import pairwise
from typing import Any

import pytest
from ltbridge.config import Config
from ltbridge.core import sizing
from ltbridge.core.languages import detect_language
from ltbridge.core.prompt import PromptBuilder
from ltbridge.core.segments import Segment
from ltbridge.pipeline import engine as engine_module
from ltbridge.pipeline import plan as plan_module
from ltbridge.pipeline import runner
from ltbridge.pipeline.plan import (
    MIN_PIECE_CHARS,
    MODE_BYTES,
    MODE_FIXED,
    MODE_TOKENS,
    Plan,
    Sizing,
    build_plan,
    size_plan,
    utf16_len,
)

from tests.unit.fake_engine import FakeEngine, make_info, run, token_count

_SENTENCES = "Sentence opens the panel and shows the list. " * 6
_FAMILY = chr(0x1F468) + chr(0x200D) + chr(0x1F469) + chr(0x200D) + chr(0x1F467)
_EMOJI = chr(0x1F600)
_E_ACUTE = "e" + chr(0x301)

_LATIN = ["alpha", "beta", "gamma", "delta", "panel", "window", "list."]
_CYRILLIC = ["альфа", "бета", "гамма", "дельта", "панель", "окно", "список."]
_CJK = ["翻訳", "機械", "言語", "文章。", "試験", "東京"]
_MARKS = [
    *(_EMOJI, _FAMILY, _E_ACUTE, _EMOJI * 40, "42", "w" * 400),
    *("\r\n", "\r\n\r\n", "\n\n", " \n", "  "),
    *("&amp;", "&nbsp;", "&quot;", "&#39;", "&lt;"),
]
_TAGS = [
    *("<p>", "</p>", "<div title='Alpha'>", "</div>", "<b>", "</b>", "<br>", "<ul><li>"),
    *("<img alt='Beta' src='u'>", "<a href='u' title='Gamma'>", "</a>", "<p <b>", "a < b", "<"),
    *("<!-- a note " + _EMOJI + " -->", "<script>var a = 'Text " + _EMOJI + "';</script>"),
]


def _config(**overrides: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **overrides)


def slice16(q: str, o: int, n: int) -> str:
    """The ``n`` UTF-16 units of ``q`` from unit ``o``; raises for a split surrogate pair."""
    return q.encode("utf-16-le")[2 * o : 2 * (o + n)].decode("utf-16-le")


def _slices(q: str, plan: Plan) -> list[tuple[str, bool]]:
    return [(slice16(q, p.o, p.n), p.t) for p in plan.pieces]


def _random_text(rng: random.Random, fmt: str) -> str:
    pools = [_LATIN, _CYRILLIC, _CJK]
    out: list[str] = [rng.choice(["", " ", "\r\n"])]
    for _ in range(rng.randint(1, 60)):
        roll = rng.random()
        if roll < 0.25:
            out.append(rng.choice(_MARKS))
        elif roll < 0.5 and fmt == "html":
            out.append(rng.choice(_TAGS))
        else:
            pool = rng.choice(pools)
            words = [rng.choice(pool) for _ in range(rng.randint(1, 40))]
            out.append(("" if pool is _CJK else " ").join(words))
        out.append(rng.choice(["", " ", "\n"]))
    return "".join(out)


def test_utf16_len() -> None:
    assert utf16_len("a") == 1
    assert utf16_len(_EMOJI) == 2
    assert utf16_len(_E_ACUTE) == 2
    assert utf16_len("") == 0


def test_plan_property() -> None:
    """The pieces cover the text exactly, and each sent piece fits or has the mark.

    MUTATION: the length of a piece is ``len(text)`` -> observed red.
    """
    rng = random.Random(7)
    marked = cut = 0
    for case in range(300):
        fmt = rng.choice(["text", "html"])
        q = _random_text(rng, fmt)
        piece_chars = rng.choice([None, rng.randint(200, 3000)])
        limit = rng.randint(300, 20_000)
        plan = build_plan(q, fmt, piece_chars, config=_config(char_limit=limit), detect=False)
        end = 0
        for piece in plan.pieces:
            assert piece.o == end, case
            assert piece.n > 0, case
            end += piece.n
            text = slice16(q, piece.o, piece.n)
            if piece.x:
                assert piece.t, case
                marked += 1
            if piece.t:
                assert piece.x == (sizing.utf8_len(text) > limit), case
        assert end == utf16_len(q), case
        assert "".join(text for text, _t in _slices(q, plan)) == q, case
        sent = [p.t for p in plan.pieces]
        assert all(a or b for a, b in pairwise(sent)), case
        assert plan.chars == len(q)
        assert plan.bytes == sizing.utf8_len(q)
        cut += sum(sent) > 1
    assert cut > 100  # the cases are not only texts of one piece
    assert marked > 0


def test_astral_characters_at_borders() -> None:
    """MUTATION: the length of a piece is ``len(text)`` -> observed red."""
    q = _EMOJI * 1500 + "a" + _EMOJI * 1499
    plan = build_plan(q, "text", 200, config=_config(), detect=False)
    assert "".join(text for text, _t in _slices(q, plan)) == q
    # Emoji hold no letter, so only a piece with a letter is sent. The same text in astral
    # letters gives many borders between surrogate pairs.
    letters = chr(0x1D400) * 3000
    plan = build_plan(letters, "text", 200, config=_config(), detect=False)
    assert len(plan.pieces) >= 15
    assert all(p.t and p.n <= 400 for p in plan.pieces)
    assert "".join(text for text, _t in _slices(letters, plan)) == letters


def test_whole_text_is_one_sent_piece() -> None:
    q = "  Alpha beta.  \n"
    plan = build_plan(q, "text", None, config=_config(), detect=False)
    assert _slices(q, plan) == [("  ", False), ("Alpha beta.", True), ("  \n", False)]
    assert plan.piece_chars == plan.chars == len(q)
    plan = build_plan("12345", "text", None, config=_config(), detect=False)
    assert _slices("12345", plan) == [("12345", True)]
    plan = build_plan(" \n ", "text", None, config=_config(), detect=False)
    assert _slices(" \n ", plan) == [(" \n ", False)]


def test_piece_chars_is_the_first_target() -> None:
    q = "Слово " * 3000
    plan = build_plan(q, "text", 6000, config=_config(char_limit=5000), detect=False)
    assert plan.piece_chars == 6000


def test_halving_until_it_fits(monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole text is cut one time; each later cut gets only a piece that is too long.

    MUTATION: each round cuts ``q`` again -> observed red.
    """
    calls: list[tuple[str, int]] = []
    real = plan_module.first_cut

    def spy(text: str, target: int, **kwargs: Any) -> list[Segment]:
        calls.append((text, target))
        return real(text, target, **kwargs)

    monkeypatch.setattr(plan_module, "first_cut", spy)
    # One short paragraph and one long one: only a part of the pieces is too long.
    q = ("Короткий абзац. " * 100 + "\n\n" + "Слова идут дальше. " * 1200)[:20_000]
    plan = build_plan(q, "text", 6_000, config=_config(char_limit=5_000), detect=False)
    sent = [text for text, t in _slices(q, plan) if t]
    assert sent
    assert all(sizing.utf8_len(text) <= 5_000 for text in sent)
    assert not any(p.x for p in plan.pieces)
    assert calls[0] == (q, 6_000)
    assert len(calls) > 1
    assert all(len(text) <= 6_000 and target < 6_000 for text, target in calls[1:])
    assert all(sizing.utf8_len(text) > 5_000 for text, _target in calls[1:])


@pytest.mark.parametrize("piece_chars", [None, 2_000])
def test_large_tag_is_copied_not_marked(piece_chars: int | None) -> None:
    tag = '<img src="data:image/png;base64,' + "A" * 30_000 + '">'
    q = f"<p>text</p>{tag}<p>more text</p>"
    plan = build_plan(q, "html", piece_chars, config=_config(char_limit=5_000), detect=False)
    holders = [p for p in plan.pieces if "<img" in slice16(q, p.o, p.n)]
    assert len(holders) == 1
    assert not holders[0].t
    assert not any(p.x for p in plan.pieces)
    assert any(p.t for p in plan.pieces)


def test_tiny_char_limit_ends() -> None:
    """MUTATION: no piece gets ``x`` -> observed red."""
    q = "w" * 5_000
    plan = build_plan(q, "text", None, config=_config(char_limit=50), detect=False)
    sent = [p for p in plan.pieces if p.t]
    assert sent
    assert all(p.x for p in sent)
    assert "".join(text for text, _t in _slices(q, plan)) == q


def _kept(q: str, piece_chars: int | None, fmt: str = "html", **overrides: Any) -> tuple[int, int]:
    plan = build_plan(q, fmt, piece_chars, config=_config(**overrides), detect=False)
    return plan.kept_attribute_texts, plan.kept_script_texts


def test_kept_attribute_counts() -> None:
    """MUTATION: the counts ignore ``html_texts`` -> observed red."""
    block = f'<div title="Alpha"><p>{_SENTENCES}</p></div>'
    q = block * 2 + f'<img alt="Beta" src="u"><p>{_SENTENCES}</p>'
    assert _kept(q, 200) == (2, 0)
    assert _kept(q, 200, html_texts=False) == (0, 0)
    assert _kept(q, 200, fmt="text") == (0, 0)
    assert _kept(q, None) == (0, 0)


def test_kept_counts_with_one_sent_piece() -> None:
    q = f'<img alt="Beta" src="{"u" * 300}"><p>Short text.</p>'
    plan = build_plan(q, "html", 200, config=_config(), detect=False)
    assert sum(p.t for p in plan.pieces) == 1
    assert plan.kept_attribute_texts == 1


def test_kept_counts_of_a_whole_text_cut_for_the_request_limit() -> None:
    """The engine takes the text whole, ``/translate`` does not: the copied tags count.

    MUTATION: no count when ``piece_chars`` is None -> observed red.
    """
    q = f'<div title="Alpha"><p>{_SENTENCES}</p></div>' * 4
    assert _kept(q, None, char_limit=300) == (1, 0)


def test_kept_script_counts() -> None:
    body = '{"@type": "Product", "description": "The small tool opens the panel."}'
    q = f'<p>{_SENTENCES}</p><script type="application/ld+json">{body}</script><p>{_SENTENCES}</p>'
    assert _kept(q, 200, html_script_texts=True) == (0, 1)
    assert _kept(q, 200, html_script_texts=True, html_texts=False) == (0, 0)
    assert _kept(q, 200) == (0, 0)


def test_an_exception_of_defer_counts_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """MUTATION: only a ``ValueError`` is caught -> observed red."""

    def broken(text: str, **kwargs: Any) -> None:
        raise RuntimeError("broken")

    q = f'<div title="Alpha"><p>{_SENTENCES}</p></div>' * 2
    assert _kept(q, 200) == (1, 0)
    monkeypatch.setattr(plan_module, "defer", broken)
    assert _kept(q, 200) == (0, 0)


def test_detect() -> None:
    """MUTATION: the detection reads all of ``q`` -> observed red."""
    english = ("The small tool opens the settings panel. " * 2500)[:100_000]
    q = english + "Маленькая программа открывает панель настроек. " * 5000
    expected = detect_language(english)
    assert expected.language.code == "en"
    assert detect_language(q) != expected
    config = _config(char_limit=10**9)
    assert build_plan(q, "text", 50_000, config=config, detect=True).detected == expected
    assert build_plan(q, "text", 50_000, config=config, detect=False).detected is None


# --- the size -----------------------------------------------------------------------------

_T_MAX = 455  # prompt_share(2048, 3.5)
_T_MAX_4096 = 910  # prompt_share(4096, 3.5): dense texts stay above MIN_PIECE_CHARS


async def _size(q: str, engine: FakeEngine, fmt: str = "text", **overrides: Any) -> Sizing:
    return await size_plan(
        q,
        fmt,
        source_name="English",
        target_name="Russian",
        config=_config(**overrides),
        engine=make_info(engine),
    )


def _counted(text: str, fmt: str = "text") -> int:
    """The fake count of the prompt that the runner counts for a whole text."""
    builder = PromptBuilder().set_source_language("English").set_target_language("Russian")
    prompt = builder.set_format(fmt).build(text)
    return token_count(prompt.system + prompt.user)


def _words(chars: int) -> str:
    return ("The small tool opens the settings panel. " * (chars // 40 + 1))[:chars]


async def test_size_fixed() -> None:
    def unknown() -> FakeEngine:
        return FakeEngine(max_model_len=None, models="error")

    assert await _size(_words(10_000), unknown()) == Sizing(MODE_FIXED, 2000)
    assert await _size(_words(1_500), unknown()) == Sizing(MODE_FIXED, None)
    assert await _size("w" * 2_000 + " " * 100, unknown()) == Sizing(MODE_FIXED, None)
    assert await _size("w" * 2_001, unknown()) == Sizing(MODE_FIXED, 2000)
    engine = FakeEngine()
    assert await _size(_words(10_000), engine, split_max_tokens=300) == Sizing(MODE_FIXED, 2000)
    assert engine.tokenize_calls == 0


async def test_size_of_a_text_that_fits() -> None:
    engine = FakeEngine()
    assert await _size(_words(1_000), engine) == Sizing(MODE_TOKENS, None)
    assert engine.tokenize_calls == 0
    # Too long by bytes (T_max is 1820), but not by tokens.
    assert await _size(_words(3_000), engine) == Sizing(MODE_TOKENS, None)
    assert engine.tokenize_calls == 1


@pytest.mark.parametrize("fmt", ["text", "html"])
async def test_size_by_one_count(fmt: str) -> None:
    for chars in (10_000, 24_000):
        q = _words(chars)
        engine = FakeEngine(max_model_len=2048)
        expected = sizing.piece_chars(_T_MAX, len(q), _counted(q, fmt))
        assert await _size(q, engine, fmt) == Sizing(MODE_TOKENS, expected)
        assert engine.tokenize_calls == 1


@pytest.mark.parametrize("dense_at", [0, 26_000, 52_000])
async def test_size_by_three_samples(dense_at: int) -> None:
    """Start, middle and end are counted at the same time; the densest one gives the size.

    MUTATION: the last sample gives the size -> observed red.
    MUTATION: the samples are counted one after the other -> observed red.
    """
    q = _words(60_000)
    q = q[:dense_at] + "語" * 8_000 + q[dense_at + 8_000 :]
    assert len(q) == 60_000
    engine = FakeEngine(max_model_len=4096, tokenize_delay_s=0.01)
    size = await _size(q, engine)
    samples = [q[:8_000], q[26_000:34_000], q[-8_000:]]
    count = max(math.ceil(_counted(s) * len(q) / len(s)) for s in samples)
    assert count > 60_000  # the dense sample, not one of the other two
    assert size == Sizing(MODE_TOKENS, sizing.piece_chars(_T_MAX_4096, len(q), count))
    assert engine.tokenize_calls == 3
    assert engine.max_tokenize_in_flight == 3


async def test_size_of_a_long_text_that_fits_by_samples() -> None:
    """The samples say that the runner sends the text whole, so it is one piece.

    MUTATION: no comparison of the estimate with ``t_max`` -> observed red.
    """
    q = _words(30_000)
    engine = FakeEngine(max_model_len=131_072)  # T_max 29127: above the tokens, below the bytes
    assert await _size(q, engine) == Sizing(MODE_TOKENS, None)
    assert engine.tokenize_calls == 3


async def test_size_by_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    for q in (_words(10_000), "Слово " * 1_500, "Слово " * 10_000):
        engine = FakeEngine(max_model_len=4096, tokenize="404")
        expected = sizing.piece_chars(_T_MAX_4096, len(q), sizing.utf8_len(q))
        assert await _size(q, engine) == Sizing(MODE_BYTES, expected)
    # One of three counts fails.
    monkeypatch.setattr(engine_module, "HELPER_TIMEOUT_S", 0.05)
    q = _words(60_000)
    engine = FakeEngine(max_model_len=4096, tokenize_hang_after=1)
    expected = sizing.piece_chars(_T_MAX_4096, len(q), sizing.utf8_len(q))
    assert await _size(q, engine) == Sizing(MODE_BYTES, expected)


@pytest.mark.parametrize("tokenize", ["ok", "404"])
@pytest.mark.parametrize("chars", [10_000, 60_000])
async def test_size_has_a_floor(chars: int, tokenize: str) -> None:
    """A budget just above the allowance does not cut a text into pieces of one character.

    MUTATION: no floor for the computed size -> observed red.
    """
    q = _words(chars)
    limit = 1_157
    t_max = sizing.prompt_share(limit, _config().split_expansion)
    assert t_max == sizing.ALLOWANCE_TOKENS + 1
    size = await _size(q, FakeEngine(tokenize=tokenize), split_max_tokens=limit)
    mode = MODE_TOKENS if tokenize == "ok" else MODE_BYTES
    assert size == Sizing(mode, MIN_PIECE_CHARS)
    plan = build_plan(q, "text", size.piece_chars, config=_config(), detect=False)
    assert len(plan.pieces) < chars // 50
    assert "".join(text for text, _t in _slices(q, plan)) == q


async def test_a_text_below_the_floor_is_one_piece() -> None:
    """The size is never more than the text: such a text is sent whole.

    MUTATION: the floor is also the size of a shorter text -> observed red.
    """

    async def size(q: str) -> Sizing:
        return await _size(q, FakeEngine(tokenize="404"), split_max_tokens=1_157)

    assert await size("w" * MIN_PIECE_CHARS + " " * 50) == Sizing(MODE_BYTES, None)
    assert await size("w" * (MIN_PIECE_CHARS + 1)) == Sizing(MODE_BYTES, MIN_PIECE_CHARS)


async def test_a_piece_of_the_floor_is_translated_complete() -> None:
    """The runner takes a piece of the smallest size also with the smallest budget."""
    for q in (_words(MIN_PIECE_CHARS), "語" * MIN_PIECE_CHARS):
        config = _config(split_max_tokens=1_157)
        result, _engine = await run(q, engine=FakeEngine(), config=config, piece=True)
        assert result.fallback is None
        assert result.untranslated_chars == 0


def _joined_copies(parts: list[tuple[str, bool]]) -> list[tuple[str, bool]]:
    out: list[tuple[str, bool]] = []
    for text, send in parts:
        if out and not send and not out[-1][1]:
            out[-1] = (out[-1][0] + text, False)
        else:
            out.append((text, send))
    return out


@pytest.mark.parametrize("fmt", ["text", "html"])
async def test_plan_and_runner_agree(fmt: str, monkeypatch: pytest.MonkeyPatch) -> None:
    if fmt == "text":
        q = "\n\n".join(_words(700) for _ in range(15))[:10_000]
    else:
        q = "".join(f'<div title="Alpha">\n<p>{_words(680)}</p></div>\n' for _ in range(14))
    cuts: list[list[Segment]] = []
    real = runner.first_cut

    def spy(*args: Any, **kwargs: Any) -> list[Segment]:
        cuts.append(real(*args, **kwargs))
        return cuts[-1]

    monkeypatch.setattr(runner, "first_cut", spy)
    await run(q, fmt=fmt, engine=FakeEngine(max_model_len=2048))
    assert len(cuts) == 1
    size = await _size(q, FakeEngine(max_model_len=2048), fmt)
    plan = build_plan(q, fmt, size.piece_chars, config=_config(char_limit=10**9), detect=False)
    assert sum(p.t for p in plan.pieces) > 5
    assert _slices(q, plan) == _joined_copies([(s.text, s.send) for s in cuts[0]])
