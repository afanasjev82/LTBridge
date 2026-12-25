"""Check 6 of the design: the cost of the new HTML checks, as a count of tokenizer passes.

Ruling 23 removed the wall-clock limit of this file (F7, CT-2): a time limit in a unit suite
is not a reliable gate (the best of 7 runs was 0.091 s on one host, for a limit of 0.1 s). The
tests count the calls of :func:`~ltbridge.core.html_tree.tokenize_html` instead. A counter
wraps the function in each module that calls it by its own name; the function itself runs, and
no check is stubbed.

What the counts show:

- :func:`~ltbridge.core.html_attrs.protected_attrs` tokenizes a text one time, and
  :func:`~ltbridge.core.script_text.fix_scripts` tokenizes the source and the answer one time
  each, also for a text of 128,000 characters with 4,000 start tags and 20 scripts.
- One short ``format=html`` request with ``html_texts`` on makes a fixed number of passes
  (:data:`SHORT_REQUEST_PASSES`), and a text of more than twice the length makes the same
  number. So the number of passes does not grow with the text. A change that adds a pass for
  each tag or for each script makes these tests red on each host.

The texts are synthetic.
"""

from __future__ import annotations

import pytest
from ltbridge.config import Config
from ltbridge.core import html_attrs, html_cut, html_tree, script_text
from ltbridge.core.checks import SHORT_MIN_CHARS
from ltbridge.core.html_attrs import protected_attrs, start_tags, tag_attrs
from ltbridge.core.html_tree import Token
from ltbridge.core.script_text import fix_scripts
from ltbridge.pipeline import optional

from tests.unit.fake_engine import FakeEngine, run

TEXT_CHARS = 128_000
ATTR_TAGS = 4_000
SCRIPTS = 20

#: The tokenizer passes of one short ``format=html`` request with ``html_texts`` on, sent
#: whole and answered by the faithful fake engine (measured on this branch, CT-21). The text
#: has at least ``SHORT_MIN_CHARS`` (200) characters, so that the length check of
#: ``check_answer`` runs too: it reads the visible text of the empty check, so it adds no pass
#: (up to v0.6.3 it made two more). The
#: malformed-source fix adds no pass for this text: ``is_mendable`` finds the ``<script``
#: marker with a regular expression first and makes no tokenizer pass (a text with no special
#: marker gets one more pass, the one tokenizer pass of ``is_mendable``, for each of the three
#: ``check_structure`` calls).
SHORT_REQUEST_PASSES = 39

#: Each module that calls ``tokenize_html`` by its own name.
_MODULES = (html_tree, html_attrs, html_cut, script_text, optional)


def _document() -> str:
    """A 128,000-character HTML text: 4,000 tags with attributes, 20 scripts, padding.

    Each eighth tag has a text attribute (``title``); the others have a protected ``id``.
    """
    parts = ["<html><body>\n"]
    for i in range(ATTR_TAGS):
        if i % 8 == 0:
            parts.append(f'<i title="Open {i:04d}.">w</i>\n')
        else:
            parts.append(f'<b id="t{i:04d}">w</b>\n')
        if i % (ATTR_TAGS // SCRIPTS) == 0:
            parts.append(
                "<script>\n"
                f"var sel = 'nav a.c{i % 7}';\n"
                f'alert("Page {i:04d} is ready for you.");\n'
                "</script>\n"
            )
    head = "".join(parts)
    tail = "</body></html>\n"
    pad = TEXT_CHARS - len(head) - len(tail)
    assert pad > 0
    return head + ("Plain text of the page. " * (pad // 24 + 1))[:pad] + tail


def _short_page(repeat: int) -> str:
    """A short HTML text with a text attribute, an image and a script. ``repeat`` repeats the
    text inside each element: the tags stay the same and the text gets longer."""
    words = " ".join(["The panel shows every item of the list."] * repeat)
    alt = " ".join(["A small blue box."] * repeat)
    note = " ".join(["Item removed from the list."] * repeat)
    return (
        f'<div title="Open the settings panel"><p>{words}</p></div>\n'
        f'<img src="box.png" alt="{alt}">\n'
        f'<script>alert("{note}");</script>'
    )


def _attr_tags(text: str) -> int:
    return sum(1 for _, start, end in start_tags(text) if tag_attrs(text, start, end))


def _count_passes(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Wrap ``tokenize_html`` in each module of :data:`_MODULES` with a counter.

    Returns:
        A list with one item: the number of calls so far.
    """
    real = html_tree.tokenize_html
    calls = [0]

    def counted(text: str) -> list[Token]:
        calls[0] += 1
        return real(text)

    for module in _MODULES:
        monkeypatch.setattr(module, "tokenize_html", counted)
    return calls


async def _request_passes(monkeypatch: pytest.MonkeyPatch, q: str) -> int:
    """The tokenizer passes of one whole ``format=html`` request with ``html_texts`` on."""
    calls = _count_passes(monkeypatch)
    config = Config(llm_url="http://e", llm_model="m", html_texts=True)
    res, fake = await run(
        q, fmt="html", source="en", target="et", config=config, engine=FakeEngine()
    )
    monkeypatch.undo()
    assert len(fake.chats) == 1, "the short request is sent whole, as one request"
    assert res.fallback is None and res.untranslated_chars == 0
    return calls[0]


def test_the_generated_document_has_the_size_and_the_tags_of_check_6() -> None:
    text = _document()
    assert len(text) == TEXT_CHARS
    assert _attr_tags(text) == ATTR_TAGS
    assert text.count("<script>") == SCRIPTS


def test_protected_attrs_tokenizes_a_large_text_one_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """F7, CT-2: one pass for 4,000 start tags, not one pass for each tag.

    MUTATION: start_tags tokenizes the text one more time -> observed red.
    """
    text = _document()
    calls = _count_passes(monkeypatch)
    protected_attrs(text)
    assert calls[0] == 1


def test_fix_scripts_tokenizes_the_source_and_the_answer_one_time_each(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F7, CT-2: two passes for 20 scripts, not one pass for each script pair.

    MUTATION: fix_scripts tokenizes the source again for each script pair -> observed red.
    MUTATION: _script_list tokenizes the text again for each script -> observed red.
    """
    text = _document()
    calls = _count_passes(monkeypatch)
    assert fix_scripts(text, text, texts=True) == text
    assert calls[0] == 2


async def test_one_short_html_request_makes_a_fixed_number_of_tokenizer_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F7, CT-2, CT-21: a short ``format=html`` request with ``html_texts`` on makes
    :data:`SHORT_REQUEST_PASSES` tokenizer passes.

    MUTATION: _script_list tokenizes the text again for each script -> observed red.
    MUTATION: start_tags tokenizes the text one more time -> observed red.
    """
    assert await _request_passes(monkeypatch, _short_page(2)) == SHORT_REQUEST_PASSES


async def test_a_text_of_twice_the_length_makes_the_same_number_of_tokenizer_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F7, CT-2, CT-21: the number of passes does not grow with the length of the text.

    MUTATION: _script_list tokenizes the text again for each script -> observed red.
    MUTATION: start_tags tokenizes the text one more time -> observed red.
    """
    short, long = _short_page(2), _short_page(6)
    assert len(short) >= SHORT_MIN_CHARS
    assert len(long) >= 2 * len(short)
    passes_short = await _request_passes(monkeypatch, short)
    passes_long = await _request_passes(monkeypatch, long)
    assert passes_long == passes_short == SHORT_REQUEST_PASSES
