"""Engine "sqlgen": model-written SQL, validated and run read-only (backend/tools/sqlgen)."""

from __future__ import annotations

import logging

from backend.observability import span

from .engine import EngineReply

log = logging.getLogger(__name__)


class SqlEngine:
    name = "sqlgen"

    def run(self, question: str, history: list[dict[str, str]]) -> EngineReply:
        from backend.tools import sqlgen  # looked up at call time so tests can patch answer_question

        with span("engine", self.name, input={"question": question, "history": history}) as sp:
            result = sqlgen.answer_question(question, history)
            log.info("sqlgen sql=%s attempts=%s", result["sql"], result["attempts"])
            sp.set(output={"blocks": [b["type"] for b in result["blocks"]]}, sql=result["sql"], attempts=result["attempts"])
            return EngineReply(
                blocks=result["blocks"],
                meta={"engine": self.name, "sql": result["sql"], "attempts": result["attempts"]},
            )
