"""Engine "hybrid": typed tools first, model-written SQL only when the tools cannot express the question.

The builder is safer and more predictable, so it gets the first try. If it returns no table (it said it cannot
help, hit an error, or its tools were not enough, e.g. grouping by year), the question goes to sqlgen.
"""

from __future__ import annotations

import logging
from typing import Any

from backend.observability import span

from .engine import EngineReply

log = logging.getLogger(__name__)


def _answered(reply: EngineReply) -> bool:
    return any(b.get("type") == "table" for b in reply.blocks)


class HybridEngine:
    name = "hybrid"

    def __init__(self, first=None, second=None) -> None:
        # injectable for tests; the defaults are the real engines
        if first is None or second is None:
            from .builder_engine import BuilderEngine
            from .sql_engine import SqlEngine

            first, second = first or BuilderEngine(), second or SqlEngine()
        self.first, self.second = first, second

    def run(self, question: str, history: list[dict[str, str]]) -> EngineReply:
        with span("engine", self.name, input={"question": question}) as sp:
            reply = self._run(question, history)
            sp.set(output={"blocks": [b["type"] for b in reply.blocks]}, route=reply.meta.get("route"))
            return reply

    def _run(self, question: str, history: list[dict[str, str]]) -> EngineReply:
        reply = self.first.run(question, history)
        if _answered(reply):
            return self._tag(reply, "builder")
        log.info("hybrid: builder gave no table, trying sqlgen")
        try:
            fallback = self.second.run(question, history)
        except Exception:
            log.warning("hybrid: sqlgen failed too", exc_info=True)
            return self._tag(reply, "builder")  # the builder's own explanation is the better answer
        return self._tag(fallback if _answered(fallback) else reply, "sqlgen" if _answered(fallback) else "builder")

    def _tag(self, reply: EngineReply, route: str) -> EngineReply:
        meta: dict[str, Any] = {**reply.meta, "engine": self.name, "route": route}
        return EngineReply(blocks=reply.blocks, meta=meta)
