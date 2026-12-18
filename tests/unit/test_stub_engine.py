"""The stub engine of the browser tests refuses a body that it cannot read (task fw3)."""

from __future__ import annotations

import http.client
import importlib.util
import json
import threading
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

_STUB = Path(__file__).resolve().parents[2] / "frontend" / "web" / "e2e" / "real" / "stub_engine.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("stub_engine", _STUB)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def stub() -> Iterator[tuple[ModuleType, int]]:
    module = _load()
    server = module.Server(("127.0.0.1", 0), module.Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield module, server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _post(port: int, path: str, raw: bytes) -> tuple[int, dict[str, object]]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("POST", path, body=raw, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


# MUTATION: `_body` returns {} for a body that is not JSON -> observed red
@pytest.mark.parametrize("path", ["/__stub__", "/tokenize", "/v1/chat/completions"])
@pytest.mark.parametrize("raw", [b"{not json", b"[1, 2]", b'"text"', b"\xff\xfe"])
def test_a_body_that_is_not_an_object_gets_400(
    stub: tuple[ModuleType, int], path: str, raw: bytes
) -> None:
    _, port = stub
    status, body = _post(port, path, raw)
    assert status == 400
    assert "error" in body


# MUTATION: the check of `delay` accepts a bool and a non-finite number again -> observed red
@pytest.mark.parametrize("delay", [b"true", b"false", b"NaN", b"Infinity", b"-Infinity", b"1e400"])
def test_a_delay_that_is_no_finite_number_gets_400(
    stub: tuple[ModuleType, int], delay: bytes
) -> None:
    module, port = stub
    status, _ = _post(port, "/__stub__", b'{"mode": "echo", "delay": ' + delay + b"}")
    assert status == 400
    assert module.STATE.read() == ("ok", 0.0)


def test_a_good_change_of_mode_is_kept(stub: tuple[ModuleType, int]) -> None:
    module, port = stub
    status, body = _post(port, "/__stub__", b'{"mode": "echo", "delay": 0.5}')
    assert (status, body) == (200, {"mode": "echo", "delay": 0.5})
    assert module.STATE.read() == ("echo", 0.5)
