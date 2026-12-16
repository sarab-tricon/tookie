"""Engine "builder": the Groq tool loop with query_loans / count_loans / find_field (backend/llm.py)."""

from __future__ import annotations

from .engine import EngineReply


class BuilderEngine:
    name = "builder"

    def run(self, question: str, history: list[dict[str, str]]) -> EngineReply:
        from backend import llm  # imported at call time so tests can patch llm.call_groq

        reply = llm.chat(question, history)
        return EngineReply(blocks=reply["blocks"], meta={"engine": self.name})
