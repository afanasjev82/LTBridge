"""Cache headers and the woff2 type for static files.

Only ``/``, ``/index.html`` and labels under ``/ui/`` get a ``cache-control``
header. Status, body and content type of every answer stay as they were.

MUTATION: give every static answer the one-year value (``_cache_control``
returns it for the index and for every other label) -> observed red
(test_index_is_no_cache and test_other_files_have_no_cache_control).
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from litestar.testing import TestClient
from ltbridge.config import Config
from ltbridge.server.app import create_app
from ltbridge_frontend import get_static_dir

boundary = importlib.import_module("ltbridge.server.boundary")
ONE_YEAR = "public, max-age=31536000, immutable"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    (tmp_path / "ui").mkdir()
    (tmp_path / "index.html").write_text("<html>x</html>")
    (tmp_path / "favicon.ico").write_bytes(b"ico")
    (tmp_path / "other.js").write_text("var a = 1;")
    (tmp_path / "ui.js").write_text("var c = 3;")
    (tmp_path / "ui" / "app-1a2b.js").write_text("var b = 2;")
    (tmp_path / "ui" / "app-1a2b.css").write_text("a{}")
    (tmp_path / "ui" / "font-3c4d.woff2").write_bytes(b"wOF2")
    monkeypatch.setattr(boundary, "_STATIC_DIR", tmp_path)
    monkeypatch.setattr(boundary, "_STATIC_ROOT", tmp_path.resolve())
    app = create_app(Config(llm_url="http://127.0.0.1:1", llm_model="m"))
    return TestClient(app=app)


@pytest.mark.parametrize("path", ["/", "/index.html"])
@pytest.mark.parametrize("method", ["get", "head"])
def test_index_is_no_cache(client: TestClient, path: str, method: str) -> None:
    with client as c:
        r = getattr(c, method)(path)
        assert r.status_code == 200
        assert r.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("method", ["get", "head"])
@pytest.mark.parametrize("path", ["/ui/app-1a2b.js", "/ui/app-1a2b.css", "/ui/font-3c4d.woff2"])
def test_ui_files_are_immutable(client: TestClient, path: str, method: str) -> None:
    with client as c:
        r = getattr(c, method)(path)
        assert r.status_code == 200
        assert r.headers["cache-control"] == ONE_YEAR


def test_woff2_type(client: TestClient) -> None:
    with client as c:
        r = c.get("/ui/font-3c4d.woff2")
        assert r.headers["content-type"] == "font/woff2"
        assert r.content == b"wOF2"


@pytest.mark.parametrize("path", ["/favicon.ico", "/other.js", "/ui.js"])
def test_other_files_have_no_cache_control(client: TestClient, path: str) -> None:
    """MUTATION: ``startswith("/ui")`` in ``_cache_control`` -> observed red (``/ui.js``)."""
    with client as c:
        assert "cache-control" not in c.get(path).headers
        assert "cache-control" not in c.head(path).headers


def test_404_and_405_have_no_cache_control(client: TestClient) -> None:
    with client as c:
        miss = c.get("/ui/missing.js")
        ref = c.get("/no/such/path")
        assert "cache-control" not in miss.headers
        assert miss.status_code == ref.status_code
        assert miss.content == ref.content
        assert dict(miss.headers) == dict(ref.headers)
        post = c.post("/ui/app-1a2b.js")
        post_ref = c.post("/no/such/path")
        assert post.status_code == 405
        assert "cache-control" not in post.headers
        assert post.content == post_ref.content
        assert dict(post.headers) == dict(post_ref.headers)


def test_alias_form_gets_the_same_header(client: TestClient) -> None:
    # The test client reads a leading "//" as a host, so that form is checked
    # on the resolver; the other alias forms go over HTTP.
    resolved = boundary._resolve_static_path("//ui//app-1a2b.js")
    assert resolved is not None
    assert boundary._cache_control(resolved[1]) == ONE_YEAR
    with client as c:
        for alias in ("/ui//app-1a2b.js", "/./ui/app-1a2b.js", "/ui/x/../app-1a2b.js"):
            r = c.get(alias)
            assert r.status_code == 200, alias
            assert r.headers["cache-control"] == ONE_YEAR, alias


def test_real_package_index() -> None:
    expected = (get_static_dir() / "index.html").read_bytes()
    app = create_app(Config(llm_url="http://127.0.0.1:1", llm_model="m"))
    with TestClient(app=app) as c:
        r = c.get("/")
        assert r.status_code == 200
        assert r.headers["cache-control"] == "no-cache"
        assert r.headers["content-type"].startswith("text/html")
        assert r.content == expected
