"""The optional phase of the split runner: text attributes of copied tags and script bodies
(``html_texts``).

Every test runs :func:`ltbridge.pipeline.runner.run_translation` against the per-unit
:class:`~tests.unit.fake_engine.FakeEngine` (``max_model_len`` 8192) with ``format=html`` on
texts long enough to be cut, so that tags are copied. An optional request is told by its unit:
a batch is the attribute values of the page, one value on each line as ``[k] value`` (a batch of
one value: the value alone); a script piece is the body of a script without its edge
whitespace (sent only with ``html_script_texts``). Every text is synthetic.
"""

from __future__ import annotations

import random
import re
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
from tests.unit.test_split_requests_golden import _GOLDEN, _WHOLE_ANSWER_FAILS_PROOF_D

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


_NUMBER = re.compile(r"\[\d+\] ")


def batch_values(unit: str) -> list[str]:
    """The values of a batch unit: each line without its ``[k] `` number (ruling 18)."""
    lines = unit.split("\n")
    if len(lines) == 1:
        return lines
    return [_NUMBER.sub("", line, count=1) for line in lines]


def batch_of(values: Iterable[str]) -> Callable[[str], bool]:
    """True for a unit that is a batch of ``values`` (every line is one of them)."""
    known = set(values)
    return lambda unit: all(v in known for v in batch_values(unit))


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
    assert fake.units[-1] == f"[1] {TITLE}\n[2] {ALT}"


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


async def test_attribute_answer_with_quotes_is_escaped_and_the_result_is_valid() -> None:
    """An answer with quotes and an ampersand is written escaped (a tag character in an answer
    keeps the source of the batch, ruling 18: see the next test).

    MUTATION: quote=True -> quote=False in Deferred.render -> observed red.
    """
    q = wrapper_page()
    is_batch = batch_of([TITLE, ALT])

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if is_batch(unit):
            return Reply(content="[1] Klõpsa \"siin\" & vaata\n[2] Sinise tööriista 'külgvaade'")
        return Reply()

    res, _ = await run_html(q, reply=reply)
    assert 'title="Klõpsa &quot;siin&quot; &amp; vaata"' in res.translated
    assert 'alt="Sinise tööriista &#x27;külgvaade&#x27;"' in res.translated
    assert res.fallback is None
    assert res.stats.attr_kept == 0


async def test_attribute_answer_with_markup_keeps_the_source_of_the_batch() -> None:
    """RN-7, B3: an answer line with ``<`` or ``>`` or a control character fails the value
    rules, and the whole batch keeps its source.

    MUTATION: value_ok does not test the characters of _BAD_CHARS (tag and control
    characters) -> observed red.
    """
    q = wrapper_page()
    is_batch = batch_of([TITLE, ALT])

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if is_batch(unit):
            return Reply(content="[1] Klõpsa siin ja vaata\n[2] <img src=x onerror=y>")
        return Reply()

    off, _ = await run_html(q, html_texts=False)
    res, _ = await run_html(q, reply=reply)
    assert res.translated == off.translated
    assert res.fallback is None
    assert res.stats.attr_texts == res.stats.attr_kept == 2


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
    """R-6 (re-review): no wall-clock assertion. If the phase waited for the slow reply, the
    titles would take its answer and ``res.translated == q`` would fail.

    MUTATION: the deadline_cut restore off -> observed red.
    MUTATION: the optional call unbounded and the phase window not cut at the deadline ->
    observed red (res.translated == q).
    """
    q = dict(CASES)["long-digit-table-titles"]
    titles = re.findall(r'title="([^"]*)"', q)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(delay_s=5.0) if batch_of(titles)(unit) else Reply()

    res, fake = await run_html(q, reply=reply, split_deadline_s=0.3)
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
    lost = batch_values(first[0])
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
    """With ``html_texts`` off the runner sends exactly the recorded requests of v0.2.1, and
    with it on it sends them first.

    CT-13: the off list is compared with the golden list, so the test cannot pass when no
    request is sent or when the switch is ignored. For a case of
    ``_WHOLE_ANSWER_FAILS_PROOF_D`` (ruling 11) the recorded request comes first and the cut
    requests follow.

    MUTATION: _deferred reads html_texts as always on -> observed red.
    """
    golden = _GOLDEN["chats"][case_id]
    off = await recorded_chats(q, html_texts=False)
    on = await recorded_chats(q)
    if case_id in _WHOLE_ANSWER_FAILS_PROOF_D:
        assert off[: len(golden)] == golden and len(off) > len(golden)
    else:
        assert off == golden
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


# --- script pieces --------------------------------------------------------------------------------

SCRIPT_BODY = '\n  var n = "Remove";\n  function f() { alert("Item removed from the list."); }\n'
SCRIPT = f"<script>{SCRIPT_BODY}</script>"
SCRIPT_ANSWER = 'var n = "Eemalda";\n  function f() { alert("Element eemaldati nimekirjast."); }'
JSON_LD = (
    '{"@type": "Product", "url": "https://example.com/drill", '
    '"description": "A strong drill for wood and metal."}'
)


def script_page(*scripts: str) -> str:
    """Visible text that is cut, with ``scripts`` between two runs of paragraphs."""
    return f"{paragraphs(20, 18)}\n{chr(10).join(scripts)}\n{paragraphs(21, 18)}"


def script_reply(answer: str, finish_reason: str | None = "stop") -> Replier:
    """``answer`` for the script piece of :data:`SCRIPT`, the fake translation for the rest."""

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == SCRIPT_BODY.strip():
            return Reply(content=answer, finish_reason=finish_reason)
        return Reply()

    return reply


async def test_script_sentences_of_a_cut_page_are_translated_and_its_code_is_kept() -> None:
    """MUTATION: d.body = done.text.strip() in place of merge_script -> observed red."""
    res, fake = await run_html(
        script_page(SCRIPT), reply=script_reply(SCRIPT_ANSWER), html_script_texts=True
    )
    assert res.stats.units_cut > 1
    assert fake.units[-1] == SCRIPT_BODY.strip()
    assert fake.chats[-1]["messages"][0]["content"] == _TEXT_SYSTEM
    expected = SCRIPT.replace("Item removed from the list.", "Element eemaldati nimekirjast.")
    assert '"Remove"' in expected
    assert expected in res.translated
    assert res.fallback is None and res.untranslated_chars == 0
    assert res.stats.script_texts == 1 and res.stats.script_kept == 0
    assert res.stats.optional_kept_chars == 0


async def test_script_answer_with_changed_code_keeps_the_source_script() -> None:
    """MUTATION: d.body = done.text.strip() in place of merge_script -> observed red."""
    changed = SCRIPT_ANSWER.replace("function f()", "function g()")
    res, fake = await run_html(
        script_page(SCRIPT), reply=script_reply(changed), html_script_texts=True
    )
    assert SCRIPT_BODY.strip() in fake.units
    assert SCRIPT in res.translated
    assert res.fallback is None and res.untranslated_chars == 0
    assert res.stats.script_texts == 1 and res.stats.script_kept == 1
    assert res.stats.optional_kept_chars == len(SCRIPT_BODY)


async def test_script_answer_cut_at_the_output_limit_keeps_the_source_script() -> None:
    """MUTATION: the finish_reason test of the script answer off -> observed red."""
    res, fake = await run_html(
        script_page(SCRIPT), reply=script_reply(SCRIPT_ANSWER, "length"), html_script_texts=True
    )
    assert SCRIPT_BODY.strip() in fake.units
    assert SCRIPT in res.translated
    assert res.fallback is None and res.untranslated_chars == 0
    assert res.stats.script_texts == 1 and res.stats.script_kept == 1


async def test_json_ld_description_is_translated_and_its_type_and_url_are_kept() -> None:
    """MUTATION: d.body = done.text.strip() in place of merge_script -> observed red."""
    script = f'<script type="application/ld+json">\n{JSON_LD}\n</script>'
    res, fake = await run_html(script_page(script), html_script_texts=True)
    assert JSON_LD in fake.units
    description = "A strong drill for wood and metal."
    translated = JSON_LD.replace(description, fake_translate(description))
    assert translated != JSON_LD
    assert f'<script type="application/ld+json">\n{translated}\n</script>' in res.translated
    assert res.fallback is None
    assert res.stats.script_texts == 1 and res.stats.script_kept == 0


async def test_template_and_importmap_scripts_are_never_sent() -> None:
    """MUTATION: _script_slot takes a script of any type as "js" -> observed red."""
    template = '<script type="text/template"><p>Hello there, dear friend.</p></script>'
    importmap = '<script type="importmap">{"imports": {"app": "/app.js"}}</script>'
    res, fake = await run_html(script_page(template, importmap), html_script_texts=True)
    assert all("Hello there" not in u and "imports" not in u for u in fake.units)
    assert template in res.translated and importmap in res.translated
    assert res.stats.script_texts == 0 and res.stats.script_kept == 0
    assert res.fallback is None


async def test_a_script_larger_than_the_prompt_share_is_never_sent() -> None:
    """MUTATION: the fits_by_bytes test of _optional_call off -> observed red."""
    body = "\n".join(f'alert("Item number {i} was removed from the list.");' for i in range(800))
    script = f"<script>{body}</script>"
    res, fake = await run_html(script_page(script), html_script_texts=True)
    assert len(body.encode()) > 8192
    assert all("alert(" not in u for u in fake.units)
    assert script in res.translated
    assert res.fallback is None and res.untranslated_chars == 0
    assert res.stats.script_texts == 1 and res.stats.script_kept == 1
    assert res.stats.optional_kept_chars == len(body)


async def test_no_request_holds_a_script_tag() -> None:
    """MUTATION: _script_slot does not call takeable -> observed red."""
    json_ld = f'<script type="application/ld+json">{JSON_LD}</script>'
    writes = "<script>document.write('<p>Hello there.</p>');</script>"
    res, fake = await run_html(script_page(SCRIPT, json_ld, writes), html_script_texts=True)
    # The document.write script has no string that can be taken: it is not sent (CT-7).
    assert res.stats.script_texts == 2
    # Task 8 (deferred minor): each of the two other bodies reached the engine as it is.
    assert SCRIPT_BODY.strip() in fake.units and JSON_LD in fake.units
    assert all("document.write" not in u for u in fake.units)
    assert len(fake.units) > 2
    assert all("<script" not in u and "</script" not in u for u in fake.units)
    assert res.fallback is None


async def test_script_answer_that_breaks_the_join_is_taken_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A page whose only optional piece is a script: the safety net of the join applies to it.

    MUTATION: the take-back test of execute looks at the attribute values only -> observed red.
    """
    q = script_page(SCRIPT)

    def broken(self: optional.Deferred) -> str:
        return _START_TAG.sub("", self.source, count=1)

    off, _ = await run_html(q, html_texts=False)
    monkeypatch.setattr(optional.Deferred, "render", broken)
    res, fake = await run_html(q, reply=script_reply(SCRIPT_ANSWER), html_script_texts=True)
    assert SCRIPT_BODY.strip() in fake.units
    assert res.translated == off.translated
    assert res.fallback is None
    assert res.stats.script_texts == res.stats.script_kept == 1
    assert res.stats.optional_kept_chars == len(SCRIPT_BODY)
    assert "join" not in res.stats.failed_checks
