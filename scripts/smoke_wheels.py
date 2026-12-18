"""Install the two release wheels in a clean environment and open the page.

Standard library only. Command:

    smoke_wheels.py DIR

DIR holds the two wheels of the version in backend/pyproject.toml. In a
temporary folder outside the repository the script:

1. exports the locked dependencies of `ltbridge`, with hashes;
2. makes a new Python 3.12 environment;
3. installs the dependencies, then the two wheels, then runs `uv pip check`;
4. starts `ltbridge` with a model name, so that no engine is necessary;
5. waits for the page and checks each file of the page and /bridge/info.

Exit 1 with the problems and the output of the server on stderr.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import release_files as rf

ROOT = rf.ROOT
START_SECONDS = 30.0
REQUEST_SECONDS = 10.0


class _Answer:
    def __init__(self, status: int, content_type: str, body: bytes) -> None:
        self.status = status
        self.content_type = content_type
        self.body = body


def _get(url: str) -> _Answer:
    try:
        with urllib.request.urlopen(url, timeout=REQUEST_SECONDS) as resp:
            return _Answer(resp.status, resp.headers.get("Content-Type", ""), resp.read())
    except urllib.error.HTTPError as exc:
        with exc:
            return _Answer(exc.code, exc.headers.get("Content-Type", ""), exc.read())


def page_problems(base_url: str, page: dict[str, bytes], version: str) -> list[str]:
    """List the problems of the page and /bridge/info at base_url. Empty if all is correct."""
    base = base_url.rstrip("/")
    out: list[str] = []
    paths = ["/"] + [
        "/" + urllib.parse.quote(name) for name in sorted(page) if name != "index.html"
    ]
    for path in paths:
        name = "index.html" if path == "/" else urllib.parse.unquote(path[1:])
        try:
            answer = _get(base + path)
        except (urllib.error.URLError, OSError) as exc:
            out.append(f"GET {path} failed: {exc}")
            continue
        if answer.status != 200:
            out.append(f"GET {path} gave {answer.status}, expected 200")
            continue
        if path == "/" and not answer.content_type.startswith("text/html"):
            out.append(f"GET / gave type {answer.content_type!r}, expected text/html")
        if answer.body != page.get(name):
            out.append(f"GET {path} gave other bytes than {name} of the wheel")
    try:
        answer = _get(base + "/bridge/info")
    except (urllib.error.URLError, OSError) as exc:
        out.append(f"GET /bridge/info failed: {exc}")
        return out
    if answer.status != 200:
        out.append(f"GET /bridge/info gave {answer.status}, expected 200")
        return out
    try:
        found = json.loads(answer.body.decode("utf-8")).get("version")
    except (ValueError, AttributeError):
        out.append("GET /bridge/info gave no JSON object")
        return out
    if found != version:
        out.append(f"GET /bridge/info gave version {found!r}, expected {version!r}")
    return out


def _run(args: list[str], cwd: Path) -> None:
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(
            f"{' '.join(args)} ended with {result.returncode}\n{result.stdout}{result.stderr}"
        )


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _server_program(venv: Path) -> Path:
    if os.name == "nt":
        return venv / "Scripts" / "ltbridge.exe"
    return venv / "bin" / "ltbridge"


def _clean_environment() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("LTBRIDGE_") and key not in ("PYTHONPATH", "VIRTUAL_ENV")
    }


def _wait_for_page(base_url: str, server: subprocess.Popen[bytes]) -> bool:
    end = time.monotonic() + START_SECONDS
    while time.monotonic() < end:
        if server.poll() is not None:
            return False
        try:
            if _get(base_url + "/").status == 200:
                return True
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.25)
    return False


def _stop(server: subprocess.Popen[bytes]) -> None:
    if server.poll() is not None:
        return
    server.terminate()
    try:
        server.wait(timeout=10)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait(timeout=10)


def smoke(directory: Path, version: str, tmp: Path) -> list[str]:
    """Install the wheels of directory in tmp, start the server, and check the page."""
    wheels = [directory.resolve() / name for name in rf.wheel_names(version)]
    for wheel in wheels:
        if not wheel.is_file():
            return [f"{wheel.name} is missing in {directory}"]
    page = rf.page_in_wheel(wheels[1])
    requirements = tmp / "requirements.txt"
    venv = tmp / "venv"
    _run(
        [
            "uv", "export", "--locked", "--package", "ltbridge", "--no-dev",
            "--no-emit-workspace", "-o", str(requirements),
        ],
        ROOT,
    )  # fmt: skip
    _run(["uv", "venv", "--python", "3.12", str(venv)], tmp)
    _run(
        ["uv", "pip", "install", "--python", str(venv), "--require-hashes",
         "-r", str(requirements)],
        tmp,
    )  # fmt: skip
    _run(
        ["uv", "pip", "install", "--python", str(venv), "--no-deps", *map(str, wheels)],
        tmp,
    )
    _run(["uv", "pip", "check", "--python", str(venv)], tmp)

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    log_path = tmp / "server.log"
    args = [
        str(_server_program(venv)),
        "--llm-url", "http://127.0.0.1:9",
        "--llm-model", "smoke",
        "--host", "127.0.0.1",
        "--port", str(port),
    ]  # fmt: skip
    with log_path.open("wb") as log:
        server = subprocess.Popen(
            args, cwd=tmp, env=_clean_environment(), stdout=log, stderr=subprocess.STDOUT
        )
        try:
            if not _wait_for_page(base_url, server):
                found = [f"the server did not give the page in {START_SECONDS:.0f} s"]
            else:
                found = page_problems(base_url, page, version)
        finally:
            _stop(server)
    if found:
        output = log_path.read_text(encoding="utf-8", errors="replace")
        found.append(f"output of the server:\n{output}")
    return found


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: smoke_wheels.py DIR", file=sys.stderr)
        return 2
    directory = Path(args[0])
    version = rf.package_version()
    with tempfile.TemporaryDirectory(prefix="ltbridge-smoke-", ignore_cleanup_errors=True) as t:
        try:
            found = smoke(directory, version, Path(t))
        except (RuntimeError, OSError, zipfile.BadZipFile) as exc:
            found = [str(exc)]
    for line in found:
        print(line, file=sys.stderr)
    if not found:
        print(f"the page and /bridge/info of {version} are correct from a clean install")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
