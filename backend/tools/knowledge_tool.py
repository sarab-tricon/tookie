"""Model-facing wrapper for the knowledge base (policies, guidelines, how-to documents).

The router sees only TOOL_DEFINITION and run(). The answering itself lives in backend/knowledge (search_docs).
"""

from __future__ import annotations

from typing import Any

from backend.knowledge import search_docs

TOOL_DEFINITION: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "ask_knowledge_base",
        "description": (
            "Answer questions about Toorak policies, guidelines, processes and how-to documents "
            '(for example "what is the max LTV for a bridge loan?" or "how do I process a payoff?"). '
            "Not for loan data and not for locating portal fields. "
            "Pass the user's request as one complete, standalone question."
        ),
        "parameters": {
            "type": "object",
            "properties": {"question": {"type": "string"}},
            "required": ["question"],
        },
    },
}


def run(args: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return (result for the model, sources). The router attaches `sources` to the final `text` block."""
    question = args.get("question")
    question = question.strip() if isinstance(question, str) else ""
    if not question:
        return {"status": "not_found"}, []

    res = search_docs(question)  # backend/knowledge: answers only from the published docs
    if not res["answered"]:
        return {"status": "not_found"}, []
    sources = [{k: src[k] for k in ("docName", "section", "lastUpdated")} for src in res["sources"]]
    return {"status": "found", "answer": res["answer"], "sources": sources}, sources
