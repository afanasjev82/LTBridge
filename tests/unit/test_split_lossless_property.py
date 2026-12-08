"""Property test of the loss-proof runner: whatever is cut, repaired, filled and joined,
the result is the source itself under an engine that echoes the text it is sent.

Built from the coordinator's independent fuzz script. Synthetic text only, seeded, about
300 requests. The engine sometimes answers with finish_reason ``length``, an empty answer
or a transport error; ``/tokenize`` works, is missing (404) or is flaky.

Every third case runs a clean engine that answers with the unit upper-cased instead, on a
plain-text or tag-free request: an echo cannot tell a copied unit from a translated one, an
upper-casing engine can, so those cases assert ``q.upper()`` back with no mark.
"""

from __future__ import annotations

import asyncio
import html
import math
import random

import httpx
from ltbridge.config import Config
from ltbridge.core import sizing
from ltbridge.llm_client import Completion, HelperCallError, TokenCount
from ltbridge.pipeline.engine import EngineInfo
from ltbridge.pipeline.runner import make_job, run_translation

SEED = 1
CASES = 300

WORDS_LAT = [
    *("alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta"),
    *("theta", "iota", "kappa", "lambda", "mu", "nu", "xi"),
]
WORDS_CYR = [
    *("альфа", "бета", "гамма", "дельта", "эпсилон", "дзета"),
    *("эта", "тета", "йота", "каппа", "лямбда"),
]
WORDS_CJK = ["翻訳", "機械", "言語", "文章", "試験", "東京", "学習"]
_FAMILY = chr(0x1F468) + chr(0x200D) + chr(0x1F469) + chr(0x200D) + chr(0x1F467)
EXTRA = ["42", "3.14", "é", _FAMILY, "x" * 90, "&", "<", "a<b", "100%", "—", "…"]
SEPS = ["\n\n", "\n", "\r\n\r\n", "\r\n", " \n \n", "\n\n\n", "\t\n\n", "\n \t \n"]
ENDS = [". ", "! ", "? ", "。", "; ", ", ", " ", "... "]
ENTITIES = ["&amp;", "&nbsp;", "&quot;", "&#39;", "&lt;", "&gt;", "&amp;lt;", "&copy;"]
BLOCK = ["div", "p", "ul", "table", "section", "h2", "blockquote"]
INLINE = ["b", "i", "a", "span", "em"]


def _sentence(rng: random.Random) -> str:
    pool = rng.choice([WORDS_LAT, WORDS_LAT, WORDS_CYR, WORDS_CJK])
    joiner = "" if pool is WORDS_CJK else " "
    words = [rng.choice(pool) for _ in range(rng.randint(1, 25))]
    if rng.random() < 0.15:
        words.insert(rng.randrange(len(words) + 1), rng.choice(EXTRA))
    return joiner.join(words) + rng.choice(ENDS)


def _plain(rng: random.Random) -> str:
    out = [rng.choice(["", "", " ", "\n", "\n\n  "])]
    for _ in range(rng.randint(1, 30)):
        kind = rng.random()
        if kind < 0.1:
            out.append(rng.choice(["Title", "ЗАГОЛОВОК", "1.", "---", "12345", "* * *"]))
        elif kind < 0.15:
            out.append("w" * rng.randint(200, 1500))
        else:
            out.append("".join(_sentence(rng) for _ in range(rng.randint(1, 8))))
        out.append(rng.choice(SEPS))
    if rng.random() < 0.5:
        out.pop()
    out.append(rng.choice(["", "", " ", "\n", " \n\n"]))
    return "".join(out)


def _inline(rng: random.Random, depth: int = 0) -> str:
    parts = []
    for _ in range(rng.randint(1, 4)):
        roll = rng.random()
        if roll < 0.55:
            parts.append(_sentence(rng).replace("<", "&lt;").replace("&", "&amp;"))
        elif roll < 0.7:
            parts.append(rng.choice(ENTITIES))
        elif roll < 0.8:
            parts.append(rng.choice(["<br>", "<br/>", '<img src="a.png" alt="x y">', "<hr />"]))
        elif depth < 2:
            tag = rng.choice(INLINE)
            attr = rng.choice(["", ' href="/a?b=1&amp;c=2"', " class='k'", ' title="a > b"'])
            parts.append(f"<{tag}{attr}>{_inline(rng, depth + 1)}</{tag}>")
    return "".join(parts)


def _block(rng: random.Random, depth: int = 0) -> str:
    roll = rng.random()
    if roll < 0.08:
        return "<!-- note\n\nwith blank lines <p>not markup</p> -->"
    if roll < 0.14:
        return "<script>\nvar a = '<p>x</p>';\n\nif (a < 2) { b(); }\n</script>"
    if roll < 0.18:
        return "<style>\n.a > .b { color: red }\n\n</style>"
    tag = rng.choice(BLOCK)
    if tag == "table":
        rows = "".join(
            "<tr>" + "".join(f"<td>{_inline(rng)}</td>" for _ in range(rng.randint(1, 4))) + "</tr>"
            for _ in range(rng.randint(1, 12))
        )
        return f"<table>{rows}</table>"
    if tag == "ul":
        items = "".join(f"<li>{_inline(rng)}</li>" for _ in range(rng.randint(1, 9)))
        return f"<ul>{items}</ul>"
    if depth < 2 and rng.random() < 0.35:
        joiner = rng.choice(["", "\n", "\n  "])
        inner = joiner.join(_block(rng, depth + 1) for _ in range(rng.randint(1, 5)))
    else:
        inner = _inline(rng)
    return f"<{tag}>{inner}</{tag}>"


def _markup(rng: random.Random) -> str:
    parts = [_block(rng) for _ in range(rng.randint(1, 14))]
    text = rng.choice(["", "\n", "\n\n", "\r\n", "  "]).join(parts)
    roll = rng.random()
    if roll < 0.08:
        text += "<div><p>unclosed " + _sentence(rng)
    elif roll < 0.14:
        text = "</p> stray " + text + " < tail"
    elif roll < 0.2:
        text = _sentence(rng) + text + _sentence(rng)
    elif roll < 0.26:
        # A stray "<" plus a letter: unterminated markup, which is text, not a tag.
        text = text + " x <y " + _sentence(rng)
    return text


def _unit_text(user: str) -> str:
    """The text inside either prompt template."""
    _, _, rest = user.partition("\n\n")
    body = rest.split(": ", 1)[1]
    return body[: body.rindex("\n\n")]


def _tokens(text: str) -> int:
    return math.ceil(len(text.encode("utf-8")) / 2) + 60


class _EchoEngine:
    """Echoes the unit it is sent; sometimes cuts it off, answers empty or raises."""

    def __init__(
        self,
        rng: random.Random,
        *,
        limit: int | None,
        tok: str,
        p_len: float,
        p_empty: float,
        p_raise: float,
        upper: bool = False,
    ) -> None:
        self.rng, self.limit, self.tok = rng, limit, tok
        self.upper = upper
        self.p_len, self.p_empty, self.p_raise = p_len, p_empty, p_raise
        self.sent: list[str] = []
        self.running = self.peak = 0

    async def complete(
        self, system: str, user: str, cap: int | None = None, *, timeout_s: float | None = None
    ) -> Completion:
        self.sent.append(user)
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            await asyncio.sleep(0)
            roll = self.rng.random()
            if roll < self.p_raise:
                raise httpx.ConnectError("synthetic")
            text = _unit_text(user)
            if self.upper:
                return Completion(text.upper(), "stop", _tokens(text), _tokens(text))
            if roll < self.p_raise + self.p_len:
                return Completion(text[: len(text) // 2], "length", _tokens(text), cap)
            if roll < self.p_raise + self.p_len + self.p_empty:
                return Completion("", "stop", _tokens(text), 0)
            return Completion(text, "stop", _tokens(text), _tokens(text))
        finally:
            self.running -= 1

    async def tokenize(
        self, system: str, user: str, *, timeout_s: float | None = None
    ) -> TokenCount:
        await asyncio.sleep(0)
        if self.tok == "missing":
            raise HelperCallError(404)
        if self.tok == "flaky" and self.rng.random() < 0.3:
            raise httpx.ReadTimeout("synthetic")
        return TokenCount(_tokens(_unit_text(user)), self.limit)

    async def read_model_limit(self, *, timeout_s: float | None = None) -> int | None:
        await asyncio.sleep(0)
        return self.limit


def _has_opaque(text: str) -> bool:
    return "<!--" in text or "<script" in text or "<style" in text


async def _upper(rng: random.Random) -> list[str]:
    """One clean request whose engine upper-cases every unit: the result is ``q.upper()``."""
    fmt = rng.choice(["text", "html"])
    q = _plain(rng)
    if not q.strip():
        return []
    limit = rng.choice([None, 600, 1400, 2000, 8192])
    engine = _EchoEngine(
        rng,
        limit=limit,
        tok=rng.choice(["ok", "missing"]),
        p_len=0,
        p_empty=0,
        p_raise=0,
        upper=True,
    )
    config = Config(
        llm_url="http://127.0.0.1:1",
        split_max_tokens=rng.choice([0, 1300, 3000]),
        split_parallel=rng.choice([1, 4, 8]),
        split_max_calls=5000,
        split_deadline_s=0.0,
    )
    job = make_job(q=q, fmt=fmt, source_code="en", target_code="ru", detected=None, config=config)
    result = await asyncio.wait_for(
        run_translation(job, config=config, llm=engine, engine=EngineInfo(engine)),  # type: ignore[arg-type]
        30,
    )
    broken: list[str] = []
    if result.translated != q.upper():
        broken.append(f"not_translated:{fmt}")
    if result.fallback is not None or result.untranslated_chars != 0:
        broken.append(f"marked:{result.fallback}")
    return broken


async def _one(case: int) -> list[str]:
    """Run one seeded request; return the names of the properties it broke."""
    rng = random.Random(SEED * 100003 + case)
    if case % 3 == 2:
        return await _upper(rng)
    fmt = rng.choice(["text", "text", "html"])
    q = _plain(rng) if fmt == "text" or rng.random() < 0.1 else _markup(rng)
    if not q.strip():
        return []
    limit = rng.choice([None, 600, 1400, 1400, 2000, 4000, 8192])
    tok = rng.choice(["ok", "ok", "missing", "flaky"])
    hostile = rng.random() < 0.6
    engine = _EchoEngine(
        rng,
        limit=limit,
        tok=tok,
        p_len=rng.choice([0.0, 0.1, 0.4]) if hostile else 0.0,
        p_empty=rng.choice([0.0, 0.1]) if hostile else 0.0,
        p_raise=rng.choice([0.0, 0.05, 0.3]) if hostile else 0.0,
    )
    config = Config(
        llm_url="http://127.0.0.1:1",
        split_max_tokens=rng.choice([0, 0, 1300, 3000]),
        split_parallel=rng.choice([1, 4, 8]),
        split_max_calls=rng.choice([3, 64, 64, 5000]),
        split_deadline_s=rng.choice([0.0, 300.0]),
    )
    job = make_job(q=q, fmt=fmt, source_code="en", target_code="ru", detected=None, config=config)
    try:
        result = await asyncio.wait_for(
            run_translation(job, config=config, llm=engine, engine=EngineInfo(engine)),  # type: ignore[arg-type]
            30,
        )
    except httpx.ConnectError:
        return []  # no unit passed: the engine failure is raised, as documented
    broken: list[str] = []
    if fmt == "text":
        same = result.translated == q
    else:
        same = html.unescape(result.translated) == html.unescape(q)
    if not same:
        broken.append(f"not_lossless:{fmt}")
    if not 0 <= result.untranslated_chars <= len(q):
        broken.append("untranslated_out_of_range")
    if (result.fallback is None) != (result.untranslated_chars == 0):
        broken.append("mark_and_count_disagree")
    if engine.peak > max(1, config.split_parallel):
        broken.append("parallel_limit_exceeded")
    if len(engine.sent) > max(1, config.split_max_calls):
        broken.append("call_limit_exceeded")
    budget = sizing.budget(limit, config.split_max_tokens)
    t_max = sizing.prompt_share(budget, config.split_expansion) if budget else None
    for user in engine.sent:
        text = _unit_text(user)
        if text == q:
            continue  # the whole text, sent before any cut
        if fmt == "html" and _has_opaque(text):
            broken.append("opaque_span_sent")
            break
        if t_max is not None and t_max > sizing.ALLOWANCE_TOKENS and _tokens(text) > t_max:
            broken.append("oversized_unit_sent")
            break
    return broken


def test_split_runner_is_lossless_under_a_hostile_echo_engine() -> None:
    async def run_all() -> list[tuple[int, str]]:
        failures: list[tuple[int, str]] = []
        for case in range(CASES):
            failures.extend((case, name) for name in await _one(case))
        return failures

    failures = asyncio.run(run_all())
    assert failures == [], f"seed {SEED}: (case, property) {failures[:20]}"
