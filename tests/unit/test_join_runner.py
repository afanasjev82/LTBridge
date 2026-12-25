"""The space between two cut parts in the runner, with a fake engine.

The source texts put no space between two sentences, and the answers are in a script with
spaces. All texts are made up: the engine writes ``Water 7.`` for sentence 7.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable, Sequence
from typing import Any

import pytest
from ltbridge.config import Config
from ltbridge.pipeline import runner

from tests.unit.fake_engine import FakeEngine, Reply, run


def config(**kwargs: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **kwargs)


def answers(by_unit: dict[str, str]) -> FakeEngine:
    return FakeEngine(reply=lambda unit, payload: Reply(content=by_unit.get(unit, "")))


HELLO_BYE = {"你好。": "Hello.", "再见。": "Goodbye."}

_SENTENCE = re.compile(r"第(\d+)句说的是水和红色的台灯。")


def chinese(first: int, last: int) -> str:
    return "".join(f"第{i}句说的是水和红色的台灯。" for i in range(first, last))


def english(first: int, last: int) -> str:
    return " ".join(f"Water {i}, and the red lamp." for i in range(first, last))


def translate(unit: str) -> str:
    """Each sentence in English, with one space between two sentences that stand together."""
    out = _SENTENCE.sub(lambda m: f"Water {m[1]}, and the red lamp. ", unit)
    return re.sub(r" (?=<|\n|$)", "", out)


def cut_engine(reply: Callable[[str, dict[str, Any]], Reply] | None = None) -> FakeEngine:
    """An engine with a small context, so a long text is cut."""
    return FakeEngine(
        reply=reply or (lambda unit, payload: Reply(content=translate(unit))), max_model_len=2048
    )


# --- text -------------------------------------------------------------------------------------


async def test_the_sentences_of_a_repair_get_a_space() -> None:
    q = "你好。再见。你好。"
    res, fake = await run(q, source="zh", target="en", engine=answers(HELLO_BYE))
    assert fake.units == [q, "你好。", "再见。", "你好。"]
    assert res.translated == "Hello. Goodbye. Hello."
    assert res.fallback is None


async def test_the_units_of_a_first_cut_get_a_space() -> None:
    res, fake = await run(chinese(0, 200), source="zh", target="en", engine=cut_engine())
    assert len(fake.chats) > 2
    assert res.translated == english(0, 200)
    assert res.fallback is None and res.stats.failed_checks == {}


async def test_a_line_break_between_two_units_stays_alone() -> None:
    q = "\n\n".join(chinese(i, i + 40) for i in range(0, 200, 40))
    res, fake = await run(q, source="zh", target="en", engine=cut_engine())
    assert len(fake.chats) > 2
    assert res.translated == "\n\n".join(english(i, i + 40) for i in range(0, 200, 40))


async def test_the_border_between_a_repaired_unit_and_the_next_unit_gets_a_space() -> None:
    """The last part of an inner cut and the first part after it are neighbours.

    MUTATION: with_spaces runs in _cut_units on the parts of its own segments only -> observed
    red."""
    refused: list[str] = []

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        # Refuse each second unit of the first cut: its sentences are sent one by one.
        if len(_SENTENCE.findall(unit)) > 8 and len(refused) < 3 and unit not in refused:
            refused.append(unit)
            return Reply(content="")
        return Reply(content=translate(unit))

    res, _ = await run(chinese(0, 200), source="zh", target="en", engine=cut_engine(reply))
    assert len(refused) == 3 and res.stats.repairs >= 3
    assert res.translated == english(0, 200)
    assert res.fallback is None


async def test_a_target_without_word_spaces_gets_no_space() -> None:
    by_unit = {"你好。": "こんにちは。", "再见。": "さようなら。"}
    res, _ = await run("你好。再见。", source="zh", target="ja", engine=answers(by_unit))
    assert res.translated == "こんにちは。さようなら。"


# --- parts that keep their source -------------------------------------------------------------


@pytest.mark.parametrize(
    ("q", "by_unit", "expected"),
    [
        ("你好！再见！", {"再见！": "Goodbye!"}, "你好！ Goodbye!"),
        ("你好！再见！", {"你好！": "Hello!"}, "Hello!再见！"),
        ("你好！OK，再见！红灯。", {"红灯。": "Red lamp."}, "你好！OK，再见！ Red lamp."),
        ("你好！OK，再见！", {}, "你好！OK，再见！"),
    ],
)
async def test_a_filled_part_follows_the_rule_on_one_side_only(
    q: str, by_unit: dict[str, str], expected: str
) -> None:
    res, _ = await run(q, source="zh", target="en", engine=answers(by_unit))
    assert res.translated == expected
    assert res.fallback == "incomplete"


# --- html -------------------------------------------------------------------------------------


async def test_html_gets_a_space_inside_a_text_and_none_beside_a_tag() -> None:
    q = f"<div><p>{chinese(0, 90)}</p><p>{chinese(90, 180)}</p></div>"
    res, fake = await run(q, fmt="html", source="zh", target="en", engine=cut_engine())
    assert len(fake.chats) > 2
    assert res.translated == f"<div><p>{english(0, 90)}</p><p>{english(90, 180)}</p></div>"
    assert res.fallback is None and res.stats.failed_checks == {}


async def test_the_text_runs_of_the_last_repair_step_get_no_space() -> None:
    """A run can be one half of a word: ``<b>un</b>believable``.

    MUTATION: a text run is a part as the others -> observed red."""
    q = "<p>你好。再见。<b>不</b>可信</p>"
    by_unit = {**HELLO_BYE, "不": "un", "可信": "believable"}
    res, fake = await run(q, fmt="html", source="zh", target="en", engine=answers(by_unit))
    assert "你好。" in fake.units  # one run is cut again, into two runs
    assert res.translated == "<p>Hello.Goodbye.<b>un</b>believable</p>"
    assert res.fallback is None


async def test_a_copied_tag_with_a_text_attribute_gets_no_space() -> None:
    q = '<div title="台灯">你好。<p>再见。</p></div>'
    by_unit = {"你好。": "Hello.", "<p>再见。</p>": "<p>Goodbye.</p>", "台灯": "Lamp"}
    res, _ = await run(q, fmt="html", source="zh", target="en", engine=answers(by_unit))
    assert res.translated == '<div title="Lamp">Hello.<p>Goodbye.</p></div>'
    assert (res.stats.attr_texts, res.stats.attr_kept) == (1, 0)


@pytest.mark.parametrize("fmt", ["text", "html"])
async def test_the_checks_of_the_join_see_the_served_text(
    monkeypatch: pytest.MonkeyPatch, fmt: str
) -> None:
    """MUTATION: the spaces are added after the join check -> observed red."""
    seen: list[tuple[list[str], str]] = []
    joined_checks: list[str] = []
    hidden, structure = runner.hidden_at_join, runner.check_structure

    def spy_hidden(parts: Sequence[str], joined: str) -> bool:
        seen.append((list(parts), joined))
        return hidden(parts, joined)

    def spy_structure(source: str, answer: str, rules: Any, **kwargs: Any) -> tuple[str, ...]:
        if kwargs.get("joined"):
            joined_checks.append(answer)
        return structure(source, answer, rules, **kwargs)

    monkeypatch.setattr(runner, "hidden_at_join", spy_hidden)
    monkeypatch.setattr(runner, "check_structure", spy_structure)
    res, _ = await run("你好。再见。", fmt=fmt, source="zh", target="en", engine=answers(HELLO_BYE))
    assert res.translated == "Hello. Goodbye."
    assert joined_checks == ["Hello. Goodbye."]
    assert seen == ([(["Hello. ", "Goodbye."], "Hello. Goodbye.")] if fmt == "html" else [])


# --- a piece of the page ----------------------------------------------------------------------


@pytest.mark.parametrize("fmt", ["text", "html"])
async def test_a_piece_gets_spaces_inside_and_none_at_its_ends(fmt: str) -> None:
    # The client joins the pieces, so the border of the piece is not a border of the runner.
    res, fake = await run(
        chinese(0, 200), fmt=fmt, source="zh", target="en", engine=cut_engine(), piece=True
    )
    assert len(fake.chats) > 2
    assert res.translated == english(0, 200)


# --- no text is lost or doubled ---------------------------------------------------------------


@pytest.mark.parametrize("fmt", ["text", "html"])
@pytest.mark.parametrize("seed", range(6))
async def test_property_without_the_spaces_the_result_is_the_old_join(
    monkeypatch: pytest.MonkeyPatch, fmt: str, seed: int
) -> None:
    def text(rng: random.Random) -> str:
        out = []
        for i in range(rng.randint(100, 200)):
            out.append(chinese(i, i + 1) if rng.random() < 0.9 else f"Plain text {i}. ")
            if rng.random() < 0.1:
                out.append(rng.choice(["\n", "\n\n", " "]))
        body = "".join(out)
        return f"<div><p>{body}</p><p>{body}</p></div>" if fmt == "html" else body

    def engine() -> FakeEngine:
        def reply(unit: str, payload: dict[str, Any]) -> Reply:
            # The unit alone decides, so the two runs get the same answers.
            roll = random.Random(unit).random()
            return Reply(content="" if roll < 0.3 else translate(unit))

        return cut_engine(reply)

    q = text(random.Random(seed))
    cfg = config(split_max_calls=400)
    res, _ = await run(q, fmt=fmt, source="zh", target="en", config=cfg, engine=engine())
    with monkeypatch.context() as patch:
        patch.setattr("ltbridge.core.join.space_between", lambda *border: False)
        old, _ = await run(q, fmt=fmt, source="zh", target="en", config=cfg, engine=engine())
    assert old.fallback == res.fallback
    assert old.untranslated_chars == res.untranslated_chars
    assert len(res.translated) > len(old.translated)
    # The old text is the new text without some spaces, each of them between two characters.
    new, at = res.translated, 0
    for ch in old.translated:
        if new[at] != ch:
            assert new[at] == " " and new[at - 1].strip() and new[at + 1].strip()
            at += 1
        assert new[at] == ch
        at += 1
    assert at == len(new)
