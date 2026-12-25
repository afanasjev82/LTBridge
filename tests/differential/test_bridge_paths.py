"""The paths and the field that the Rust program does not have.

``POST /translate_plan``, ``GET /bridge/info`` and the field ``piece`` exist only in the
Python server. The suite runs the Python server with the split off. So the difference is
decided, and each test here pins one side of it. These cases are not part of
``test_method_path_matrix.py``.
"""

from __future__ import annotations

import json

from .helpers import assert_parity, fire_both, last_payload, with_text_label


def test_piece_field_is_ignored_like_any_unknown_field(pair) -> None:
    """The polish adds the full stop of ``q`` to the answer of the engine, which has none.

    MUTATION: ``piece = body.get("piece") is True`` in /translate -> observed red.
    """
    pair.reset()
    rust, py = fire_both(
        pair,
        "POST",
        "/translate",
        json_body={"q": "Hello.", "source": "en", "target": "ru", "piece": True},
    )
    assert_parity(rust, py)
    assert json.loads(py.body) == {"translatedText": "MOCK_TRANSLATION."}
    assert with_text_label(last_payload(pair.rust), "English") == last_payload(pair.py)


def test_translate_plan_is_a_decided_difference(pair) -> None:
    pair.reset()
    rust, py = fire_both(
        pair,
        "POST",
        "/translate_plan",
        json_body={"q": "Hello", "source": "en", "target": "ru"},
    )
    assert rust.status == 405
    assert rust.body == b"This resource only supports GET and HEAD."
    assert py.status == 501
    assert json.loads(py.body) == {"error": "Not implemented"}


def test_bridge_info_is_a_decided_difference(pair) -> None:
    """MUTATION: ``"plan": config.split_enabled`` -> ``"plan": True`` in /bridge/info -> observed red."""
    pair.reset()
    rust, py = fire_both(pair, "GET", "/bridge/info")
    assert rust.status == 404
    assert rust.body == b"Not found"
    assert py.status == 200
    assert json.loads(py.body)["features"]["plan"] is False


def test_wrong_methods_on_the_new_paths_match(pair) -> None:
    pair.reset()
    for method, path in (
        ("GET", "/translate_plan"),
        ("DELETE", "/translate_plan"),
        ("POST", "/bridge/info"),
    ):
        rust, py = fire_both(pair, method, path)
        assert_parity(rust, py)
