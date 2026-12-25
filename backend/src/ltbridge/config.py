"""Server configuration dataclass."""

from __future__ import annotations

import logging
import math
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

_N = TypeVar("_N", int, float)

_log = logging.getLogger("ltbridge.config")

_OFF_WORDS = frozenset({"0", "false", "off", "no"})
_ON_WORDS = frozenset({"1", "true", "on", "yes"})


def env_flag(name: str, default: bool) -> bool:
    """Read a boolean environment variable: true iff its stripped, lower-cased value is
    one of ``1``, ``true``, ``on``, ``yes``; unset gives ``default``."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "on", "yes")


def split_number(name: str, default: _N, parse: Callable[[str], _N]) -> _N:
    """Read one of the ``LTBRIDGE_SPLIT_*`` numbers with ``parse`` (``int`` or ``float``).

    Unset or blank gives ``default`` silently (a compose placeholder that renders empty); a
    value that does not parse gives ``default`` and one WARNING naming the variable, never its
    value. So no split number can stop the server from starting.
    """
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return parse(raw)
    except ValueError:
        _log.warning("%s is not a number: the default %s is used", name, default)
        return default


def split_flag(name: str = "LTBRIDGE_SPLIT") -> bool:
    """Read the loss-proof switch, failing safe: off only for an explicit ``0``, ``false``,
    ``off`` or ``no`` (case-insensitive, surrounding whitespace ignored).

    Unset, empty or any other value means on, so a placeholder or a typo never removes the
    protection; an unrecognised non-empty value logs one WARNING naming the variable.
    """
    raw = os.environ.get(name)
    if raw is None:
        return True
    value = raw.strip().lower()
    if value in _OFF_WORDS:
        return False
    if value and value not in _ON_WORDS:
        _log.warning("%s=%r is not one of 0/false/off/no or 1/true/on/yes: read as on", name, raw)
    return True


def html_flag(name: str, default: bool) -> bool:
    """Read one of the switches ``LTBRIDGE_HTML_TEXTS``, ``LTBRIDGE_HTML_SCRIPT_TEXTS`` and
    ``LTBRIDGE_COPY_SOURCE_STYLE``, failing to off.

    On for ``1``, ``true``, ``on``, ``yes``; off for ``0``, ``false``, ``off``, ``no``
    (case-insensitive, surrounding whitespace ignored). Unset or empty gives ``default``. Any
    other value gives off and one WARNING that names the variable, never its value: off of an
    HTML switch is the source text of v0.2.1, so a typo in a roll-back switch never leaves the
    feature on, and off of the style switch is the answer of the engine.
    """
    raw = os.environ.get(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if not value:
        return default
    if value in _ON_WORDS:
        return True
    if value not in _OFF_WORDS:
        _log.warning("%s is not one of 1/true/on/yes or 0/false/off/no: read as off", name)
    return False


@dataclass
class Config:
    """Runtime configuration for ltbridge, sourced from CLI arguments."""

    llm_url: str
    host: str = "0.0.0.0"
    port: int = 5050
    char_limit: int = 5000
    api_key: str = ""
    llm_api_key: str = ""
    llm_model: str = ""  # empty = auto-resolved from /v1/models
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
    # its meaning. `split_enabled=False` = one call and no checks, as v0.1.6.
    split_enabled: bool = True
    split_max_tokens: int = 0  # 0 = the engine's max_model_len alone
    split_expansion: float = 3.5
    split_parallel: int = 4
    split_max_calls: int = 64
    split_deadline_s: float = 300.0  # 0 = no limit in LTBridge
    # v0.3.0: translate the text attributes of the copied tags of HTML that is cut.
    # Off = the copied tags stay as v0.2.1 sends them. Appended last.
    html_texts: bool = True
    # v0.3.0: also translate the proven strings of scripts (only with html_texts on). Off =
    # each script keeps its source body. Appended last.
    html_script_texts: bool = False
    # v0.4.0: a client that sends `X-Translate-Stats: 1` gets the numbers of its request as
    # response headers. Off = the header is ignored. Appended last.
    stats_headers: bool = True
    # Largest text in UTF-8 bytes that `POST /translate_plan` accepts; 0 = no limit.
    # `/translate` keeps `char_limit`. Appended last.
    plan_char_limit: int = 5_000_000
    # v0.6.0: the configured price table of the cost headers (docs/cost-headers.md): JSON
    # text, or "@path" of a UTF-8 file; empty = no configured price. Read one time, when the
    # router is made. Appended last.
    prices: str = ""
    # v0.7.0: copy the last punctuation mark and the case of the source text to the answer, as
    # the Rust program does. Off = the answer as the engine wrote it, stripped at both ends.
    # Appended last.
    copy_source_style: bool = False

    def __post_init__(self) -> None:
        """Normalise the loss-proof settings and ``plan_char_limit``; nothing raises.

        A ``split_expansion`` or ``split_deadline_s`` that is not finite or is negative
        takes its default; a negative ``split_max_tokens`` is 0; ``split_parallel`` and
        ``split_max_calls`` are at least 1. A negative plan_char_limit takes its default, with
        one WARNING. Every other field is left as it is.
        """
        if not math.isfinite(self.split_expansion) or self.split_expansion < 0:
            self.split_expansion = 3.5
        if not math.isfinite(self.split_deadline_s) or self.split_deadline_s < 0:
            self.split_deadline_s = 300.0
        self.split_max_tokens = max(self.split_max_tokens, 0)
        self.split_parallel = max(self.split_parallel, 1)
        self.split_max_calls = max(self.split_max_calls, 1)
        if self.plan_char_limit < 0:
            _log.warning("plan_char_limit is negative: the default 5000000 is used")
            self.plan_char_limit = 5_000_000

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
            split_enabled=split_flag("LTBRIDGE_SPLIT"),
            split_max_tokens=split_number("LTBRIDGE_SPLIT_MAX_TOKENS", 0, int),
            split_expansion=split_number("LTBRIDGE_SPLIT_EXPANSION", 3.5, float),
            split_parallel=split_number("LTBRIDGE_SPLIT_PARALLEL", 4, int),
            split_max_calls=split_number("LTBRIDGE_SPLIT_MAX_CALLS", 64, int),
            split_deadline_s=split_number("LTBRIDGE_SPLIT_DEADLINE_S", 300.0, float),
            html_texts=html_flag("LTBRIDGE_HTML_TEXTS", True),
            html_script_texts=html_flag("LTBRIDGE_HTML_SCRIPT_TEXTS", False),
            stats_headers=split_flag("LTBRIDGE_STATS_HEADERS"),
            plan_char_limit=split_number("LTBRIDGE_PLAN_CHAR_LIMIT", 5_000_000, int),
            prices=os.environ.get("LTBRIDGE_PRICES", ""),
            copy_source_style=html_flag("LTBRIDGE_COPY_SOURCE_STYLE", False),
        )
