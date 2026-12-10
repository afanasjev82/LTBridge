"""Token sums of the split runner (v0.4.0): ``TranslateStats.prompt_tokens`` and
``TranslateStats.completion_tokens``.

Each field is the sum over every engine answer of the request (refused answers and optional
phase answers included). A call that failed gives no answer and adds nothing. Both fields are
None when no call gave an answer, or when one answer had no prompt count or no output count.
Every text is synthetic.
"""

from __future__ import annotations

from typing import Any, cast

import httpx
import pytest
from ltbridge.config import Config
from ltbridge.core.errors import LlmError
from ltbridge.llm_client import LLMClient
from ltbridge.pipeline.observer import TranslateStats
from ltbridge.pipeline.runner import make_job, run_translation

from tests.unit.fake_engine import FakeEngine, Reply, fake_translate, make_info, run, token_count
from tests.unit.test_html_texts_runner import TITLE
from tests.unit.test_html_texts_runner import paragraphs as html_paragraphs
from tests.unit.test_split_runner import long_text, paragraphs, prompt_tokens


def _sent_prompt_counts(engine: FakeEngine, indexes: range | None = None) -> int:
    """The sum of the prompt counts that the fake sent (its tokenizer over each prompt)."""
    chats = engine.chats if indexes is None else [engine.chats[i] for i in indexes]
    return sum(prompt_tokens(c) for c in chats)


async def test_one_answer_gives_its_counts() -> None:
    engine = FakeEngine(reply=lambda unit, payload: Reply(prompt_tokens=11, completion_tokens=7))
    res, fake = await run("Short text to translate.", engine=engine)
    assert len(fake.chats) == 1
    assert res.stats.prompt_tokens == 11
    assert res.stats.completion_tokens == 7


async def test_sums_include_a_refused_answer() -> None:
    """The whole answer drops its last paragraph and ends with ``length``: it is refused and
    repaired (calls 5, repairs 1), and its counts are still in the sums.

    MUTATION: count only when finish_reason == "stop" -> observed red (green while the
    refused answer ended with "stop", so that answer now ends with "length").
    """
    q = paragraphs(6, 2)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == q:  # the whole answer drops the last paragraph: refused, then repaired
            return Reply(
                content=fake_translate(q.rsplit("\n\n", 1)[0]),
                finish_reason="length",
                completion_tokens=3,
            )
        return Reply(completion_tokens=3)

    res, fake = await run(q, engine=FakeEngine(reply=reply))
    assert res.stats.calls == 5 and res.stats.repairs == 1
    assert res.fallback is None
    assert res.stats.completion_tokens == 3 * len(fake.chats)
    assert res.stats.prompt_tokens == _sent_prompt_counts(fake)


async def test_a_failed_call_is_not_counted() -> None:
    seen: list[str] = []

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        seen.append(unit)
        if len(seen) == 1:
            return Reply(status=500)
        return Reply(completion_tokens=3)

    res, fake = await run(long_text(9000), engine=FakeEngine(reply=reply))
    assert res.fallback is None and res.stats.units_cut > 1
    assert res.stats.engine_failures == 1
    assert len(fake.chats) >= 2
    assert res.stats.completion_tokens == 3 * (len(fake.chats) - 1)
    assert res.stats.prompt_tokens == _sent_prompt_counts(fake, range(1, len(fake.chats)))


async def test_one_answer_without_an_output_count_gives_none() -> None:
    q = paragraphs(6, 2)
    last = q.rsplit("\n\n", 1)[1]

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == q:
            return Reply(content=fake_translate(q.rsplit("\n\n", 1)[0]), completion_tokens=3)
        if last in unit:  # one answer of the repair has no output count
            return Reply(completion_tokens=None)
        return Reply(completion_tokens=3)

    res, fake = await run(q, engine=FakeEngine(reply=reply))
    assert res.fallback is None and len(fake.chats) > 1
    assert res.stats.prompt_tokens is None
    assert res.stats.completion_tokens is None


async def test_no_usage_object_gives_none() -> None:
    engine = FakeEngine(reply=lambda unit, payload: Reply(usage=False))
    res, fake = await run("Short text to translate.", engine=engine)
    assert res.fallback is None and len(fake.chats) == 1
    assert res.stats.prompt_tokens is None
    assert res.stats.completion_tokens is None


class _Keep:
    def __init__(self) -> None:
        self.stats: list[TranslateStats] = []

    def on_translate(self, stats: TranslateStats) -> None:
        self.stats.append(stats)


async def test_no_answer_gives_none() -> None:
    engine = FakeEngine(reply=lambda unit, payload: Reply(status=500))
    config = Config(llm_url="http://e", llm_model="m")
    llm = LLMClient(url="http://e", model="m", http_client=cast(httpx.AsyncClient, engine))
    q = paragraphs(6, 2)
    job = make_job(
        q=q, fmt="text", source_code="en", target_code="ru", detected=None, config=config
    )
    keep = _Keep()
    with pytest.raises((LlmError, httpx.HTTPError)):
        await run_translation(job, config=config, llm=llm, engine=make_info(engine), observer=keep)
    assert len(keep.stats) == 1 and keep.stats[0].calls >= 1
    assert keep.stats[0].prompt_tokens is None
    assert keep.stats[0].completion_tokens is None


async def test_optional_phase_calls_are_counted() -> None:
    sections = "\n".join(
        f'<section id="s{i}">\n{html_paragraphs(i, 9)}\n</section>' for i in range(4)
    )
    q = f'<div title="{TITLE}">\n{sections}\n</div>'
    engine = FakeEngine(reply=lambda unit, payload: Reply(completion_tokens=3))
    config = Config(llm_url="http://e", llm_model="m", html_texts=True)
    res, fake = await run(q, fmt="html", source="en", target="et", config=config, engine=engine)
    assert res.stats.units_cut > 1
    assert res.stats.attr_texts == 1
    assert TITLE in fake.units  # one chat of the run is the optional phase call
    assert f'title="{fake_translate(TITLE)}"' in res.translated
    assert res.stats.completion_tokens == 3 * len(fake.chats)
    assert res.stats.prompt_tokens == sum(
        token_count(c["messages"][0]["content"] + c["messages"][1]["content"]) for c in fake.chats
    )
