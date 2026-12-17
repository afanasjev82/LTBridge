"""The first cut is one shared function, ``ltbridge.pipeline.cut.first_cut``.

The runner calls it, and so will the plan route, so both cut a text the same way.

MUTATION: ``first_cut`` passes ``html=False`` to ``cut_text`` -> observed red in the existing
``test_split_runner_fixes.py::test_html_without_tags_long_run_never_cut_inside_a_reference``
(6 cases; this file has no test for it).
MUTATION: ``structure_applies`` returns ``fmt == "text"`` -> observed red in
``test_kinds`` (here) and in three tests of ``test_split_runner.py``.
"""

from __future__ import annotations

from typing import Any

import pytest
from ltbridge.core.segments import KIND_HTML, KIND_TEXT, Segment, sent_text
from ltbridge.pipeline import runner
from ltbridge.pipeline.cut import first_cut, structure_applies

from tests.unit.fake_engine import FakeEngine, run


def _long_text() -> str:
    return "\n\n".join(
        f"Paragraph {i} " + " ".join(["lorem ipsum dolor sit amet."] * 12) for i in range(40)
    )


_TEXT = _long_text()
_HTML_TAGS = "".join(f"<p>Item {i} with some words in it.</p>\n" for i in range(60))
_HTML_COMMENT = "<!-- a note -->\n\n".join(f"Plain paragraph number {i}." for i in range(60))
_CRLF = "\r\n\r\n".join(f"Line block {i} with words in it." for i in range(60))


@pytest.mark.parametrize(
    ("q", "fmt"),
    [(_TEXT, "text"), (_HTML_TAGS, "html"), (_HTML_COMMENT, "html"), (_CRLF, "text")],
)
def test_first_cut_covers_q(q: str, fmt: str) -> None:
    structure = structure_applies(q, fmt)
    pieces = first_cut(q, 300, fmt=fmt, structure=structure)
    assert len(pieces) > 1
    assert "".join(s.text for s in pieces) == q


def test_kinds() -> None:
    for q, fmt in [(_TEXT, "text"), (_HTML_COMMENT, "html")]:
        pieces = first_cut(q, 300, fmt=fmt, structure=structure_applies(q, fmt))
        sent = [s for s in pieces if s.send]
        assert sent
        assert {s.kind for s in sent} == {KIND_TEXT}
    pieces = first_cut(_HTML_TAGS, 300, fmt="html", structure=structure_applies(_HTML_TAGS, "html"))
    sent = [s for s in pieces if s.send]
    assert sent
    assert {s.kind for s in sent} == {KIND_HTML}


def test_structure_applies() -> None:
    assert structure_applies("a <b>c</b>", "text")
    assert structure_applies("a <!-- c --> b", "html")
    assert not structure_applies("a <b>c</b>", "html")


async def test_runner_calls_the_shared_function(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[Segment]] = []
    real = runner.first_cut

    def spy(*args: Any, **kwargs: Any) -> list[Segment]:
        out = real(*args, **kwargs)
        calls.append(out)
        return out

    monkeypatch.setattr(runner, "first_cut", spy)
    engine = FakeEngine(max_model_len=2048)
    await run(_TEXT, engine=engine)
    assert len(calls) == 1
    sent = sorted(sent_text(s) for s in calls[0] if s.send)
    assert sent == sorted(engine.units)
