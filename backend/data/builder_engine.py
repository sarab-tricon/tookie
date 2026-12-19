"""Engine "builder": a Groq tool loop over query_loans and count_loans. The model never writes SQL."""

from __future__ import annotations

import json
from typing import Any

from backend.observability import span
from backend.orchestrator import llm_client
from backend.tools.loans import AGGREGATE_TOOL_DEFINITION as AGGREGATE_TOOL
from backend.tools.loans import COUNT_TOOL_DEFINITION as COUNT_TOOL
from backend.tools.loans import TOOL_DEFINITION as LOANS_TOOL
from backend.tools.loans import aggregate_loans, count_loans, error_blocks, query_loans, to_blocks

from .engine import EngineReply

MAX_STEPS = 4
MAX_HISTORY = 6
TOOLS = [LOANS_TOOL, COUNT_TOOL, AGGREGATE_TOOL]

SYSTEM_PROMPT = (
    "You answer questions about Toorak loans. "
    "For questions that list loans, call the query_loans tool (never write SQL). Use only fields the tool allows. "
    'For "how many" questions, call count_loans (not query_loans) and state the number from its result. '
    'For "total", "average", "highest" or "lowest" amounts, call aggregate_loans and state the numbers from its result. '
    "State values are two-letter codes (TX, FL, CO), so convert names like Texas to TX. "
    "Earlier assistant messages may end with a [context: ...] note about what was run; use it to understand "
    "follow-ups, but never repeat it. "
    "After a tool returns, reply with one short sentence; the table is shown to the user separately, "
    "so do not repeat the rows (but do state a count's number). "
    "If the request cannot be answered with these tools, say briefly that you cannot help with that yet."
)


def _run_tool(name: str, raw_args: str) -> tuple[str, list[dict[str, Any]]]:
    """Run one tool call. Returns (content for the model, reply blocks)."""
    try:
        args = json.loads(raw_args or "{}")
        if not isinstance(args, dict):
            raise ValueError("arguments must be an object")
        if name == "query_loans":
            result = query_loans(args)
            blocks = [b for b in to_blocks(result) if b["type"] == "table"]
            summary = {"columns": result["columns"], "row_count": len(result["rows"]), "truncated": result["truncated"]}
            return json.dumps(summary), blocks
        if name == "aggregate_loans":
            result = aggregate_loans(args)
            blocks = [b for b in to_blocks(result) if b["type"] == "table"]
            return json.dumps(result), blocks  # a handful of numbers, so the model sees them to quote
        if name == "count_loans":
            result = count_loans(args)
            blocks = [b for b in to_blocks(result) if b["type"] == "table"]
            return json.dumps(result), blocks  # counts are tiny, so the model sees the numbers
        return json.dumps({"error": f'Unknown tool "{name}".'}), []
    except Exception as err:  # lets the model correct itself; details stay in the log
        text = error_blocks(err)[0]["text"]
        return json.dumps({"error": text}), []


class BuilderEngine:
    name = "builder"

    def run(self, question: str, history: list[dict[str, str]]) -> EngineReply:
        with span("engine", self.name, input={"question": question, "history": history}) as sp:
            reply = self._run(question, history)
            sp.set(output={"blocks": [b["type"] for b in reply.blocks]})
            return reply

    def _run(self, question: str, history: list[dict[str, str]]) -> EngineReply:
        messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        messages += history[-MAX_HISTORY:]
        messages.append({"role": "user", "content": question})
        extra_blocks: list[dict[str, Any]] = []
        tool_calls: list[dict[str, Any]] = []

        for _ in range(MAX_STEPS):
            msg = llm_client.complete(messages, TOOLS)
            calls = msg.get("tool_calls") or []
            if not calls:
                text = (msg.get("content") or "").strip() or "Done."
                return EngineReply(
                    blocks=[{"type": "text", "text": text}, *extra_blocks],
                    meta={"engine": self.name, "tool_calls": tool_calls},
                )
            messages.append(msg)
            for call in calls:
                name, raw = call["function"]["name"], call["function"].get("arguments", "")
                tool_calls.append({"tool": name, "args": raw})
                with span("tool", name, input=raw) as sp:
                    content, blocks = _run_tool(name, raw)
                    result = json.loads(content)
                    sp.set(output=result, tables=len(blocks))
                    if "error" in result:
                        sp.fail(result["error"])
                extra_blocks.extend(blocks)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
        return EngineReply(
            blocks=[{"type": "error", "text": "I could not finish that request."}],
            meta={"engine": self.name, "tool_calls": tool_calls},
        )
