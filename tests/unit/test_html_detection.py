"""The language detection of an ``html`` text reads the visible text, not the markup.

``/translate`` and ``/translate_plan`` share :func:`~ltbridge.pipeline.plan.detect_html`. The
detection of a ``text`` request and ``POST /detect`` (it has no format) do not change. Every
text is synthetic.
"""

from __future__ import annotations

import json
import threading
from typing import Any

import pytest
from ltbridge.config import Config
from ltbridge.core.html_tree import strip_markup
from ltbridge.core.languages import detect_language
from ltbridge.pipeline import plan as plan_module
from ltbridge.pipeline.plan import DETECT_CHARS, detect_html

from tests.unit.fake_engine import FakeEngine, post_translate

_TITLE = "Белый чайник на кухню"
_STYLED = (
    '<p style="margin: 0; text-align: center"><span style="color: #333333">'
    f"<strong>{_TITLE}</strong></span></p>"
)
_RULE = ".a-row{display:flex;color:red;margin:0 auto}\n"


def _style_first(chars: int) -> str:
    """At least ``chars`` characters of a style sheet, then the title."""
    return f"<style>{_RULE * (chars // len(_RULE) + 1)}</style><p>{_TITLE}</p>"


def _config(**overrides: Any) -> Config:
    return Config(llm_url="http://e", llm_model="m", **overrides)


def test_the_markup_does_not_count() -> None:
    """MUTATION: detect_html reads ``q`` -> observed red."""
    assert detect_language(_STYLED).language.code != "ru"
    assert detect_html(_STYLED) == detect_language(_TITLE)
    assert detect_html(_STYLED).language.code == "ru"


@pytest.mark.parametrize("chars", [6_000, DETECT_CHARS + 1])
def test_the_markup_goes_before_the_cut(chars: int) -> None:
    """A long style sheet at the start does not use up the characters that are read.

    MUTATION: strip_markup(q[:DETECT_CHARS]) -> observed red (the longer row)."""
    q = _style_first(chars)
    assert detect_language(q[:DETECT_CHARS]).language.code != "ru"
    assert detect_html(q).language.code == "ru"


def test_at_most_the_first_characters_of_the_visible_text_are_read() -> None:
    """MUTATION: no cut after strip_markup -> observed red."""
    english = ("The small tool opens the settings panel. " * 2500)[:DETECT_CHARS]
    russian = "Маленькая программа открывает панель настроек. " * 5000
    q = f"{english}<b>{russian}</b>"
    assert detect_html(q) == detect_language(english)
    assert detect_language(strip_markup(q)) != detect_language(english)


@pytest.mark.parametrize("q", ["<p>12</p>", '<img alt="Чайник">', "<b> </b>", ""])
def test_without_a_visible_letter_the_raw_text_is_read(q: str) -> None:
    """MUTATION: detect_html reads the visible text also without a letter -> observed red (each
    row but the last one)."""
    assert detect_html(q) == detect_language(q)


async def test_a_reference_that_cannot_be_decoded_does_not_fail_the_request() -> None:
    """Python refuses a number of more than 4,300 digits (:func:`~.html_tree.unescape`).

    MUTATION: strip_markup with ``html.unescape`` -> observed red."""
    q = f"<p>The small tool opens the panel.</p>&#{'9' * 4400};"
    visible = detect_language(strip_markup(q))
    assert visible.language.name == "English"
    assert detect_html(q) == visible
    payload = {"q": q, "source": "auto", "target": "ru", "format": "html"}
    detected = await _detected("/translate", payload, _config(split_enabled=False))
    assert detected == {"confidence": visible.confidence, "language": visible.language.code}


# --- the requests -------------------------------------------------------------------------


class _Stripped:
    """Counts the calls of ``strip_markup`` for the detection, with their thread names."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.threads: list[str] = []
        monkeypatch.setattr(plan_module, "strip_markup", self._strip)

    def _strip(self, text: str) -> str:
        self.threads.append(threading.current_thread().name)
        return strip_markup(text)


async def _detected(path: str, payload: dict[str, Any], config: Config) -> dict[str, Any] | None:
    status, _streamed, chunks = await post_translate(config, FakeEngine(), payload, path=path)
    assert status == 200
    body: dict[str, Any] = json.loads(b"".join(chunks))
    return body.get("detectedLanguage")


@pytest.mark.parametrize(
    ("path", "split", "thread"),
    [
        ("/translate", True, "ltbridge-detect"),
        ("/translate", False, "ltbridge-detect"),
        ("/translate_plan", True, "ltbridge-plan"),
    ],
    ids=["translate", "translate_no_split", "plan"],
)
async def test_a_request_strips_one_time_and_not_on_the_event_loop(
    monkeypatch: pytest.MonkeyPatch, path: str, split: bool, thread: str
) -> None:
    """MUTATION: the route calls detect_language(q) for html -> observed red.
    MUTATION: the route calls detect_html on the event loop -> observed red.
    MUTATION: the plan calls detect_language(q[:DETECT_CHARS]) for html -> observed red."""
    stripped = _Stripped(monkeypatch)
    payload = {"q": _STYLED, "source": "auto", "target": "en", "format": "html"}
    detected = await _detected(path, payload, _config(split_enabled=split))
    expected = detect_language(_TITLE)
    assert detected == {"confidence": expected.confidence, "language": "ru"}
    assert len(stripped.threads) == 1
    assert stripped.threads[0].startswith(thread)


@pytest.mark.parametrize("path", ["/translate", "/translate_plan"])
@pytest.mark.parametrize(
    ("source", "fmt"), [("ru", "html"), ("ru", "text"), ("auto", "text"), ("auto", None)]
)
async def test_other_requests_do_not_strip(
    monkeypatch: pytest.MonkeyPatch, path: str, source: str, fmt: str | None
) -> None:
    """A text request is detected as before, with its ``<`` and ``>``: they are its text.

    MUTATION: the route calls detect_html for each format -> observed red.
    MUTATION: the plan calls detect_html for each format -> observed red."""
    stripped = _Stripped(monkeypatch)
    payload = {"q": _STYLED, "source": source, "target": "en"}
    if fmt is not None:
        payload["format"] = fmt
    detected = await _detected(path, payload, _config())
    assert stripped.threads == []
    if source != "auto":
        assert detected is None
    else:
        raw = detect_language(_STYLED)
        assert detected == {"confidence": raw.confidence, "language": raw.language.code}


async def test_the_detect_route_reads_the_raw_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """``/detect`` has no format: it answers as the Rust program does."""
    stripped = _Stripped(monkeypatch)
    status, _streamed, chunks = await post_translate(
        _config(), FakeEngine(), {"q": _STYLED, "format": "html"}, path="/detect"
    )
    raw = detect_language(_STYLED)
    assert status == 200
    assert json.loads(b"".join(chunks)) == [
        {"confidence": raw.confidence, "language": raw.language.code}
    ]
    assert stripped.threads == []


async def test_the_parts_of_a_long_text_name_the_detected_language() -> None:
    """The runner gets the detection of the route: each part of a cut text names Russian.

    MUTATION: the route calls detect_language(q) for html -> observed red."""
    q = "".join(_STYLED.replace(_TITLE, f"{_TITLE}, номер {n}.") for n in range(100))
    assert detect_language(q).language.code != "ru"
    engine = FakeEngine(max_model_len=2048)
    payload = {"q": q, "source": "auto", "target": "en", "format": "html"}
    status, _streamed, _chunks = await post_translate(
        _config(char_limit=10**6), engine, payload
    )
    assert status == 200
    assert len(engine.chats) > 1
    assert all("from Russian to English" in c["messages"][1]["content"] for c in engine.chats)
