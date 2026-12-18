"""A stub engine for the browser tests against a real LTBridge (``pnpm e2e:real``).

A standard-library HTTP server with the three engine paths that LTBridge calls, in the answer
shapes of ``tests.unit.fake_engine.FakeEngine``: ``GET /v1/models``, ``POST /tokenize`` and
``POST /v1/chat/completions``. The model is ``stub-model`` with a ``max_model_len`` of 2048.
The chat answer is ``fake_translate`` of the unit text.

``POST /__stub__`` with ``{"mode": "ok" | "echo" | "down", "delay": <seconds>}`` changes the
mode (start value ``ok``) and the time of each chat answer (start value 0). In ``echo`` the chat
answer is the unit text itself. In ``down`` each other path closes the connection with no answer.

Usage, from the repository root: ``uv run --no-sync python frontend/web/e2e/real/stub_engine.py``
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from tests.unit.fake_engine import fake_translate, token_count, unit_text

MODEL = "stub-model"
MAX_MODEL_LEN = 2048
MODES = ("ok", "echo", "down")


class State:
    """The mode and the delay of the stub; the handler threads share them."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.mode = "ok"
        self.delay_s = 0.0

    def read(self) -> tuple[str, float]:
        with self.lock:
            return self.mode, self.delay_s

    def set(self, mode: str, delay_s: float) -> None:
        with self.lock:
            self.mode = mode
            self.delay_s = delay_s


STATE = State()


def prompt_text(payload: dict[str, Any]) -> str:
    """The system and user text of a request, as the fake engine counts it."""
    messages = payload["messages"]
    return str(messages[0]["content"]) + str(messages[1]["content"])


def chat_answer(payload: dict[str, Any], mode: str) -> dict[str, Any]:
    """The body of a chat answer for the mode ``ok`` or ``echo``."""
    unit = unit_text(payload)
    content = unit if mode == "echo" else fake_translate(unit)
    return {
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": token_count(prompt_text(payload)),
            "completion_tokens": token_count(content),
        },
    }


class Handler(BaseHTTPRequestHandler):
    """One request to the stub. HTTP/1.1, so LTBridge can keep its connections open."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        """No log: a line per request is only noise in a test run."""

    def _body(self) -> dict[str, Any] | None:
        """The JSON object of the body; None for a body that is no JSON object."""
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            data = json.loads(raw or b"{}")
        except ValueError:  # Also a body that is not UTF-8.
            return None
        return data if isinstance(data, dict) else None

    def _send(self, status: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _down(self) -> bool:
        """In the mode ``down``: close the connection with no answer."""
        if STATE.read()[0] != "down":
            return False
        self.close_connection = True
        return True

    def do_GET(self) -> None:
        if self._down():
            return
        if self.path == "/v1/models":
            self._send(200, {"data": [{"id": MODEL, "max_model_len": MAX_MODEL_LEN}]})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:
        payload = self._body()
        if payload is None:
            self._send(400, {"error": "the body is not a JSON object"})
            return
        if self.path == "/__stub__":
            mode = payload.get("mode")
            delay = payload.get("delay", 0)
            is_number = isinstance(delay, int | float) and not isinstance(delay, bool)
            if mode not in MODES or not is_number or not math.isfinite(delay) or delay < 0:
                self._send(400, {"error": "mode is ok, echo or down; delay is 0 or more"})
                return
            STATE.set(str(mode), float(delay))
            self._send(200, {"mode": mode, "delay": float(delay)})
            return
        if self._down():
            return
        if self.path == "/tokenize":
            count = token_count(prompt_text(payload))
            self._send(200, {"count": count, "max_model_len": MAX_MODEL_LEN})
        elif self.path == "/v1/chat/completions":
            mode, delay_s = STATE.read()
            if delay_s > 0:
                time.sleep(delay_s)
            # The mode can be down now: an answer that was on its way when the engine stopped.
            if self._down():
                return
            self._send(200, chat_answer(payload, mode))
        else:
            self._send(404, {"error": "not found"})


class Server(ThreadingHTTPServer):
    """LTBridge opens up to ``--split-parallel`` connections at one time; the default queue is 5."""

    request_queue_size = 64


def main() -> None:
    parser = argparse.ArgumentParser(description="A stub engine for the browser tests.")
    parser.add_argument("--port", type=int, default=8999)
    args = parser.parse_args()
    server = Server(("127.0.0.1", args.port), Handler)
    server.daemon_threads = True
    print(f"stub engine on 127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
