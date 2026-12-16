"""Shared Groq client (OpenAI-compatible chat completions + tool calling) with 429 retry.

Needs GROQ_API_KEY. Optional: GROQ_MODEL (default below), GROQ_BASE_URL.
Everything that talks to the model goes through complete(), so rate-limit handling lives in one place.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any

import httpx

MAX_RETRIES = 3  # extra tries after a 429
MAX_WAIT_S = 30


def enabled() -> bool:
    return bool(os.environ.get("GROQ_API_KEY"))


def call_groq(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> httpx.Response:
    """One HTTP call, no retry."""
    base_url = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    body: dict[str, Any] = {
        "model": os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"),
        "messages": messages,
        "temperature": 0,
    }
    if tools:
        body.update(tools=tools, tool_choice="auto")
    return httpx.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
        json=body,
        timeout=60,
    )


def _wait_seconds(res: httpx.Response) -> float:
    """How long Groq asks us to wait (Retry-After header or 'try again in 1.5s'), capped."""
    header = res.headers.get("retry-after")
    if header and re.fullmatch(r"[\d.]+", header):
        return min(float(header) + 0.5, MAX_WAIT_S)
    hit = re.search(r"try again in ([\d.]+)s", res.text)
    return min(float(hit.group(1)) + 1, MAX_WAIT_S) if hit else 5.0


def complete(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Return the model's reply message. Retries on 429; other failures raise RuntimeError (details stay in logs)."""
    for attempt in range(MAX_RETRIES + 1):
        res = call_groq(messages, tools)
        if res.status_code == 429 and attempt < MAX_RETRIES:
            time.sleep(_wait_seconds(res))
            continue
        break
    if res.status_code != 200:
        raise RuntimeError(f"Groq {res.status_code}: {res.text[:300]}")
    return res.json()["choices"][0]["message"]
