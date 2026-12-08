"""The split runner after the final review: loss, limits and the runner's own robustness.

Every test runs :func:`ltbridge.pipeline.runner.run_translation` against the per-unit
:class:`~tests.unit.fake_engine.FakeEngine` (``max_model_len`` 8192, so ``T_max`` is 1820,
unless a test says otherwise). Texts are generated here; none is client text.
"""

from __future__ import annotations

import asyncio
import html
import logging
import random
import re
import time
from typing import Any

import httpx
import pytest
from ltbridge.config import Config
from ltbridge.core.segments import KIND_RUN, Segment, render_answer, sent_text
from ltbridge.pipeline import runner

from tests.unit.fake_engine import FakeEngine, Reply, fake_translate, run

_WORDS = [
    *("alpha", "beta", "gamma", "delta", "epsilon", "zeta", "theta", "kappa", "lambda"),
    *("sigma", "omega", "tempus", "lorem", "ipsum", "dolor", "amet", "harbor", "river"),
]


def config(**overrides: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **overrides)


def paragraph(seed: int, sentences: int = 4) -> str:
    rng = random.Random(seed)
    text = " ".join(
        " ".join(rng.choice(_WORDS) for _ in range(12)).capitalize() + "." for _ in range(sentences)
    )
    return f"P{seed}x {text}"


def long_text(chars: int) -> str:
    paras: list[str] = []
    while sum(len(p) + 2 for p in paras) < chars:
        paras.append(paragraph(len(paras)))
    return "\n\n".join(paras)


def echo(unit: str, payload: dict[str, Any]) -> Reply:
    return Reply(content=unit)


# --- R1: a literal </think> in the source ----------------------------------------------------


async def test_think_close_tag_in_single_line_source_is_filled_and_marked() -> None:
    q = "Close the reasoning block with </think> and then write the final answer."
    res, _fake = await run(q)
    assert res.fallback == "incomplete"
    assert res.translated == q
    assert res.untranslated_chars == len(q)
    assert res.stats.failed_checks.get("cut", 0) >= 1


async def test_think_close_tag_in_one_paragraph_fills_only_that_paragraph() -> None:
    paras = [
        "Para one has several words about the model.",
        "Para two says: end the hidden part with </think> before the answer.",
        "Para three is the last one.",
    ]
    q = "\n\n".join(paras)
    res, _fake = await run(q)
    assert res.fallback == "incomplete"
    out = res.translated.split("\n\n")
    assert out == [fake_translate(paras[0]), paras[1], fake_translate(paras[2])]
    assert res.untranslated_chars == len(paras[1])


async def test_think_close_tag_case_insensitive() -> None:
    q = "Close the block with </THINK> and then write the final answer."

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content="reasoning</think>" + fake_translate(unit))

    res, _ = await run(q, engine=FakeEngine(reply=reply))
    assert res.fallback == "incomplete"
    assert res.translated == q


async def test_real_reasoning_block_stripped_without_the_string_passes() -> None:
    q = "Para one has several words.\n\nPara two has more words."

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content="<think>some notes</think>" + fake_translate(unit))

    res, fake = await run(q, engine=FakeEngine(reply=reply))
    assert len(fake.chats) == 1
    assert res.fallback is None
    assert res.translated == fake_translate(q)


# --- R2: &nbsp; and other decoded whitespace at the edge of a text run ------------------------


@pytest.mark.parametrize("source", ["Price&nbsp;", "&nbsp;Price", "&#160;a&nbsp;b&nbsp;"])
def test_run_edge_whitespace_from_entities_survives_an_echo(source: str) -> None:
    segment = Segment(source, True, KIND_RUN)
    sent = sent_text(segment)
    assert sent == sent.strip()
    out = render_answer(segment, sent)
    assert html.unescape(out) == html.unescape(source)


async def test_runner_text_runs_keep_entity_edge_whitespace() -> None:
    q = "<p>Price&nbsp;<b>now</b>&nbsp;Price &#160;a&nbsp;b&nbsp;<i>x y</i></p>"

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        # The whole answer drops a tag, so the text runs are sent; each run is echoed.
        if "<b>" in unit:
            return Reply(content=unit.replace("<b>", "", 1))
        return Reply(content=unit)

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.chats) > 1
    assert html.unescape(res.translated) == html.unescape(q)
    assert res.fallback is None


# --- R3: no cut inside a character reference for an html request without tags ---------------


# Each repeat count puts a character cut inside a "&amp;" when html= is not passed (checked
# by removing it in memory); not every count does.
@pytest.mark.parametrize("repeat", [299, 313, 327])
async def test_html_without_tags_long_run_never_cut_inside_a_reference(repeat: int) -> None:
    q = "abcd&amp;" * repeat  # about 3,000 characters, no whitespace
    fake = FakeEngine(max_model_len=2048, reply=echo)
    res, fake = await run(q, fmt="html", engine=fake)
    assert len(fake.units) > 1
    for u in fake.units:
        assert u.count("&") == u.count("&amp;") == u.count("amp;"), u[:20] + "..." + u[-20:]
    assert res.translated == q
    assert res.fallback is None


# --- R5: a unit task that ends cancelled ----------------------------------------------------


async def test_unit_task_ending_cancelled_is_filled() -> None:
    q = long_text(20000)
    marker = "P5x "

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(exc=asyncio.CancelledError()) if marker in unit else Reply()

    res, fake = await run(q, engine=FakeEngine(reply=reply))
    cancelled = next(u for u in fake.units if marker in u)
    assert res.fallback == "incomplete"
    assert res.stats.filled_units == 1
    assert res.untranslated_chars == len(cancelled)
    assert cancelled in res.translated


# --- R6: no ExceptionGroup out of run_translation -------------------------------------------


async def test_unexpected_error_in_a_unit_raises_its_own_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = runner.render_answer

    def boom(segment: Segment, answer: str) -> str:
        if "P3x " in segment.text:
            raise ValueError("synthetic")
        return real(segment, answer)

    monkeypatch.setattr(runner, "render_answer", boom)
    with pytest.raises(ValueError, match="synthetic"):
        await run(long_text(20000))


# --- R7: the repair must shrink -------------------------------------------------------------


async def test_repair_returning_the_same_unit_is_not_followed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def same(text: str, kind: str = "text", max_parts: int = 4) -> list[Segment]:
        return [Segment(text, True, kind)]

    monkeypatch.setattr(runner, "repair_text", same)
    q = "Para one is here.\n\nPara two is here."
    res, fake = await run(q, engine=FakeEngine(reply=lambda unit, payload: Reply(content="")))
    assert len(fake.chats) == 2
    assert res.fallback == "incomplete"
    assert res.translated == q


# --- R8: /tokenize under the request's parallel limit ---------------------------------------


@pytest.mark.parametrize("parallel", [1, 2, 4])
async def test_tokenize_peak_bounded_by_split_parallel(parallel: int) -> None:
    fake = FakeEngine(tokenize_delay_s=0.002)
    res, fake = await run(long_text(80000), config=config(split_parallel=parallel), engine=fake)
    assert fake.tokenize_calls > parallel
    assert fake.max_tokenize_in_flight <= parallel
    assert fake.max_in_flight <= parallel
    assert res.fallback is None


async def test_units_stopped_by_the_call_limit_are_not_counted() -> None:
    cfg = config(split_max_calls=2)
    fake = FakeEngine(tokenize_delay_s=0.001)
    res, fake = await run(long_text(100000), config=cfg, engine=fake)
    assert len(fake.chats) == 2
    # The whole text's count, then at most one count per call and per slot.
    assert fake.tokenize_calls <= 1 + cfg.split_max_calls + cfg.split_parallel
    assert res.fallback == "incomplete"


async def test_html_repair_burst_counts_track_calls() -> None:
    # One paragraph with 1,500 inline tags and an engine that drops every tag: the text runs
    # of repair step 2 are many; counts may not run ahead of the calls (review finding 3).
    q = "<p>" + " ".join(f"w{i} <b>b{i}</b>" for i in range(1500)) + "</p>"

    def drop_tags(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=re.sub(r"<[^>]*>", "", unit).replace("a", "ä") or "x")

    fake = FakeEngine(reply=drop_tags, tokenize_delay_s=0.002)
    cfg = config()
    res, fake = await run(q, fmt="html", config=cfg, engine=fake)
    assert res.stats.calls == cfg.split_max_calls
    assert fake.max_tokenize_in_flight <= cfg.split_parallel
    assert fake.tokenize_calls <= res.stats.calls + 2 * cfg.split_parallel
    assert res.fallback == "incomplete"


# --- R9: a count at the deadline --------------------------------------------------------------


async def test_count_is_bounded_by_the_deadline() -> None:
    # The whole text's count answers; every unit count hangs past the 2 s helper timeout.
    fake = FakeEngine(tokenize_hang_after=1, reply=lambda unit, payload: Reply())
    q = long_text(20000)
    t0 = time.monotonic()
    res, fake = await run(q, config=config(split_deadline_s=0.5), engine=fake)
    assert time.monotonic() - t0 < 1.5
    assert fake.chats == []
    assert res.translated == q
    assert res.fallback == "llm_timeout"
    assert res.untranslated_chars == len(q)


# --- R10: unit_cap with an unknown budget -----------------------------------------------------


async def test_repair_parts_with_unknown_budget_stay_under_llm_max_tokens() -> None:
    paras = [paragraph(i, 30) for i in range(4)]
    q = "\n\n".join(paras)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == q:
            return Reply(content=fake_translate(q.rsplit("\n\n", 1)[0]))
        return Reply()

    fake = FakeEngine(models="error", max_model_len=None, reply=reply)
    res, fake = await run(q, config=config(llm_max_tokens=4096), engine=fake)
    assert len(fake.chats) > 1
    assert all(c["max_tokens"] <= 4096 for c in fake.chats)
    assert res.fallback is None


# --- R11: an engine failure's type is logged --------------------------------------------------


async def test_engine_failure_logs_type_and_status_once(caplog: pytest.LogCaptureFixture) -> None:
    q = long_text(20000)
    marker = "P5x "
    seen: list[str] = []

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if marker in unit and not seen:
            seen.append(unit)
            return Reply(status=503)
        return Reply()

    with caplog.at_level(logging.WARNING, logger="ltbridge.split"):
        res, _ = await run(q, engine=FakeEngine(reply=reply))
    assert res.fallback is None
    lines = [r.getMessage() for r in caplog.records if "engine failure" in r.getMessage()]
    assert len(lines) == 1
    assert "LlmError" in lines[0] and "503" in lines[0]
    assert marker.strip() not in lines[0]


async def test_engine_transport_failure_logs_type_without_status(
    caplog: pytest.LogCaptureFixture,
) -> None:
    q = long_text(20000)
    seen: list[str] = []

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if "P5x " in unit and not seen:
            seen.append(unit)
            return Reply(exc=httpx.ConnectError("synthetic text not to be logged"))
        return Reply()

    with caplog.at_level(logging.WARNING, logger="ltbridge.split"):
        await run(q, engine=FakeEngine(reply=reply))
    lines = [r.getMessage() for r in caplog.records if "engine failure" in r.getMessage()]
    assert len(lines) == 1
    assert "synthetic" not in lines[0]


# --- R12: pins the review found missing -------------------------------------------------------


async def test_fitting_html_whole_answer_adding_a_tag_passes_in_one_call() -> None:
    q = "<p>Hello <b>world</b> and more words here.</p>"

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=fake_translate(unit).replace(" änd ", " <br>änd ", 1))

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.chats) == 1
    assert res.fallback is None
    assert "<br>" in res.translated


async def test_length_finish_without_output_limit_goes_straight_to_repair() -> None:
    q = "\n\n".join(paragraph(i, 2) for i in range(4))

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(finish_reason="length") if unit == q else Reply()

    res, fake = await run(q, engine=FakeEngine(reply=reply))
    assert "max_tokens" not in fake.chats[0]
    assert fake.units.count(q) == 1
    assert res.stats.repairs == 1
    assert res.stats.retries == 0
    assert res.translated == fake_translate(q)
    assert res.fallback is None


# --- K1: </think> written as character references ---------------------------------------------


def unescaping_echo(unit: str, payload: dict[str, Any]) -> Reply:
    """An engine that answers with the unit's character references decoded."""
    return Reply(content=html.unescape(unit))


_THINK_TEXT = "Alpha beta gamma delta close &lt;/think&gt; and the tail stays here."
_THINK_HTML = "Alpha beta gamma delta close &lt;/think&gt; and the <b>tail</b> stays here."


@pytest.mark.parametrize(
    "q,fmt",
    [
        (_THINK_TEXT, "html"),
        (_THINK_TEXT.replace("&lt;", "&#60;").replace("&gt;", "&#62;"), "html"),
        (_THINK_TEXT, "text"),
    ],
)
async def test_think_close_as_references_is_filled_and_marked(q: str, fmt: str) -> None:
    res, _fake = await run(q, fmt=fmt, engine=FakeEngine(reply=unescaping_echo))
    assert res.fallback == "incomplete"
    assert res.translated == q
    assert res.untranslated_chars == len(q)


async def test_think_close_as_references_with_a_tag_after_fills_only_its_run() -> None:
    res, _fake = await run(_THINK_HTML, fmt="html", engine=FakeEngine(reply=unescaping_echo))
    assert res.fallback == "incomplete"
    assert "Alpha beta gamma delta close &lt;/think&gt; and the " in res.translated
    assert "<b>tail</b>" in res.translated
    assert 0 < res.untranslated_chars < len(_THINK_HTML)


async def test_think_close_as_double_escaped_references_is_marked() -> None:
    q = "Alpha beta gamma close &amp;lt;/think&amp;gt; and the tail stays here."

    def twice(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=html.unescape(html.unescape(unit)))

    res, _fake = await run(q, fmt="html", engine=FakeEngine(reply=twice))
    assert res.fallback == "incomplete"
    assert res.translated == q


@pytest.mark.parametrize("q,fmt", [(_THINK_TEXT, "html"), (_THINK_HTML, "html")])
async def test_think_close_as_references_with_a_literal_echo_passes(q: str, fmt: str) -> None:
    res, fake = await run(q, fmt=fmt, engine=FakeEngine(reply=echo))
    assert len(fake.chats) == 1
    assert res.fallback is None
    assert res.translated == q


# --- K4: a repair that changes the kind is progress -------------------------------------------

_K4_WORDS = ["north", "stone", "light", "table", "garden", "window", "paper", "cloud"]


async def test_tagless_html_unit_is_repaired_down_to_the_failing_sentence() -> None:
    sentences = [
        " ".join(_K4_WORDS[(i * 3 + j) % 8] for j in range(9)).capitalize() + f" number {i}."
        for i in range(300)
    ]
    bad = "Qxvork never answered here."
    sentences[200] = bad
    q = "<section><h2>Head line.</h2>" + " ".join(sentences) + "<p>End line.</p></section>"

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content="") if "Qxvork" in unit else Reply(content=fake_translate(unit))

    res, _fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert res.fallback == "incomplete"
    assert res.untranslated_chars == len(bad)
    assert bad in res.translated


# --- K8: a cancelled request ends cancelled ---------------------------------------------------


@pytest.mark.parametrize("cancel_too", [False, True])
async def test_unit_error_and_request_cancel_in_one_tick(
    monkeypatch: pytest.MonkeyPatch, cancel_too: bool
) -> None:
    from ltbridge.llm_client import LLMClient
    from ltbridge.pipeline.engine import EngineInfo

    holder: dict[str, asyncio.Task[Any]] = {}
    real = runner.render_answer

    def boom(segment: Segment, answer: str) -> str:
        if "P3x " in segment.text:
            if cancel_too:
                holder["t"].cancel()  # the client leaves in the same tick
            raise ValueError("synthetic")
        return real(segment, answer)

    monkeypatch.setattr(runner, "render_answer", boom)
    published: list[Any] = []

    class Observer:
        def on_translate(self, stats: Any) -> None:
            published.append(stats)

    cfg = config()
    llm = LLMClient(url="http://e", model="m", http_client=FakeEngine(reply=echo))  # type: ignore[arg-type]
    job = runner.make_job(
        q=long_text(20000),
        fmt="text",
        source_code="en",
        target_code="ru",
        detected=None,
        config=cfg,
    )
    task = asyncio.create_task(
        runner.run_translation(
            job, config=cfg, llm=llm, engine=EngineInfo(llm), observer=Observer()
        )
    )
    holder["t"] = task
    if cancel_too:
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled()
        assert published == []
    else:
        with pytest.raises(ValueError, match="synthetic"):
            await task
        assert len(published) == 1 and published[0].outcome == "raised"


# --- K9: tests the re-review found missing ----------------------------------------------------


@pytest.mark.parametrize("repeat", [299, 313, 327])
async def test_html_without_tags_halved_run_never_cut_inside_a_reference(
    monkeypatch: pytest.MonkeyPatch, repeat: int
) -> None:
    from ltbridge.core import sizing

    real_piece = sizing.piece_chars
    halves: list[int] = []
    real_halve = runner._Run._halve

    def counting(self: Any, segment: Segment) -> Any:
        halves.append(len(segment.text))
        return real_halve(self, segment)

    # A first cut three times too coarse leaves every unit above T_max: each is halved.
    monkeypatch.setattr(sizing, "piece_chars", lambda *a: real_piece(*a) * 3)
    monkeypatch.setattr(runner._Run, "_halve", counting)
    q = "abcd&amp;" * repeat
    res, fake = await run(q, fmt="html", engine=FakeEngine(max_model_len=2048, reply=echo))
    assert halves
    for u in fake.units:
        assert u.count("&") == u.count("&amp;") == u.count("amp;"), u[:20] + "..." + u[-20:]
    assert res.translated == q
    assert res.fallback is None


async def test_unit_ending_cancelled_after_the_deadline_sets_the_deadline_flag() -> None:
    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        time.sleep(0.4)  # blocks the loop past the deadline, so no timer ends the call
        return Reply(exc=asyncio.CancelledError())

    q = long_text(20000)
    cfg = config(split_deadline_s=0.3, split_parallel=1)
    res, fake = await run(q, config=cfg, engine=FakeEngine(reply=reply))
    assert len(fake.chats) == 1
    assert res.fallback == "llm_timeout"
    assert res.translated == q
    assert res.untranslated_chars == len(q)
