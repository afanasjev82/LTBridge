"""Tests for scripts/smoke_wheels.py (the page from a clean install)."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import smoke_wheels as sw

PAGE = {
    "index.html": b"<!doctype html><title>t</title>\n",
    "favicon.ico": b"\x00\x00\x01\x00",
    "ui/a.js": b"console.log(1)\r\n",
}


def _routes(version: str = "0.5.0") -> dict[str, tuple[int, str, bytes]]:
    info = json.dumps({"name": "ltbridge", "version": version}).encode("utf-8")
    return {
        "/": (200, "text/html; charset=utf-8", PAGE["index.html"]),
        "/favicon.ico": (200, "image/x-icon", PAGE["favicon.ico"]),
        "/ui/a.js": (200, "text/javascript", PAGE["ui/a.js"]),
        "/bridge/info": (200, "application/json", info),
    }


@contextmanager
def _server(routes: dict[str, tuple[int, str, bytes]]) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            status, ctype, body = routes.get(self.path, (404, "text/plain", b"Not found"))
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_page_problems_is_empty_for_a_good_server() -> None:
    with _server(_routes()) as url:
        assert sw.page_problems(url, PAGE, "0.5.0") == []


def test_page_problems_names_a_missing_file() -> None:
    routes = _routes()
    del routes["/ui/a.js"]
    with _server(routes) as url:
        found = sw.page_problems(url, PAGE, "0.5.0")
    assert len(found) == 1
    assert "/ui/a.js" in found[0] and "404" in found[0]


def test_page_problems_names_other_bytes_and_a_wrong_type() -> None:
    routes = _routes()
    routes["/"] = (200, "text/plain", b"other")
    routes["/favicon.ico"] = (200, "image/x-icon", b"old")
    with _server(routes) as url:
        found = sw.page_problems(url, PAGE, "0.5.0")
    assert any("text/html" in p for p in found)
    assert any("index.html" in p for p in found)
    assert any("/favicon.ico" in p for p in found)


def test_page_problems_names_a_wrong_version() -> None:
    with _server(_routes(version="0.4.1")) as url:
        found = sw.page_problems(url, PAGE, "0.5.0")
    assert len(found) == 1
    assert "0.4.1" in found[0] and "0.5.0" in found[0]


def test_page_problems_names_a_server_that_does_not_answer() -> None:
    found = sw.page_problems("http://127.0.0.1:9", PAGE, "0.5.0")
    assert found
