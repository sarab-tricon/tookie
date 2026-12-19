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

from backend.observability import span

# Running token totals, read by the eval harness (reset with reset_usage()).
usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}

MAX_RETRIES = 3  # extra tries after a 429
MAX_WAIT_S = 30


def reset_usage() -> None:
    usage.update(calls=0, prompt_tokens=0, completion_tokens=0)


def _model() -> str:
    return os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")


def enabled() -> bool:
    return bool(os.environ.get("GROQ_API_KEY"))


def call_groq(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> httpx.Response:
    """One HTTP call, no retry."""
    base_url = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    body: dict[str, Any] = {
        "model": _model(),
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
    tool_names = [t["function"]["name"] for t in tools or []]
    with span("llm", _model(), input={"messages": messages, "tools_offered": tool_names}) as sp:
        waits: list[float] = []
        for attempt in range(MAX_RETRIES + 1):
            res = call_groq(messages, tools)
            if res.status_code == 429 and attempt < MAX_RETRIES:
                wait = _wait_seconds(res)
                waits.append(wait)
                time.sleep(wait)
                continue
            break
        sp.set(http_status=res.status_code, rate_limit_waits_s=waits)
        if res.status_code != 200:
            raise RuntimeError(f"Groq {res.status_code}: {res.text[:300]}")
        body = res.json()
        u = body.get("usage") or {}
        usage["calls"] += 1
        usage["prompt_tokens"] += u.get("prompt_tokens", 0)
        usage["completion_tokens"] += u.get("completion_tokens", 0)
        message = body["choices"][0]["message"]
        sp.set(output=message, prompt_tokens=u.get("prompt_tokens", 0), completion_tokens=u.get("completion_tokens", 0))
        return message
