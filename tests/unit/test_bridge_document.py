"""The document for the author of a client names no host, address or other repository."""

from __future__ import annotations

import re
from pathlib import Path

_DOCUMENT = Path(__file__).resolve().parents[2] / "docs" / "bridge-api.md"


def test_document_names_no_host_address_or_other_repository() -> None:
    """MUTATION: the document before this test, which named the proxy of an embedder ->
    observed red."""
    text = _DOCUMENT.read_text(encoding="utf-8")
    assert re.findall(r"smartech", text, re.IGNORECASE) == []
    assert re.findall(r"https?://|\b\d{1,3}(?:\.\d{1,3}){3}\b", text) == []
