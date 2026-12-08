"""Server configuration dataclass."""

from __future__ import annotations

import os
from dataclasses import dataclass


def env_flag(name: str, default: bool) -> bool:
    """Read a boolean environment variable: true iff its stripped, lower-cased value is
    one of ``1``, ``true``, ``on``, ``yes``; unset gives ``default``."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "on", "yes")


@dataclass
class Config:
    """Runtime configuration for ltbridge, sourced from CLI arguments."""

    llm_url: str
    host: str = "0.0.0.0"
    port: int = 5050
    char_limit: int = 5000
    api_key: str = ""
    llm_api_key: str = ""
    llm_model: str = ""     # empty = auto-resolved from /v1/models
    llm_max_tokens: int = 0
    llm_chars_per_token: float = 0.0
    llm_max_tokens_mult: float = 0.0
    llm_max_tokens_floor: int = 64
    llm_timeout: float = 120.0
    llm_reasoning_effort: str = ""  # empty = `reasoning_effort` omitted from requests
    verbose: bool = False
    # Opt-in (v0.1.5, Python-only): a slow-failure fallback body also carries
    # `"fallback": "llm_timeout" | "llm_error"`. Off = Rust's bytes. Last field,
    # so a positional Config(...) built by an embedder keeps its meaning.
    mark_fallback: bool = False
    # Loss-proof translation (v0.2.0). Appended last so a positional Config(...) keeps
    # its meaning. `split_enabled=False` restores v0.1.6 behaviour exactly.
    split_enabled: bool = True
    split_max_tokens: int = 0       # 0 = the engine's max_model_len alone
    split_expansion: float = 3.5
    split_parallel: int = 4
    split_max_calls: int = 64
    split_deadline_s: float = 300.0  # 0 = no limit in LTBridge

    @classmethod
    def from_env(cls) -> Config:
        """Rebuild a Config from the LTBRIDGE_* environment variables.

        Used by `app.app_factory()` inside a Granian worker process, which on
        Windows/macOS is spawned via `multiprocessing`'s 'spawn' start method (no
        fork) and therefore cannot receive a live Config/Litestar object across the
        process boundary — see the comment in `__main__.py` next to the Granian(...)
        call for the full explanation. `__main__.py` sets these variables from the
        parsed CLI args before starting Granian.
        """
        return cls(
            llm_url=os.environ["LTBRIDGE_LLM_URL"],
            host=os.environ.get("LTBRIDGE_HOST", "0.0.0.0"),
            port=int(os.environ.get("LTBRIDGE_PORT", "5050")),
            char_limit=int(os.environ.get("LTBRIDGE_CHAR_LIMIT", "5000")),
            api_key=os.environ.get("LTBRIDGE_API_KEY", ""),
            llm_api_key=os.environ.get("LTBRIDGE_LLM_API_KEY", ""),
            llm_model=os.environ.get("LTBRIDGE_LLM_MODEL", ""),
            llm_max_tokens=int(os.environ.get("LTBRIDGE_LLM_MAX_TOKENS", "0")),
            llm_chars_per_token=float(os.environ.get("LTBRIDGE_LLM_CHARS_PER_TOKEN", "0.0")),
            llm_max_tokens_mult=float(os.environ.get("LTBRIDGE_LLM_MAX_TOKENS_MULT", "0.0")),
            llm_max_tokens_floor=int(os.environ.get("LTBRIDGE_LLM_MAX_TOKENS_FLOOR", "64")),
            llm_timeout=float(os.environ.get("LTBRIDGE_LLM_TIMEOUT", "120.0")),
            llm_reasoning_effort=os.environ.get("LTBRIDGE_LLM_REASONING_EFFORT", ""),
            verbose=os.environ.get("LTBRIDGE_VERBOSE", "") == "1",
            mark_fallback=os.environ.get("LTBRIDGE_MARK_FALLBACK", "") == "1",
            split_enabled=env_flag("LTBRIDGE_SPLIT", True),
            split_max_tokens=int(os.environ.get("LTBRIDGE_SPLIT_MAX_TOKENS", "0")),
            split_expansion=float(os.environ.get("LTBRIDGE_SPLIT_EXPANSION", "3.5")),
            split_parallel=int(os.environ.get("LTBRIDGE_SPLIT_PARALLEL", "4")),
            split_max_calls=int(os.environ.get("LTBRIDGE_SPLIT_MAX_CALLS", "64")),
            split_deadline_s=float(os.environ.get("LTBRIDGE_SPLIT_DEADLINE_S", "300")),
        )
