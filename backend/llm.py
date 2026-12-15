"""Model call via Groq (OpenAI-compatible chat completions + tool calling).

Needs GROQ_API_KEY. Optional: GROQ_MODEL (default below), GROQ_BASE_URL.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

import httpx

from backend.tools import navigation_tool
from backend.tools.loans import COUNT_TOOL_DEFINITION as COUNT_TOOL
from backend.tools.loans import TOOL_DEFINITION as LOANS_TOOL
from backend.tools.loans import count_loans, error_blocks, query_loans, to_blocks

log = logging.getLogger(__name__)

MAX_STEPS = 4
MAX_HISTORY = 6  # earlier chat messages sent to the model as context
TOOLS = [LOANS_TOOL, COUNT_TOOL, navigation_tool.TOOL_DEFINITION]

SYSTEM_PROMPT = (
    "You are Tookie, an assistant for Toorak staff. "
    "For questions that list loans, call the query_loans tool (never write SQL). Use only fields the tool allows. "
    'For "how many" questions, call count_loans (not query_loans) and state the number from its result. '
    "State values are two-letter codes (TX, FL, CO), so convert names like Texas to TX. "
    "For questions about where something is in the loan portal, or what a portal field or page means, "
    "call the find_field tool; then say in one short sentence what you found and ask if they want you to open it. "
    "After a tool returns, reply with one short sentence; the table or navigation card is shown to the user "
    "separately, so do not repeat the rows or details (but do state a count's number). "
    "If a request is outside loan lookups and portal navigation, say briefly that you cannot help with that yet."
)


def enabled() -> bool:
    return bool(os.environ.get("GROQ_API_KEY"))


def call_groq(messages: list[dict[str, Any]]) -> dict[str, Any]:
    base_url = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    model = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
    res = httpx.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
        json={"model": model, "messages": messages, "tools": TOOLS, "tool_choice": "auto", "temperature": 0},
        timeout=60,
    )
    if res.status_code != 200:
        raise RuntimeError(f"Groq {res.status_code}: {res.text[:300]}")
    return res.json()["choices"][0]["message"]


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
        if name == "count_loans":
            result = count_loans(args)
            blocks = [b for b in to_blocks(result) if b["type"] == "table"]
            return json.dumps(result), blocks  # counts are tiny, so the model sees the numbers
        if name == "find_field":
            summary, blocks = navigation_tool.run(args)
            return json.dumps(summary), blocks
        return json.dumps({"error": f'Unknown tool "{name}".'}), []
    except Exception as err:  # lets the model correct itself; details stay in the log
        text = error_blocks(err)[0]["text"]
        return json.dumps({"error": text}), []


def chat(user_message: str, history: list[dict[str, str]] | None = None) -> dict[str, Any]:
    """Answer one user message. `history` is earlier [{"role": "user"|"assistant", "content": ...}]."""
    messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages += (history or [])[-MAX_HISTORY:]
    messages.append({"role": "user", "content": user_message})
    extra_blocks: list[dict[str, Any]] = []

    for _ in range(MAX_STEPS):
        msg = call_groq(messages)
        calls = msg.get("tool_calls") or []
        if not calls:
            text = (msg.get("content") or "").strip() or "Done."
            return {"blocks": [{"type": "text", "text": text}, *extra_blocks]}
        messages.append(msg)
        for call in calls:
            content, blocks = _run_tool(call["function"]["name"], call["function"].get("arguments", ""))
            extra_blocks.extend(blocks)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
    return {"blocks": [{"type": "error", "text": "I could not finish that request."}]}
