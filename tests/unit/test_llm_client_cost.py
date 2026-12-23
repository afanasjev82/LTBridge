"""The counts of one answer (cost protocol 1, ``docs/cost-headers.md``) and the model-list read.

``LLMClient.complete`` keeps the cached and the reasoning counts of each answer; a missing or
empty detail is "not known", never 0. ``read_model_info`` gives the raw ``pricing`` of the row of
the client's model id only, never of another row.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from ltbridge.llm_client import LLMClient, ModelInfo


class _Engine:
    """Answers one chat call with ``usage`` and ``GET /v1/models`` with ``rows``."""

    def __init__(self, usage: Any = None, rows: list[Any] | None = None) -> None:
        self.usage = usage
        self.rows = rows or []

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:
        body: dict[str, Any] = {"choices": [{"message": {"content": "T"}}]}
        if self.usage is not None:
            body["usage"] = self.usage
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    async def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(200, json={"data": self.rows}, request=httpx.Request("GET", url))


def _llm(engine: _Engine, model: str = "m") -> LLMClient:
    return LLMClient(url="http://e", model=model, http_client=engine)  # type: ignore[arg-type]


async def _counts(usage: Any) -> tuple[int | None, int | None]:
    done = await _llm(_Engine(usage)).complete("s", "u")
    return done.cached_tokens, done.reasoning_tokens


BASE = {"prompt_tokens": 603, "completion_tokens": 600}


@pytest.mark.parametrize(
    ("extra", "cached"),
    [
        ({"prompt_tokens_details": {"cached_tokens": 576}}, 576),
        ({"prompt_cache_hit_tokens": 576}, 576),
        # The first field in order with a valid value gives the count.
        ({"prompt_tokens_details": {"cached_tokens": 10}, "prompt_cache_hit_tokens": 20}, 10),
        ({"prompt_tokens_details": {"cached_tokens": None}, "prompt_cache_hit_tokens": 20}, 20),
        ({"prompt_tokens_details": {}, "prompt_cache_hit_tokens": 20}, 20),
        ({"prompt_tokens_details": {}}, None),
        ({"prompt_tokens_details": None}, None),
        ({"prompt_tokens_details": {"cached_tokens": True}}, None),
        ({"prompt_tokens_details": {"cached_tokens": -1}}, None),
        ({"prompt_tokens_details": {"cached_tokens": 1.0}}, None),
        ({"prompt_tokens_details": {"cached_tokens": "5"}}, None),
        ({"prompt_tokens_details": {"cached_tokens": 0}}, 0),
        # Above the prompt count: not known (the computation case "cached too large").
        ({"prompt_tokens_details": {"cached_tokens": 700}}, None),
        ({"prompt_tokens_details": {"cached_tokens": 603}}, 603),
        ({}, None),
    ],
)
async def test_the_cached_count(extra: dict[str, Any], cached: int | None) -> None:
    """MUTATION: an empty detail object read as 0 -> observed red.
    MUTATION: the above-the-prompt test removed (``_not_above``) -> observed red (700)."""
    assert (await _counts({**BASE, **extra}))[0] == cached


@pytest.mark.parametrize(
    ("extra", "reasoning"),
    [
        ({"completion_tokens_details": {"reasoning_tokens": 85}}, 85),
        ({"completion_tokens_details": {"reasoning_tokens": 0}}, 0),
        ({"completion_tokens_details": {}}, None),
        ({"completion_tokens_details": None}, None),
        ({"completion_tokens_details": {"reasoning_tokens": False}}, None),
        ({"completion_tokens_details": {"reasoning_tokens": 601}}, None),
        ({"reasoning_tokens": 85}, None),
    ],
)
async def test_the_reasoning_count(extra: dict[str, Any], reasoning: int | None) -> None:
    assert (await _counts({**BASE, **extra}))[1] == reasoning


async def test_no_prompt_count_gives_no_cached_count() -> None:
    usage = {"completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": 3}}
    assert await _counts(usage) == (None, None)
    assert await _counts(None) == (None, None)


async def test_read_model_info_takes_the_pricing_of_the_own_row_only() -> None:
    """MUTATION: the pricing of ``rows[0]`` used when no row has the model id -> observed red."""
    rows = [
        {"id": "other", "max_model_len": 4096, "pricing": {"prompt": "1"}},
        {"id": "m", "max_model_len": 8192, "pricing": {"prompt": "2"}},
    ]
    assert await _llm(_Engine(rows=rows)).read_model_info(timeout_s=1.0) == ModelInfo(
        8192, {"prompt": "2"}, "m"
    )
    got = await _llm(_Engine(rows=rows), model="zz").read_model_info(timeout_s=1.0)
    # The limit keeps its first-row fallback; the price never takes another row.
    assert got == ModelInfo(4096, None, "zz")
    assert await _llm(_Engine(rows=rows), model="zz").read_model_limit(timeout_s=1.0) == 4096


@pytest.mark.parametrize("bad", [{}, {"id": None}])
async def test_a_row_without_a_string_id_is_no_row_of_the_model(bad: dict[str, Any]) -> None:
    """``resolve_model`` leaves the client with the model None when the first id is ``null``.

    MUTATION: the ``isinstance`` test of the row id removed -> observed red (2 cases)."""
    llm = _llm(_Engine(rows=[{**bad, "max_model_len": 4096, "pricing": {"prompt": "1"}}]))
    llm.model = None  # type: ignore[assignment]
    assert (await llm.read_model_info(timeout_s=1.0)).pricing is None
