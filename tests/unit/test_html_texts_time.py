"""Check 6 of the design: the time of the new HTML checks on a 128,000-character text.

An HTML answer is checked with :func:`~ltbridge.core.html_attrs.protected_attrs` (once for the
source, once for the answer) and corrected with :func:`~ltbridge.core.script_text.fix_scripts`.
On a generated text of 128,000 characters with 4,000 start tags that have attributes, the three
calls together take at most 0.1 s (best of 5 runs). The text is synthetic.
"""

import time

from ltbridge.core.html_attrs import protected_attrs, start_tags, tag_attrs
from ltbridge.core.script_text import fix_scripts

TEXT_CHARS = 128_000
ATTR_TAGS = 4_000
SCRIPTS = 20
LIMIT_S = 0.1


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


def _attr_tags(text: str) -> int:
    return sum(1 for _, start, end in start_tags(text) if tag_attrs(text, start, end))


def test_the_generated_document_has_the_size_and_the_tags_of_check_6() -> None:
    text = _document()
    assert len(text) == TEXT_CHARS
    assert _attr_tags(text) == ATTR_TAGS
    assert text.count("<script>") == SCRIPTS


def test_two_protected_attribute_counts_and_one_script_fix_take_at_most_a_tenth_of_a_second() -> (
    None
):
    """Best of 5: ``protected_attrs`` twice plus ``fix_scripts(text, text)`` <= 0.1 s.

    MUTATION: fix_scripts tokenizes the source again for each script pair -> observed red.
    """
    text = _document()
    best = float("inf")
    for _ in range(5):
        start = time.perf_counter()
        protected_attrs(text)
        protected_attrs(text)
        fixed = fix_scripts(text, text)
        best = min(best, time.perf_counter() - start)
    assert fixed == text
    assert best <= LIMIT_S, f"best of 5 took {best:.3f} s"
