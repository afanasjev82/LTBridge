"""The plan of a long text: the pieces that a client sends to ``/translate`` one by one.

:func:`size_plan` chooses the piece size as the runner does for a whole text: the engine limit,
the byte fit, then a ``/tokenize`` count. A text above :data:`WHOLE_COUNT_CHARS` characters is
counted by three samples. :func:`build_plan` cuts the text with the shared first cut and makes
each sent piece fit into the request limit. It gives each piece as an offset and a length in
UTF-16 units, because JavaScript cuts a text with them. It is synchronous and does no I/O, so a
caller can run it in a thread. No Litestar import, and nothing here writes a log line.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..config import Config
from ..core import sizing
from ..core.html_tree import strip_markup
from ..core.languages import DetectionResult, detect_language
from ..core.prompt import PromptBuilder
from ..core.segments import Segment, copy
from .cut import first_cut, structure_applies
from .engine import EngineInfo
from .optional import defer

#: A text of at most this many characters is counted whole, with one ``/tokenize`` call.
WHOLE_COUNT_CHARS = 24_000
#: The length of each of the three samples of a longer text.
SAMPLE_CHARS = 8_000
#: The piece size when the engine limit is not known or the budget is too small to cut.
FIXED_PIECE_CHARS = 2_000
#: The smallest piece size. A budget just above the allowance would give pieces of a few
#: characters, and a piece above the request limit is cut again: both stop here.
MIN_PIECE_CHARS = 200
#: The language detection of a plan and of an html text reads at most this many characters.
DETECT_CHARS = 100_000

#: The engine counted the text, or the text needs no count.
MODE_TOKENS = "tokens"
#: The engine did not count: the size comes from the UTF-8 bytes, so the pieces are smaller.
MODE_BYTES = "bytes"
#: The engine limit is not known, or the budget is too small to cut.
MODE_FIXED = "fixed"


@dataclass(frozen=True)
class Sizing:
    """The piece size in characters and how it was chosen. ``piece_chars`` None: one piece."""

    mode: str
    piece_chars: int | None


@dataclass(frozen=True)
class Piece:
    """One piece of the text. ``o`` (offset) and ``n`` (length) count UTF-16 units. ``t`` is
    True for a piece that is sent and False for a copy. ``x`` marks a sent piece that is too
    long for a request."""

    o: int
    n: int
    t: bool
    x: bool = False


@dataclass(frozen=True)
class Plan:
    """The pieces of a text without a gap, and the figures of the plan.

    ``piece_chars`` is the target of the first cut, or ``chars`` for a text that is sent whole.
    The two ``kept`` counts are the attribute texts and the scripts with texts in copied parts:
    the client does not send them, so they stay in the source language.
    """

    bytes: int
    chars: int
    piece_chars: int
    pieces: tuple[Piece, ...]
    kept_attribute_texts: int
    kept_script_texts: int
    detected: DetectionResult | None


def utf16_len(text: str) -> int:
    """The length of ``text`` in UTF-16 units."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


async def size_plan(
    q: str,
    fmt: str,
    *,
    source_name: str,
    target_name: str,
    config: Config,
    engine: EngineInfo,
) -> Sizing:
    """Choose the piece size of ``q``, in the order of the runner (``_Run._fit_or_cut``).

    The size is at least :data:`MIN_PIECE_CHARS`, so the number of pieces stays in proportion
    to the text. The runner has no such floor: ``split_max_calls`` stops it. It cuts a sent
    piece again when the piece does not fit.
    """
    budget = sizing.budget(await engine.model_limit(), config.split_max_tokens)
    t_max = 0 if budget is None else sizing.prompt_share(budget, config.split_expansion)
    if t_max <= sizing.ALLOWANCE_TOKENS:
        one = len(q.strip()) <= FIXED_PIECE_CHARS
        return Sizing(MODE_FIXED, None if one else FIXED_PIECE_CHARS)
    if sizing.fits_by_bytes(q, t_max):
        return Sizing(MODE_TOKENS, None)

    def cut_size(mode: str, tokens: int) -> Sizing:
        if len(q.strip()) <= MIN_PIECE_CHARS:
            return Sizing(mode, None)
        return Sizing(mode, max(MIN_PIECE_CHARS, sizing.piece_chars(t_max, len(q), tokens)))

    async def count(text: str) -> int | None:
        builder = PromptBuilder()
        builder.set_source_language(source_name)
        builder.set_target_language(target_name)
        builder.set_format(fmt)
        prompt = builder.build(text)
        return await engine.count(prompt.system, prompt.user)

    if len(q) <= WHOLE_COUNT_CHARS:
        samples = [q]
    else:
        middle = len(q) // 2 - SAMPLE_CHARS // 2
        samples = [q[:SAMPLE_CHARS], q[middle : middle + SAMPLE_CHARS], q[-SAMPLE_CHARS:]]
    counts = await asyncio.gather(*(count(s) for s in samples))
    estimate = 0
    for sample, counted in zip(samples, counts, strict=True):
        if counted is None:
            return cut_size(MODE_BYTES, sizing.utf8_len(q))
        estimate = max(estimate, math.ceil(counted * len(q) / len(sample)))
    if estimate <= t_max:
        return Sizing(MODE_TOKENS, None)
    return cut_size(MODE_TOKENS, estimate)


def detect_html(q: str) -> DetectionResult:
    """The language of the visible text of the html text ``q``.

    The markup goes first, because tag names, attributes, style sheets and scripts are not text
    of a language. Then the first :data:`DETECT_CHARS` characters are read. When no letter is
    left, ``q`` itself is read. The work grows with ``q``: about 0.1 s for a million characters,
    and up to 0.5 s with very dense markup. So a caller on the event loop runs this function in
    a thread. It does not raise.
    """
    try:
        text = strip_markup(q)
    except ValueError:  # Python decodes no character reference with thousands of digits
        text = q
    if not any(map(str.isalpha, text)):
        text = q
    return detect_language(text[:DETECT_CHARS])


def build_plan(q: str, fmt: str, piece_chars: int | None, *, config: Config, detect: bool) -> Plan:
    """Cut ``q`` into pieces of about ``piece_chars`` characters (None: one sent piece).

    A sent piece with more than ``config.char_limit`` UTF-8 bytes is cut again with half the
    target, down to :data:`MIN_PIECE_CHARS`. One that is still too long gets ``x``. ``q`` holds
    no lone surrogate (the caller refuses such a text).
    """
    structure = structure_applies(q, fmt)

    def cut(text: str, target: int) -> list[Segment]:
        return first_cut(text, target, fmt=fmt, structure=structure)

    def too_long(segment: Segment) -> bool:
        return segment.send and sizing.utf8_len(segment.text) > config.char_limit

    target = first_target = len(q) if piece_chars is None else piece_chars
    segments = _whole(q) if piece_chars is None else cut(q, target)
    while target > MIN_PIECE_CHARS and any(too_long(s) for s in segments):
        target = max(MIN_PIECE_CHARS, target // 2)
        segments = [p for s in segments for p in (cut(s.text, target) if too_long(s) else [s])]

    detected = None
    if detect:
        detected = detect_html(q) if fmt == "html" else detect_language(q[:DETECT_CHARS])
    attribute_texts = script_texts = 0
    if config.html_texts and fmt == "html" and not structure:
        attribute_texts, script_texts = _kept_texts(segments, scripts=config.html_script_texts)
    return Plan(
        bytes=sizing.utf8_len(q),
        chars=len(q),
        piece_chars=first_target,
        pieces=_pieces(segments, too_long),
        kept_attribute_texts=attribute_texts,
        kept_script_texts=script_texts,
        detected=detected,
    )


def _whole(q: str) -> list[Segment]:
    """``q`` as one sent piece (also without a letter, as the runner sends it), with its outer
    whitespace copied."""
    core = q.strip()
    if not core:
        return [copy(q)] if q else []
    start = len(q) - len(q.lstrip())
    parts = [copy(q[:start]), Segment(core, True), copy(q[start + len(core) :])]
    return [p for p in parts if p.text]


def _kept_texts(segments: Sequence[Segment], *, scripts: bool) -> tuple[int, int]:
    """How many different attribute texts, and how many scripts with texts, the copies hold.

    These are the texts that the runner translates in its optional phase (:func:`defer`). A
    copy that raises counts nothing, as the runner keeps it unchanged.
    """
    values: set[str] = set()
    script_texts = 0
    for segment in segments:
        if segment.send:
            continue
        try:
            deferred = defer(segment.text, scripts=scripts)
        except Exception:  # noqa: BLE001 - a count never fails a plan
            deferred = None
        if deferred is not None:
            values.update(slot.value for slot in deferred.attrs)
            script_texts += deferred.script is not None
    return len(values), script_texts


def _pieces(segments: Sequence[Segment], too_long: Callable[[Segment], bool]) -> tuple[Piece, ...]:
    """The segments as pieces with UTF-16 offsets; neighbouring copies become one piece."""
    out: list[Piece] = []
    offset = 0
    for segment in segments:
        n = utf16_len(segment.text)
        if out and not segment.send and not out[-1].t:
            out[-1] = Piece(out[-1].o, out[-1].n + n, False)
        else:
            out.append(Piece(offset, n, segment.send, too_long(segment)))
        offset += n
    return tuple(out)
