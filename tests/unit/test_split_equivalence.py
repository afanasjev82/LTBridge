"""On with a passing answer equals off (design 5): the switch changes nothing a client sees.

When every answer passes the checks, ``/translate`` with the loss-proof feature on sends the
same chat calls and returns the same status, streamed flag and body bytes as with it off. The
long shape does not fit by bytes, so it is counted once over ``/tokenize`` and fits by count;
the first call's output limit is then lowered to the room left in the budget, which here is
above every configured cap, so the calls stay byte-identical. Every text is synthetic.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from ltbridge.config import Config

from tests.unit.fake_engine import FakeEngine, post_translate


def _latin_sentences(chars: int) -> str:
    """Generated Latin-style sentences, single-spaced, no blank line, exactly ``chars`` long."""
    out: list[str] = []
    size = 0
    n = 0
    while size < chars:
        sentence = f"Lorem ipsum dolor sit amet {n} consectetur adipiscing elit sed do."
        out.append(sentence)
        size += len(sentence) + 1
        n += 1
    return " ".join(out)[:chars]


SHAPES: list[dict[str, Any]] = [
    {"q": "Hello, world.", "source": "en", "target": "ru"},
    {"q": "Hello", "source": "auto", "target": "ru"},
    {"q": "<p>Hi <b>there</b></p>", "source": "en", "target": "de", "format": "html"},
    {"q": "Two\n\nparagraphs here.", "source": "en", "target": "ru", "alternatives": 2},
    {"q": _latin_sentences(10000), "source": "en", "target": "ru"},
]
FITS_BY_COUNT = 4  # index of the shape above that fits by the /tokenize count, not by bytes
CONFIGS: list[dict[str, Any]] = [
    {"char_limit": 131072},
    {
        "char_limit": 131072,
        "llm_max_tokens": 16384,
        "llm_chars_per_token": 4.0,
        "llm_max_tokens_mult": 3.0,
    },
]


@pytest.mark.parametrize("payload", SHAPES)
@pytest.mark.parametrize("extra", CONFIGS)
async def test_on_with_passing_answer_equals_off(
    payload: dict[str, Any], extra: dict[str, Any]
) -> None:
    on_engine, off_engine = FakeEngine(max_model_len=32768), FakeEngine(max_model_len=32768)
    on = await post_translate(
        Config(llm_url="http://e", llm_model="m", **extra), on_engine, payload
    )
    off = await post_translate(
        Config(llm_url="http://e", llm_model="m", split_enabled=False, **extra),
        off_engine,
        payload,
    )
    assert [json.dumps(c) for c in on_engine.chats] == [json.dumps(c) for c in off_engine.chats]
    assert len(on_engine.chats) == 1
    assert on_engine.tokenize_calls == (1 if payload is SHAPES[FITS_BY_COUNT] else 0)
    assert off_engine.tokenize_calls == 0
    assert off_engine.models_calls == 0
    assert on == off  # status, streamed flag and body bytes


async def test_short_html_with_a_script_sends_the_request_of_the_split_off_path() -> None:
    """A guard, not a driver: it cannot fail before proof D, which changes the answer only.

    MUTATION: the whole request is built as a run of plain text (KIND_RUN) -> observed red.
    """
    # Proof D runs on the answer only: a short html text with a script is still sent whole,
    # in the same one chat request as with the split off.
    payload = {
        "q": '<p title="Hint here">Hi <b>there</b></p><script>var s = "Please wait.";</script>',
        "source": "en",
        "target": "de",
        "format": "html",
    }
    on, off = FakeEngine(max_model_len=32768), FakeEngine(max_model_len=32768)
    await post_translate(Config(llm_url="http://e", llm_model="m"), on, payload)
    await post_translate(
        Config(llm_url="http://e", llm_model="m", split_enabled=False), off, payload
    )
    assert [json.dumps(c) for c in on.chats] == [json.dumps(c) for c in off.chats]
    assert len(on.chats) == 1
