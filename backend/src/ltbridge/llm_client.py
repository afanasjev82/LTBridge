"""Async OpenAI-compatible LLM API client.

Port of LTEngine's llm_api.rs — calls an external OpenAI-compatible server
(e.g. vLLM, llama-server, Ollama, OpenAI) to perform translation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import httpx

from .core import errors

#: Reasoning models (Qwen3, QwQ, DeepSeek-R1) wrap their chain of thought in
#: ``<think>...</think>``. Only a block that OPENS the reply counts — a literal
#: tag later in the text is translated content, not reasoning.
_THINK_OPEN = re.compile(r"\s*<think>")
_THINK_CLOSE = "</think>"

#: The share of a ``/tokenize`` call's own timeout it may wait for a pooled connection.
HELPER_POOL_SHARE = 0.75


def _strip_reasoning(content: str) -> str:
    """Drop a leading reasoning block from ``message.content``.

    Not in the Rust reference: it is a safety net for backends that leave
    thinking inline instead of moving it to ``reasoning_content``/``reasoning``
    (vLLM without ``--reasoning-parser``, LM Studio with reasoning separation
    turned off, llama-server with ``--reasoning-format none``). Three shapes:

    - ``<think>…</think>answer`` → ``answer``;
    - ``…</think>answer`` with no opening tag (the chat template opened
      ``<think>`` inside the generation prompt) → ``answer``;
    - ``<think>…`` never closed (cut off mid-thought, e.g. by ``max_tokens``)
      → :func:`errors.bad_response`: the whole reply is reasoning, and passing
      it through would hand the client the model's notes as a "translation".

    Content with no reasoning block is returned untouched.
    """
    close = content.find(_THINK_CLOSE)
    if _THINK_OPEN.match(content):
        if close == -1:
            raise errors.bad_response("reasoning block not terminated (missing </think>)")
        return content[close + len(_THINK_CLOSE) :].lstrip()
    if close != -1 and "<think>" not in content[:close]:
        return content[close + len(_THINK_CLOSE) :].lstrip()
    return content


def _is_valid_completion_shape(data: object) -> bool:
    """Return True iff ``data`` matches ``ChatCompletionResponse``'s strict shape.

    Mirrors serde's structural contract for llm_api.rs's
    ``ChatCompletionResponse { choices: Vec<Choice>, usage: Option<Usage> }`` /
    ``Choice { message: ResponseMessage, finish_reason: Option<String> }`` /
    ``ResponseMessage { content: String }``: the body must be a JSON object with
    a ``choices`` array, and every element of that array must itself be an
    object with a ``message`` object carrying a string ``content`` field.
    ``usage`` and ``finish_reason`` are optional (serde ``#[serde(default)]``):
    absent or ``null`` is fine (Option semantics), but final-review guard
    T6-10 closes a silent-200 gap — if PRESENT and non-null, each must match
    its Rust type (``usage`` -> an object/``Usage`` struct, ``finish_reason``
    -> a string) or the WHOLE deserialize fails in Rust
    (``response.json::<ChatCompletionResponse>()`` -> ``ApiError::Parse``,
    500), same as a malformed ``choices``/``message``/``content``. A
    wrong-typed ``usage``/``finish_reason`` used to slip through unchecked and
    200 here. ``usage``'s OWN inner fields (e.g. ``completion_tokens``) are
    NOT walked — nothing downstream reads them, so a nested type mismatch
    there remains an unaddressed edge (deferred). Deliberately does NOT check
    ``choices`` for non-emptiness — an empty-but-well-shaped list is the
    separate ``NoChoices`` case, checked by the caller once this returns True.
    """
    if not isinstance(data, dict) or "choices" not in data:
        return False
    if "usage" in data and data["usage"] is not None and not isinstance(data["usage"], dict):
        return False
    choices = data["choices"]
    if not isinstance(choices, list):
        return False
    for choice in choices:
        if not isinstance(choice, dict) or "message" not in choice:
            return False
        message = choice["message"]
        if not isinstance(message, dict) or "content" not in message:
            return False
        if not isinstance(message["content"], str):
            return False
        if (
            "finish_reason" in choice
            and choice["finish_reason"] is not None
            and not isinstance(choice["finish_reason"], str)
        ):
            return False
    return True


@dataclass(frozen=True)
class Completion:
    """One chat completion: the reply text plus what the engine said about it.

    ``finish_reason`` is the first choice's value (None when absent);
    ``prompt_tokens`` / ``completion_tokens`` come from ``usage`` and are None
    unless the engine reported a non-negative integer. ``reasoning_stripped`` is
    True when a reasoning block was taken off the reply (``text`` is then shorter
    than the engine's ``content``).

    ``cached_tokens`` (v0.6.0): the prompt tokens that the engine took from its prefix
    cache, from ``usage.prompt_tokens_details.cached_tokens``, else
    ``usage.prompt_cache_hit_tokens``; None when neither is a valid count or the count is
    above the prompt count (``docs/cost-headers.md``, "The counts of one answer").
    ``reasoning_tokens``: ``usage.completion_tokens_details.reasoning_tokens``; None when it
    is not a valid count or is above the output count. An empty detail object is "not known".
    """

    text: str
    finish_reason: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    reasoning_stripped: bool = False
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None


@dataclass(frozen=True)
class ModelInfo:
    """One read of ``GET /v1/models``.

    ``max_model_len``: of the row whose ``id`` is the client's model, else of the first row
    (None when that row has no positive integer limit). ``pricing``: the raw ``pricing`` value
    of the row whose ``id`` is ``model`` only (never of another row), None when there is no
    such row or member. ``model``: the client's model id at the time of the read.
    """

    max_model_len: int | None
    pricing: object
    model: str


@dataclass(frozen=True)
class TokenCount:
    """The engine's ``/tokenize`` answer: the prompt's token count and its context limit."""

    count: int
    max_model_len: int | None


class HelperCallError(Exception):
    """A helper call (``/tokenize``, ``GET /v1/models``) failed.

    ``status`` is the HTTP status of a non-2xx answer, else None (transport
    error, timeout, unusable body, or a client without the needed method).
    """

    def __init__(self, status: int | None) -> None:
        super().__init__(f"helper call failed (status {status})")
        self.status = status


def _count(value: object) -> int | None:
    """Return ``value`` when it is a non-negative int (bool excluded), else None."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _detail(usage: dict[str, Any], details: str, field: str) -> int | None:
    """``usage[details][field]`` when it is a valid count, else None (also for ``{}``/null)."""
    obj = usage.get(details)
    return _count(obj.get(field)) if isinstance(obj, dict) else None


def _not_above(value: int | None, limit: int | None) -> int | None:
    """``value``, or None when it or ``limit`` is not known or it is above ``limit``."""
    if value is None or limit is None or value > limit:
        return None
    return value


def _positive(value: object) -> int | None:
    """Return ``value`` when it is a positive int (bool excluded), else None."""
    count = _count(value)
    return count if count else None


def _bounded_timeout(client_timeout: object, limit_s: float) -> httpx.Timeout:
    """Cap every phase of ``client_timeout`` at ``limit_s`` (a None phase is unlimited).

    ``client_timeout`` is the client's ``timeout`` attribute: an :class:`httpx.Timeout`, or,
    for a duck-typed client, a number of seconds, None or anything else (read as unlimited).
    """

    def cap(phase: float | None) -> float:
        return limit_s if phase is None else min(phase, limit_s)

    if isinstance(client_timeout, (int, float)) and not isinstance(client_timeout, bool):
        return httpx.Timeout(cap(float(client_timeout)))
    if not isinstance(client_timeout, httpx.Timeout):
        return httpx.Timeout(limit_s)
    return httpx.Timeout(
        connect=cap(client_timeout.connect),
        read=cap(client_timeout.read),
        write=cap(client_timeout.write),
        pool=cap(client_timeout.pool),
    )


class LLMClient:
    """Async client for an OpenAI-compatible /v1/chat/completions endpoint."""

    def __init__(
        self,
        url: str,
        model: str = "",
        api_key: str = "",
        reasoning_effort: str = "",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.url = url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.reasoning_effort = reasoning_effort
        # Accept an externally-managed client (e.g. with connection pooling)
        # or create a private one if none is provided.
        self._external_client = http_client is not None
        self._client = http_client or httpx.AsyncClient(timeout=120.0)

    async def close(self) -> None:
        """Close the underlying HTTP client (no-op if externally managed)."""
        if not self._external_client:
            await self._client.aclose()

    def _auth_headers(self) -> dict[str, str]:
        if self.api_key:
            return {"Authorization": f"Bearer {self.api_key}"}
        return {}

    async def resolve_model(self) -> str:
        """Fetch the first available model from /v1/models and cache it."""
        endpoint = f"{self.url}/v1/models"
        response = await self._client.get(endpoint, headers=self._auth_headers())
        response.raise_for_status()
        data = response.json()
        models = data.get("data", [])
        if not models:
            raise RuntimeError("No models available on the LLM server")
        self.model = models[0]["id"]
        return self.model

    async def translate(self, system: str, user: str, max_tokens: int | None = None) -> str:
        """Run a chat completion and return the assistant's reply text.

        Raises:
            errors.LlmError: on any upstream failure (transport, non-2xx
                status, unparseable body, or an empty ``choices`` list) — the
                taxonomy transcribed from ``llm_api.rs::ApiError``.
        """
        return (await self.complete(system, user, max_tokens)).text

    async def complete(
        self,
        system: str,
        user: str,
        max_tokens: int | None = None,
        *,
        timeout_s: float | None = None,
    ) -> Completion:
        """Run a chat completion; return the reply text, ``finish_reason`` and usage.

        Sends exactly the payload :meth:`translate` always sent. With
        ``timeout_s`` set, every phase of the client's timeout is capped at it;
        with None, no ``timeout`` argument reaches ``post`` (the client's own
        timeout applies, as in v0.1.6).

        Raises:
            errors.LlmError: as :meth:`translate`.
        """
        endpoint = f"{self.url}/v1/chat/completions"
        payload: dict[str, object] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.0,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        # Opt-in, so the default payload stays byte-identical to Rust's. vLLM maps
        # "none" onto enable_thinking=false itself; LM Studio honours only this
        # field and ignores chat_template_kwargs entirely.
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort

        extra: dict[str, Any] = {}
        if timeout_s is not None:
            extra["timeout"] = _bounded_timeout(getattr(self._client, "timeout", None), timeout_s)

        try:
            response = await self._client.post(
                endpoint,
                json=payload,
                headers=self._auth_headers(),
                **extra,
            )
        except httpx.InvalidURL as exc:
            # Not an httpx.HTTPError subclass (it's a plain Exception), so it
            # would otherwise escape translate() as a non-LlmError. Rust has no
            # equivalent failure mode pre-request (a malformed --llm-url fails
            # reqwest::Client construction at startup, not per-request), so this
            # is mapped to the same bucket as a connect failure: unreachable.
            raise errors.unreachable(str(exc)) from exc
        except httpx.HTTPError as exc:
            raise errors.map_llm_failure(exc) from exc

        if not response.is_success:
            raise errors.remote_status(response.status_code, response.text)

        def _parse_error() -> errors.LlmError:
            # Mirrors reqwest's ``error decoding response body for url (<url>)``
            # template verbatim, substituting this instance's own upstream URL —
            # the only part of the observed Rust text that is inherently
            # per-instance (see errors.py's module docstring / task-6 report).
            # Confirmed empirically (Fix wave 2) that Rust emits this EXACT
            # generic message for every completion-body deserialize failure —
            # a JSON-syntax error AND every structural mismatch against the
            # strict ChatCompletionResponse shape (missing `choices`, a choice
            # without `message`, a message without `content`, `content: null`,
            # a non-object body) alike. There is no interpolated serde detail
            # (e.g. "missing field `choices`") in the observed text — reqwest's
            # Response::json() decode-error Display doesn't include the source
            # chain. See .superpowers/sdd/task-6-report.md, Fix wave 2.
            return errors.bad_response(f"error decoding response body for url ({response.url})")

        try:
            data = response.json()
        except ValueError as exc:
            raise _parse_error() from exc

        # Deserialize the WHOLE body into the strict completion shape before
        # ever looking at `choices`' contents — matches Rust's
        # `response.json::<ChatCompletionResponse>()`, which fails on any
        # structural mismatch (ApiError::Parse) BEFORE the NoChoices check.
        # `choices` present-but-empty is the only path to `empty_choices()`.
        if not _is_valid_completion_shape(data):
            raise _parse_error()

        choices = data["choices"]
        if not choices:
            raise errors.empty_choices()
        content = choices[0]["message"]["content"]
        text = _strip_reasoning(content)
        usage = data.get("usage") or {}
        prompt_tokens = _count(usage.get("prompt_tokens"))
        completion_tokens = _count(usage.get("completion_tokens"))
        # The first field in order with a valid value gives the cached count.
        cached = _detail(usage, "prompt_tokens_details", "cached_tokens")
        if cached is None:
            cached = _count(usage.get("prompt_cache_hit_tokens"))
        reasoning = _detail(usage, "completion_tokens_details", "reasoning_tokens")
        return Completion(
            text=text,
            finish_reason=choices[0].get("finish_reason"),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            reasoning_stripped=text != content,
            cached_tokens=_not_above(cached, prompt_tokens),
            reasoning_tokens=_not_above(reasoning, completion_tokens),
        )

    async def tokenize(self, system: str, user: str, *, timeout_s: float) -> TokenCount:
        """Count the prompt's tokens with the engine's ``POST /tokenize``.

        The messages and chat-template switches match :meth:`complete`, so the
        count is the prompt the engine would see. The wait for a pooled connection
        is :data:`HELPER_POOL_SHARE` of ``timeout_s``, so a full pool shows as
        :class:`httpx.PoolTimeout` (the error's ``__cause__``) before a caller's
        own ``timeout_s`` bound fires.

        Raises:
            HelperCallError: with the HTTP status of a non-2xx answer, or with
                None for any other failure (transport, timeout, unusable body,
                a count that is not a non-negative integer).
        """
        payload: dict[str, object] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "add_generation_prompt": True,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        try:
            response = await self._client.post(
                f"{self.url}/tokenize",
                json=payload,
                headers=self._auth_headers(),
                timeout=httpx.Timeout(timeout_s, pool=timeout_s * HELPER_POOL_SHARE),
            )
            data = self._helper_json(response)
            count = _count(data.get("count"))
            max_model_len = _positive(data.get("max_model_len"))
        except HelperCallError:
            raise
        except Exception as exc:
            raise HelperCallError(None) from exc
        if count is None:
            raise HelperCallError(None)
        return TokenCount(count=count, max_model_len=max_model_len)

    async def read_model_limit(self, *, timeout_s: float) -> int | None:
        """Read the served model's ``max_model_len`` from ``GET /v1/models``.

        Picks the row whose ``id`` is this client's model, else the first row.
        Returns None when that row carries no positive integer limit.

        Raises:
            HelperCallError: as :meth:`tokenize`; also when ``data`` is not a
                non-empty list of objects.
        """
        return (await self.read_model_info(timeout_s=timeout_s)).max_model_len

    async def read_model_info(self, *, timeout_s: float) -> ModelInfo:
        """Read ``GET /v1/models`` once: the limit of :meth:`read_model_limit` and the raw
        ``pricing`` of the row whose ``id`` is this client's model (no first-row fallback).

        Raises:
            HelperCallError: as :meth:`read_model_limit`.
        """
        model = self.model
        try:
            response = await self._client.get(
                f"{self.url}/v1/models",
                headers=self._auth_headers(),
                timeout=httpx.Timeout(timeout_s),
            )
            rows = self._helper_json(response)["data"]
            if not isinstance(rows, list) or not rows:
                raise HelperCallError(None)
            # A row without a string id is no row of the model, also when the model is None.
            own = next((r for r in rows if isinstance(r.get("id"), str) and r["id"] == model), None)
            row = rows[0] if own is None else own
            return ModelInfo(
                max_model_len=_positive(row.get("max_model_len")),
                pricing=None if own is None else own.get("pricing"),
                model=model,
            )
        except HelperCallError:
            raise
        except Exception as exc:
            raise HelperCallError(None) from exc

    @staticmethod
    def _helper_json(response: httpx.Response) -> Any:
        """Return a helper answer's JSON object; a non-2xx answer raises with its status."""
        if not response.is_success:
            raise HelperCallError(response.status_code)
        data = response.json()
        if not isinstance(data, dict):
            raise HelperCallError(None)
        return data
