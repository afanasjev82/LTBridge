"""The space between the answers of two cut parts (``ltbridge.core.join``).

The examples of the rule are in ``tests/fixtures/join_space_examples.json``. The tests of the page
read the same file, because the page joins its pieces itself. All texts are made up.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pytest
from ltbridge.core.join import Part, space_between, with_spaces

_FIXTURE = Path(__file__).parents[1] / "fixtures" / "join_space_examples.json"
_EXAMPLES: list[dict[str, Any]] = json.loads(_FIXTURE.read_text(encoding="utf-8"))["examples"]


# --- space_between ----------------------------------------------------------------------------


@pytest.mark.parametrize("example", _EXAMPLES, ids=[e["about"] for e in _EXAMPLES])
def test_each_shared_example(example: dict[str, Any]) -> None:
    border = (example[k] for k in ("source_left", "source_right", "left", "right"))
    assert space_between(*border) is example["space"]


def test_the_fixture_has_examples_of_both_results_and_shows_what_a_reader_cannot_see() -> None:
    assert len(_EXAMPLES) >= 25
    assert {e["space"] for e in _EXAMPLES} == {True, False}
    keys = {"about", "source_left", "source_right", "left", "right", "space"}
    assert all(set(e) == keys for e in _EXAMPLES)
    raw = _FIXTURE.read_text(encoding="utf-8")
    # A white space other than the space, and a mark without its letter, is an escape there.
    assert not {"\u00a0", "\u3000", "\u0301", "\u200b", "\r", "\t"} & set(raw)


def test_only_the_characters_at_the_border_decide() -> None:
    assert space_between("a a。", "b a", "水 a", "b 水") is True
    assert space_between("水 a", "b 水", "a a", "b b") is False


# --- with_spaces ------------------------------------------------------------------------------

HELLO = Part("你好。", "Hello.")
BYE = Part("再见。", "Goodbye.")


def test_with_spaces_adds_the_space_to_the_left_part() -> None:
    assert with_spaces([HELLO, BYE]) == ["Hello. ", "Goodbye."]
    assert with_spaces([HELLO, BYE, HELLO]) == ["Hello. ", "Goodbye. ", "Hello."]
    assert with_spaces([HELLO]) == ["Hello."]
    assert with_spaces([]) == []


def test_with_spaces_adds_nothing_beside_another_object_than_a_part() -> None:
    """MUTATION: the part before a copy stays the left neighbour -> observed red."""
    markup = object()
    for between in ("\n", "<br>", "", markup):
        assert with_spaces([HELLO, between, BYE]) == ["Hello.", between, "Goodbye."]
    assert with_spaces(["Hello.", BYE]) == ["Hello.", "Goodbye."]
    assert with_spaces([HELLO, "Goodbye."]) == ["Hello.", "Goodbye."]


def test_with_spaces_and_parts_that_keep_their_source() -> None:
    """MUTATION: no rule for two parts that keep their source -> observed red."""
    left, right = Part("你好！", "你好！"), Part("OK，再见。", "OK，再见。")
    assert with_spaces([left, right]) == ["你好！", "OK，再见。"]
    assert with_spaces([left, BYE]) == ["你好！ ", "Goodbye."]
    assert with_spaces([HELLO, right]) == ["Hello. ", "OK，再见。"]


_ENDS = ["。", "！", "a", "水", "5", ".", "(", "“", "”", "-", "é", "e\u0301", ">", "<", " ", "\n", "ー", "।"]


def test_property_the_parts_change_only_by_one_space_at_their_end() -> None:
    """No text is lost or doubled: without the added spaces the join is the join of v0.6.3."""
    rng = random.Random(11)

    def text() -> str:
        return "".join(rng.choices(_ENDS, k=rng.randint(0, 3)))

    added = 0
    for _ in range(3_000):
        parts: list[Part | str] = []
        for _ in range(rng.randint(0, 6)):
            source = text()
            parts.append(
                rng.choice([Part(source, text()), Part(source, text()), Part(source, source), source])
            )
        out = with_spaces(parts)
        plain = [p.text if isinstance(p, Part) else p for p in parts]
        assert len(out) == len(plain)
        for i, (got, was) in enumerate(zip(out, plain, strict=True)):
            if got == was:
                continue
            added += 1
            left, right = parts[i], parts[i + 1]
            assert got == was + " "
            assert isinstance(left, Part) and isinstance(right, Part)
            assert left.text[-1:].strip() and right.text[:1].strip()
            assert left.source[-1:].strip() and right.source[:1].strip()
    assert added > 50
