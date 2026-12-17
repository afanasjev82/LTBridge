"""The queue of ``/translate_plan``: one plan at a time, and a limit for the plans that wait.

The plan of a long text takes seconds of CPU time, so it runs in one thread beside the event
loop. A request waits for its turn on the event loop, not in the queue of the thread pool:

* a request that is cancelled while it waits makes no plan, and its text is free at once;
* at the stop of the process only the plan that runs is in the pool. Python waits for each job
  of a thread pool before it exits, so waiting jobs there would delay the stop.

A plan that runs cannot be stopped. The next one starts when its thread is ready.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from types import TracebackType
from typing import Self

from ..pipeline.plan import Plan

#: This many plans may wait, beside the one that runs. Each one holds its text in memory.
MAX_WAITING_PLANS = 8
#: The ``Retry-After`` value, in seconds, of a request that found no place.
RETRY_AFTER_S = 2


class PlanQueue:
    """One thread for the plans, and the places of the requests that wait for it."""

    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ltbridge-plan")
        self._turn = asyncio.Lock()
        self._waiting = 0

    def take_place(self) -> PlanPlace | None:
        """A place in the queue, or None when :data:`MAX_WAITING_PLANS` requests wait."""
        if self._waiting >= MAX_WAITING_PLANS:
            return None
        self._waiting += 1
        return PlanPlace(self)

    def _leave(self) -> None:
        self._waiting -= 1

    async def _run(self, place: PlanPlace, job: Callable[[], Plan]) -> Plan:
        await self._turn.acquire()
        place.leave()
        try:
            future = asyncio.get_running_loop().run_in_executor(self._pool, job)
        except BaseException:
            self._turn.release()
            raise
        # The turn ends with the thread, not with the request: shield keeps the future of a
        # request that is cancelled.
        future.add_done_callback(lambda _: self._turn.release())
        return await asyncio.shield(future)


class PlanPlace:
    """The place of one request: from :meth:`PlanQueue.take_place` until its plan starts or
    the ``with`` block ends."""

    def __init__(self, queue: PlanQueue) -> None:
        self._queue = queue
        self._held = True

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.leave()

    def leave(self) -> None:
        """Give the place back (only the first call counts)."""
        if self._held:
            self._held = False
            self._queue._leave()

    async def run(self, job: Callable[[], Plan]) -> Plan:
        """Wait for the turn of this request, then run ``job`` in the plan thread."""
        return await self._queue._run(self, job)
