"""Unit coverage for the engine client's completion details and helper calls.

``complete`` returns the reply text with ``finish_reason`` and token usage;
``translate`` delegates to it. ``tokenize`` and ``read_model_limit`` are the
helper calls (``POST /tokenize``, ``GET /v1/models``) that report failures as
:class:`HelperCallError` and never as :class:`LlmError`.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from ltbridge.core.errors import LlmError
from ltbridge.llm_client import Completion, HelperCallError, LLMClient, TokenCount

_OK_BODY: dict[str, Any] = {"choices": [{"message": {"content": "T"}, "finish_reason": "stop"}]}


class _CapturingClient:
    """Duck-types httpx.AsyncClient's ``post``/``get``; records ``(url, kwargs)``."""

    def __init__(
        self,
        status: int = 200,
        body: Any = None,
        *,
        text: str | None = None,
        raises: Exception | None = None,
        timeout: httpx.Timeout | None = None,
    ) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._status = status
        self._body = _OK_BODY if body is None else body
        self._text = text
        self._raises = raises
        self.timeout = timeout

    def _answer(self, method: str, url: str, kwargs: dict[str, Any]) -> httpx.Response:
        self.calls.append((url, kwargs))
        if self._raises is not None:
            raise self._raises
        request = httpx.Request(method, url)
        if self._text is not None:
            return httpx.Response(self._status, text=self._text, request=request)
        return httpx.Response(self._status, json=self._body, request=request)

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:
        return self._answer("POST", url, kwargs)

    async def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return self._answer("GET", url, kwargs)


class _PostOnlyClient:
    """A duck-typed client with ``post`` but no ``get``."""

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:
        raise AssertionError("not used")


class _GetOnlyClient:
    """A duck-typed client with ``get`` but no ``post``."""

    async def get(self, url: str, **kwargs: Any) -> httpx.Response:
        raise AssertionError("not used")


def _llm(http: object, model: str = "m") -> LLMClient:
    return LLMClient(url="http://127.0.0.1:1", model=model, http_client=http)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# complete / translate
# ---------------------------------------------------------------------------


async def test_complete_sends_the_same_payload_as_translate() -> None:
    http = _CapturingClient()
    llm = _llm(http)
    await llm.translate("sys", "usr", 77)
    await llm.complete("sys", "usr", 77)
    first, second = http.calls[0][1]["json"], http.calls[1][1]["json"]
    assert first == second
    assert list(second) == [
        "model",
        "messages",
        "temperature",
        "chat_template_kwargs",
        "max_tokens",
    ]
    assert http.calls[0][0] == http.calls[1][0] == "http://127.0.0.1:1/v1/chat/completions"


async def test_complete_returns_finish_reason_and_usage() -> None:
    body = {
        "choices": [{"message": {"content": "T"}, "finish_reason": "length"}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 34},
    }
    result = await _llm(_CapturingClient(body=body)).complete("sys", "usr")
    assert result == Completion(
        text="T", finish_reason="length", prompt_tokens=12, completion_tokens=34
    )


async def test_complete_missing_finish_and_usage_are_none() -> None:
    body: dict[str, Any] = {"choices": [{"message": {"content": "T"}}]}
    result = await _llm(_CapturingClient(body=body)).complete("sys", "usr")
    assert result == Completion(
        text="T", finish_reason=None, prompt_tokens=None, completion_tokens=None
    )

    body = {
        "choices": [{"message": {"content": "T"}}],
        "usage": {"prompt_tokens": True, "completion_tokens": -1},
    }
    result = await _llm(_CapturingClient(body=body)).complete("sys", "usr")
    assert result.prompt_tokens is None
    assert result.completion_tokens is None


async def test_complete_errors_match_translate() -> None:
    for call in ("translate", "complete"):
        llm = _llm(_CapturingClient(status=502, text="bad gateway"))
        with pytest.raises(LlmError) as exc_info:
            await getattr(llm, call)("sys", "usr")
        assert exc_info.value.http_status == 503
        assert exc_info.value.message == "LLM API returned status 502: bad gateway"
        assert exc_info.value.upstream_status == 502

        llm = _llm(_CapturingClient(text="garbage{"))
        with pytest.raises(LlmError) as exc_info:
            await getattr(llm, call)("sys", "usr")
        assert exc_info.value.http_status == 500
        assert exc_info.value.message.startswith("LLM API response parse error: ")


async def test_complete_timeout_bounds_every_phase() -> None:
    def phases(t: httpx.Timeout) -> tuple[float | None, ...]:
        return (t.connect, t.read, t.write, t.pool)

    http = _CapturingClient(timeout=httpx.Timeout(360.0))
    await _llm(http).complete("sys", "usr", timeout_s=10.0)
    assert phases(http.calls[0][1]["timeout"]) == (10.0, 10.0, 10.0, 10.0)

    http = _CapturingClient(timeout=httpx.Timeout(5.0))
    await _llm(http).complete("sys", "usr", timeout_s=10.0)
    assert phases(http.calls[0][1]["timeout"]) == (5.0, 5.0, 5.0, 5.0)

    http = _CapturingClient(timeout=httpx.Timeout(None))
    await _llm(http).complete("sys", "usr", timeout_s=10.0)
    assert phases(http.calls[0][1]["timeout"]) == (10.0, 10.0, 10.0, 10.0)

    http = _CapturingClient(timeout=httpx.Timeout(360.0, read=3.0, pool=None))
    await _llm(http).complete("sys", "usr", timeout_s=10.0)
    assert phases(http.calls[0][1]["timeout"]) == (10.0, 3.0, 10.0, 10.0)

    http = _CapturingClient()
    await _llm(http).complete("sys", "usr")
    assert "timeout" not in http.calls[0][1]


async def test_translate_passes_no_timeout_kwarg() -> None:
    http = _CapturingClient(timeout=httpx.Timeout(360.0))
    assert await _llm(http).translate("sys", "usr") == "T"
    assert "timeout" not in http.calls[0][1]


# ---------------------------------------------------------------------------
# tokenize
# ---------------------------------------------------------------------------


async def test_tokenize_body_and_result() -> None:
    http = _CapturingClient(body={"count": 57, "max_model_len": 8192, "tokens": [1, 2]})
    result = await _llm(http).tokenize("sys", "usr", timeout_s=2.0)
    assert result == TokenCount(57, 8192)
    url, kwargs = http.calls[0]
    assert url.endswith("/tokenize")
    assert url == "http://127.0.0.1:1/tokenize"
    assert kwargs["json"] == {
        "model": "m",
        "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "usr"},
        ],
        "add_generation_prompt": True,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    timeout = kwargs["timeout"]
    assert (timeout.connect, timeout.read, timeout.write, timeout.pool) == (2.0, 2.0, 2.0, 1.5)


async def test_complete_timeout_with_a_duck_typed_client_timeout() -> None:
    def phases(t: httpx.Timeout) -> tuple[float | None, ...]:
        return (t.connect, t.read, t.write, t.pool)

    for client_timeout, expected in ((5.0, 5.0), (60, 10.0), (None, 10.0), ("x", 10.0)):
        http = _CapturingClient()
        http.timeout = client_timeout  # type: ignore[assignment]
        await _llm(http).complete("sys", "usr", timeout_s=10.0)
        assert phases(http.calls[0][1]["timeout"]) == (expected,) * 4


async def test_complete_reports_a_stripped_reasoning_block() -> None:
    for content, text, stripped in (
        ("T", "T", False),
        ("<think>notes</think>T", "T", True),
        ("notes</think>T", "T", True),
        ("A <think>later</think> B", "A <think>later</think> B", False),
    ):
        body = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
        done = await _llm(_CapturingClient(body=body)).complete("sys", "usr")
        assert (done.text, done.reasoning_stripped) == (text, stripped)
        assert await _llm(_CapturingClient(body=body)).translate("sys", "usr") == text


async def test_tokenize_max_model_len_absent_or_bad_is_none() -> None:
    for extra in ({}, {"max_model_len": 0}, {"max_model_len": True}, {"max_model_len": "8"}):
        http = _CapturingClient(body={"count": 3, **extra})
        assert await _llm(http).tokenize("s", "u", timeout_s=2.0) == TokenCount(3, None)


async def test_tokenize_sends_auth_headers() -> None:
    http = _CapturingClient(body={"count": 1})
    llm = LLMClient(url="http://127.0.0.1:1", model="m", api_key="k", http_client=http)  # type: ignore[arg-type]
    await llm.tokenize("s", "u", timeout_s=2.0)
    assert http.calls[0][1]["headers"] == {"Authorization": "Bearer k"}


async def test_tokenize_404_raises_with_status() -> None:
    http = _CapturingClient(status=404, body={"detail": "Not Found"})
    with pytest.raises(HelperCallError) as exc_info:
        await _llm(http).tokenize("s", "u", timeout_s=2.0)
    assert exc_info.value.status == 404


async def test_tokenize_transport_error_raises_without_status() -> None:
    http = _CapturingClient(raises=httpx.ConnectError("refused"))
    with pytest.raises(HelperCallError) as exc_info:
        await _llm(http).tokenize("s", "u", timeout_s=2.0)
    assert exc_info.value.status is None
    assert isinstance(exc_info.value.__cause__, httpx.ConnectError)


async def test_tokenize_bad_count_raises() -> None:
    for body in ({"count": "x"}, {"count": True}, {"count": -1}, {}, [1, 2]):
        http = _CapturingClient(body=body)
        with pytest.raises(HelperCallError) as exc_info:
            await _llm(http).tokenize("s", "u", timeout_s=2.0)
        assert exc_info.value.status is None

    http = _CapturingClient(text="not json")
    with pytest.raises(HelperCallError) as exc_info:
        await _llm(http).tokenize("s", "u", timeout_s=2.0)
    assert exc_info.value.status is None


async def test_tokenize_on_client_without_post_attribute_raises_helper_error() -> None:
    with pytest.raises(HelperCallError) as exc_info:
        await _llm(_GetOnlyClient()).tokenize("s", "u", timeout_s=2.0)
    assert exc_info.value.status is None
    assert isinstance(exc_info.value.__cause__, AttributeError)


# ---------------------------------------------------------------------------
# read_model_limit
# ---------------------------------------------------------------------------


async def test_read_model_limit_picks_served_model_row() -> None:
    rows = [{"id": "a", "max_model_len": 4096}, {"id": "m", "max_model_len": 32768}]
    http = _CapturingClient(body={"data": rows})
    assert await _llm(http, model="m").read_model_limit(timeout_s=2.0) == 32768
    url, kwargs = http.calls[0]
    assert url == "http://127.0.0.1:1/v1/models"
    timeout = kwargs["timeout"]
    assert (timeout.connect, timeout.read, timeout.write, timeout.pool) == (2.0, 2.0, 2.0, 2.0)

    http = _CapturingClient(body={"data": rows})
    assert await _llm(http, model="zz").read_model_limit(timeout_s=2.0) == 4096

    for row in ({"id": "m"}, {"id": "m", "max_model_len": True}, {"id": "m", "max_model_len": 0}):
        http = _CapturingClient(body={"data": [row]})
        assert await _llm(http).read_model_limit(timeout_s=2.0) is None


async def test_read_model_limit_failures_raise_helper_error() -> None:
    http = _CapturingClient(status=405, body={})
    with pytest.raises(HelperCallError) as exc_info:
        await _llm(http).read_model_limit(timeout_s=2.0)
    assert exc_info.value.status == 405

    for client in (
        _CapturingClient(raises=httpx.ReadTimeout("slow")),
        _CapturingClient(text="not json"),
        _CapturingClient(body={"data": []}),
        _CapturingClient(body={"data": "x"}),
        _CapturingClient(body=[1]),
    ):
        with pytest.raises(HelperCallError) as exc_info:
            await _llm(client).read_model_limit(timeout_s=2.0)
        assert exc_info.value.status is None


async def test_read_model_limit_on_client_without_get_raises_helper_error() -> None:
    with pytest.raises(HelperCallError) as exc_info:
        await _llm(_PostOnlyClient()).read_model_limit(timeout_s=2.0)
    assert exc_info.value.status is None
    assert isinstance(exc_info.value.__cause__, AttributeError)
