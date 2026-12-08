"""What LTBridge knows about the engine: its context limit and whether ``/tokenize`` works.

:class:`EngineInfo` keeps the engine's ``max_model_len`` (read from ``GET /v1/models``)
and remembers ``/tokenize`` failures, so that neither helper can fail a request or
delay it beyond :data:`HELPER_TIMEOUT_S`. Helper failures of any type are absorbed:
every method returns None instead of raising.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

from ..llm_client import HelperCallError, LLMClient

#: Own timeout of a helper call (``/tokenize``, ``GET /v1/models``), in seconds.
HELPER_TIMEOUT_S = 2.0
#: A limit older than this is re-read in the background, in seconds.
LIMIT_MAX_AGE_S = 60.0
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
        #: Set by the runner once it has logged the "split budget too small" WARNING.
        self.small_budget_warned = False

    async def model_limit(self) -> int | None:
        """Return the engine's ``max_model_len``, or None when it is not known.

        A stale value is returned at once while one background read refreshes it.
        Only when no value was ever read does the caller wait, on a read shared by
        all callers and shielded from their cancellation (at most
        :data:`HELPER_TIMEOUT_S`); after that read fails, callers within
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
        await asyncio.shield(read)
        return self._limit

    async def count(self, system: str, user: str) -> int | None:
        """Return the prompt's token count from ``/tokenize``, or None.

        None comes without a call while a failure hold lasts
        (:data:`TOKENIZE_MISSING_HOLD_S` after a 404 or 405,
        :data:`TOKENIZE_FAILURE_HOLD_S` after any other failure or a timeout), and
        to concurrent callers while the single probe after a hold runs. A count
        that carries ``max_model_len`` also stores it as a fresh limit.
        """
        if self._clock() < self._count_hold_until or self._count_probing:
            return None
        probe = self._count_held
        if probe:
            self._count_probing = True
        try:
            result = await asyncio.wait_for(
                self._llm.tokenize(system, user, timeout_s=HELPER_TIMEOUT_S), HELPER_TIMEOUT_S
            )
            count = result.count
            max_model_len = result.max_model_len
        except Exception as exc:  # noqa: BLE001 - a helper never fails a request
            missing = isinstance(exc, HelperCallError) and exc.status in _MISSING_STATUSES
            hold = TOKENIZE_MISSING_HOLD_S if missing else TOKENIZE_FAILURE_HOLD_S
            self._count_hold_until = self._clock() + hold
            self._count_held = True
            return None
        finally:
            if probe:
                self._count_probing = False
        self._count_held = False
        if max_model_len is not None:
            self._store_limit(max_model_len)
        return count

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
        """Read the limit; a failure, or no limit reported, keeps the old value and holds."""
        try:
            value = await asyncio.wait_for(
                self._llm.read_model_limit(timeout_s=HELPER_TIMEOUT_S), HELPER_TIMEOUT_S
            )
        except Exception:  # noqa: BLE001 - a helper never fails a request
            value = None
        if value is None:
            self._limit_hold_until = self._clock() + LIMIT_RETRY_HOLD_S
            return
        self._store_limit(value)
