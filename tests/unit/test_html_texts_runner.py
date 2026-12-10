"""The optional phase of the split runner: text attributes of copied tags (``html_texts``).

Every test runs :func:`ltbridge.pipeline.runner.run_translation` against the per-unit
:class:`~tests.unit.fake_engine.FakeEngine` (``max_model_len`` 8192) with ``format=html`` on
texts long enough to be cut, so that tags are copied. An optional request is told by its unit:
a batch is the attribute values of the page, one value on each line. Every text is synthetic.
"""

from __future__ import annotations

import random
import re
import time
from collections.abc import Callable, Iterable
from typing import Any

import httpx
import pytest
from ltbridge.config import Config
from ltbridge.core.prompt import PromptBuilder
from ltbridge.pipeline import optional
from ltbridge.pipeline.runner import RunResult

from tests.unit.fake_engine import FakeEngine, Reply, fake_translate, run
from tests.unit.split_request_corpus import CASES, recorded_chats

_TEXT_SYSTEM = PromptBuilder().set_format("text").build("x").system
_WORDS = [
    *("tool", "list", "item", "page", "user", "panel", "button", "window", "file", "report"),
    *("opens", "shows", "saves", "keeps", "moves", "checks", "small", "large", "blue", "green"),
]
TITLE = "Click to see details"
ALT = "Side view of the blue tool"
_START_TAG = re.compile(r"<[A-Za-z][^>]*>")

Replier = Callable[[str, dict[str, Any]], Reply]


def cfg(**overrides: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **overrides)


async def run_html(
    q: str, *, reply: Replier | None = None, **overrides: Any
) -> tuple[RunResult, FakeEngine]:
    """One ``format=html`` request from ``en`` to ``et``, the config fields in ``overrides``."""
    return await run(
        q,
        fmt="html",
        source="en",
        target="et",
        config=cfg(**overrides),
        engine=FakeEngine(reply=reply),
    )


def paragraphs(seed: int, n: int, sentences: int = 6) -> str:
    rng = random.Random(seed)

    def sentence() -> str:
        text = " ".join(rng.choice(_WORDS) for _ in range(12))
        return text[0].upper() + text[1:] + "."

    return "\n".join(f"<p>{' '.join(sentence() for _ in range(sentences))}</p>" for _ in range(n))


def wrapper_page() -> str:
    """A ``div`` with a ``title`` that is opened by the cut, and a lone image between two
    comments (a piece with no visible text): both start tags are copied."""
    sections = "\n".join(f'<section id="s{i}">\n{paragraphs(i, 9)}\n</section>' for i in range(4))
    return (
        f'<div title="{TITLE}">\n{sections}\n'
        f'<!-- a --><img src="a.png" alt="{ALT}"><!-- b -->\n</div>'
    )


def gallery_alts() -> list[str]:
    return [f"Picture {i} of the blue tool" for i in range(50)]


def gallery_page() -> str:
    """100 images with 50 different ``alt`` texts in a gallery between two comments, then
    visible text that is cut."""
    alts = gallery_alts()
    images = "".join(f'<img src="g{i}.png" alt="{alts[i % 50]}">' for i in range(100))
    return (
        f'{paragraphs(10, 9)}\n<!-- g --><div class="gallery">{images}</div><!-- end -->\n'
        f"{paragraphs(11, 18)}"
    )


def batch_of(values: Iterable[str]) -> Callable[[str], bool]:
    """True for a unit that is a batch of ``values`` (every line is one of them)."""
    known = set(values)
    return lambda unit: all(line in known for line in unit.split("\n"))


def batch_indexes(fake: FakeEngine, is_batch: Callable[[str], bool]) -> list[int]:
    return [
        i
        for i, (chat, unit) in enumerate(zip(fake.chats, fake.units, strict=True))
        if chat["messages"][0]["content"] == _TEXT_SYSTEM and is_batch(unit)
    ]


def attr(name: str, value: str) -> str:
    return f'{name}="{fake_translate(value)}"'


# --- translated --------------------------------------------------------------------------------


async def test_wrapper_title_and_lone_image_alt_of_a_cut_page_are_translated() -> None:
    q = wrapper_page()
    res, fake = await run_html(q)
    assert res.stats.units_cut > 1
    assert attr("title", TITLE) in res.translated
    assert attr("alt", ALT) in res.translated
    assert res.fallback is None and res.untranslated_chars == 0
    assert res.stats.attr_texts == 2 and res.stats.attr_kept == 0
    assert res.stats.optional_kept_chars == 0
    assert all("<div" not in u for u in fake.units)
    assert fake.units[-1] == f"{TITLE}\n{ALT}"


async def test_attribute_value_with_a_line_break_is_sent_alone_and_translated() -> None:
    """A lone value with a line break takes the whole answer, which has more than one line.

    MUTATION: answer_lines uses split_lines(answer, len(batch)) for every batch -> observed red.
    """
    multi = "Click to see\nthe details"
    q = wrapper_page().replace(TITLE, multi, 1)
    res, fake = await run_html(q)
    assert multi in fake.units
    assert attr("title", multi) in res.translated
    assert attr("alt", ALT) in res.translated
    assert res.stats.attr_texts == 2 and res.stats.attr_kept == 0
    assert res.stats.optional_kept_chars == 0
    assert res.fallback is None and res.untranslated_chars == 0


async def test_attribute_requests_come_after_all_visible_text_requests() -> None:
    """MUTATION: the optional phase runs on the copies of the first cut before _cut_units ->
    observed red."""
    res, fake = await run_html(gallery_page(), split_parallel=1)
    batches = batch_indexes(fake, batch_of(gallery_alts()))
    others = [i for i in range(len(fake.chats)) if i not in batches]
    assert batches and others
    assert batches[0] > max(others)
    assert res.fallback is None


async def test_equal_alt_texts_are_sent_once_in_batches() -> None:
    """Fifty different values go in three batches of at most 20.

    MUTATION: the optional phase runs on the copies of the first cut before _cut_units ->
    observed red.
    """
    res, fake = await run_html(gallery_page())
    assert len(batch_indexes(fake, batch_of(gallery_alts()))) == 3
    for alt in gallery_alts():
        assert res.translated.count(attr("alt", alt)) == 2
    assert res.stats.attr_texts == 50 and res.stats.attr_kept == 0
    assert res.fallback is None


async def test_attribute_answer_with_markup_is_escaped_and_the_result_is_valid() -> None:
    """MUTATION: quote=True -> quote=False in Deferred.render -> observed red."""
    q = wrapper_page()
    is_batch = batch_of([TITLE, ALT])

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if is_batch(unit):
            return Reply(content='Klõpsa "<b>siin</b>" & vaata\n<img src=x onerror=y>')
        return Reply()

    res, _ = await run_html(q, reply=reply)
    assert 'title="Klõpsa &quot;&lt;b&gt;siin&lt;/b&gt;&quot; &amp; vaata"' in res.translated
    assert 'alt="&lt;img src=x onerror=y&gt;"' in res.translated
    assert res.fallback is None
    assert res.stats.attr_kept == 0


# --- kept as source, no mark -------------------------------------------------------------------


async def test_attribute_texts_past_the_call_limit_keep_their_source_and_give_no_mark() -> None:
    q = gallery_page()
    _, off = await run_html(q, html_texts=False)
    visible = len(off.chats)
    res, fake = await run_html(q, split_max_calls=visible + 1)
    assert len(fake.chats) == visible + 1
    assert res.fallback is None
    assert res.untranslated_chars == 0
    assert res.stats.attr_kept == 30
    assert res.stats.optional_kept_chars > 0
    assert res.stats.filled_units == 0


async def test_engine_failure_in_the_optional_phase_changes_nothing_else() -> None:
    """MUTATION: the stop of the phase at its first failure off -> observed red."""
    q = gallery_page()
    is_batch = batch_of(gallery_alts())

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if is_batch(unit):
            return Reply(exc=httpx.ConnectError("engine down"))
        return Reply()

    off, _ = await run_html(q, html_texts=False, split_parallel=1)
    res, fake = await run_html(q, reply=reply, split_parallel=1)
    assert res.translated == off.translated
    assert res.fallback is None
    assert res.stats.engine_failures == 0
    assert res.stats.retries == off.stats.retries
    assert len(batch_indexes(fake, is_batch)) == 1
    assert res.stats.attr_kept == res.stats.attr_texts == 50


async def test_deadline_in_the_optional_phase_gives_no_llm_timeout() -> None:
    """MUTATION: the deadline_cut restore off -> observed red."""
    q = dict(CASES)["long-digit-table-titles"]
    titles = re.findall(r'title="([^"]*)"', q)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(delay_s=5.0) if batch_of(titles)(unit) else Reply()

    began = time.monotonic()
    res, fake = await run_html(q, reply=reply, split_deadline_s=0.3)
    assert time.monotonic() - began < 3.0
    assert fake.chats
    assert res.translated == q
    assert res.fallback is None
    assert res.untranslated_chars == 0
    assert res.stats.attr_kept == res.stats.attr_texts > 0


async def test_batch_answer_with_a_lost_line_keeps_the_source_of_that_batch() -> None:
    """Only the values of the batch whose answer lost a line keep their source.

    MUTATION: the optional phase runs on the copies of the first cut before _cut_units ->
    observed red.
    """
    q = gallery_page()
    is_batch = batch_of(gallery_alts())
    first: list[str] = []

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if is_batch(unit) and not first:
            first.append(unit)
            return Reply(content=fake_translate(unit.rsplit("\n", 1)[0]))
        return Reply()

    res, _ = await run_html(q, reply=reply, split_parallel=1)
    lost = first[0].split("\n")
    assert len(lost) == 20
    for alt in gallery_alts():
        if alt in lost:
            assert res.translated.count(f'alt="{alt}"') == 2
        else:
            assert res.translated.count(attr("alt", alt)) == 2
    assert res.stats.attr_kept == 20
    assert res.stats.optional_kept_chars == sum(len(v) for v in lost)
    assert res.fallback is None


async def test_no_optional_request_when_a_visible_unit_was_filled() -> None:
    """MUTATION: the filled_units gate off -> observed red.
    MUTATION: the optional phase runs on the copies of the first cut before _cut_units ->
    observed red.
    """
    marker = '<section id="s2">\n<p>'
    q = wrapper_page().replace(marker, f"{marker}Zebra ", 1)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        # One unit fails twice with a 5xx and is filled; the engine-failure limit (3) and the
        # call limit are not reached, so only the gate keeps the optional phase from sending.
        if "Zebra" in unit:
            return Reply(status=500)
        return Reply()

    res, fake = await run_html(q, reply=reply)
    assert res.stats.filled_units == 1
    assert res.stats.engine_failures == 2
    assert res.fallback == "llm_error"
    assert batch_indexes(fake, batch_of([TITLE, ALT])) == []
    assert f'title="{TITLE}"' in res.translated
    assert res.stats.attr_texts == 2 and res.stats.attr_kept == 2


# --- requests of today and the safety net at the join --------------------------------------------


@pytest.mark.parametrize("case_id,q", CASES, ids=[c[0] for c in CASES])
async def test_html_texts_off_sends_the_requests_of_today(case_id: str, q: str) -> None:
    off = await recorded_chats(q, html_texts=False)
    on = await recorded_chats(q)
    assert on[: len(off)] == off


async def test_attribute_answer_that_breaks_the_join_is_taken_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MUTATION: the take-back branch of execute removed -> observed red."""
    q = wrapper_page()

    def broken(self: optional.Deferred) -> str:
        return _START_TAG.sub("", self.source, count=1)

    off, _ = await run_html(q, html_texts=False)
    monkeypatch.setattr(optional.Deferred, "render", broken)
    res, fake = await run_html(q)
    assert batch_indexes(fake, batch_of([TITLE, ALT]))
    assert res.translated == off.translated
    assert res.fallback is None
    assert res.stats.attr_texts == 2
    assert res.stats.attr_kept == res.stats.attr_texts
    assert res.stats.optional_kept_chars == len(TITLE) + len(ALT)
    assert "join" not in res.stats.failed_checks
