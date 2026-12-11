"""``respond_with_stats`` under a real Granian server (the server of LTBridge).

Two properties of Granian that ``respond_with_stats`` depends on, pinned in
the repository (before, only a throwaway probe showed them):

1. A pending ``receive()`` that is cancelled does not lose a later
   ``http.disconnect``. On the stream path, ``respond_with_stats`` cancels its
   watcher before it returns the ``Stream``; Litestar's own disconnect
   listener must still get the disconnect, so that the work is cancelled.
2. An application that raises ``asyncio.CancelledError`` (the one-response
   path, on a client disconnect) is handled by Granian: the worker stays up
   and serves the next request.

The test starts one Granian process with the app of ``_granian_stats_app.py``
on a free port of 127.0.0.1. No engine and no container. Each wait has a wide
deadline; no assertion is on speed.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_DEADLINE_S = 30.0


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _Server:
    def __init__(self, port: int, events: Path, proc: subprocess.Popen[bytes]) -> None:
        self.port = port
        self.events = events
        self.proc = proc

    def lines(self, tag: str) -> list[str]:
        if not self.events.exists():
            return []
        prefix = f"{tag} "
        text = self.events.read_text(encoding="utf-8")
        return [line[len(prefix) :] for line in text.splitlines() if line.startswith(prefix)]

    def wait_for(self, tag: str, event: str) -> list[str]:
        """Wait until ``event`` is in the lines of ``tag``; return the lines."""
        end = time.monotonic() + _DEADLINE_S
        while time.monotonic() < end:
            seen = self.lines(tag)
            if event in seen:
                return seen
            time.sleep(0.05)
        pytest.fail(f"no {event!r} for {tag!r}; events: {self.lines(tag)}")

    def open(self, tag: str, *, sleep: float, limit: float | None = None) -> socket.socket:
        """Send one POST and return the open socket (the response is not read)."""
        query = f"tag={tag}&sleep={sleep}"
        if limit is not None:
            query += f"&limit={limit}"
        body = b"abc"
        head = (
            f"POST /t?{query} HTTP/1.1\r\n"
            "Host: 127.0.0.1\r\n"
            "Content-Type: application/octet-stream\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Connection: close\r\n\r\n"
        ).encode("ascii")
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=_DEADLINE_S)
        sock.sendall(head + body)
        return sock


def _read_all(sock: socket.socket) -> bytes:
    chunks: list[bytes] = []
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)


#: Lines of ``server.log`` put in a failure message.
_LOG_TAIL_LINES = 40


def _log_tail(log: Path) -> str:
    """The last lines of ``log``, for a failure message."""
    if not log.exists():
        return "(no server.log)"
    lines = log.read_text(errors="replace").splitlines()
    return "\n".join(lines[-_LOG_TAIL_LINES:])


def _stop_process(proc: subprocess.Popen[bytes]) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _start(log: Path, env: dict[str, str]) -> tuple[int, subprocess.Popen[bytes]] | None:
    """Start Granian on a free port and wait until it listens.

    Returns None when the process exits during startup (for example, another process took
    the free port first), so the caller can try a new port. A server that does not listen
    before the deadline fails the test, with the last lines of ``server.log``.
    """
    port = _free_port()
    with log.open("ab") as log_handle:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "granian",
                "--interface",
                "asgi",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--workers",
                "1",
                "--working-dir",
                str(_HERE),
                "_granian_stats_app:app",
            ],
            env=env,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
        )
    end = time.monotonic() + _DEADLINE_S
    while True:
        if proc.poll() is not None:
            return None
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1.0).close()
            return port, proc
        except OSError:
            if time.monotonic() > end:
                _stop_process(proc)
                pytest.fail(f"granian did not listen on port {port}; server.log:\n{_log_tail(log)}")
            time.sleep(0.1)


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Server]:
    events = tmp_path_factory.mktemp("granian") / "events.txt"
    log = events.with_name("server.log")
    env = dict(os.environ, LTB_STATS_EVENTS=str(events))
    started = _start(log, env)
    if started is None:
        # One more time, on a new port.
        started = _start(log, env)
    if started is None:
        pytest.fail(f"granian exited during startup two times; server.log:\n{_log_tail(log)}")
    port, proc = started
    try:
        yield _Server(port, events, proc)
    finally:
        _stop_process(proc)


def test_a_cancelled_receive_does_not_lose_the_disconnect(server: _Server) -> None:
    """Stream path: the watcher's pending ``receive()`` is cancelled at the
    limit; the client leaves later; Litestar's listener still gets the
    disconnect, and the work is cancelled.

    MUTATION: in respond_with_stats, `finally: await _stop(watcher)` ->
    `finally: pass` (watcher not cancelled before the Stream return)
    -> observed red (`'receive-cancelled' in ['body-read']` failed: the
    watcher was still a reader when the Stream started).
    """
    sock = server.open("S", sleep=60.0, limit=0.3)
    try:
        sock.settimeout(_DEADLINE_S)
        first = sock.recv(65536)
        assert first.startswith(b"HTTP/1.1 200"), first
        # The Stream response started, so respond_with_stats has returned.
        assert "receive-cancelled" in server.lines("S")
        assert "work-cancelled" not in server.lines("S")
    finally:
        sock.close()
    seen = server.wait_for("S", "work-cancelled")
    assert "watcher-got:http.disconnect" not in seen
    assert "work-done" not in seen


def test_a_raised_cancelled_error_is_handled_by_granian(server: _Server) -> None:
    """One-response path: the client leaves while the work runs; the watcher
    gets the disconnect, the work is cancelled and respond_with_stats raises
    ``CancelledError``. Granian stays up and serves the next request with the
    statistics header.

    MUTATION: in respond_with_stats, `await _stop(task)` in the watcher branch
    -> `pass` -> observed red (no "work-cancelled"; the work ran to "work-done").
    """
    sock = server.open("D", sleep=60.0)
    try:
        server.wait_for("D", "body-read")
    finally:
        sock.close()
    seen = server.wait_for("D", "raised-cancelled")
    assert "watcher-got:http.disconnect" in seen
    assert "work-cancelled" in seen
    assert "work-done" not in seen

    assert server.proc.poll() is None
    next_sock = server.open("N", sleep=0.1)
    try:
        response = _read_all(next_sock)
    finally:
        next_sock.close()
    head, _, body = response.partition(b"\r\n\r\n")
    assert head.startswith(b"HTTP/1.1 200"), response
    assert b"x-translate-stats: 1" in head.lower()
    assert body == b'{"translatedText":"3"}'
    assert server.proc.poll() is None
