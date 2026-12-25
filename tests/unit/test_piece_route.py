"""The optional field ``piece`` of ``POST /translate``.

``"piece": true`` says that ``q`` is one piece of a longer text that the client cut. The text
runs as one unit of a cut text, and the answer is served as the runner gives it: it is not
polished. Only the JSON value ``true`` counts, and only with the split on. Every case drives
``create_router`` as raw ASGI (``fake_engine.post_translate``), so the bytes compared are those
on the wire. Every text is synthetic.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from ltbridge.config import Config
from ltbridge.core import errors

from tests.unit.fake_engine import FakeEngine, Reply, fake_translate, post_translate

#: Past the grace: the 200 is on the wire before the engine fails.
_SLOW_S = 1.5
_ASK = [(b"x-translate-stats", b"1")]
#: The polish of a whole text breaks this answer: it ends with a character reference.
_HTML: dict[str, Any] = {"q": "He said go.", "source": "en", "target": "de", "format": "html"}
_HTML_ANSWER = "Er sagte &quot;go&quot;"
_HTML_POLISHED = "Er sagte &quot;go&quot."


def _config(**overrides: Any) -> Config:
    """The style of the source is on: a whole text is polished, and a piece must not be."""
    overrides.setdefault("copy_source_style", True)
    return Config(llm_url="http://e", llm_model="m", **overrides)


def _answers(content: str, **reply: Any) -> FakeEngine:
    """An engine that gives ``content`` for every unit."""
    return FakeEngine(reply=lambda unit, payload: Reply(content=content, **reply))


def _long_text() -> str:
    """Synthetic paragraphs that ``FakeEngine(max_model_len=2048)`` cannot take whole."""
    return "\n\n".join(
        " ".join(
            f"Lorem ipsum dolor sit amet number {p * 5 + s} consectetur adipiscing elit."
            for s in range(5)
        )
        for p in range(12)
    )


async def _post(
    engine: FakeEngine, payload: dict[str, Any], *, config: Config | None = None, **kwargs: Any
) -> tuple[int, bytes]:
    """The status and the joined body bytes of one request."""
    status, _streamed, chunks = await post_translate(config or _config(), engine, payload, **kwargs)
    return status, b"".join(chunks)


@pytest.mark.parametrize(
    "payload,answer,polished",
    [
        (_HTML, _HTML_ANSWER, _HTML_POLISHED),
        (
            {"q": "Hello world.", "source": "en", "target": "ru"},
            "privet mir",
            "Privet mir.",
        ),
    ],
    ids=["html_reference", "text_case_and_mark"],
)
async def test_piece_true_serves_the_unit_answer(
    payload: dict[str, Any], answer: str, polished: str
) -> None:
    """A piece gets the answer of the engine. The same request without the field gets the
    polished text of today: that is the damage the field prevents.

    MUTATION: ``polish=not piece`` dropped from ``_result_body`` -> observed red (both cases).
    """
    status, body = await _post(_answers(answer), {**payload, "piece": True})
    assert (status, body) == (200, b'{"translatedText":"%s"}' % answer.encode())

    status, body = await _post(_answers(answer), payload)
    assert status == 200
    assert json.loads(body) == {"translatedText": polished}


@pytest.mark.parametrize("text", ["short", "cut"])
@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"piece": False},
        {"piece": None},
        {"piece": "true"},
        {"piece": 1},
        {"piece": 0},
        {"piece": [True]},
        {"piece": {"a": True}},
    ],
    ids=["absent", "false", "null", "string", "one", "zero", "list", "object"],
)
async def test_other_values_change_nothing(text: str, extra: dict[str, Any]) -> None:
    """Every value but ``true`` gives the status, the bytes and the engine requests of a
    request without the field.

    MUTATION: ``piece = engine is not None and bool(body.get("piece"))`` -> observed red
    (string, one, list, object; short and cut).
    MUTATION: ``piece=piece`` dropped from ``make_job`` -> observed red (every cut case, at the
    last assertion).
    """

    def engine() -> FakeEngine:
        return _answers(_HTML_ANSWER) if text == "short" else FakeEngine(max_model_len=2048)

    payload = _HTML if text == "short" else {"q": _long_text(), "source": "en", "target": "ru"}
    plain = engine()
    expected = await _post(plain, payload)
    assert expected[0] == 200

    asked = engine()
    assert await _post(asked, {**payload, **extra}) == expected
    assert asked.chats == plain.chats

    # The comparison can see a difference: the value ``true`` changes the result.
    piece = engine()
    assert (await _post(piece, {**payload, "piece": True}), piece.chats) != (
        expected,
        plain.chats,
    )


def _urlencoded(fields: list[tuple[str, str]]) -> tuple[bytes, bytes]:
    body = "&".join(f"{name}={value.replace(' ', '+')}" for name, value in fields)
    return body.encode(), b"application/x-www-form-urlencoded"


def _multipart(fields: list[tuple[str, str]]) -> tuple[bytes, bytes]:
    parts = "".join(
        f'--XyZ\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
        for name, value in fields
    )
    return f"{parts}--XyZ--\r\n".encode(), b"multipart/form-data; boundary=XyZ"


@pytest.mark.parametrize("encode", [_urlencoded, _multipart], ids=["urlencoded", "multipart"])
async def test_forms_cannot_ask(encode: Any) -> None:
    """A form gives strings only, so ``piece=true`` in a form changes nothing.

    MUTATION: ``piece = engine is not None and bool(body.get("piece"))`` -> observed red
    (both forms).
    """
    fields = list(_HTML.items())

    async def send(form: list[tuple[str, str]]) -> tuple[tuple[int, bytes], list[dict[str, Any]]]:
        engine = _answers(_HTML_ANSWER)
        raw, content_type = encode(form)
        return await _post(engine, {}, raw_body=raw, content_type=content_type), engine.chats

    plain = await send(fields)
    (status, body), chats = plain
    assert status == 200
    assert json.loads(body) == {"translatedText": _HTML_POLISHED}
    assert len(chats) == 1
    assert await send([*fields, ("piece", "true")]) == plain


async def test_split_off_ignores_the_field() -> None:
    """With the split off the field is ignored: the bytes and the one engine request are those
    of a request without it.

    MUTATION: ``piece = body.get("piece") is True`` (no ``engine is not None``) -> observed red.
    """
    config = _config(split_enabled=False)
    plain, asked = _answers(_HTML_ANSWER), _answers(_HTML_ANSWER)
    expected = await _post(plain, _HTML, config=config)
    assert expected[0] == 200
    assert json.loads(expected[1]) == {"translatedText": _HTML_POLISHED}
    assert await _post(asked, {**_HTML, "piece": True}, config=config) == expected
    assert asked.chats == plain.chats
    assert len(asked.chats) == 1


async def test_identity_piece_is_not_polished() -> None:
    """The same source and target language: a piece comes back as it was sent.

    MUTATION: ``polish=not piece`` dropped from ``_result_body`` -> observed red.
    """
    payload = {"q": "abc. ", "source": "en", "target": "en"}
    engine = FakeEngine()
    assert await _post(engine, {**payload, "piece": True}) == (200, b'{"translatedText":"abc. "}')
    assert await _post(engine, payload) == (200, b'{"translatedText":"abc"}')
    # Without the style of the source a whole text is stripped, and a piece is not.
    plain = _config(copy_source_style=False)
    for extra, text in (({"piece": True}, b"abc. "), ({}, b"abc.")):
        answer = await _post(engine, {**payload, **extra}, config=plain)
        assert answer == (200, b'{"translatedText":"%s"}' % text)
    assert engine.chats == []


async def test_marked_piece_keeps_the_body_form() -> None:
    """The engine always answers an empty text: the body is marked as today and holds ``q``.

    MUTATION: ``polish=not piece`` dropped from ``_result_body`` -> observed red.
    """
    q = "abc def. "
    payload = {"q": q, "source": "en", "target": "ru", "piece": True}
    status, body = await _post(_answers(""), payload)
    assert status == 200
    answer = json.loads(body)
    assert list(answer) == ["fallback", "translatedText", "untranslatedChars"]
    assert answer["translatedText"] == q
    assert answer["fallback"] == "incomplete"


@pytest.mark.parametrize(
    "fmt,parts",
    [
        ("text", ["Good first text.\n\n", "Bad second text.", "\n\nGood last text."]),
        ("html", ["<p>Good first text.</p><p>", "Bad second text.", "</p> 5 <"]),
    ],
    ids=["text", "html_open_end"],
)
async def test_partly_filled_piece_is_a_mix(fmt: str, parts: list[str]) -> None:
    """One paragraph always fails: the marked body holds its source text between translated
    text. So a client must not read the source of a marked piece from ``translatedText``
    (``docs/bridge-api.md``, "How a client joins the pieces").

    MUTATION: the ``filled_units`` branch of ``execute`` returns ``q`` -> observed red (both
    cases).
    """

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content="") if "Bad" in unit else Reply()

    before, bad, after = parts
    payload = {"q": "".join(parts), "source": "en", "target": "ru", "format": fmt, "piece": True}
    status, body = await _post(FakeEngine(reply=reply), payload)
    assert status == 200
    assert json.loads(body) == {
        "fallback": "incomplete",
        "translatedText": fake_translate(before) + bad + fake_translate(after),
        "untranslatedChars": len(bad),
    }


@pytest.mark.parametrize("hook_raises", [False, True], ids=["hook", "hook_raises"])
async def test_fallback_echo_of_a_piece_is_not_polished(
    hook_raises: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The engine fails after the grace: the streamed echo holds ``q`` with its last space and
    mark. The body that is served when the fallback hook raises holds the same text.

    MUTATION: ``polish=not piece`` dropped from ``_result_body`` -> observed red (both cases).
    """
    if hook_raises:

        def broken(exc: BaseException) -> str:
            raise RuntimeError("hook bug")

        monkeypatch.setattr(errors, "fallback_reason", broken)
    q = "abc. "
    engine = FakeEngine(reply=lambda unit, payload: Reply(status=502, delay_s=_SLOW_S))
    status, streamed, chunks = await post_translate(
        _config(), engine, {"q": q, "source": "en", "target": "ru", "piece": True}
    )
    assert status == 200 and streamed
    assert json.loads(b"".join(chunks)) == {
        "fallback": "llm_error",
        "translatedText": q,
        "untranslatedChars": len(q),
    }


async def test_stats_headers_of_a_piece() -> None:
    """A piece that asks for statistics gets the header names of a normal asked request, each
    one time.
    """

    async def names(payload: dict[str, Any]) -> list[str]:
        lines: list[tuple[str, str]] = []
        status, _body = await _post(
            _answers(_HTML_ANSWER, completion_tokens=7), payload, headers=_ASK, header_lines=lines
        )
        assert status == 200
        return [name for name, _value in lines]

    piece = await names({**_HTML, "piece": True})
    assert piece == await names(_HTML)
    assert len(piece) == len(set(piece))
    assert {
        "x-translate-stats",
        "x-translate-time-ms",
        "x-translate-model",
        "x-translate-calls",
        "x-translate-tokens-in",
        "x-translate-tokens-out",
    } <= set(piece)
