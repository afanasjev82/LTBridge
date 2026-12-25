"""CLI entry point for ltbridge.

Parses command-line arguments (mirroring LTEngine's --features api flags),
builds a Config, then starts a Granian ASGI server.
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .config import Config


def _build_parser() -> argparse.ArgumentParser:
    from .config import html_flag, split_flag, split_number

    p = argparse.ArgumentParser(
        prog="ltbridge",
        description="LibreTranslate-compatible translation server backed by an OpenAI-compatible LLM.",
    )
    p.add_argument(
        "--llm-url",
        required=True,
        metavar="URL",
        help="OpenAI-compatible API base URL (e.g. http://localhost:8000)",
    )
    p.add_argument(
        "--llm-model",
        default="",
        metavar="MODEL",
        help="Model name to use (auto-resolved from /v1/models if empty)",
    )
    p.add_argument(
        "--llm-api-key",
        default="",
        metavar="KEY",
        help="API key for the LLM server",
    )
    p.add_argument(
        "--host",
        default="0.0.0.0",
        metavar="HOST",
        help="Hostname to bind to (default: 0.0.0.0)",
    )
    p.add_argument(
        "--port",
        "-p",
        type=int,
        default=5050,
        metavar="PORT",
        help="Port to bind to (default: 5050)",
    )
    p.add_argument(
        "--char-limit",
        type=int,
        default=5000,
        metavar="N",
        help="Max characters per translation request (default: 5000)",
    )
    p.add_argument(
        "--api-key",
        default="",
        metavar="KEY",
        help="Optional API key to protect this server",
    )
    p.add_argument(
        "--llm-max-tokens",
        type=int,
        default=0,
        metavar="LLM_MAX_TOKENS",
        help="Maximum output tokens per LLM request (0 = no limit) (default: 0)",
    )
    p.add_argument(
        "--llm-chars-per-token",
        type=float,
        default=0.0,
        metavar="LLM_CHARS_PER_TOKEN",
        help="Dynamic cap (opt-in): characters-per-token divisor. The cap is active only "
        "when this, --llm-max-tokens, and --llm-max-tokens-mult are all > 0 (default: 0)",
    )
    p.add_argument(
        "--llm-max-tokens-mult",
        type=float,
        default=0.0,
        metavar="LLM_MAX_TOKENS_MULT",
        help="Dynamic cap (opt-in): output safety multiple. The cap is active only when "
        "this, --llm-max-tokens, and --llm-chars-per-token are all > 0 (default: 0)",
    )
    p.add_argument(
        "--llm-max-tokens-floor",
        type=int,
        default=64,
        metavar="LLM_MAX_TOKENS_FLOOR",
        help="Dynamic cap: minimum output tokens for tiny inputs (default: 64)",
    )
    p.add_argument(
        "--llm-timeout",
        type=float,
        default=120.0,
        metavar="LLM_TIMEOUT",
        help="HTTP timeout in seconds for LLM API requests (0 = no timeout) (default: 120)",
    )
    p.add_argument(
        "--llm-reasoning-effort",
        default="",
        metavar="EFFORT",
        help=(
            "Send OpenAI's `reasoning_effort` with every request, verbatim (e.g. none, minimal, "
            "low, medium, high). Use `none` to switch thinking off on reasoning models served by "
            "backends that ignore `chat_template_kwargs.enable_thinking` (LM Studio). Empty = "
            "field omitted, byte-identical to the Rust reference (default: empty)"
        ),
    )
    p.add_argument(
        "--mark-fallback",
        action="store_true",
        # The one flag that also reads its LTBRIDGE_* variable here: main() writes
        # every LTBRIDGE_* back from the parsed args before Granian starts, so
        # without this default `LTBRIDGE_MARK_FALLBACK=1 ltbridge ...` would be
        # silently overwritten with 0.
        default=os.environ.get("LTBRIDGE_MARK_FALLBACK", "") == "1",
        help=(
            "When the LLM call fails after the 1 s grace period (the 200 is already sent), "
            'add "fallback": "llm_timeout" | "llm_error" to the body that echoes the original '
            "text. Off = byte-identical to the Rust reference. Also on with "
            "LTBRIDGE_MARK_FALLBACK=1. Every such fallback is logged at WARNING either way "
            "(default: off)"
        ),
    )
    # Like --mark-fallback, each split flag's default reads its LTBRIDGE_* variable, because
    # _export_env() writes every LTBRIDGE_* back from the parsed args before Granian starts.
    p.add_argument(
        "--split",
        action=argparse.BooleanOptionalAction,
        default=split_flag("LTBRIDGE_SPLIT"),
        help=(
            "Check every answer, cut long texts into parallel pieces sized from the engine's "
            "limit, repair failed parts, mark what could not be translated (`fallback`, "
            "`untranslatedChars`). --no-split = v0.1.6 behaviour: one call, no checks, no extra "
            "keys; it removes the protection, it is not a rollback. Also LTBRIDGE_SPLIT: off "
            "only for 0/false/off/no, anything else (unset, empty, a typo) is on "
            "(default: on)"
        ),
    )
    p.add_argument(
        "--split-max-tokens",
        type=int,
        default=split_number("LTBRIDGE_SPLIT_MAX_TOKENS", 0, int),
        metavar="N",
        help=(
            "Upper bound for the per-request token budget (prompt plus answer); 0 = the "
            "engine's max_model_len alone. Also LTBRIDGE_SPLIT_MAX_TOKENS (default: 0)"
        ),
    )
    p.add_argument(
        "--split-expansion",
        type=float,
        default=split_number("LTBRIDGE_SPLIT_EXPANSION", 3.5, float),
        metavar="X",
        help=(
            "Answer tokens reserved per prompt token when sizing pieces and output limits. "
            "Also LTBRIDGE_SPLIT_EXPANSION (default: 3.5)"
        ),
    )
    p.add_argument(
        "--split-parallel",
        type=int,
        default=split_number("LTBRIDGE_SPLIT_PARALLEL", 4, int),
        metavar="N",
        help=(
            "Engine calls of one request at a time; 1 = one after another. "
            "Also LTBRIDGE_SPLIT_PARALLEL (default: 4)"
        ),
    )
    p.add_argument(
        "--split-max-calls",
        type=int,
        default=split_number("LTBRIDGE_SPLIT_MAX_CALLS", 64, int),
        metavar="N",
        help=(
            "Engine translate calls one request may make (helper calls not counted). "
            "Also LTBRIDGE_SPLIT_MAX_CALLS (default: 64)"
        ),
    )
    p.add_argument(
        "--split-deadline-s",
        type=float,
        default=split_number("LTBRIDGE_SPLIT_DEADLINE_S", 300.0, float),
        metavar="SECONDS",
        help=(
            "Wall-time limit per request once more than one call is needed; unfinished parts "
            "are filled with source text and marked; 0 = no limit in LTBridge. "
            "Also LTBRIDGE_SPLIT_DEADLINE_S (default: 300)"
        ),
    )
    p.add_argument(
        "--html-texts",
        action=argparse.BooleanOptionalAction,
        default=html_flag("LTBRIDGE_HTML_TEXTS", True),
        help=(
            "On HTML that is cut (a long text, or the repair of a failed short answer), also "
            "translate the text attributes (alt, title, placeholder, ...); a piece that fails "
            "keeps its source text and is not marked. --no-html-texts = copy them as v0.2.1 "
            "does. Also LTBRIDGE_HTML_TEXTS: on for 1/true/on/yes, off for 0/false/off/no, "
            "unset or empty is the default, anything else is off with a warning (default: on)"
        ),
    )
    p.add_argument(
        "--html-script-texts",
        action=argparse.BooleanOptionalAction,
        default=html_flag("LTBRIDGE_HTML_SCRIPT_TEXTS", False),
        help=(
            "With --html-texts, also translate the proven sentence-like strings of JavaScript "
            "and JSON-LD scripts; off = each script keeps its source body. Also "
            "LTBRIDGE_HTML_SCRIPT_TEXTS: on for 1/true/on/yes, off for 0/false/off/no, unset "
            "or empty is the default, anything else is off with a warning (default: off)"
        ),
    )
    p.add_argument(
        "--stats-headers",
        action=argparse.BooleanOptionalAction,
        default=split_flag("LTBRIDGE_STATS_HEADERS"),
        help=(
            "A client that sends `X-Translate-Stats: 1` gets the numbers of its request as "
            "response headers. Also LTBRIDGE_STATS_HEADERS: off only for 0/false/off/no, "
            "anything else (unset, empty, a typo) is on (default: on)"
        ),
    )
    p.add_argument(
        "--plan-char-limit",
        type=int,
        default=split_number("LTBRIDGE_PLAN_CHAR_LIMIT", 5_000_000, int),
        help=(
            "Largest text in UTF-8 bytes that POST /translate_plan accepts; 0 = no limit. "
            "/translate keeps --char-limit. Also LTBRIDGE_PLAN_CHAR_LIMIT (default: 5000000)"
        ),
    )
    p.add_argument(
        "--prices",
        default=os.environ.get("LTBRIDGE_PRICES", ""),
        metavar="JSON|@FILE",
        help=(
            "The price table of the cost headers (docs/cost-headers.md): JSON text, or @ and "
            "the path of a UTF-8 file with the JSON text. Read one time, at the start. A value "
            "that is not valid gives one WARNING and no price. Also LTBRIDGE_PRICES "
            "(default: empty, no configured price)"
        ),
    )
    p.add_argument(
        "--copy-source-style",
        action=argparse.BooleanOptionalAction,
        default=html_flag("LTBRIDGE_COPY_SOURCE_STYLE", False),
        help=(
            "Copy the last punctuation mark and the case of the source text to the answer, as "
            "the Rust reference does. Off = the answer as the engine wrote it, without outer "
            "white space. Also LTBRIDGE_COPY_SOURCE_STYLE: on for 1/true/on/yes, off for "
            "0/false/off/no, unset or empty is the default, anything else is off with a warning "
            "(default: off)"
        ),
    )
    p.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose/debug logging",
    )
    p.add_argument(
        "--workers",
        type=int,
        default=1,
        metavar="N",
        help=(
            "Granian worker processes (default: 1). The Rust reference binary's actix-web "
            "runtime defaults to one OS thread per CPU core with no --workers flag at all; a "
            "single Python worker process is GIL-bound to one core no matter how many "
            "concurrent requests arrive, so this is the Python-side lever for the same "
            "real-parallelism headroom (see bench/REPORT.md, B1 optimizations). Left at 1 for "
            "every existing caller (differential/live tests, default CLI use) — raise it "
            "explicitly for a concurrency benchmark or a real multi-core deployment. "
            "WARNING: N>1 currently BREAKS /metrics — each worker is a separate process with "
            "its own CollectorRegistry (built fresh per-process in create_app()), so scrapes "
            "land on whichever worker answered that request and counters are not aggregated "
            "across workers; a client polling /metrics sees per-process values that jump "
            "around and are not monotonically increasing for the service as a whole, breaking "
            "Prometheus rate()/counter semantics. Fine for a throughput benchmark that ignores "
            "/metrics (as bench/bench_overhead.py does); do not use N>1 in any deployment that "
            "scrapes metrics until a shared/aggregated registry exists."
        ),
    )
    return p


def _resolve_model_or_exit(llm_url: str, llm_api_key: str) -> str:
    """Synchronously pre-resolve the model name from ``{llm_url}/v1/models``
    before Granian spawns, exiting the process with code 1 on any failure —
    mirrors the Rust reference's fail-fast startup (``main.rs`` calls
    ``llm_instance.resolve_model()`` and ``process::exit(1)``s on error).

    This is the path a real CLI launch takes whenever ``--llm-model`` is
    omitted. The async lifespan resolve in ``server/app.py`` (``if not
    config.llm_model:``) stays in place as a fallback for programmatic
    ``create_app()`` callers that never go through this module — but a
    Granian worker spawned from here always sees an already-resolved
    ``LTBRIDGE_LLM_MODEL`` env var (see the handoff below) and skips it.
    """
    import httpx

    endpoint = f"{llm_url.rstrip('/')}/v1/models"
    headers = {"Authorization": f"Bearer {llm_api_key}"} if llm_api_key else {}
    try:
        response = httpx.get(endpoint, headers=headers, timeout=10.0)
        response.raise_for_status()
        data = response.json()
        models = data.get("data", []) if isinstance(data, dict) else []
        model_id = models[0].get("id") if models and isinstance(models[0], dict) else None
    except httpx.HTTPError as exc:
        print(f"Failed to resolve model from server: {exc}", file=sys.stderr)
        sys.exit(1)
    except ValueError as exc:
        print(
            f"Failed to resolve model from server: invalid JSON from {endpoint}: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

    if not model_id:
        print(
            f"Failed to resolve model from server: no models available at {endpoint}",
            file=sys.stderr,
        )
        sys.exit(1)

    return str(model_id)


def _export_env(config: Config, resolved_model: str | None) -> None:
    """Hand ``config`` to Granian's worker processes through ``LTBRIDGE_*`` variables.

    ``Config.from_env()`` reads them back inside ``app_factory()``; ``resolved_model``
    fills ``LTBRIDGE_LLM_MODEL`` only when ``config.llm_model`` is empty.
    """
    os.environ["LTBRIDGE_LLM_URL"] = config.llm_url
    os.environ["LTBRIDGE_HOST"] = config.host
    os.environ["LTBRIDGE_PORT"] = str(config.port)
    os.environ["LTBRIDGE_CHAR_LIMIT"] = str(config.char_limit)
    os.environ["LTBRIDGE_API_KEY"] = config.api_key
    os.environ["LTBRIDGE_LLM_API_KEY"] = config.llm_api_key
    # Carry the already-resolved name through so a spawned worker's lifespan
    # (`server/app.py`'s `if not config.llm_model:`) sees it pre-filled and
    # skips its own /v1/models round-trip. `config.llm_model` wins when set
    # (an explicit --llm-model); `resolved_model` fills the gap only when it
    # was empty and this process already resolved it above.
    os.environ["LTBRIDGE_LLM_MODEL"] = config.llm_model or resolved_model or ""
    os.environ["LTBRIDGE_LLM_MAX_TOKENS"] = str(config.llm_max_tokens)
    os.environ["LTBRIDGE_LLM_CHARS_PER_TOKEN"] = str(config.llm_chars_per_token)
    os.environ["LTBRIDGE_LLM_MAX_TOKENS_MULT"] = str(config.llm_max_tokens_mult)
    os.environ["LTBRIDGE_LLM_MAX_TOKENS_FLOOR"] = str(config.llm_max_tokens_floor)
    os.environ["LTBRIDGE_LLM_TIMEOUT"] = str(config.llm_timeout)
    os.environ["LTBRIDGE_LLM_REASONING_EFFORT"] = config.llm_reasoning_effort
    os.environ["LTBRIDGE_VERBOSE"] = "1" if config.verbose else "0"
    os.environ["LTBRIDGE_MARK_FALLBACK"] = "1" if config.mark_fallback else "0"
    os.environ["LTBRIDGE_SPLIT"] = "1" if config.split_enabled else "0"
    os.environ["LTBRIDGE_SPLIT_MAX_TOKENS"] = str(config.split_max_tokens)
    os.environ["LTBRIDGE_SPLIT_EXPANSION"] = str(config.split_expansion)
    os.environ["LTBRIDGE_SPLIT_PARALLEL"] = str(config.split_parallel)
    os.environ["LTBRIDGE_SPLIT_MAX_CALLS"] = str(config.split_max_calls)
    os.environ["LTBRIDGE_SPLIT_DEADLINE_S"] = str(config.split_deadline_s)
    os.environ["LTBRIDGE_HTML_TEXTS"] = "1" if config.html_texts else "0"
    os.environ["LTBRIDGE_HTML_SCRIPT_TEXTS"] = "1" if config.html_script_texts else "0"
    os.environ["LTBRIDGE_STATS_HEADERS"] = "1" if config.stats_headers else "0"
    os.environ["LTBRIDGE_PLAN_CHAR_LIMIT"] = str(config.plan_char_limit)
    os.environ["LTBRIDGE_PRICES"] = config.prices
    os.environ["LTBRIDGE_COPY_SOURCE_STYLE"] = "1" if config.copy_source_style else "0"


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    from .config import Config

    config = Config(
        llm_url=args.llm_url,
        host=args.host,
        port=args.port,
        char_limit=args.char_limit,
        api_key=args.api_key,
        llm_api_key=args.llm_api_key,
        llm_model=args.llm_model,
        llm_max_tokens=args.llm_max_tokens,
        llm_chars_per_token=args.llm_chars_per_token,
        llm_max_tokens_mult=args.llm_max_tokens_mult,
        llm_max_tokens_floor=args.llm_max_tokens_floor,
        llm_timeout=args.llm_timeout,
        llm_reasoning_effort=args.llm_reasoning_effort,
        verbose=args.verbose,
        mark_fallback=args.mark_fallback,
        split_enabled=args.split,
        split_max_tokens=args.split_max_tokens,
        split_expansion=args.split_expansion,
        split_parallel=args.split_parallel,
        split_max_calls=args.split_max_calls,
        split_deadline_s=args.split_deadline_s,
        html_texts=args.html_texts,
        html_script_texts=args.html_script_texts,
        stats_headers=args.stats_headers,
        plan_char_limit=args.plan_char_limit,
        prices=args.prices,
        copy_source_style=args.copy_source_style,
    )

    # Fail fast, before Granian spawns anything — matches the Rust reference's
    # startup-time model resolution. `resolved_model` is None (never shown as
    # "(resolved)") when --llm-model was given explicitly.
    resolved_model: str | None = None
    if not config.llm_model:
        resolved_model = _resolve_model_or_exit(config.llm_url, config.llm_api_key)

    from .server.banner import render_banner

    print(render_banner(config, resolved_model, args.workers))

    from granian import Granian
    from granian.constants import Interfaces
    from granian.log import LogLevels

    # Granian spawns worker processes via `multiprocessing`. On Windows (always) and
    # macOS (default since Python 3.8) the start method is 'spawn', not 'fork': the
    # worker process is a fresh interpreter that must *import* its target rather than
    # receive a pickled one, because a live Litestar app (its `lifespan` closure, etc.)
    # is not picklable — passing `target=<app instance>` only works on 'fork' platforms,
    # where the child inherits the parent's memory instead of unpickling. So we use
    # Granian's documented factory-import pattern: an import-string target
    # ("ltbridge.server.app:app_factory") + factory=True, and hand the config to the worker via
    # environment variables (Config.from_env(), read inside app_factory()) instead of a
    # live object.
    _export_env(config, resolved_model)

    print(f"Listening on http://{config.host}:{config.port}")

    Granian(
        target="ltbridge.server.app:app_factory",
        factory=True,
        address=config.host,
        port=config.port,
        interface=Interfaces.ASGI,
        workers=args.workers,
        log_level=LogLevels.debug if config.verbose else LogLevels.info,
    ).serve()


if __name__ == "__main__":
    main()
