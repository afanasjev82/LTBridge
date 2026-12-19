"""What LTBridge knows about the engine: its context limit, its price and whether
``/tokenize`` works.

:class:`EngineInfo` keeps the engine's ``max_model_len`` (read from ``GET /v1/models``)
and remembers ``/tokenize`` failures, so that neither helper can fail a request or
delay it beyond :data:`HELPER_TIMEOUT_S`. Helper failures of any type are absorbed:
every method returns None instead of raising.

v0.6.0: the same ``GET /v1/models`` read also gives the engine's price (the ``pricing`` of
the row of the model id, ``docs/cost-headers.md``, "The engine's price"). The price has its
own age (:data:`PRICE_MAX_AGE_S`): a limit from ``/tokenize`` refreshes only the limit
(``_store_limit``), never the price.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import TypeGuard, cast

import httpx

from ..core.prices import Price, engine_price
from ..llm_client import HelperCallError, LLMClient, ModelInfo

#: Own timeout of a helper call (``/tokenize``, ``GET /v1/models``), in seconds.
HELPER_TIMEOUT_S = 2.0
#: The longest a request waits for the first read of the limit, in seconds (well inside the
#: 1 s grace); the read itself goes on and fills the cache for later requests.
FIRST_READ_WAIT_S = 0.5
#: A limit older than this is re-read in the background, in seconds.
LIMIT_MAX_AGE_S = 60.0
#: A price whose last read is older than this is re-read in the background, in seconds.
PRICE_MAX_AGE_S = 60.0
#: After a failed limit read, no new read starts for this long, in seconds.
LIMIT_RETRY_HOLD_S = 5.0
#: ``/tokenize`` is not called for this long after a 404 or 405, in seconds.
TOKENIZE_MISSING_HOLD_S = 60.0
#: ``/tokenize`` is not called for this long after any other failure, in seconds.
TOKENIZE_FAILURE_HOLD_S = 5.0

_MISSING_STATUSES = frozenset({404, 405})


class EngineInfo:
    """The engine limit cache and the ``/tokenize`` failure memory, shared by all requests.

    Args:
        llm: the client whose ``read_model_limit`` and ``tokenize`` helpers are called.
        clock: monotonic time source in seconds (injectable for tests).
    """

    def __init__(self, llm: LLMClient, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._llm = llm
        self._clock = clock
        self._limit: int | None = None
        self._limit_at = 0.0
        self._read: asyncio.Task[None] | None = None
        self._tasks: set[asyncio.Task[None]] = set()
        self._limit_hold_until = 0.0
        self._count_hold_until = 0.0
        self._count_held = False
        self._count_probing = False
        #: Bumped by every failed count: a success clears the held state only when no count
        #: failed while it ran.
        self._count_failures = 0
        #: Set by the runner once it has logged the "split budget too small" WARNING.
        self.small_budget_warned = False
        #: The engine's price of ``_price_model`` from the last read that succeeded (None: no
        #: usable price), and the clock time of that read (None: no read succeeded yet).
        self._price: Price | None = None
        self._price_model: str | None = None
        self._price_at: float | None = None

    async def model_limit(self) -> int | None:
        """Return the engine's ``max_model_len``, or None when it is not known.

        A stale value is returned at once while one background read refreshes it.
        Only when no value was ever read does the caller wait, on a read shared by
        all callers and never cancelled by them, for at most :data:`FIRST_READ_WAIT_S`
        (the read itself is bounded by :data:`HELPER_TIMEOUT_S` and fills the cache
        when it lands later); after that read fails, callers within
        :data:`LIMIT_RETRY_HOLD_S` get None without waiting.
        """
        now = self._clock()
        if self._limit is not None:
            stale = now - self._limit_at > LIMIT_MAX_AGE_S
            if stale and self._read is None and now >= self._limit_hold_until:
                self._start_read()
            return self._limit
        read = self._read
        if read is None:
            if now < self._limit_hold_until:
                return None
            read = self._start_read()
        await asyncio.wait([read], timeout=FIRST_READ_WAIT_S)
        return self._limit

    async def count(self, system: str, user: str) -> int | None:
        """Return the prompt's token count from ``/tokenize``, or None.

        None comes without a call while a failure hold lasts
        (:data:`TOKENIZE_MISSING_HOLD_S` after a 404 or 405,
        :data:`TOKENIZE_FAILURE_HOLD_S` after any other failure or a timeout), and
        to concurrent callers while the single probe after a hold runs. A count
        that carries a positive ``max_model_len`` also stores it as a fresh limit.
        A wait for a pooled connection that timed out (:class:`httpx.PoolTimeout`)
        returns None to this caller only: a full pool says nothing about ``/tokenize``.
        A success clears the held state only when no other count failed while it ran.
        """
        if self._clock() < self._count_hold_until or self._count_probing:
            return None
        probe = self._count_held
        if probe:
            self._count_probing = True
        failures = self._count_failures
        try:
            result = await asyncio.wait_for(
                self._llm.tokenize(system, user, timeout_s=HELPER_TIMEOUT_S), HELPER_TIMEOUT_S
            )
            count = result.count
            max_model_len = result.max_model_len
        except Exception as exc:  # noqa: BLE001 - a helper never fails a request
            if _is_pool_timeout(exc):
                return None
            missing = isinstance(exc, HelperCallError) and exc.status in _MISSING_STATUSES
            hold = TOKENIZE_MISSING_HOLD_S if missing else TOKENIZE_FAILURE_HOLD_S
            self._count_hold_until = self._clock() + hold
            self._count_held = True
            self._count_failures += 1
            return None
        finally:
            if probe:
                self._count_probing = False
        if self._count_failures == failures:
            self._count_held = False
        if _usable_limit(max_model_len):
            self._store_limit(max_model_len)
        return count

    def engine_price(self, model_id: str) -> Price | None:
        """Return the engine's price for ``model_id`` held now, or None; never waits.

        Starts one background read of the model list when no read succeeded yet or the last
        one is older than :data:`PRICE_MAX_AGE_S` (outside the hold after a failed read). A
        price of another model id is never returned. Each call takes the price held at its
        start.
        """
        now = self._clock()
        if self._price_stale(now) and self._read is None and now >= self._limit_hold_until:
            self._start_read()
        return self._held_price(model_id)

    async def price(self, model_id: str) -> Price | None:
        """Return the engine's price for ``model_id``; wait for the first read as
        :meth:`model_limit` does (at most :data:`FIRST_READ_WAIT_S`)."""
        if self._price_at is not None and self._price_model == model_id:
            return self.engine_price(model_id)
        read = self._read
        if read is None:
            if self._clock() < self._limit_hold_until:
                return self._held_price(model_id)
            read = self._start_read()
        await asyncio.wait([read], timeout=FIRST_READ_WAIT_S)
        return self._held_price(model_id)

    def _held_price(self, model_id: str) -> Price | None:
        return self._price if self._price_model == model_id else None

    def _price_stale(self, now: float) -> bool:
        return self._price_at is None or now - self._price_at > PRICE_MAX_AGE_S

    def _store_limit(self, value: int) -> None:
        self._limit = value
        self._limit_at = self._clock()

    def _start_read(self) -> asyncio.Task[None]:
        """Start the one limit read, owned by this object rather than any caller."""
        task = asyncio.get_running_loop().create_task(self._read_limit())
        self._read = task
        self._tasks.add(task)
        task.add_done_callback(self._read_done)
        return task

    def _read_done(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if self._read is task:
            self._read = None
        if not task.cancelled():
            task.exception()  # consumed: a read never fails a request

    async def _read_limit(self) -> None:
        """Read the limit and the price.

        A failure keeps the old limit and the old price, and holds. A read that succeeds
        stores the price of the model id (None removes it); with no limit reported it keeps
        the old limit and holds.
        """
        try:
            info = await asyncio.wait_for(self._read_info(), HELPER_TIMEOUT_S)
        except Exception:  # noqa: BLE001 - a helper never fails a request
            info = None
        if info is None:
            self._limit_hold_until = self._clock() + LIMIT_RETRY_HOLD_S
            return
        self._price = engine_price(info.pricing)
        self._price_model = info.model
        self._price_at = self._clock()
        if not _usable_limit(info.max_model_len):
            self._limit_hold_until = self._clock() + LIMIT_RETRY_HOLD_S
            return
        self._store_limit(info.max_model_len)

    async def _read_info(self) -> ModelInfo:
        """One read of the model list. A client with only ``read_model_limit`` (an embedder's
        or a test's) gives the limit and no price."""
        read_info = getattr(self._llm, "read_model_info", None)
        if read_info is not None:
            return cast(ModelInfo, await read_info(timeout_s=HELPER_TIMEOUT_S))
        limit = await self._llm.read_model_limit(timeout_s=HELPER_TIMEOUT_S)
        return ModelInfo(max_model_len=limit, pricing=None, model=getattr(self._llm, "model", ""))


def _usable_limit(value: object) -> TypeGuard[int]:
    """True for a limit worth storing: an int above 0 (0 or below is a failed read)."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_pool_timeout(exc: BaseException) -> bool:
    """True when ``exc`` is, or was raised from, a wait for a pooled connection."""
    return isinstance(exc, httpx.PoolTimeout) or isinstance(exc.__cause__, httpx.PoolTimeout)
