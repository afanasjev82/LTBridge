"""A code fence around an engine answer, on each path of a ``/translate`` request.

:func:`~ltbridge.core.fence.drop_fence` runs in :meth:`~ltbridge.core.prompt.Prompt.clean`, before
and after the removal of the echo of the prompt, so the wrapper goes on each path: split on, split
off, a cut unit and an optional text. A fence that is left fails the check ``fence``. The normal
repair then runs, and at its end the source text comes back with the mark. ``B`` is a fence of
three backticks. All texts are made up.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from ltbridge.config import Config
from ltbridge.core.prompt import Prompt, PromptBuilder

from tests.unit.fake_engine import FakeEngine, Reply, fake_translate, post_translate, run

B = "`" * 3
SOURCE = "Red lamp"
TEXT = "Raudona lempa"
HTML_SOURCE = "<p>Red lamp</p>"
HTML_TEXT = "<p>Raudona lempa</p>"

#: Answers that hold the translation and a wrapper: the served text is the translation alone.
WRAPPED = [
    f"{TEXT}\n{B}",
    f"{TEXT}{B}",
    f"{B}\n{TEXT}\n{B}",
    f"{B}text\r\n{TEXT}\r\n{B}\r\n",
    # The fence is outside the label of the prompt, or inside it.
    f"{B}lithuanian\n{TEXT}\n{B}\n\nLithuanian:\n",
    f"{B}\n{TEXT}\n\nLithuanian:\n{B}",
    f"Lithuanian:\n{B}\n{TEXT}\n{B}",
    # A label in another language.
    f"{B}\n{TEXT}\n\nLietuviškai:\n{B}",
]
#: Answers with a fence that is no wrapper: the check refuses them.
REFUSED = [
    f"Here is the translation:\n{B}\n{TEXT}\n{B}",
    f"{TEXT}\n{B}\n{TEXT}\n{B}",
    f"{B}\n{B}",
    f"{B}{TEXT}{B}",
    f"{B}2026\n{TEXT}\n{B}",
]


def config(**kwargs: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **kwargs)


def always(answer: str) -> FakeEngine:
    return answers({}, answer)


def answers(by_unit: dict[str, str], other: str | None = None) -> FakeEngine:
    """An engine with a fixed answer for some units. For each other unit it gives ``other``, or
    the translation of the fake engine."""
    return FakeEngine(reply=lambda unit, payload: Reply(content=by_unit.get(unit, other)))


# --- Prompt.clean -----------------------------------------------------------------------------


def _prompt(text: str, target: str = "Lithuanian") -> Prompt:
    return PromptBuilder().set_target_language(target).build(text)


@pytest.mark.parametrize("answer", WRAPPED)
def test_clean_drops_the_wrapper_and_the_label(answer: str) -> None:
    """MUTATION: no drop_fence before the labels -> observed red (the label inside the fence).
    MUTATION: no drop_fence after the labels -> observed red (the label outside the fence)."""
    assert _prompt(SOURCE).clean(answer) == TEXT


def test_clean_drops_the_wrapper_of_an_answer_with_no_more_colons_than_the_source() -> None:
    # The rules of the labels do not run for these answers.
    assert _prompt("Size: 5").clean(f"{B}\nDydis: 5\n{B}") == "Dydis: 5"
    assert _prompt("One - two").clean(f"{B}html\nVienas du\n{B}") == "Vienas du"


def test_clean_takes_the_source_word_for_word_out_of_a_wrapper() -> None:
    assert _prompt("Original").clean(f"{B}\nText: Original\n{B}") == "Original"
    assert _prompt("Original").clean(f"Text:\n{B}\nOriginal\n{B}") == "Original"


@pytest.mark.parametrize("answer", REFUSED)
def test_clean_keeps_an_answer_with_a_fence_that_is_no_wrapper(answer: str) -> None:
    assert _prompt(SOURCE).clean(answer) == answer


def test_clean_and_a_label_in_another_language_after_the_block() -> None:
    """The rule of such a label compares the end of the source with the end of the part above
    the label. Here a fence ends that part. So the label goes only when the source ends with a
    mark. In the other case the answer stays as it came, and the check ``fence`` refuses it."""
    answer = f"{B}\nRaudona lempa.\n{B}\n\nLietuviškai:"
    assert _prompt("Red lamp.").clean(answer) == "Raudona lempa."
    assert _prompt("Red lamp").clean(answer) == answer


def test_clean_keeps_the_fences_of_a_source_that_has_one() -> None:
    source = f"Run it:\n{B}\nstart\n{B}"
    answer = f"Paleiskite:\n{B}\nstart\n{B}"
    assert _prompt(source).clean(answer) == answer
    assert _prompt(source).clean(f"{answer}\n\nLithuanian:\n") == answer


def test_clean_of_a_prompt_that_does_not_know_its_text_changes_nothing() -> None:
    answer = f"{B}\n{TEXT}\n{B}"
    assert Prompt(system="s", user="u").clean(answer) == answer


# --- split on ---------------------------------------------------------------------------------


@pytest.mark.parametrize("answer", WRAPPED)
async def test_split_on_serves_the_text_without_the_wrapper(answer: str) -> None:
    res, fake = await run(SOURCE, target="lt", engine=always(answer))
    assert res.translated == TEXT
    assert res.fallback is None
    assert res.stats.failed_checks == {}
    assert len(fake.chats) == 1


async def test_split_on_serves_html_without_the_wrapper() -> None:
    engine = always(f"{B}html\r\n{HTML_TEXT}\r\n{B}")
    res, fake = await run(HTML_SOURCE, fmt="html", target="lt", engine=engine)
    assert res.translated == HTML_TEXT
    assert res.stats.failed_checks == {}
    assert len(fake.chats) == 1


async def test_a_source_with_its_own_fence_keeps_it() -> None:
    source = f"Run it now:\n{B}\nstart\n{B}"
    res, fake = await run(source, target="lt")
    assert res.translated == fake_translate(source)
    assert res.stats.failed_checks == {}
    assert len(fake.chats) == 1


# --- split off --------------------------------------------------------------------------------


@pytest.mark.parametrize("asked", [False, True])
@pytest.mark.parametrize("answer", WRAPPED)
async def test_split_off_serves_the_text_without_the_wrapper(answer: str, asked: bool) -> None:
    payload = {"q": SOURCE, "source": "en", "target": "lt", "format": "text"}
    headers = [(b"x-translate-stats", b"1")] if asked else []
    status, _, chunks = await post_translate(
        config(split_enabled=False), always(answer), payload, headers=headers
    )
    assert status == 200
    assert json.loads(b"".join(chunks))["translatedText"] == TEXT


async def test_split_off_has_no_check_so_a_comment_with_a_fence_is_served() -> None:
    payload = {"q": SOURCE, "source": "en", "target": "lt", "format": "text"}
    _, _, chunks = await post_translate(config(split_enabled=False), always(REFUSED[0]), payload)
    assert json.loads(b"".join(chunks))["translatedText"] == REFUSED[0]


# --- a cut unit -------------------------------------------------------------------------------


async def test_each_cut_unit_loses_its_wrapper() -> None:
    q = "\n\n".join(f"Sentence number {i} of the made up text." for i in range(400))
    engine = FakeEngine(
        reply=lambda unit, payload: Reply(content=f"{B}\n{fake_translate(unit)}\n{B}"),
        max_model_len=2048,
    )
    res, fake = await run(q, engine=engine)
    assert len(fake.chats) > 1
    assert res.translated == fake_translate(q)
    assert res.stats.failed_checks == {}


# --- an optional text -------------------------------------------------------------------------

_ATTR_Q = '<div title="A red apple"><p>One line here.</p><p>Two lines here.</p></div>'


def _attribute_answer(answer: str) -> FakeEngine:
    # The answer to the whole text fails, so the text is cut and its tags are copied.
    return answers({_ATTR_Q: "", "A red apple": answer})


async def test_the_answer_of_an_attribute_loses_its_wrapper() -> None:
    engine = _attribute_answer(f"{B}text\nRaudonas obuolys\n{B}")
    res, _ = await run(_ATTR_Q, fmt="html", target="lt", engine=engine)
    assert res.translated == fake_translate(_ATTR_Q).replace("A red apple", "Raudonas obuolys")
    assert res.fallback is None
    assert (res.stats.attr_texts, res.stats.attr_kept) == (1, 0)


@pytest.mark.parametrize("answer", [f"Raudonas {B} obuolys", f"{B}Raudonas obuolys{B}"])
async def test_an_attribute_keeps_its_source_when_the_answer_has_a_fence(answer: str) -> None:
    """MUTATION: no check ``fence`` in check_answer -> observed red."""
    res, _ = await run(_ATTR_Q, fmt="html", target="lt", engine=_attribute_answer(answer))
    assert 'title="A red apple"' in res.translated
    assert res.fallback is None
    assert (res.stats.attr_texts, res.stats.attr_kept) == (1, 1)


# --- the repair and the mark ------------------------------------------------------------------


async def test_a_refused_fence_starts_the_repair() -> None:
    """MUTATION: no check ``fence`` in check_answer -> observed red."""
    q = "The lamp is red.\nThe table is green."
    bad = f"Here is the translation:\n{B}\n{fake_translate(q)}\n{B}"
    res, fake = await run(q, engine=answers({q: bad}))
    assert fake.units == [q, "The lamp is red.", "The table is green."]
    assert res.translated == fake_translate(q)
    assert res.fallback is None
    assert res.stats.failed_checks == {"fence": 1}
    assert res.stats.repairs == 1


@pytest.mark.parametrize("answer", REFUSED[:2] + REFUSED[3:])
@pytest.mark.parametrize(("source", "fmt"), [(SOURCE, "text"), (SOURCE, "html")])
async def test_a_fence_in_each_answer_gives_the_source_with_the_mark(
    source: str, fmt: str, answer: str
) -> None:
    res, fake = await run(source, fmt=fmt, target="lt", engine=always(answer))
    assert res.translated == source
    assert res.fallback == "incomplete"
    assert res.untranslated_chars == len(source)
    assert res.stats.failed_checks == {"fence": 2}
    assert len(fake.chats) == 2


async def test_one_good_unit_and_one_with_a_fence() -> None:
    q = "The lamp is red.\nThe table is green."
    engine = answers({q: "", "The lamp is red.": "Raudona.", "The table is green.": f"a {B} b"})
    res, _ = await run(q, target="lt", engine=engine)
    assert res.translated == "Raudona.\nThe table is green."
    assert res.fallback == "incomplete"
    assert res.stats.failed_checks["fence"] == 2
