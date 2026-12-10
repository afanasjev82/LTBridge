"""Check 7 (a): for visible text, the runner sends the engine requests of v0.2.1.

``tests/fixtures/split_requests_v021.json.gz`` holds the chat requests that v0.2.1 sent for
each document of :data:`~tests.unit.split_request_corpus.CASES`, one call at a time. A later
version must send the same requests first, in the same order. A request after them may only
be a plain-text request (an optional piece such as an attribute or a script string), never a
changed request for visible text.

Regenerate only from a v0.2.1 checkout, with::

    uv run --no-sync python scripts/dump_split_requests.py
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import pytest
from ltbridge.core.prompt import PromptBuilder
from ltbridge.core.script_text import fix_scripts

from tests.unit.fake_engine import fake_translate
from tests.unit.split_request_corpus import CASES, recorded_chats

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "split_requests_v021.json.gz"


def _load() -> dict[str, Any]:
    if not FIXTURE.exists():
        return {"meta": {}, "chats": {}}
    with gzip.open(FIXTURE, "rt", encoding="utf-8") as fh:
        return json.load(fh)  # type: ignore[no-any-return]


_GOLDEN = _load()
_TEXT_SYSTEM = PromptBuilder().set_format("text").build("x").system

#: The cases whose one whole answer from the fake engine changes the code of two scripts with
#: equal start tags. By ruling 11 (proof D pairs scripts by proof) those scripts do not pair, so
#: the answer fails the tags check and the runner cuts the text, as for an answer that fails
#: proof C; v0.2.1 served that changed code. Only the recorded request is pinned for them.
_WHOLE_ANSWER_FAILS_PROOF_D = {"gen-15"}


def _is_plain_text_request(chat: str) -> bool:
    """The request carries the system message that ``PromptBuilder`` builds for ``text``."""
    return json.loads(chat)["messages"][0]["content"] == _TEXT_SYSTEM


def test_the_fixture_is_from_v0_2_1() -> None:
    assert _GOLDEN["meta"].get("version") == "0.2.1"
    assert _GOLDEN["meta"].get("cases") == len(CASES)


def test_every_case_has_a_recording() -> None:
    assert sorted(_GOLDEN["chats"]) == sorted(case_id for case_id, _ in CASES)


@pytest.mark.parametrize("case_id,q", CASES, ids=[c[0] for c in CASES])
async def test_visible_text_requests_are_the_requests_of_v0_2_1(case_id: str, q: str) -> None:
    """The recorded requests come first and unchanged; any later request is plain text.

    MUTATION: runner unit_cap gets split_expansion + 0.5 -> observed red (25 cases: every
    case that is cut into units).
    MUTATION: llm_client payload temperature 0.0 -> 0.1 -> observed red (29 cases: every
    case that sends a request).
    MUTATION: the plain-text clause starts at len(golden) - 1 -> observed red (29 cases: the
    last recorded request is an html request).
    MUTATION: fix_scripts pairs the leftovers of a key group by position -> observed red
    (gen-15).
    MUTATION: a None from fix_scripts serves done.text -> observed red (gen-15).
    """
    golden = _GOLDEN["chats"][case_id]
    chats = await recorded_chats(q)
    assert chats[: len(golden)] == golden
    if case_id in _WHOLE_ANSWER_FAILS_PROOF_D:
        assert len(golden) == 1 and len(chats) > 1
        assert fix_scripts(q, fake_translate(q), texts=False) is None
        return
    assert all(_is_plain_text_request(c) for c in chats[len(golden) :])
