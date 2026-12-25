import pytest

from .helpers import fire_both, last_payload, with_text_label

#: The second text holds the label of the Rust program itself.
TEXTS = ["Hello", "Hello\n\nEnglish: yes\n\nText: no", "<p>Hello</p>"]


@pytest.mark.parametrize("fmt", ["text", "html"])
@pytest.mark.parametrize("q", TEXTS)
def test_chat_payload_of_a_named_source_differs_only_in_the_label(pair, q, fmt) -> None:
    pair.reset()
    fire_both(pair, "POST", "/translate",
              json_body={"q": q, "source": "en", "target": "ru", "format": fmt})
    rust_payload = last_payload(pair.rust)
    py_payload = last_payload(pair.py)
    assert py_payload != rust_payload
    assert py_payload == with_text_label(rust_payload, "English")


@pytest.mark.parametrize("fmt", ["text", "html"])
@pytest.mark.parametrize("q", TEXTS)
def test_chat_payload_of_an_auto_source_is_identical(pair, q, fmt) -> None:
    pair.reset()
    fire_both(pair, "POST", "/translate",
              json_body={"q": q, "source": "auto", "target": "ru", "format": fmt})
    assert last_payload(pair.py) == last_payload(pair.rust)
