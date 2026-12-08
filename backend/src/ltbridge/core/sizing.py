"""Sizing arithmetic for loss-proof translation: budget, prompt share, byte fit, output caps.

Pure functions, no I/O. The budget ``B`` is the smaller of the engine's ``max_model_len`` and
``split_max_tokens`` (a value of 0 or unknown is left out); ``T_max`` is the prompt's share of
``B`` after reserving room for an answer ``split_expansion`` times as long. A fixed allowance of
``ALLOWANCE_TOKENS`` covers the system prompt and chat template around the text.
"""

from __future__ import annotations

import math

ALLOWANCE_TOKENS: int = 256


def budget(engine_limit: int | None, split_max_tokens: int) -> int | None:
    """Return the smaller of the positive limits, or None when neither is positive."""
    values = [v for v in (engine_limit, split_max_tokens) if v is not None and v > 0]
    return min(values) if values else None


def prompt_share(budget: int, expansion: float) -> int:
    """Return ``T_max``: the largest prompt whose expanded answer still fits ``budget``."""
    return math.floor(budget / (1 + max(expansion, 0.0)))


def utf8_len(text: str) -> int:
    """Return the UTF-8 byte length of ``text``."""
    return len(text.encode("utf-8"))


def fits_by_bytes(text: str, t_max: int) -> bool:
    """True when the UTF-8 bytes of ``text`` plus the allowance are at most ``t_max``."""
    return utf8_len(text) + ALLOWANCE_TOKENS <= t_max


def byte_count(text: str) -> int:
    """Return the stand-in token count used when ``/tokenize`` is unavailable."""
    return utf8_len(text) + ALLOWANCE_TOKENS


def piece_chars(t_max: int, q_chars: int, count: int) -> int:
    """Return the characters per piece so each piece's count stays within ``t_max``."""
    return max(1, math.floor((t_max - ALLOWANCE_TOKENS) * q_chars / max(count, 1)))


def first_call_cap(cap: int | None, budget: int | None, count: int | None) -> int | None:
    """Return the first call's output limit: ``cap`` lowered to the room left in ``budget``."""
    if cap is None or budget is None or count is None:
        return cap
    return min(cap, max(budget - count, 1))


def unit_cap(
    count: int, budget: int | None, expansion: float, floor: int, llm_max_tokens: int = 0
) -> int:
    """Return a cut unit's output limit: expanded count, at least ``floor``, within budget.

    With ``budget`` unknown, a positive ``llm_max_tokens`` takes its place as the bound (as
    :func:`length_retry_cap` does), so a unit never asks for more than the operator's ceiling.
    """
    v = max(math.ceil(expansion * count), floor)
    if budget is not None:
        v = min(v, budget - count)
    elif llm_max_tokens > 0:
        v = min(v, llm_max_tokens)
    return max(v, 1)


def length_retry_cap(
    prompt_tokens: int, budget: int | None, expansion: float, llm_max_tokens: int
) -> int:
    """Return the output limit for a retry after a ``length`` finish."""
    allowed = math.ceil(expansion * prompt_tokens)
    if budget is not None:
        allowed = min(allowed, budget - prompt_tokens)
    elif llm_max_tokens > 0:
        allowed = min(allowed, llm_max_tokens)
    return max(allowed, 1)
