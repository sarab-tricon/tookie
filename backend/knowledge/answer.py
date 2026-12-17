"""Turns retrieved sections into an answer that comes only from those sections.

Model choice (first that applies):
  1. OLLAMA_MODEL set  -> local Ollama (OLLAMA_URL, default http://localhost:11434); data stays on this machine.
  2. GROQ_API_KEY set  -> the shared Groq client.
  3. neither           -> extractive: the best section's own text is returned, no model involved.
"""

from __future__ import annotations

import os
from typing import Any

from .store import Section

NO_ANSWER = "NO_ANSWER"
SYSTEM_PROMPT = (
    "You answer questions for Toorak staff using ONLY the document excerpts provided. "
    "Do not use outside knowledge and do not guess. Be concise (at most 4 sentences). "
    f"If the excerpts do not clearly answer the question, reply with exactly {NO_ANSWER} and nothing else."
)
MAX_EXTRACT_CHARS = 700


def _prompt(question: str, sections: list[Section]) -> list[dict[str, Any]]:
    excerpts = "\n\n".join(f"[{s.doc} > {s.section}]\n{s.text}" for s in sections)
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Excerpts:\n{excerpts}\n\nQuestion: {question}"},
    ]


def mode() -> str:
    if os.environ.get("OLLAMA_MODEL"):
        return "ollama"
    return "groq" if os.environ.get("GROQ_API_KEY") else "extractive"


def _extractive(sections: list[Section]) -> str:
    text = sections[0].text
    return text if len(text) <= MAX_EXTRACT_CHARS else text[:MAX_EXTRACT_CHARS].rsplit(" ", 1)[0] + "..."


def generate(question: str, sections: list[Section]) -> str | None:
    """Answer text, or None when the docs do not cover the question."""
    m = mode()
    if m == "extractive":
        return _extractive(sections)
    messages = _prompt(question, sections)
    if m == "ollama":
        import httpx

        res = httpx.post(
            os.environ.get("OLLAMA_URL", "http://localhost:11434") + "/api/chat",
            json={"model": os.environ["OLLAMA_MODEL"], "messages": messages, "stream": False, "options": {"temperature": 0}},
            timeout=120,
        )
        res.raise_for_status()
        text = (res.json().get("message") or {}).get("content", "")
    else:
        from backend.orchestrator import llm_client

        text = llm_client.complete(messages).get("content") or ""
    text = text.strip()
    return None if not text or NO_ANSWER in text else text
