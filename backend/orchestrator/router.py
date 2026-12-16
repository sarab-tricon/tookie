"""The orchestrator: decides what a message needs, then hands it to the right module.

The model sees two tools: ask_data (any question about loan data; answered by the selected DataEngine)
and find_field (portal navigation, ask-first). The knowledge base will become a third tool.
"""

from __future__ import annotations

import json
from typing import Any

from backend.data import DataEngine, EngineReply
from backend.tools import navigation_tool

from . import llm_client

MAX_STEPS = 3
MAX_HISTORY = 6  # earlier chat messages sent to the model as context

ASK_DATA_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "ask_data",
        "description": (
            "Answer any question about loan data: lists, counts, filters, comparisons. "
            "Pass the user's request as one complete, standalone question; use the earlier chat to resolve "
            'words like "those" or "only in Florida".'
        ),
        "parameters": {
            "type": "object",
            "properties": {"question": {"type": "string"}},
            "required": ["question"],
        },
    },
}
TOOLS = [ASK_DATA_TOOL, navigation_tool.TOOL_DEFINITION]

SYSTEM_PROMPT = (
    "You are Tookie, an assistant for Toorak staff. "
    "For any question about loan data (listing, counting, filtering, comparing loans) call ask_data; "
    "never answer data questions yourself. "
    "For questions about where something is in the loan portal, or what a portal field or page means, "
    "call the find_field tool; then say in one short sentence what you found and ask if they want you to open it. "
    "Earlier assistant messages may end with a [context: ...] note about what was run; use it to understand "
    "follow-ups, but never repeat it to the user. "
    "If a request is outside loan data and portal navigation, say briefly that you cannot help with that yet."
)


def respond(user_message: str, history: list[dict[str, str]], engine: DataEngine) -> EngineReply:
    """Answer one user message. `history` is earlier [{"role": "user"|"assistant", "content": ...}]."""
    messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages += history[-MAX_HISTORY:]
    messages.append({"role": "user", "content": user_message})
    extra_blocks: list[dict[str, Any]] = []

    for _ in range(MAX_STEPS):
        msg = llm_client.complete(messages, TOOLS)
        calls = msg.get("tool_calls") or []
        if not calls:
            text = (msg.get("content") or "").strip() or "Done."
            return EngineReply(blocks=[{"type": "text", "text": text}, *extra_blocks], meta={"engine": engine.name})
        messages.append(msg)
        for call in calls:
            name, raw = call["function"]["name"], call["function"].get("arguments", "")
            if name == "ask_data":  # the engine writes the whole reply, so no further model call is needed
                return engine.run(_question(raw, user_message), history[-MAX_HISTORY:])
            content, blocks = _run_find_field(name, raw)
            extra_blocks.extend(blocks)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
    return EngineReply(blocks=[{"type": "error", "text": "I could not finish that request."}], meta={"engine": engine.name})


def _question(raw_args: str, fallback: str) -> str:
    try:
        q = json.loads(raw_args or "{}").get("question")
    except (ValueError, AttributeError):
        q = None
    return q.strip() if isinstance(q, str) and q.strip() else fallback


def _run_find_field(name: str, raw_args: str) -> tuple[str, list[dict[str, Any]]]:
    if name != "find_field":
        return json.dumps({"error": f'Unknown tool "{name}".'}), []
    try:
        args = json.loads(raw_args or "{}")
        if not isinstance(args, dict):
            raise ValueError("arguments must be an object")
        summary, blocks = navigation_tool.run(args)
        return json.dumps(summary), blocks
    except Exception:
        return json.dumps({"error": "That lookup failed."}), []
