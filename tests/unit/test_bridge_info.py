"""``GET /bridge/info``, and the boundary behaviour of the two paths that only LTBridge has."""

from __future__ import annotations

import json
import time
from importlib import metadata
from typing import Any

import pytest
from litestar.testing import TestClient
from ltbridge.config import Config
from ltbridge.server import boundary
from ltbridge.server.app import create_app

from tests.unit.fake_engine import FakeEngine, translate_app


def _config(**overrides: Any) -> Config:
    # Nothing listens on port 1, so an engine call fails at once.
    return Config(llm_url="http://127.0.0.1:1", llm_model="m", **overrides)


def _client(config: Config, engine: FakeEngine) -> TestClient:
    """The router over ``engine``, behind the boundary as on a server."""
    return TestClient(app=boundary(translate_app(config, engine)[0]))


def test_info_body() -> None:
    """MUTATION: ``/bridge/info`` removed from ``API_PATHS`` -> observed red."""
    expected = {
        "features": {"modelSelect": False, "piece": True, "plan": True},
        "keyRequired": False,
        "limits": {"parallel": 16, "planBytes": 5_000_000, "requestBytes": 131072},
        "model": {"id": "m", "maxModelLen": 8192},
        "price": None,
        "version": metadata.version("ltbridge"),
    }
    config = _config(split_parallel=16, char_limit=131072)
    with _client(config, FakeEngine(max_model_len=8192)) as client:
        r = client.get("/bridge/info")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/json"
    assert r.content == json.dumps(expected, separators=(",", ":")).encode()


def test_info_split_off() -> None:
    engine = FakeEngine(max_model_len=8192)
    with _client(_config(split_enabled=False), engine) as client:
        body = client.get("/bridge/info").json()
    assert body["features"] == {"modelSelect": False, "piece": False, "plan": False}
    assert body["model"] == {"id": "m", "maxModelLen": None}
    assert engine.models_calls == 0


@pytest.mark.parametrize("models", ["error", "hang"])
def test_info_engine_down(models: str) -> None:
    with _client(_config(), FakeEngine(models=models)) as client:
        start = time.monotonic()
        r = client.get("/bridge/info")
        assert time.monotonic() - start < 1.5
    assert r.status_code == 200
    assert r.json()["model"] == {"id": "m", "maxModelLen": None}


def test_info_needs_no_key() -> None:
    with TestClient(app=create_app(_config(api_key="k"))) as client:
        r = client.get("/bridge/info")
        assert r.status_code == 200
        assert r.json()["keyRequired"] is True
        assert b'"k"' not in r.content
        # Always false there, as in the Rust program.
        assert client.get("/frontend/settings").json()["keyRequired"] is False


def test_info_reads_the_model_at_request_time() -> None:
    """The model name can be resolved after ``create_router``.

    MUTATION: ``llm_client.model`` read one time in ``create_router`` -> observed red.
    """
    app, llm = translate_app(_config(), FakeEngine(), model="")
    with TestClient(app=app) as client:
        assert client.get("/bridge/info").json()["model"]["id"] == ""
        llm.model = "resolved"
        assert client.get("/bridge/info").json()["model"]["id"] == "resolved"


def test_info_model_id_is_always_a_string() -> None:
    """An embedder can give a client whose model is None.

    MUTATION: ``llm_client.model`` served as it is -> observed red.
    """
    app, llm = translate_app(_config(), FakeEngine())
    llm.model = None  # type: ignore[assignment]
    with TestClient(app=app) as client:
        assert client.get("/bridge/info").json()["model"]["id"] == ""


def _answer(client: TestClient, method: str, path: str) -> tuple[int, bytes, dict[str, str | None]]:
    r = client.request(method, path)
    names = ("content-type", "content-length", "allow")
    return r.status_code, r.content, {name: r.headers.get(name) for name in names}


def test_methods_of_the_new_paths() -> None:
    """A wrong method, or a last slash, gets the answer of the other API paths."""
    with TestClient(app=create_app(_config())) as client:
        for method in ("GET", "HEAD", "DELETE", "PUT"):
            expected = _answer(client, method, "/translate")
            assert expected[0] == (404 if method in ("GET", "HEAD") else 405)
            assert _answer(client, method, "/translate_plan") == expected, method
        for method in ("POST", "HEAD"):
            expected = _answer(client, method, "/languages")
            assert expected[0] == (405 if method == "POST" else 404)
            assert _answer(client, method, "/bridge/info") == expected, method

        status, body, headers = _answer(client, "POST", "/translate_plan/")
        assert (status, body) == (405, b"This resource only supports GET and HEAD.")
        assert headers["allow"] == "GET, HEAD"
        status, body, headers = _answer(client, "GET", "/bridge/info/")
        assert (status, body, headers["content-type"]) == (404, b"Not found", None)
        # The route itself is there.
        assert _answer(client, "GET", "/bridge/info")[0] == 200
        assert _answer(client, "POST", "/translate_plan")[0] == 400
