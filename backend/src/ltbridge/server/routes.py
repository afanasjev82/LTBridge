"""API route handlers for the LibreTranslate-compatible surface.

Extracted from app.py's route-handler closures (Task 12, pure move): every
handler that answers a public endpoint — ``/health``, ``/languages``,
``/frontend/settings``, ``/detect``, ``/translate``, ``/translate_file``,
``/suggest`` — lives here, built by :func:`create_router`. ``/metrics`` stays
in ``server/app.py`` alongside the Prometheus registry it reads from.

Two paths are not part of the LibreTranslate API: ``/translate_plan`` gives the
pieces of a long text, and ``/bridge/info`` says what this server can do.
"""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from litestar import Request, Response, Router, get, post
from litestar.datastructures import State
from litestar.response.base import ASGIResponse
from litestar.status_codes import (
    HTTP_200_OK,
    HTTP_400_BAD_REQUEST,
    HTTP_403_FORBIDDEN,
    HTTP_429_TOO_MANY_REQUESTS,
    HTTP_501_NOT_IMPLEMENTED,
)

from ..config import Config
from ..core import cost_headers, errors, prices, stats_headers
from ..core.formatting import finish
from ..core.languages import LANGUAGES, DetectionResult, detect_language, get_language_by_code
from ..core.prompt import PromptBuilder
from ..core.token_budget import output_cap
from ..llm_client import Completion, LLMClient
from ..pipeline.engine import EngineInfo
from ..pipeline.observer import TranslateObserver, TranslateStats
from ..pipeline.plan import Piece, Plan, Sizing, build_plan, detect_html, size_plan
from ..pipeline.pricing import Pricing
from ..pipeline.runner import make_job, run_translation
from .banner import _pkg_version
from .plan_queue import RETRY_AFTER_S, PlanQueue
from .streaming import logger as _fallback_logger
from .streaming import respond_with_grace, respond_with_stats, run_while_connected

_plan_log = logging.getLogger("ltbridge.plan")

#: The status of a request whose client left. Nobody reads the answer: the number keeps these
#: requests out of the 5xx counts and their tracebacks out of the log.
_CLIENT_LEFT = 499

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _validate_format(fmt: str) -> str | None:
    """Return an error message if fmt is not supported, else None."""
    if fmt not in ("text", "html"):
        return "Invalid format. Supported formats: text, html"
    return None


class _EmptyOkResponse(Response[None]):
    """A ``Response`` whose ASGI conversion is a genuinely EMPTY 200 body
    with NO content-type header. Oracle-verified (coordinator follow-up,
    spec S3.4): ``GET /health`` is Rust's bare ``HttpResponse::Ok().finish()``
    — ``Content-Length: 0``, no body, no content-type. ``Response``'s own
    conversion pipeline always ``setdefault``s a content-type whenever the
    status allows a body, with no supported opt-out through the public API —
    same reason ``server/app.py``'s ``_NotFoundResponse`` exists for the 404
    case — so the header is stripped by hand here too (self-contained rather
    than importing app.py's helper: routes.py is imported BY app.py, so the
    reverse import would be circular).
    """

    def to_asgi_response(self, *args: Any, **kwargs: Any) -> ASGIResponse:  # type: ignore[override]
        resp = ASGIResponse(body=b"", status_code=HTTP_200_OK)
        del resp.headers["content-type"]
        return resp


def _json_400(message: str) -> Response:
    """Build a Rust-matching ``{"error": ...}`` 400 response."""
    return Response(
        content={"error": message},
        status_code=HTTP_400_BAD_REQUEST,
        media_type="application/json",
    )


async def _parse_translate_payload(request: Request[Any, Any, State]) -> dict[str, Any] | Response:
    """Parse + type-validate a ``/translate`` or ``/detect`` request body.

    Port of main.rs's shared ``parse_payload`` (used by BOTH handlers — the
    Rust ``detect`` handler calls the exact same function as ``translate``)
    plus the typed-field half of serde's derived ``TranslateRequest``
    deserialize:

    - A content-type outside JSON / ``application/x-www-form-urlencoded`` /
      ``multipart/form-data`` is rejected with ``"Unsupported content-type"``
      before any parsing is attempted (Rust: the trailing ``else`` branch of
      ``parse_payload``'s content-type match). The match is a case-SENSITIVE
      prefix check on the RAW header value (Rust: ``content_type.starts_with
      ("application/json")`` et al — final-review IMPORTANT 3, oracle-
      verified: ``Content-Type: Application/JSON`` 400s even though the body
      is valid JSON, while ``application/json; charset=utf-8`` still matches,
      since it's a prefix not an equality check). Litestar's own
      ``request.content_type`` property lowercases via ``parse_content_header``
      (right for Litestar's internal use, wrong for reproducing this gate),
      so the raw value is read straight from ``request.headers`` instead.
    - For JSON, a body that is not valid UTF-8 400s via
      :func:`errors.invalid_utf8_error` (serde validates UTF-8 lazily, per
      string token, so the message is usually ``invalid unicode code point``
      but can be an ordinary syntax error when the bad byte falls outside a
      string); a syntax failure 400s via :func:`errors.json_deserialize_error`
      (Task 6); a present-but-wrong-typed field (e.g. ``"q":123`` where
      ``q: Option<String>``) 400s via :func:`errors.serde_invalid_type_error` —
      both BEFORE any handler-level (``check_params``) validation runs,
      matching Rust's parse-then-validate ordering exactly (``check_params``
      never runs on a payload that failed to parse/type-check).
    - For form/multipart, Rust ALSO type-checks at parse time — this is a
      correction of a prior version of this docstring, which incorrectly
      claimed "HTTP form encoding has no wire-level type system, so no
      typed-field check applies there." In fact ``parse_payload`` deserializes
      form bodies into the SAME typed ``TranslateRequest`` struct via actix's
      ``web::Form<TranslateRequest>`` (serde_urlencoded) and multipart bodies
      via ``MultipartForm<MPTranslateRequest>`` (each field ``Option<MPText<T>>``).
      The only non-string field is ``alternatives: Option<u32>``
      (``Option<MPText<u32>>`` for multipart); a malformed value there fails
      at the actix EXTRACTOR — before ``check_params`` — with a shape that
      differs from both the JSON path and from the OTHER form content-type,
      oracle-verified (``alternatives=lots``): see :func:`_check_form_alternatives`.

    Returns the parsed body dict, or a `Response` the caller must return
    unchanged (check via ``isinstance(result, Response)``).
    """
    raw_content_type = request.headers.get("content-type", "")

    if raw_content_type.startswith("application/json"):
        raw = await request.body()
        # STRICT UTF-8 first, then parse the decoded text — deliberately not
        # `json.loads(raw)`, which decodes the bytes itself with rules serde
        # does not share: it runs `detect_encoding` (a UTF-16/32 BOM sends the
        # whole body down a different decode) and then decodes with
        # `surrogatepass` (CESU-8 surrogate bytes are accepted where Rust
        # rejects them). Worse, on ordinary invalid UTF-8 it raises
        # `UnicodeDecodeError`, which is NOT a `json.JSONDecodeError` and so
        # escaped the handler below entirely — a corrupt body 500'd with
        # Litestar's default `{"status_code":500,...}` where Rust 400s. See
        # `errors.invalid_utf8_error`.
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return _json_400(errors.invalid_utf8_error(raw))
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            return _json_400(errors.json_deserialize_error(raw, exc, text=text))
        if isinstance(parsed, dict):
            type_error = _check_typed_fields(text, parsed)
            if type_error is not None:
                return type_error
        return parsed  # type: ignore[no-any-return]

    is_multipart = raw_content_type.startswith("multipart/form-data")
    if raw_content_type.startswith("application/x-www-form-urlencoded") or is_multipart:
        form = await request.form()
        body = dict(form)
        type_error = _check_form_alternatives(body, multipart=is_multipart)
        if type_error is not None:
            return type_error
        return body

    return _json_400("Unsupported content-type")


#: ``u32::MAX`` — Rust's ``alternatives: Option<u32>`` overflow ceiling
#: (final-review IMPORTANT 4, oracle-verified: ``"4294967296"`` 400s "number
#: too large to fit in target type.", ``"4294967295"`` is accepted).
_U32_MAX = 4_294_967_295

#: A string Rust's ``u32::from_str`` would accept: an optional leading "+"
#: (accepted for unsigned types too) followed by one or more ASCII digits —
#: no interior/leading/trailing whitespace, no Unicode digits. Python's own
#: ``int()`` accepts both of those, which is exactly the gap this closes
#: (oracle-verified for ``" 3"``, ``"3 "``, and the full-width ``"３"``). A
#: bare ``"+"`` with no digits falls through to the "empty" classification
#: below, matching Rust's own ``[b'+' | b'-'] => Empty`` special case.
_ALTERNATIVES_RE = re.compile(r"\+?[0-9]+")


def _classify_u32_failure(raw: str) -> str | None:
    """Classify why ``raw`` fails to parse as a Rust ``u32``, or ``None`` if
    it parses fine. Mirrors ``std::num::ParseIntError``'s three reachable
    kinds for this type (oracle-verified wording for all three, via
    serde_urlencoded's ``"Parse error: {0}"`` wrapping): ``"empty"`` (empty
    string, or a bare sign with no digits), ``"invalid_digit"`` (any
    character outside ``[+0-9]`` — whitespace, a decimal point, a Unicode
    digit, a leading ``"-"``), ``"overflow"`` (parses but exceeds
    ``u32::MAX``). There is no reachable ``NegOverflow``/``Zero`` kind for
    this type — a leading ``"-"`` is rejected as ``InvalidDigit`` before any
    magnitude check ever runs (unsigned types don't parse a sign-then-digits
    the way signed types do).
    """
    if not _ALTERNATIVES_RE.fullmatch(raw):
        return "empty" if raw in ("", "+") else "invalid_digit"
    digits = raw[1:] if raw[0] == "+" else raw
    return "overflow" if int(digits) > _U32_MAX else None


#: Rust's ``serde_urlencoded`` wraps a ``u32`` ``FromStr`` failure as
#: ``"Parse error: {ParseIntError}."`` — the underlying message VARIES by
#: failure kind (oracle-verified for all three; see
#: :func:`_classify_u32_failure`).
_FORM_ALTERNATIVES_MESSAGES = {
    "empty": "Parse error: cannot parse integer from empty string.",
    "invalid_digit": "Parse error: invalid digit found in string.",
    "overflow": "Parse error: number too large to fit in target type.",
}


def _check_form_alternatives(body: dict[str, Any], *, multipart: bool) -> Response | None:
    """Reject a malformed ``alternatives`` field the way actix's own
    extractor does — at PARSE time, before ``check_params`` ever runs, same
    ordering as the JSON path's :func:`_check_typed_fields`. A KEY absent
    from ``body`` is fine (``Option<u32>`` -> ``None``); a PRESENT-but-empty
    value (``alternatives=``) is NOT the same as absent — final-review
    IMPORTANT 4, oracle-verified: Rust deserializes it as ``Some("")``,
    which then fails to parse as ``u32`` ("cannot parse integer from empty
    string."), a genuine 400, not a silent skip.

    Unlike the JSON path, form-urlencoded and multipart produce genuinely
    DIFFERENT error shapes from each other (oracle-verified across every
    failure kind, not just the non-numeric ``"lots"`` case):

    - ``application/x-www-form-urlencoded`` (serde_urlencoded's ``u32``
      ``FromStr`` failure): 400, kind-specific message — see
      :data:`_FORM_ALTERNATIVES_MESSAGES`.
    - ``multipart/form-data`` (actix-multipart's ``MPText<u32>`` field
      failure): ALWAYS 400 ``"An error occurred processing field:
      alternatives"``, regardless of failure kind — oracle-verified: the
      overflow, empty, and invalid-digit cases are byte-identical on this
      content type; actix-multipart's wrapper discards the underlying
      ``ParseIntError`` detail entirely, unlike serde_urlencoded's.
    """
    if "alternatives" not in body:
        return None
    raw = body["alternatives"]
    raw_str = raw if isinstance(raw, str) else str(raw)
    kind = _classify_u32_failure(raw_str)
    if kind is None:
        return None
    if multipart:
        return _json_400("An error occurred processing field: alternatives")
    return _json_400(_FORM_ALTERNATIVES_MESSAGES[kind])


def _field_type_mismatch(key: str, value: Any) -> bool:
    """True iff ``value`` doesn't match ``key``'s Rust type — the single source of
    truth for the per-field rule both :func:`_has_type_mismatch` (fast, no error
    detail) and :func:`_check_typed_fields` (precise, builds the error message) key
    off, so the rule can't drift between the two passes. ``None`` never mismatches
    (every field is ``Option<T>``). ``STRING_FIELDS`` and ``U32_FIELD`` are disjoint,
    so at most one of the two conditions can ever fire for a given key.
    """
    if value is None:
        return False
    if key in errors.STRING_FIELDS and not isinstance(value, str):
        return True
    return key == errors.U32_FIELD and (
        isinstance(value, bool) or not isinstance(value, int) or value < 0
    )


def _has_type_mismatch(body: dict[str, Any]) -> bool:
    """Cheap type check against the already-parsed body — no re-walk of the JSON
    source. Same per-field rule (:func:`_field_type_mismatch`) as
    :func:`_check_typed_fields`'s precise pass.
    """
    return any(_field_type_mismatch(key, value) for key, value in body.items())


def _check_typed_fields(text: str, body: dict[str, Any]) -> Response | None:
    """Reject the first field (in JSON source order) whose value doesn't
    match its Rust type — see `errors.field_spans`/`errors.serde_invalid_type_error`.
    Returns `None` when every present field type-checks.

    ``body`` is the SAME dict ``json.loads(text-as-bytes)`` already produced by the
    caller — its key order and values are therefore already identical to what
    ``errors.field_spans(text)`` would re-derive by walking ``text`` a second time
    (both go through CPython's json decoder over the same bytes; Python dicts
    preserve JSON source/insertion order either way, including the last-value-wins
    behaviour of a duplicate key). ``_has_type_mismatch`` exploits that to skip the
    expensive span-tracking re-parse entirely on the overwhelmingly common
    well-typed request — ``field_spans`` only runs when there's an actual mismatch
    to build a precise (span-based) error message for, which is the one thing the
    fast check can't produce on its own.
    """
    if not _has_type_mismatch(body):
        return None
    for key, (value, _start, end) in errors.field_spans(text).items():
        if not _field_type_mismatch(key, value):
            continue
        expected = "a string" if key in errors.STRING_FIELDS else "u32"
        return _json_400(errors.serde_invalid_type_error(text, end, value, expected))
    return None


def _check_params(
    body: dict[str, Any],
    config: Config,
    required: list[str],
    *,
    limit: int | None = None,
    strict_unicode: bool = False,
) -> Response | None:
    """Port of main.rs's ``check_params``: missing-required -> api-key ->
    byte char-limit, in that exact order — verified against the oracle with
    combined-violation inputs (a bad key alongside an over-limit ``q`` 403s,
    not 400; a missing ``q`` alongside a bad api key 400s on the missing
    param, not 403). ``"q"`` must be present in ``required`` for every caller
    ('/translate': q, source, target; '/detect': q) since the char-limit
    check always reads it, mirroring Rust's ``body.q.as_ref().unwrap()``
    (safe there for the identical reason).

    ``limit`` and ``strict_unicode`` are for ``/translate_plan`` only. ``limit``
    replaces ``config.char_limit``; None keeps it, and 0 means no length check.
    A ``q`` with a lone surrogate has no UTF-8 length: with ``strict_unicode``
    it is a 400 at the length step, else the encoding error is raised.
    """
    for key in required:
        value = body.get(key)
        if not isinstance(value, str) or not value.strip():
            return _json_400(f"Invalid request: missing {key} parameter")

    if config.api_key and body.get("api_key") != config.api_key:
        return Response(
            content={"error": "Invalid API key"},
            status_code=HTTP_403_FORBIDDEN,
            media_type="application/json",
        )

    q_value = body.get("q")
    q = q_value if isinstance(q_value, str) else ""
    try:
        q_bytes = len(q.encode("utf-8"))
    except UnicodeEncodeError:
        if not strict_unicode:
            raise
        return _json_400("Invalid request: q is not well-formed Unicode")
    max_bytes = config.char_limit if limit is None else limit
    if limit != 0 and q_bytes > max_bytes:
        return _json_400(f"Invalid request: request ({q_bytes}) exceeds text limit ({max_bytes})")
    return None


def _detection_json(result: DetectionResult) -> dict[str, Any]:
    """``{"confidence": ..., "language": ...}`` — shared by ``/detect``'s
    top-level list item and ``/translate``'s nested ``detectedLanguage``
    object (:func:`_translate_response_body`). Key order matches Rust's
    ``serde_json::json!({"language": ..., "confidence": ...})``: a
    dynamically-built ``Value::Object`` serializes via serde_json's default
    BTreeMap (alphabetical: confidence < language), NOT insertion order —
    oracle-verified across every dynamic response body that carries this
    shape.
    """
    return {"confidence": result.confidence, "language": result.language.code}


def _piece_json(piece: Piece) -> dict[str, Any]:
    """One piece of a plan; ``x`` is present only when it is true."""
    body: dict[str, Any] = {"o": piece.o, "n": piece.n, "t": piece.t}
    if piece.x:
        body["x"] = True
    return body


def _translate_response_body(
    q: str,
    translated_text: str,
    *,
    alternatives: int,
    detected: DetectionResult | None,
    fallback: str | None = None,
    untranslated_chars: int | None = None,
    polish: bool = True,
    copy_style: bool = False,
) -> dict[str, Any]:
    """Port of main.rs's ``translate_response_json``. Single source of truth
    for EVERY ``/translate`` 200 body — identity, fast success, and the
    streamed-fallback body alike (the ``translate`` handler below calls this
    same function for all three) — so the streamed fallback body can never
    drift from the success body (oracle-verified: a slow failure with
    ``source="auto"`` still carries ``detectedLanguage``, and ``alternatives``
    when requested). Extracted to module level (final-review alphabetical-key
    structural guard) so its key-order invariant is directly unit-testable
    without spinning up a server.

    Key order (both here and the nested ``detectedLanguage`` object) matches
    Rust's ``serde_json::json!({...})`` — a dynamically-built ``Value::Object``
    serializes via serde_json's default BTreeMap (alphabetical), not
    insertion order: alternatives < detectedLanguage < fallback <
    translatedText < untranslatedChars. Insert in that fixed order regardless
    of which optional keys end up present.

    ``fallback`` is Python-only (v0.1.5, ``--mark-fallback``): the reason a
    slow-failure fallback is echoing the original text (``"llm_timeout"`` or
    ``"llm_error"``; with the switch on also ``"incomplete"``). ``None`` omits
    the key, which is every body Rust builds.

    ``untranslated_chars`` is Python-only too (v0.2.0, loss-proof translation):
    the characters of ``q`` left untranslated in a marked body, sorted last
    (``translatedText < untranslatedChars``). ``None`` omits the key; the route
    passes it only together with ``fallback``.

    ``polish`` False serves ``translated_text`` unchanged: the text is one piece of a longer
    text (the request field ``piece``), and the polish is right only for a whole text. The
    polish is :func:`~ltbridge.core.formatting.finish` with ``copy_style`` (v0.7.0, the setting
    ``copy_source_style``); only with it are the bytes those of Rust.
    """
    body: dict[str, Any] = {}

    if alternatives > 0:
        body["alternatives"] = []

    if detected is not None:
        body["detectedLanguage"] = _detection_json(detected)

    if fallback is not None:
        body["fallback"] = fallback

    if polish:
        translated_text = finish(q, translated_text, copy_style=copy_style)
    body["translatedText"] = translated_text

    if untranslated_chars is not None:
        body["untranslatedChars"] = untranslated_chars
    return body


# ---------------------------------------------------------------------------
# Router factory
# ---------------------------------------------------------------------------


@dataclass
class _RunCounts:
    """The counts of one ``/translate`` run, filled by its ``work()`` (v0.4.0).

    ``stats``: the split runner's statistics (split on). ``completion``: the one engine call
    (split off). Both stay None when the run raised. ``tally``: the token kinds and the cost of
    ``completion`` (v0.6.0, cost protocol 1).
    """

    stats: TranslateStats | None = None
    completion: Completion | None = None
    tally: prices.CostTally | None = None


def _with_cost(p1: dict[str, str], **counts: Any) -> dict[str, str]:
    """The protocol 1 headers ``p1`` and, after them, the cost headers of a run that returned a
    result (``prices.cost_arguments`` of ``counts``). The two token kinds come only with the
    token pair of ``p1``."""
    tokens_pair = stats_headers.H_TOKENS_IN in p1 and stats_headers.H_TOKENS_OUT in p1
    args = prices.cost_arguments(tokens_pair=tokens_pair, **counts)
    return {**p1, **cost_headers.cost_headers(**args)}


def create_router(
    config: Config, llm_client: LLMClient, *, observer: TranslateObserver | None = None
) -> Router:
    """Build the ``Router`` housing every public API route handler.

    ``config`` and ``llm_client`` are closed over by the handlers below (plain
    closure DI, matching the rest of this codebase — no Litestar ``Provide``
    machinery). ``llm_client`` is a live object whose ``.model`` may still be
    filled in later by ``server/app.py``'s lifespan (``resolve_model()``); the
    same instance is captured here, so that later mutation is visible to every
    handler without any additional wiring.

    v0.2.0: with ``config.split_enabled`` (loss-proof translation, see
    ``ltbridge.pipeline.runner``) one :class:`EngineInfo` is kept per router and
    ``observer`` receives the counts of every translated request. With the
    switch off neither is used and ``/translate`` is v0.1.6 byte for byte.
    """
    engine = EngineInfo(llm_client) if config.split_enabled else None
    # v0.6.0: the price table is read one time, here (docs/cost-headers.md, "Configuration").
    pricing = Pricing(prices.read_price_setting(config.prices), engine)
    plans = PlanQueue()
    # One thread for the detection of all html texts: the event loop then shares the interpreter
    # with one thread and not with many.
    detect_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ltbridge-detect")
    version = _pkg_version("ltbridge", "0.0.0")

    @get("/health", name="health")
    async def health() -> Response:
        return _EmptyOkResponse(content=None, status_code=HTTP_200_OK)

    @get("/languages", name="languages")
    async def languages() -> list[dict[str, Any]]:
        return [
            {"code": lang.code, "name": lang.name, "targets": lang.targets} for lang in LANGUAGES
        ]

    @get("/frontend/settings", name="frontend_settings")
    async def frontend_settings() -> dict[str, Any]:
        return {
            # Rust hardcodes both of these to False regardless of whether
            # --api-key is set (main.rs's get_frontend_settings) — the
            # frontend settings payload lies about auth even when an API key
            # is actually enforced server-side. Not a bug to "fix"; parity.
            "apiKeys": False,
            "charLimit": config.char_limit,
            "filesTranslation": False,
            "frontendTimeout": 1000,
            "keyRequired": False,
            "language": {
                "source": {"code": "auto", "name": "Auto Detect"},
                "target": {"code": "en", "name": "English"},
            },
            "suggestions": False,
            "supportedFilesFormat": [],
        }

    @post("/detect", name="detect")
    async def detect(request: Request[Any, Any, State]) -> Response:
        parsed = await _parse_translate_payload(request)
        if isinstance(parsed, Response):
            return parsed
        if not isinstance(parsed, dict):
            return _json_400("Invalid request body")
        body = parsed

        err = _check_params(body, config, ["q"])
        if err is not None:
            return err

        q_value = body.get("q")
        q = q_value if isinstance(q_value, str) else ""
        result = detect_language(q)
        return Response(
            content=[_detection_json(result)],
            status_code=HTTP_200_OK,
            media_type="application/json",
        )

    @post("/translate", name="translate")
    async def translate(request: Request[Any, Any, State]) -> Response:
        started = time.monotonic()
        parsed = await _parse_translate_payload(request)
        if isinstance(parsed, Response):
            return parsed
        if not isinstance(parsed, dict):
            return _json_400("Invalid request body")
        body = parsed

        # `alternatives` is typed `Option<u32>` on the Rust struct and is
        # type-checked at PARSE time for EVERY content type — JSON via
        # `_check_typed_fields`, form/multipart via `_check_form_alternatives`
        # — both called from `_parse_translate_payload` above, before
        # `check_params` ever runs. By the time control reaches here the
        # value (if present) is therefore already guaranteed to be a
        # non-negative int-parseable value; this is a plain coercion, not a
        # second validation pass.
        raw_alternatives = body.get("alternatives")
        alternatives = 0 if raw_alternatives in (None, "") else int(raw_alternatives)

        err = _check_params(body, config, ["q", "source", "target"])
        if err is not None:
            return err

        # Optional, not part of the LibreTranslate API: `q` is one piece of a longer text that
        # the client cut. Only the JSON value `true` counts (a form gives strings only), and
        # only with the split on; every other value is ignored, as any unknown field is.
        piece = engine is not None and body.get("piece") is True

        def _str_field(key: str) -> str:
            value = body.get(key)
            return value if isinstance(value, str) else ""

        q = _str_field("q")
        source = _str_field("source")
        target = _str_field("target")
        fmt = _str_field("format") or "text"

        # Format check
        fmt_error = _validate_format(fmt)
        if fmt_error:
            return _json_400(fmt_error)

        # Build prompt
        pb = PromptBuilder()
        pb.set_format(fmt)

        if source == "auto":
            pb.set_source_language("auto")
        else:
            src_lang = get_language_by_code(source)
            if src_lang is None:
                return _json_400(f"{source} is not supported")
            pb.set_source_language(src_lang.name)

        tgt_lang = get_language_by_code(target)
        if tgt_lang is None:
            return _json_400(f"{target} is not supported")
        pb.set_target_language(tgt_lang.name)

        # v0.4.0: statistics in response headers (docs/stats-headers.md). Decided once, after
        # the body was read (the watcher of `respond_with_stats` reads `request.receive`).
        asked = config.stats_headers and stats_headers.asked(
            request.headers.get(stats_headers.REQUEST_HEADER)
        )

        def _elapsed_ms() -> int:
            return stats_headers.whole_ms(time.monotonic() - started)

        # Rust builds EVERY /translate 200 body — identity, fast success, and
        # the slow-failure fallback alike — through one function,
        # `translate_response_json(q, translated_text, source, alternatives)`,
        # which applies `improve_formatting` itself (here: `finish`, which
        # calls it only with `copy_source_style` on). Mirroring that single
        # builder here is what guarantees the streamed fallback body cannot
        # drift from the success body (oracle-verified: a slow failure with
        # source="auto" still carries `detectedLanguage`, and `alternatives`
        # when requested).
        #
        # Detection is hoisted out of the builder so it runs at most once per
        # request even though the builder may be called twice (success body +
        # fallback body); it is a pure function of `q`, so for `format=text`
        # this is a byte-identical rearrangement of Rust's per-call `detect_lang`.
        # Rust reads the markup of an html text too. From v0.7.0 only the visible
        # text counts. To take the markup off can cost more than the detection, so
        # it does not run on the event loop.
        detected: DetectionResult | None = None
        if source == "auto":
            if fmt == "html":
                loop = asyncio.get_running_loop()
                detected = await loop.run_in_executor(detect_pool, detect_html, q)
            else:
                detected = detect_language(q)

        def _result_body(
            translated_text: str,
            *,
            fallback: str | None = None,
            untranslated_chars: int | None = None,
        ) -> dict[str, Any]:
            return _translate_response_body(
                q,
                translated_text,
                alternatives=alternatives,
                detected=detected,
                fallback=fallback,
                untranslated_chars=untranslated_chars,
                polish=not piece,
                copy_style=config.copy_source_style,
            )

        # Identity path: no LLM call, so no grace machinery — Rust returns here
        # before the race is even set up. The last step still runs
        # (`improve_formatting(&q, &q)` in Rust), so the response is not the
        # raw untouched q: its outer white space goes.
        # A piece is the exception: its q is served as it came.
        if source == target:
            if asked:
                return Response(
                    content=_result_body(q),
                    status_code=HTTP_200_OK,
                    media_type="application/json",
                    headers=_with_cost(
                        stats_headers.stats_headers(time_ms=_elapsed_ms(), calls=0),
                        calls=0,
                        cached_tokens=None,
                        reasoning_tokens=None,
                        cost=None,
                    ),
                )
            return Response(
                content=_result_body(q), status_code=HTTP_200_OK, media_type="application/json"
            )

        counts = _RunCounts()

        if engine is None:
            prompt = pb.build(q)
            cap = output_cap(
                len(q),
                config.llm_max_tokens,
                config.llm_chars_per_token,
                config.llm_max_tokens_mult,
                config.llm_max_tokens_floor,
            )

            if asked:

                async def work() -> dict[str, Any]:
                    # `complete` sends the engine request of `translate` and keeps the counts.
                    # The price is the one held at the start of the call (configured only:
                    # with the split off no model list is read for a request).
                    start = prices.utc_now()
                    price = pricing.price_for(llm_client.model)
                    done = await llm_client.complete(prompt.system, prompt.user, cap)
                    tally = prices.CostTally()
                    tally.add(
                        price=price,
                        start=start,
                        prompt=done.prompt_tokens,
                        completion=done.completion_tokens,
                        cached=done.cached_tokens,
                        reasoning=done.reasoning_tokens,
                    )
                    counts.completion = done
                    counts.tally = tally
                    return _result_body(prompt.clean(done.text))

            else:
                # A request that did not ask: the call of v0.3.0, unchanged (an embedder
                # can override `translate`).
                async def work() -> dict[str, Any]:
                    raw = await llm_client.translate(prompt.system, prompt.user, max_tokens=cap)
                    return _result_body(prompt.clean(raw))

            fallback_body = _result_body(q)
        else:
            # With the switch on, see ltbridge.pipeline.runner: the text is sent whole
            # when it fits, else cut into units; every answer is checked, a failed unit
            # is repaired or filled, and a body with a filled unit is marked. It all runs
            # inside this one `work()` task, so the grace, the heartbeats and the cancel
            # on client disconnect below cover every engine call of the request. The
            # runner publishes the request's counts itself (once; never when cancelled).
            job = make_job(
                q=q,
                fmt=fmt,
                source_code=source,
                target_code=target,
                detected=detected,
                config=config,
                piece=piece,
            )
            split_engine = engine

            async def work() -> dict[str, Any]:
                result = await run_translation(
                    job,
                    config=config,
                    llm=llm_client,
                    engine=split_engine,
                    observer=observer,
                    started=time.monotonic(),
                    pricing=pricing,
                )
                counts.stats = result.stats
                return _result_body(
                    result.translated,
                    fallback=result.fallback,
                    untranslated_chars=result.untranslated_chars if result.fallback else None,
                )

            # Served when the fallback hook itself raises: marked like the hook's own
            # body would be, with the reason it cannot name any more.
            fallback_body = _result_body(
                q, fallback=errors.FALLBACK_LLM_ERROR, untranslated_chars=len(q)
            )

        # Grace-race (main.rs:364-411). A failure that lands INSIDE the grace
        # period propagates as an LlmError to `_llm_error_handler` (server/app.py
        # exception handler; Rust taxonomy: transient upstream -> 503, other
        # upstream statuses / parse failures / empty choices -> 500). Only a
        # failure that arrives AFTER the 200 has been committed to the wire
        # degrades to the original text — Rust's wart, reproduced deliberately.
        # See streaming.py.
        def _on_fallback(exc: Exception, elapsed_s: float) -> dict[str, Any]:
            # Rust serves this echo silently; the committed 200 leaves nothing
            # else to see it by, so it is ALWAYS logged (flag on or off). Never
            # `q` and never the exception's message (an upstream error body can
            # quote the request): its length, the codes and the classes only.
            # `error` names the httpx cause LLMClient chains (`... from exc`).
            reason = errors.fallback_reason(exc)
            cause = exc.__cause__ if exc.__cause__ is not None else exc
            _fallback_logger.warning(
                "translate fallback served (reason=%s error=%s elapsed_s=%.1f chars=%d "
                "src=%s tgt=%s)",
                reason,
                type(cause).__name__,
                elapsed_s,
                len(q),
                source,
                target,
            )
            if engine is not None:
                # With the switch on (see ltbridge.pipeline.runner) the whole-text echo
                # is always marked, whatever `mark_fallback` says: nothing of q was
                # translated.
                return _result_body(q, fallback=reason, untranslated_chars=len(q))
            # Opt-in marker (Python-only); off = the body Rust builds, byte for byte.
            return _result_body(q, fallback=reason if config.mark_fallback else None)

        if asked:

            def headers_for(raised: bool) -> dict[str, str]:
                # `llm_client.model` is read here, per request: an embedder can fill it in
                # after `create_router`. Never `q` or the translation.
                # The cost headers (v0.6.0, docs/cost-headers.md) follow the headers of
                # protocol 1; a run that raised has only their marker.
                run, done, tally = counts.stats, counts.completion, counts.tally
                if not raised and run is not None:
                    return _with_cost(
                        stats_headers.stats_headers(
                            time_ms=_elapsed_ms(),
                            model=llm_client.model,
                            calls=run.calls,
                            units=run.units_cut,
                            repairs=run.repairs,
                            tokens_in=run.prompt_tokens,
                            tokens_out=run.completion_tokens,
                        ),
                        calls=run.calls,
                        cached_tokens=run.cached_tokens,
                        reasoning_tokens=run.reasoning_tokens,
                        cost=run.cost,
                    )
                if not raised and done is not None and tally is not None:
                    return _with_cost(
                        stats_headers.stats_headers(
                            time_ms=_elapsed_ms(),
                            model=llm_client.model,
                            calls=1,
                            tokens_in=done.prompt_tokens,
                            tokens_out=done.completion_tokens,
                        ),
                        calls=1,
                        cached_tokens=tally.cached_tokens,
                        reasoning_tokens=tally.reasoning_tokens,
                        cost=tally.cost,
                    )
                return {
                    **stats_headers.stats_headers(time_ms=_elapsed_ms()),
                    **cost_headers.cost_headers(),
                }

            return await respond_with_stats(
                work(),
                fallback_body,
                headers=headers_for,
                receive=request.receive,
                on_fallback=_on_fallback,
            )

        return await respond_with_grace(
            work(), fallback_body=fallback_body, on_fallback=_on_fallback
        )

    @post("/translate_plan", name="translate_plan")
    async def translate_plan(request: Request[Any, Any, State]) -> Response:
        started = time.monotonic()
        if engine is None:
            return Response(
                content={"error": "Not implemented"},
                status_code=HTTP_501_NOT_IMPLEMENTED,
                media_type="application/json",
            )
        body = await _parse_translate_payload(request)
        if isinstance(body, Response):
            return body
        if not isinstance(body, dict):
            return _json_400("Invalid request body")

        err = _check_params(
            body,
            config,
            ["q", "source", "target"],
            limit=config.plan_char_limit,
            strict_unicode=True,
        )
        if err is not None:
            return err
        # `_check_params` made sure that these three are strings.
        q: str = body["q"]
        source: str = body["source"]
        target: str = body["target"]
        fmt_value = body.get("format")
        fmt = (fmt_value if isinstance(fmt_value, str) else "") or "text"

        # The checks of `/translate`, in its order and with its texts. A test compares the bytes.
        fmt_error = _validate_format(fmt)
        if fmt_error:
            return _json_400(fmt_error)
        source_name = "auto"
        if source != "auto":
            src_lang = get_language_by_code(source)
            if src_lang is None:
                return _json_400(f"{source} is not supported")
            source_name = src_lang.name
        tgt_lang = get_language_by_code(target)
        if tgt_lang is None:
            return _json_400(f"{target} is not supported")

        place = plans.take_place()
        if place is None:
            return Response(
                content={"error": "Too many plans are waiting. Try again later."},
                status_code=HTTP_429_TOO_MANY_REQUESTS,
                media_type="application/json",
                headers={"retry-after": str(RETRY_AFTER_S)},
            )

        async def make_plan() -> tuple[Sizing, Plan]:
            sizing = await size_plan(
                q,
                fmt,
                source_name=source_name,
                target_name=tgt_lang.name,
                config=config,
                engine=engine,
            )
            build = functools.partial(
                build_plan, q, fmt, sizing.piece_chars, config=config, detect=source == "auto"
            )
            return sizing, await place.run(build)

        # A page asks again after each change of the text and drops the older request: the
        # plan of a client that left is not made while the next client waits.
        with place:
            made = await run_while_connected(make_plan(), request.receive)
        if made is None:
            return Response(
                content={"error": "The client left"},
                status_code=_CLIENT_LEFT,
                media_type="application/json",
            )
        sizing, plan = made
        # Counts only, never the text.
        _plan_log.info(
            "translate plan (chars=%d bytes=%d pieces=%d sent=%d too_long=%d mode=%s seconds=%.3f)",
            plan.chars,
            plan.bytes,
            len(plan.pieces),
            sum(piece.t and not piece.x for piece in plan.pieces),
            sum(piece.x for piece in plan.pieces),
            sizing.mode,
            time.monotonic() - started,
        )
        content: dict[str, Any] = {"bytes": plan.bytes, "chars": plan.chars}
        if plan.detected is not None:
            content["detectedLanguage"] = _detection_json(plan.detected)
        content["keptAttributeTexts"] = plan.kept_attribute_texts
        content["keptScriptTexts"] = plan.kept_script_texts
        content["mode"] = sizing.mode
        content["offsetUnit"] = "utf16"
        content["pieceChars"] = plan.piece_chars
        content["pieces"] = [_piece_json(piece) for piece in plan.pieces]
        content["requestBytes"] = config.char_limit
        return Response(content=content, status_code=HTTP_200_OK, media_type="application/json")

    @get("/bridge/info", name="bridge_info")
    async def bridge_info() -> dict[str, Any]:
        # No key check: a page reads `keyRequired` here to know that it must ask for one.
        # The limit and the price come from one read of the model list; the two waits for
        # its first read run together, so the answer waits at most one FIRST_READ_WAIT_S.
        model_id = llm_client.model or ""
        if engine is None:
            max_model_len, price = None, await pricing.info_price(model_id)
        else:
            max_model_len, price = await asyncio.gather(
                engine.model_limit(), pricing.info_price(model_id)
            )
        return {
            "features": {
                "modelSelect": False,
                "piece": config.split_enabled,
                "plan": config.split_enabled,
            },
            "keyRequired": bool(config.api_key),
            "limits": {
                "parallel": config.split_parallel,
                "planBytes": config.plan_char_limit,
                "requestBytes": config.char_limit,
            },
            "model": {
                # An embedder can have a client with no model name yet (None).
                "id": model_id,
                "maxModelLen": max_model_len,
            },
            # v0.6.0: the price of the model id (docs/cost-headers.md, "GET /bridge/info").
            "price": prices.price_info(price),
            "version": version,
        }

    @post("/translate_file", name="translate_file")
    async def translate_file() -> Response:
        return Response(
            content={"error": "Not implemented"},
            status_code=HTTP_501_NOT_IMPLEMENTED,
            media_type="application/json",
        )

    @post("/suggest", name="suggest")
    async def suggest() -> Response:
        return Response(
            content={"error": "Not implemented"},
            status_code=HTTP_501_NOT_IMPLEMENTED,
            media_type="application/json",
        )

    return Router(
        path="/",
        route_handlers=[
            health,
            languages,
            frontend_settings,
            detect,
            translate,
            translate_plan,
            bridge_info,
            translate_file,
            suggest,
        ],
    )
