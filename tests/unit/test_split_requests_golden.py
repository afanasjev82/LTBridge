"""Check 7 (a): for visible text, the runner sends the engine requests of v0.2.1.

``tests/fixtures/split_requests_v021.json.gz`` holds the chat requests that v0.2.1 sent for
each document of :data:`~tests.unit.split_request_corpus.CASES`, one call at a time. A later
version must send the same requests first, in the same order. A request after them may only
be a plain-text request (an optional piece such as an attribute or a script string), never a
changed request for visible text.

One difference is decided: since v0.7.0 the label before the text is ``Text:`` and not the name of
the source language. :func:`_with_text_label` makes this one change in the recorded requests, and
the output limit that the runner computes from the shorter prompt.

The fixture is the proof "equal to v0.2.1", so its content is pinned by the sha256 of its
decompressed bytes (ruling 24, CT-4), and ``scripts/dump_split_requests.py`` refuses to write
over it without ``--force`` and refuses a package version other than 0.2.1. Regenerate it only
from tag v0.2.1 plus the three files that the script names, with::

    uv run --no-sync python scripts/dump_split_requests.py --force
"""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
import math
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from ltbridge.core.prompt import PromptBuilder
from ltbridge.core.script_text import fix_scripts

from tests.unit.fake_engine import fake_translate, token_count
from tests.unit.split_request_corpus import CASES, recorded_chats

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "split_requests_v021.json.gz"
DUMP_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "dump_split_requests.py"
#: The sha256 of the decompressed JSON of the fixture (the ``.gz`` digest depends on zlib).
FIXTURE_JSON_SHA256 = "96f8bc97ee0f7837700e48a3655eedc68b5d2bfeede7e1318acc83aa6bc34720"


def _load() -> dict[str, Any]:
    if not FIXTURE.exists():
        return {"meta": {}, "chats": {}}
    with gzip.open(FIXTURE, "rt", encoding="utf-8") as fh:
        return json.load(fh)  # type: ignore[no-any-return]


def _output_limit(messages: list[dict[str, str]]) -> int:
    """The limit of a request in the recording: 3.5 tokens for each prompt token, at least 64,
    within the 8192 tokens of the fake engine."""
    count = token_count("".join(m["content"] for m in messages))
    return min(max(math.ceil(3.5 * count), 64), 8192 - count)


def _with_text_label(chat: str) -> str:
    """The recorded request with ``Text:`` in place of ``English:`` before the text."""
    payload = json.loads(chat)
    user = payload["messages"][1]
    limited = "max_tokens" in payload
    if limited:
        assert payload["max_tokens"] == _output_limit(payload["messages"])
    order, label, rest = user["content"].partition(" to Estonian.\n\nEnglish: ")
    assert order == "Translate the text below from English" and label
    user["content"] = f"{order} to Estonian.\n\nText: {rest}"
    if limited:
        payload["max_tokens"] = _output_limit(payload["messages"])
    return json.dumps(payload, sort_keys=True)


_GOLDEN = _load()
_GOLDEN["chats"] = {
    case_id: [_with_text_label(chat) for chat in chats]
    for case_id, chats in _GOLDEN["chats"].items()
}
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


def test_the_fixture_holds_the_recorded_bytes_of_v0_2_1() -> None:
    """CT-4, ruling 24: the decompressed fixture has the pinned sha256.

    MUTATION: one byte of the decompressed JSON changed before the digest -> observed red.
    """
    assert FIXTURE.exists(), f"the golden fixture is missing: {FIXTURE}"
    raw = gzip.decompress(FIXTURE.read_bytes())
    assert hashlib.sha256(raw).hexdigest() == FIXTURE_JSON_SHA256


def _dump_script(monkeypatch: pytest.MonkeyPatch, version: str) -> ModuleType:
    """``scripts/dump_split_requests.py`` as a module, with ``installed_version`` giving
    ``version`` and ``record`` failing the test: a guard must refuse before any recording."""
    spec = importlib.util.spec_from_file_location("dump_split_requests", DUMP_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "installed_version", lambda: version)

    async def no_record(version: str) -> dict[str, object]:
        raise AssertionError("the dump script recorded after a guard should have refused")

    monkeypatch.setattr(module, "record", no_record)
    return module


def test_the_dump_script_refuses_to_write_over_an_existing_file_without_force(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CT-4, ruling 24: an existing file and no ``--force`` give exit code 2; the file and its
    bytes stay. The default output path is guarded too.

    MUTATION: the exists guard removed -> observed red.
    """
    out = tmp_path / "golden.json.gz"
    out.write_bytes(b"recorded")
    dump = _dump_script(monkeypatch, "0.2.1")
    assert dump.main(["--out", str(out)]) == 2
    assert "exists" in capsys.readouterr().err
    monkeypatch.setattr(dump, "DEFAULT_OUT", out)
    assert dump.main([]) == 2
    assert "--force" in capsys.readouterr().err
    assert out.read_bytes() == b"recorded"


def test_the_dump_script_refuses_a_package_version_other_than_0_2_1(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CT-4, ruling 24: the installed version 0.3.0 gives exit code 2, also with ``--force``,
    and no file is written.

    MUTATION: the version guard removed -> observed red.
    """
    out = tmp_path / "golden.json.gz"
    dump = _dump_script(monkeypatch, "0.3.0")
    assert dump.main(["--out", str(out), "--force"]) == 2
    err = capsys.readouterr().err
    assert "0.3.0" in err and "0.2.1" in err
    assert not out.exists()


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
