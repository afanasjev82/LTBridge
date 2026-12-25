"""The last step of an answer: the text as the engine wrote it, or with the style of the source.

``copy_source_style`` is off by default: the answer is only stripped at both ends. On gives
``improve_formatting``, the rules of the Rust program. The runner checks the joined text with
the same function, so it checks the text that the client gets. Every text is synthetic.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from ltbridge.config import Config
from ltbridge.core.formatting import finish, improve_formatting

from tests.unit.fake_engine import FakeEngine, Reply, post_translate, run

#: Past the grace: the 200 is on the wire before the engine fails.
_SLOW_S = 1.5


def _config(**overrides: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **overrides)


def _answers(content: str, **reply: Any) -> FakeEngine:
    """An engine that gives ``content`` for every unit."""
    return FakeEngine(reply=lambda unit, payload: Reply(content=content, **reply))


#: (source, answer of the engine, the answer with the style of the source). The answer of the
#: engine is right in each row, and the style of the source damages it.
_DAMAGED = [
    ("water filter", "Wasserfilter", "wasserfilter"),
    ("The 5th", "Der 5.", "Der 5"),
    ('He said "go"', "Er sagte &quot;go&quot;", "Er sagte &quot;go&quot"),
    ("NEW LED LAMP", "Neue LED-Lampe", "NEUE LED-LAMPE"),
    ("Wait.", "等一下。", "等一下."),
]


@pytest.mark.parametrize(("source", "answer", "copied"), _DAMAGED)
def test_the_answer_stays_as_the_engine_wrote_it(source: str, answer: str, copied: str) -> None:
    """MUTATION: ``finish`` always calls improve_formatting -> observed red (each row)."""
    assert finish(source, answer, copy_style=False) == answer
    assert finish(source, answer, copy_style=True) == copied


_SOURCES = ["", " ", "a", "A", "abc.", "ABC!", "abc. ", " Abc", "Abc;\n", "你好。", "&quot;"]
_TRANSLATIONS = ["", "  \n", "x", "X", " xyz. ", "Xyz", "xyz;", "\tXYZ?\n", "好。", "&quot;"]


@pytest.mark.parametrize("source", _SOURCES)
@pytest.mark.parametrize("translation", _TRANSLATIONS)
def test_the_two_forms_agree_on_an_empty_side(source: str, translation: str) -> None:
    """On is improve_formatting. Off is the stripped answer. Both give ``""`` for an empty
    source and the source as it came for an empty answer.

    MUTATION: off without ``if not source`` -> observed red.
    MUTATION: off without ``or source`` -> observed red."""
    copied = finish(source, translation, copy_style=True)
    assert copied == improve_formatting(source, translation)
    plain = finish(source, translation, copy_style=False)
    if not source or not translation.strip():
        assert plain == copied == source
    else:
        assert plain == translation.strip()


# --- the served text ----------------------------------------------------------------------


async def _body(config: Config, engine: FakeEngine, payload: dict[str, Any]) -> dict[str, Any]:
    status, _streamed, chunks = await post_translate(config, engine, payload)
    assert status == 200
    body: dict[str, Any] = json.loads(b"".join(chunks))
    return body


@pytest.mark.parametrize("split", [True, False], ids=["split", "no_split"])
@pytest.mark.parametrize(("source", "answer", "copied"), _DAMAGED[:3])
async def test_the_route_reads_the_switch(
    split: bool, source: str, answer: str, copied: str
) -> None:
    """MUTATION: the route calls finish with copy_style=True -> observed red.
    MUTATION: the route calls finish with copy_style=False -> observed red."""
    payload = {"q": source, "source": "en", "target": "de"}
    config = _config(split_enabled=split)
    assert await _body(config, _answers(f" {answer}\n"), payload) == {"translatedText": answer}
    config = _config(split_enabled=split, copy_source_style=True)
    assert await _body(config, _answers(f" {answer}\n"), payload) == {"translatedText": copied}


@pytest.mark.parametrize("split", [True, False], ids=["split", "no_split"])
@pytest.mark.parametrize("target", ["en", "de"], ids=["identity", "engine_failure"])
async def test_the_echo_of_the_text_is_the_stripped_text(split: bool, target: str) -> None:
    """The same language on both sides and the fallback after the grace both serve ``q``
    without its outer white space. With the style of the source the last mark goes, as before.

    MUTATION: off gives the answer without strip -> observed red."""
    payload = {"q": " Wait for the bell. \n", "source": "en", "target": target}
    for copy_style, served in ((False, "Wait for the bell."), (True, "Wait for the bell")):
        engine = _answers("", status=502, delay_s=_SLOW_S)
        config = _config(split_enabled=split, copy_source_style=copy_style)
        assert (await _body(config, engine, payload))["translatedText"] == served
        assert bool(engine.chats) is (target == "de")


# --- the join check -----------------------------------------------------------------------


async def test_the_join_check_reads_the_text_as_served() -> None:
    """The style of the source removes the last ``.`` here, and with it the last line: the join
    check then fails. Without the style both lines are served, and the check must pass.

    MUTATION: ``_join_failed`` always calls improve_formatting -> observed red.
    MUTATION: ``_join_failed`` calls finish with copy_style=False -> observed red."""
    q = "Wait here\n-"
    result, _ = await run(q, config=_config(), engine=_answers("Zhdi zdes\n."))
    assert result.fallback is None
    assert result.translated == "Zhdi zdes\n."
    copied = _config(copy_source_style=True)
    result, _ = await run(q, config=copied, engine=_answers("Zhdi zdes\n."))
    assert result.fallback == "incomplete"
