"""``POST /translate_plan``: the plan of a long text, and the translation of its pieces.

The route checks a request as ``/translate`` does, with one difference: the length limit is
``plan_char_limit``. The round trips cut the text with the offsets of the plan, send each piece
to ``/translate`` with ``"piece": true`` and join the answers, as a page does. Every case drives
``create_router`` as raw ASGI, so the bytes compared are those on the wire. Every text is
synthetic.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from litestar import Litestar
from litestar.testing import TestClient
from ltbridge.config import Config
from ltbridge.core.html_tree import ends_open
from ltbridge.pipeline.plan import Plan, build_plan
from ltbridge.server import routes
from ltbridge.server.plan_queue import MAX_WAITING_PLANS
from ltbridge.server.streaming import run_while_connected

from tests.unit.fake_engine import FakeEngine, Reply, post_app, translate_app

_EMOJI = chr(0x1F600)
_E_ACUTE = "e" + chr(0x301)
_FORM = b"application/x-www-form-urlencoded"
_BAD_UNICODE = b'{"error":"Invalid request: q is not well-formed Unicode"}'
_KEYS = [
    "bytes",
    "chars",
    "keptAttributeTexts",
    "keptScriptTexts",
    "mode",
    "offsetUnit",
    "pieceChars",
    "pieces",
    "requestBytes",
]


def _config(**overrides: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **overrides)


def _app(config: Config, engine: FakeEngine | None = None) -> Litestar:
    return translate_app(config, engine or FakeEngine())[0]


def _unit_engine(answer: Callable[[str], str], *, max_model_len: int | None = 2048) -> FakeEngine:
    """An engine that answers each unit with ``answer(unit)``."""
    return FakeEngine(
        reply=lambda unit, payload: Reply(content=answer(unit)), max_model_len=max_model_len
    )


async def _post(
    app: Litestar, path: str, payload: dict[str, Any], **kwargs: Any
) -> tuple[int, bytes]:
    status, _streamed, chunks = await post_app(app, payload, path=path, **kwargs)
    return status, b"".join(chunks)


async def _plan(app: Litestar, payload: dict[str, Any]) -> dict[str, Any]:
    status, body = await _post(app, "/translate_plan", payload)
    assert status == 200, body
    plan: dict[str, Any] = json.loads(body)
    return plan


def _slice16(q: str, piece: dict[str, Any]) -> str:
    """The text of ``piece``, cut as JavaScript cuts it."""
    raw = q.encode("utf-16-le")
    return raw[2 * piece["o"] : 2 * (piece["o"] + piece["n"])].decode("utf-16-le")


async def run_pieces(
    config: Config,
    engine: FakeEngine,
    q: str,
    fmt: str,
    plan: dict[str, Any],
    *,
    source: str = "en",
) -> tuple[list[tuple[str, dict[str, Any]]], str]:
    """Send each piece with ``t`` and no ``x`` to ``/translate`` and copy the other pieces.

    Returns the sent pieces with their answers, and the joined text.
    """
    app = _app(config, engine)
    answers: list[tuple[str, dict[str, Any]]] = []
    joined: list[str] = []
    for piece in plan["pieces"]:
        text = _slice16(q, piece)
        if not piece["t"] or piece.get("x"):
            joined.append(text)
            continue
        payload = {"q": text, "source": source, "target": "ru", "format": fmt, "piece": True}
        status, body = await _post(app, "/translate", payload)
        assert status == 200, body
        answer = json.loads(body)
        answers.append((text, answer))
        joined.append(answer["translatedText"])
    return answers, "".join(joined)


def _text_document() -> str:
    """Paragraphs with emoji, combining marks, CRLF and character references."""
    paragraphs = [
        " ".join(
            f"Sentence {p * 4 + s} of the caf{_E_ACUTE} {_EMOJI} list &amp; panel is short."
            for s in range(4)
        )
        for p in range(30)
    ]
    return "\r\n" + "\r\n\r\n".join(paragraphs) + "\r\n"


def _html_document() -> str:
    """The same with tags, a script and a comment."""
    paragraphs = [
        "<p class='c'>"
        + " ".join(
            f"Sentence {p * 4 + s} of the <b>caf{_E_ACUTE}</b> {_EMOJI} list &amp; panel is short."
            for s in range(4)
        )
        + "</p>"
        for p in range(30)
    ]
    script = f"<script>var a = '{_EMOJI} text < more';</script>"
    comment = f"<!-- a note {_EMOJI} with <b> -->"
    half = len(paragraphs) // 2
    return (
        "<div>\r\n"
        + "\r\n".join([*paragraphs[:half], script, comment, *paragraphs[half:]])
        + "\r\n</div>\r\n"
    )


# ---------------------------------------------------------------------------
# The answer and the checks
# ---------------------------------------------------------------------------


async def test_answer_shape() -> None:
    q = _text_document()
    config = _config(char_limit=1234)
    app = _app(config, FakeEngine(max_model_len=2048))
    payload = {"q": q, "source": "en", "target": "ru"}
    headers: dict[str, str] = {}
    status, body = await _post(app, "/translate_plan", payload, response_headers=headers)
    assert status == 200
    assert headers["content-type"] == "application/json"
    plan = json.loads(body)
    assert list(plan) == _KEYS
    assert plan["offsetUnit"] == "utf16"
    assert plan["requestBytes"] == 1234
    assert plan["bytes"] == len(q.encode())
    assert plan["chars"] == len(q)
    assert plan["mode"] == "tokens"
    assert plan["keptAttributeTexts"] == plan["keptScriptTexts"] == 0
    assert len(plan["pieces"]) > 2
    assert all(list(piece) == ["o", "n", "t"] for piece in plan["pieces"])
    assert "".join(_slice16(q, piece) for piece in plan["pieces"]) == q

    auto = await _plan(app, {**payload, "source": "auto"})
    assert list(auto) == [*_KEYS[:2], "detectedLanguage", *_KEYS[2:]]
    assert list(auto["detectedLanguage"]) == ["confidence", "language"]
    assert auto["detectedLanguage"]["language"] == "en"


async def test_a_piece_that_is_too_long_has_the_mark() -> None:
    app = _app(_config(char_limit=100))
    plan = await _plan(app, {"q": "w" * 300 + " " + "a b.", "source": "en", "target": "ru"})
    marked = [piece for piece in plan["pieces"] if "x" in piece]
    assert marked
    assert all(list(piece) == ["o", "n", "t", "x"] and piece["x"] is True for piece in marked)


async def test_kept_texts_are_counted() -> None:
    q = "<div title='Alpha text'>" + "<p>One short sentence here.</p>" * 200 + "</div>"
    app = _app(_config(), FakeEngine(max_model_len=2048))
    plan = await _plan(app, {"q": q, "source": "en", "target": "ru", "format": "html"})
    assert plan["keptAttributeTexts"] == 1


_OK: dict[str, Any] = {"q": "Hello world.", "source": "en", "target": "ru"}


def _without(key: str) -> dict[str, Any]:
    return {name: value for name, value in _OK.items() if name != key}


def _multipart(fields: dict[str, str]) -> dict[str, Any]:
    parts = "".join(
        f'--XyZ\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
        for name, value in fields.items()
    )
    return {
        "raw_body": f"{parts}--XyZ--\r\n".encode(),
        "content_type": b"multipart/form-data; boundary=XyZ",
    }


_ERRORS: dict[str, tuple[dict[str, Any], dict[str, Any], int]] = {
    "no_q": (_without("q"), {}, 400),
    "blank_source": ({**_OK, "source": "  "}, {}, 400),
    "no_target": (_without("target"), {}, 400),
    "bad_key_and_no_q": ({**_without("q"), "api_key": "bad"}, {}, 400),
    "bad_key_and_too_long": ({**_OK, "q": "a" * 101, "api_key": "bad"}, {}, 403),
    "too_long": ({**_OK, "q": "a" * 101, "api_key": "k"}, {}, 400),
    "too_long_and_bad_format": (
        {**_OK, "q": "a" * 101, "format": "xml", "api_key": "k"},
        {},
        400,
    ),
    "bad_format": ({**_OK, "format": "xml", "api_key": "k"}, {}, 400),
    "bad_format_and_source": ({**_OK, "format": "xml", "source": "xx", "api_key": "k"}, {}, 400),
    "bad_source": ({**_OK, "source": "xx", "api_key": "k"}, {}, 400),
    "bad_source_and_target": ({**_OK, "source": "xx", "target": "yy", "api_key": "k"}, {}, 400),
    "bad_target": ({**_OK, "target": "xx", "api_key": "k"}, {}, 400),
    "q_is_a_number": ({**_OK, "q": 123}, {}, 400),
    "json_syntax": ({}, {"raw_body": b'{"q":"a",}'}, 400),
    "a_list": ({}, {"raw_body": b"[1]"}, 400),
    "content_type": (_OK, {"content_type": b"text/plain"}, 400),
    "form_alternatives": (
        {},
        {"raw_body": b"q=a&source=en&target=ru&alternatives=lots", "content_type": _FORM},
        400,
    ),
    "multipart_alternatives": (
        {},
        _multipart({"q": "a", "source": "en", "target": "ru", "alternatives": "lots"}),
        400,
    ),
    "not_utf8": ({}, {"raw_body": b'{"q":"\xff","source":"en","target":"ru"}'}, 400),
}


@pytest.mark.parametrize("case", list(_ERRORS))
async def test_error_bytes_equal_those_of_translate(case: str) -> None:
    """The same request gets the same status, content type and bytes from both routes.

    MUTATION: the language checks before the format check -> observed red (bad_format_and_source).
    """
    payload, extra, expected = _ERRORS[case]
    app = _app(_config(char_limit=100, plan_char_limit=100, api_key="k"))
    seen = []
    for path in ("/translate", "/translate_plan"):
        headers: dict[str, str] = {}
        status, body = await _post(app, path, payload, response_headers=headers, **extra)
        seen.append((status, body, headers))
    assert seen[1] == seen[0]
    assert seen[0][0] == expected


async def test_limit_is_plan_char_limit() -> None:
    """``char_limit`` does not stop a plan; ``plan_char_limit`` does, and 0 means no limit.

    MUTATION: ``limit=config.char_limit`` in the plan handler -> observed red.
    """
    app = _app(_config(char_limit=100, plan_char_limit=1000))
    assert (await _plan(app, {**_OK, "q": "a" * 500}))["requestBytes"] == 100
    assert await _post(app, "/translate_plan", {**_OK, "q": "a" * 1001}) == (
        400,
        b'{"error":"Invalid request: request (1001) exceeds text limit (1000)"}',
    )
    # The length is counted in bytes.
    status, _body = await _post(app, "/translate_plan", {**_OK, "q": "д" * 501})
    assert status == 400

    app = _app(_config(plan_char_limit=0))
    assert (await _plan(app, {**_OK, "q": "word " * 40_000}))["bytes"] == 200_000


async def test_key() -> None:
    app = _app(_config(api_key="k"))
    assert await _post(app, "/translate_plan", _OK) == (403, b'{"error":"Invalid API key"}')
    assert (await _plan(app, {**_OK, "api_key": "k"}))["chars"] == 12


async def test_lone_surrogate_is_400_here_only() -> None:
    """A lone surrogate has no UTF-8 length. This route refuses it; ``/translate`` stays as it is.

    MUTATION: ``strict_unicode=True`` dropped in the plan handler -> observed red.
    """
    raw = b'{"q":"a\\ud83db","source":"en","target":"ru"}'
    app = _app(_config())
    assert await _post(app, "/translate_plan", {}, raw_body=raw) == (400, _BAD_UNICODE)
    # The key check comes first.
    status, _body = await _post(_app(_config(api_key="k")), "/translate_plan", {}, raw_body=raw)
    assert status == 403
    # An escaped surrogate pair is one good character.
    pair = raw.replace(b"\\ud83d", b"\\ud83d\\ude00")
    status, body = await _post(app, "/translate_plan", {}, raw_body=pair)
    assert (status, json.loads(body)["chars"]) == (200, 3)

    with pytest.raises(UnicodeEncodeError):
        routes._check_params(json.loads(raw), _config(), ["q", "source", "target"])


def test_check_params_defaults_keep_char_limit() -> None:
    """With the defaults ``char_limit`` applies, and 0 there refuses every text, as before.

    MUTATION: ``if max_bytes and q_bytes > max_bytes`` -> observed red.
    """
    refused = routes._check_params({"q": "ab"}, _config(char_limit=0), ["q"])
    assert refused is not None
    assert refused.content == {"error": "Invalid request: request (2) exceeds text limit (0)"}
    assert routes._check_params({"q": "ab"}, _config(char_limit=2), ["q"]) is None
    assert routes._check_params({"q": "ab"}, _config(char_limit=1), ["q"], limit=0) is None


def test_split_off_is_501() -> None:
    """The bytes of ``/suggest``, before the body is read.

    MUTATION: the body is parsed before the 501 -> observed red.
    """
    app = _app(_config(split_enabled=False, api_key="k"))
    with TestClient(app=app) as client:
        suggest = client.post("/suggest")
        assert suggest.status_code == 501
        for kwargs in ({}, {"json": _OK}, {"content": b"{"}):
            r = client.post("/translate_plan", **kwargs)  # type: ignore[arg-type]
            assert (r.status_code, r.content) == (501, suggest.content)
            assert r.headers["content-type"] == suggest.headers["content-type"]


async def test_engine_down() -> None:
    engine = FakeEngine(max_model_len=None, models="error", tokenize="error")
    q = _text_document()
    plan = await _plan(_app(_config(), engine), {**_OK, "q": q})
    assert plan["mode"] == "fixed"
    sent = [_slice16(q, piece) for piece in plan["pieces"] if piece["t"]]
    assert len(sent) > 1
    assert all(len(text) <= 2000 for text in sent)


async def test_tokenize_missing() -> None:
    engine = FakeEngine(max_model_len=2048, tokenize="404")
    plan = await _plan(_app(_config(), engine), {**_OK, "q": _text_document()})
    assert plan["mode"] == "bytes"


# ---------------------------------------------------------------------------
# Round trips: plan, pieces, join
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", ["text", "html"])
async def test_round_trip_echo(fmt: str) -> None:
    """An engine that returns its input: the joined text is the source text, byte for byte."""
    q = _text_document() if fmt == "text" else _html_document()
    config = _config(char_limit=5000)
    engine = _unit_engine(lambda unit: unit)
    plan = await _plan(_app(config, engine), {**_OK, "q": q, "format": fmt})
    answers, joined = await run_pieces(config, engine, q, fmt, plan)
    assert len(answers) > 2
    assert joined == q
    assert all("fallback" not in answer for _text, answer in answers)


_KEPT = re.compile(r"(<[^>]*>|&#?\w+;)")


def shifty(unit: str) -> str:
    """Change the edges of ``unit`` outside its tags and character references: the case of the
    first letter, the last full stop, and each straight quote."""
    parts = _KEPT.split(unit)
    for i in range(0, len(parts), 2):
        parts[i] = parts[i].replace('"', "”")
    for i in range(0, len(parts), 2):
        letter = next((at for at, ch in enumerate(parts[i]) if ch.isalpha()), None)
        if letter is not None:
            parts[i] = parts[i][:letter] + parts[i][letter].swapcase() + parts[i][letter + 1 :]
            break
    last = max((i for i in range(0, len(parts), 2) if parts[i].strip()), default=0)
    if last == len(parts) - 1 and parts[last].endswith("."):
        parts[last] = parts[last][:-1]
    elif len(parts) == 1 or parts[-2].startswith("&"):
        parts[-1] += "."
    return "".join(parts)


@pytest.mark.parametrize("fmt", ["text", "html"])
async def test_round_trip_engine_that_changes_edges(fmt: str) -> None:
    """The answer of each piece is the answer of the engine, also at its edges. The polish of a
    whole text would break a last ``&quot;`` (``&quot.``).
    """
    sentences = [
        f'He said "go" number {n} &amp; it&#39;s fine, then &quot;stop the list&quot;'
        for n in range(120)
    ]
    q = "\n\n".join(sentences) if fmt == "text" else "<br>".join(sentences)
    config = _config()
    engine = _unit_engine(shifty)
    plan = await _plan(_app(config, engine), {**_OK, "q": q, "format": fmt})
    answers, joined = await run_pieces(config, engine, q, fmt, plan)
    assert len(answers) > 2
    assert any(text.endswith("&quot;") for text, _answer in answers)
    for text, answer in answers:
        assert "fallback" not in answer
        assert answer["translatedText"] == shifty(text).strip()
        assert answer["translatedText"] != text
    for reference in ("&quot;", "&amp;", "&#39;"):
        assert joined.count(reference) == q.count(reference) > 0


@pytest.mark.parametrize("fmt", ["text", "html"])
async def test_no_outer_whitespace_in_a_piece_or_its_answer(fmt: str) -> None:
    """A page joins the answers as they are, so the whitespace between them is that of the copies.

    MUTATION: ``render_answer`` without ``strip`` -> observed red.
    """
    q = _text_document() if fmt == "text" else _html_document()
    config = _config(char_limit=1000)
    engine = _unit_engine(lambda unit: f" \n{unit}\n ")
    plan = await _plan(_app(config, engine), {**_OK, "q": q, "format": fmt})
    answers, joined = await run_pieces(config, engine, q, fmt, plan)
    assert len(answers) > 2
    for text, answer in answers:
        assert text == text.strip()
        assert answer["translatedText"] == text
    assert joined == q


async def test_html_answer_that_ends_open_is_repaired_or_marked() -> None:
    """An answer that ends with ``<`` could make a tag with the text of the next piece."""
    q = _html_document()
    config = _config()
    engine = _unit_engine(lambda unit: unit + " 5 <")
    plan = await _plan(_app(config, engine), {**_OK, "q": q, "format": "html"})
    answers, _joined = await run_pieces(config, engine, q, "html", plan)
    assert len(answers) > 2
    for _text, answer in answers:
        assert "fallback" in answer or not ends_open(answer["translatedText"])


async def test_html_text_node_longer_than_one_piece() -> None:
    """A piece of a long text node holds no tag. An engine that joins its lines costs more
    calls, because the lines are counted, but the piece is complete and has no mark."""
    q = (
        "<div>"
        + "\n".join(
            f"Sentence {n} opens the panel and shows the list of the rows." for n in range(60)
        )
        + "</div>"
    )
    config = _config()
    engine = _unit_engine(lambda unit: unit.replace("\n", " "))
    plan = await _plan(_app(config, engine), {**_OK, "q": q, "format": "html"})
    answers, _joined = await run_pieces(config, engine, q, "html", plan)
    assert len(answers) > 1
    assert any("\n" in text and "<" not in text for text, _answer in answers)
    assert all("fallback" not in answer for _text, answer in answers)


# ---------------------------------------------------------------------------
# Log and thread
# ---------------------------------------------------------------------------


async def test_no_text_in_the_log(caplog: pytest.LogCaptureFixture) -> None:
    """MUTATION: ``q[:20]`` as an argument of the log line -> observed red."""
    caplog.set_level(logging.DEBUG)
    q = "zebrafinch " * 2000
    plan = await _plan(_app(_config(), FakeEngine(max_model_len=2048)), {**_OK, "q": q})
    messages = [record.getMessage() for record in caplog.records]
    assert not any("zebrafinch" in message for message in messages)
    lines = [r.getMessage() for r in caplog.records if r.name == "ltbridge.plan"]
    assert len(lines) == 1
    sent = sum(piece["t"] for piece in plan["pieces"])
    start = (
        f"translate plan (chars=22000 bytes=22000 pieces={len(plan['pieces'])} sent={sent} "
        "too_long=0 mode=tokens seconds="
    )
    assert lines[0].startswith(start)


async def test_log_counts_only_the_pieces_that_a_client_sends(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A piece that is too long has ``t`` and ``x``. A client does not send it.

    MUTATION: ``sum(piece.t for piece in plan.pieces)`` in the log call -> observed red.
    """
    caplog.set_level(logging.INFO)
    q = "w" * 400 + " a b."
    plan = await _plan(_app(_config(char_limit=100)), {**_OK, "q": q})
    too_long = sum("x" in piece for piece in plan["pieces"])
    sent = sum(piece["t"] and "x" not in piece for piece in plan["pieces"])
    assert too_long > 0
    assert sent > 0
    lines = [r.getMessage() for r in caplog.records if r.name == "ltbridge.plan"]
    assert len(lines) == 1
    assert f" sent={sent} too_long={too_long} " in lines[0]


def _spy(monkeypatch: pytest.MonkeyPatch, *, hold_s: float = 0.0) -> list[tuple[str, float, float]]:
    """Record the thread name, the start and the end of each ``build_plan`` of the route."""
    runs: list[tuple[str, float, float]] = []

    def spy(*args: Any, **kwargs: Any) -> Plan:
        start = time.monotonic()
        time.sleep(hold_s)
        plan = build_plan(*args, **kwargs)
        runs.append((threading.current_thread().name, start, time.monotonic()))
        return plan

    monkeypatch.setattr(routes, "build_plan", spy)
    return runs


async def test_plan_runs_in_the_plan_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    """MUTATION: ``build_plan`` called on the event loop -> observed red."""
    runs = _spy(monkeypatch)
    await _plan(_app(_config()), _OK)
    assert len(runs) == 1
    assert runs[0][0].startswith("ltbridge-plan")


def _long(chars: int) -> str:
    sentence = "Sentence opens the panel and shows the list of the rows.\n"
    return (sentence * (chars // len(sentence) + 1))[:chars]


async def test_translate_is_not_delayed_by_a_running_plan() -> None:
    """The event loop stays free while a plan of 4,000,000 characters runs.

    MUTATION: ``build_plan`` called on the event loop -> observed red.
    """
    app = _app(_config(plan_char_limit=0), FakeEngine(max_model_len=2048))
    raw = json.dumps({**_OK, "q": _long(4_000_000)}).encode()
    gaps: list[float] = []

    async def ticker() -> None:
        last = time.monotonic()
        while True:
            await asyncio.sleep(0.01)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    ticks = asyncio.create_task(ticker())
    plan = asyncio.create_task(_post(app, "/translate_plan", {}, raw_body=raw))
    await asyncio.sleep(0.05)
    status, _body = await _post(app, "/translate", _OK)
    assert status == 200
    assert not plan.done()
    status, _body = await plan
    ticks.cancel()
    assert status == 200
    assert max(gaps) < 0.5


async def test_two_plans_do_not_overlap(monkeypatch: pytest.MonkeyPatch) -> None:
    """One plan at a time, and the thread serves the next request after them.

    MUTATION: ``max_workers=2`` -> observed red.
    """
    runs = _spy(monkeypatch, hold_s=0.05)
    app = _app(_config(), FakeEngine(max_model_len=2048))
    payload = {**_OK, "q": _long(500_000)}
    await asyncio.gather(_plan(app, payload), _plan(app, payload))
    assert len(runs) == 2
    first, second = sorted(runs, key=lambda run: run[1])
    assert first[2] <= second[1]
    await _plan(app, _OK)
    assert len(runs) == 3


# ---------------------------------------------------------------------------
# The queue of the plans: a limit, and no plan for a client that left
# ---------------------------------------------------------------------------


class _Gate:
    """``build_plan`` of the route, held until :meth:`open`. ``started`` counts the plans."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.started = 0
        self.running = 0
        self.max_running = 0
        self._open = threading.Event()
        monkeypatch.setattr(routes, "build_plan", self._build)

    def _build(self, *args: Any, **kwargs: Any) -> Plan:
        self.started += 1
        self.running += 1
        self.max_running = max(self.max_running, self.running)
        try:
            assert self._open.wait(30)
            return build_plan(*args, **kwargs)
        finally:
            self.running -= 1

    def open(self) -> None:
        self._open.set()

    async def until_started(self, count: int) -> None:
        async with asyncio.timeout(10):
            while self.started < count:
                await asyncio.sleep(0.005)


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Gate]:
    """The gate opens at the end, so a test that fails leaves no plan in the thread."""
    held = _Gate(monkeypatch)
    yield held
    held.open()


async def _hold_one_plan(app: Litestar, gate: _Gate) -> asyncio.Task[dict[str, Any]]:
    """A request whose plan runs in the thread until the gate opens."""
    running = asyncio.create_task(_plan(app, _OK))
    await gate.until_started(1)
    return running


async def test_too_many_waiting_plans_get_429(gate: _Gate) -> None:
    """One plan runs and eight wait. The next request is refused at once, with a time to wait.

    MUTATIONS, each one observed red: no limit in ``take_place``; a place that is not given
    back when its plan starts.
    """
    app = _app(_config())
    running = await _hold_one_plan(app, gate)
    waiting = [asyncio.create_task(_plan(app, _OK)) for _ in range(MAX_WAITING_PLANS)]
    await asyncio.sleep(0.05)
    headers: dict[str, str] = {}
    status, body = await asyncio.wait_for(
        _post(app, "/translate_plan", _OK, response_headers=headers), 10
    )
    assert (status, body) == (429, b'{"error":"Too many plans are waiting. Try again later."}')
    assert headers["retry-after"] == "2"
    assert headers["content-type"] == "application/json"
    # A bad request gets its own error, and `/translate` has no such limit.
    assert (await _post(app, "/translate_plan", {**_OK, "target": "xx"}))[0] == 400
    assert (await _post(app, "/translate", _OK))[0] == 200
    gate.open()
    plans = await asyncio.gather(running, *waiting)
    assert [plan["chars"] for plan in plans] == [12] * (1 + MAX_WAITING_PLANS)
    assert gate.max_running == 1
    again = await asyncio.gather(*(_plan(app, _OK) for _ in range(MAX_WAITING_PLANS)))
    assert len(again) == MAX_WAITING_PLANS


async def test_plan_of_a_client_that_left_is_not_made(gate: _Gate) -> None:
    """The waiting requests of clients that left give their places back and make no plan.

    MUTATION: ``make_plan`` awaited without ``run_while_connected`` -> observed red.
    """
    app = _app(_config())
    running = await _hold_one_plan(app, gate)
    left = [
        _post(app, "/translate_plan", _OK, disconnect_after_s=0.05)
        for _ in range(MAX_WAITING_PLANS)
    ]
    async with asyncio.timeout(10):
        results = await asyncio.gather(*left)
    assert {status for status, _body in results} == {499}
    live = asyncio.create_task(_plan(app, _OK))
    await asyncio.sleep(0.05)
    assert not live.done()
    gate.open()
    assert (await running)["chars"] == (await live)["chars"] == 12
    assert gate.started == 2


async def test_client_that_left_during_the_count_gives_its_place_back() -> None:
    """The engine does not answer the token count."""
    engine = FakeEngine(max_model_len=2048, tokenize="hang")
    app = _app(_config(), engine)
    payload = {**_OK, "q": _text_document()}
    for _round in range(2):
        left = [
            _post(app, "/translate_plan", payload, disconnect_after_s=0.05)
            for _ in range(MAX_WAITING_PLANS)
        ]
        async with asyncio.timeout(10):
            results = await asyncio.gather(*left)
        assert {status for status, _body in results} == {499}
    assert engine.tokenize_in_flight == 0
    assert (await _plan(app, _OK))["chars"] == 12


async def test_running_plan_of_a_client_that_left_keeps_the_thread(gate: _Gate) -> None:
    """A plan that runs cannot be stopped. The next one waits for its end outside the thread
    pool, so a client that leaves in that time still costs nothing.

    MUTATION: the turn given back when the request ends, not when the thread ends -> observed
    red.
    """
    app = _app(_config())
    assert (await _post(app, "/translate_plan", _OK, disconnect_after_s=0.05))[0] == 499
    assert gate.started == 1
    assert (await _post(app, "/translate_plan", _OK, disconnect_after_s=0.05))[0] == 499
    live = [asyncio.create_task(_plan(app, _OK)) for _ in range(MAX_WAITING_PLANS)]
    await asyncio.sleep(0.05)
    async with asyncio.timeout(10):
        assert (await _post(app, "/translate_plan", _OK))[0] == 429
    gate.open()
    await asyncio.gather(*live)
    assert gate.started == 1 + MAX_WAITING_PLANS
    assert gate.max_running == 1


async def test_plan_that_raises_gives_the_thread_back(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: Any, **kwargs: Any) -> Plan:
        raise ValueError("no plan")

    app = _app(_config())
    with monkeypatch.context() as patch:
        patch.setattr(routes, "build_plan", broken)
        for _ in range(MAX_WAITING_PLANS + 2):
            status, _body = await _post(app, "/translate_plan", _OK)
            assert status == 500
    async with asyncio.timeout(10):
        assert (await _plan(app, _OK))["chars"] == 12


def test_waiting_plans_do_not_start_when_the_loop_stops(gate: _Gate) -> None:
    """At the stop of the process Python waits for the jobs of each thread pool. Only the plan
    that runs is there; the waiting ones are on the event loop and end with it.

    MUTATION: each plan handed to the pool at once -> observed red.
    """
    app = _app(_config())
    loop = asyncio.new_event_loop()
    try:
        tasks = [loop.create_task(_plan(app, _OK)) for _ in range(4)]
        loop.run_until_complete(gate.until_started(1))
        loop.run_until_complete(asyncio.sleep(0.05))
        gate.open()  # the loop does not run any more
        time.sleep(0.3)
        assert gate.started == 1
        for task in tasks:
            task.cancel()
        loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
    finally:
        loop.close()


async def test_receive_that_raises_counts_as_a_client_that_left(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cancelled = asyncio.Event()

    async def work() -> int:
        try:
            await asyncio.sleep(30)
        finally:
            cancelled.set()
        return 1

    async def receive() -> Any:
        raise OSError("the text of a message")

    async with asyncio.timeout(10):
        assert await run_while_connected(work(), receive) is None
    assert cancelled.is_set()
    lines = [r.getMessage() for r in caplog.records if r.name == "ltbridge.server.streaming"]
    assert lines == ["wait for the client: receive() raised (error=OSError); cancelling the work"]
