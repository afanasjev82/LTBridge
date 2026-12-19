"""Which price applies to a model id: the configured table, else the engine's price.

``docs/cost-headers.md``, "The price table": a configured price for the model id wins over the
engine's price for the same id, as a whole. When no configured price has the id, the engine's
price applies (only with the split on: :class:`~.engine.EngineInfo` reads it). A configured
table that is not valid gives no price from either source.
"""

from __future__ import annotations

from ..core.prices import Price, PriceTable
from .engine import EngineInfo


class Pricing:
    """The price lookup of one router.

    Args:
        table: the configured prices (``read_price_setting`` of ``--prices``).
        engine: the engine info that holds the engine's price; None with the split off.
    """

    def __init__(self, table: PriceTable, engine: EngineInfo | None) -> None:
        self.table = table
        self.engine = engine

    def price_for(self, model_id: str) -> Price | None:
        """The price that applies now to ``model_id``, or None; never waits."""
        if not self.table.valid:
            return None
        configured = self.table.get(model_id)
        if configured is not None or self.engine is None:
            return configured
        return self.engine.engine_price(model_id)

    async def info_price(self, model_id: str) -> Price | None:
        """The price for ``GET /bridge/info``: as :meth:`price_for`, but it waits for the first
        read of the engine's price as ``maxModelLen`` does."""
        if not self.table.valid:
            return None
        configured = self.table.get(model_id)
        if configured is not None or self.engine is None:
            return configured
        return await self.engine.price(model_id)
