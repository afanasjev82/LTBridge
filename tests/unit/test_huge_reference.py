"""A decimal character reference with more digits than Python reads.

``html.unescape`` raises ``ValueError`` for more than 4,300 digits. A source text can hold such a
reference, and an engine that runs on with digits after ``&#`` can write one. It must not fail
the whole request.
"""

from __future__ import annotations

import html
from typing import Any

import pytest
from ltbridge.config import Config
from ltbridge.core.html_tree import unescape
from ltbridge.pipeline.plan import build_plan

from tests.unit.fake_engine import FakeEngine, Reply, fake_translate, run

HUGE = f"&#{'9' * 5000};"


def test_the_text_beside_a_huge_reference_is_decoded() -> None:
    with pytest.raises(ValueError, match="digits"):
        html.unescape(HUGE)
    assert unescape(f"a &lt; b {HUGE} &amp; c") == "a < b \N{REPLACEMENT CHARACTER} & c"
    assert unescape(f"{HUGE[:-1]}x") == "\N{REPLACEMENT CHARACTER}x"


@pytest.mark.parametrize("text", ["&lt;b&gt; &#65; &#x41; &nbsp;", f"&#{'9' * 4300};", "&#;", ""])
def test_each_other_text_is_decoded_as_before(text: str) -> None:
    assert unescape(text) == html.unescape(text)


@pytest.mark.parametrize("first", ["good", "bad"])
@pytest.mark.parametrize(
    "q",
    [
        f"<p>{HUGE} red lamp</p>",
        f'<p title="blue {HUGE}">red lamp</p>',
        f"{HUGE} red lamp",
        f"<p>red lamp</p><p>{HUGE}</p>" * 30,
    ],
    ids=["text", "attribute", "no-tag", "long"],
)
async def test_a_source_with_a_huge_reference_is_translated(q: str, first: str) -> None:
    calls = 0

    def answer(unit: str, payload: dict[str, Any]) -> Reply:
        nonlocal calls
        calls += 1
        return Reply(content="" if first == "bad" and calls == 1 else fake_translate(unit))

    result, _ = await run(q, fmt="html", engine=FakeEngine(reply=answer))
    assert result.fallback is None
    assert result.translated.count("<p") == q.count("<p")


async def test_an_answer_with_a_huge_reference_fails_only_its_own_unit() -> None:
    """The engine runs on with digits one time. The unit is sent again."""
    replies = [Reply(content=f"<p>&#{'1' * 6000}", finish_reason="length")]

    def answer(unit: str, payload: dict[str, Any]) -> Reply:
        return replies.pop() if replies else Reply(content=fake_translate(unit))

    result, engine = await run("<p>red lamp</p>", fmt="html", engine=FakeEngine(reply=answer))
    assert result.fallback is None
    assert "1" * 10 not in result.translated
    assert len(engine.chats) > 1


def test_the_plan_of_a_text_with_a_huge_reference() -> None:
    config = Config(llm_url="http://e", llm_model="m")
    assert build_plan(f"<p>{HUGE} red lamp</p>" * 40, "html", None, config=config, detect=True).pieces
