"""Shared LLM client (OpenAI-compatible chat completions + tool calling) with 429 retry, fallback tier, and circuit breaker.

Primary: GROQ_API_KEY, GROQ_MODEL, GROQ_BASE_URL.
Optional fallback: LLM_FALLBACK_MODEL (+ LLM_FALLBACK_API_KEY / GEMINI_API_KEY, LLM_FALLBACK_BASE_URL).
Everything that talks to the model goes through complete(), so rate-limit and resilience handling live in one place.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from backend.observability import span

# Running token totals, read by the eval harness (reset with reset_usage()).
usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "fallbacks": 0}

MAX_RETRIES = 3  # extra tries after a 429
MAX_WAIT_S = 30
DEFAULT_TIMEOUT_S = 60.0
GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
TRANSIENT_STATUSES = {502, 503, 504}


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    base_url: str
    api_key: str
    model: str


class CircuitBreaker:
    """Simple consecutive-failure circuit breaker for an LLM provider."""

    def __init__(self, threshold: int = 5, cooldown_s: float = 60.0) -> None:
        self.threshold = threshold
        self.cooldown_s = cooldown_s
        self.failures = 0
        self.open_until = 0.0

    def is_open(self, now: float | None = None) -> bool:
        t = time.monotonic() if now is None else now
        return t < self.open_until

    def record_success(self) -> None:
        self.failures = 0
        self.open_until = 0.0

    def record_failure(self, now: float | None = None) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            t = time.monotonic() if now is None else now
            self.open_until = t + self.cooldown_s

    def reset(self) -> None:
        self.failures = 0
        self.open_until = 0.0


_primary_cb = CircuitBreaker()


def reset_usage() -> None:
    usage.update(calls=0, prompt_tokens=0, completion_tokens=0, fallbacks=0)


def _model() -> str:
    return os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")


def _timeout() -> float:
    raw = os.environ.get("LLM_TIMEOUT_S", "")
    try:
        return float(raw) if raw else DEFAULT_TIMEOUT_S
    except ValueError:
        return DEFAULT_TIMEOUT_S


def _primary_config() -> ProviderConfig | None:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        return None
    return ProviderConfig(
        name="primary",
        base_url=os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/"),
        api_key=key,
        model=_model(),
    )


def _fallback_config() -> ProviderConfig | None:
    """Resolve optional fallback provider (explicit LLM_FALLBACK_*, GEMINI_API_KEY, or secondary Groq model)."""
    fb_model = os.environ.get("LLM_FALLBACK_MODEL", "").strip()
    fb_key = os.environ.get("LLM_FALLBACK_API_KEY", "").strip()
    fb_url = os.environ.get("LLM_FALLBACK_BASE_URL", "").strip()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    gemini_model = os.environ.get("GEMINI_MODEL", "").strip()
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()

    if fb_model or fb_key or fb_url:
        key = fb_key or gemini_key or groq_key
        if not key:
            return None
        default_url = GEMINI_OPENAI_BASE_URL if (gemini_key and not fb_key and not groq_key) else os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
        return ProviderConfig(
            name="fallback",
            base_url=(fb_url or default_url).rstrip("/"),
            api_key=key,
            model=fb_model or gemini_model or _model(),
        )
    if gemini_key and gemini_model:
        return ProviderConfig(
            name="fallback",
            base_url=GEMINI_OPENAI_BASE_URL,
            api_key=gemini_key,
            model=gemini_model,
        )
    return None


def enabled() -> bool:
    return bool(_primary_config() or _fallback_config())


def _post_completion(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
) -> httpx.Response:
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0,
    }
    max_tokens = os.environ.get("LLM_MAX_TOKENS", "").strip()
    if max_tokens.isdigit():
        body["max_tokens"] = int(max_tokens)
    if tools:
        body.update(tools=tools, tool_choice="auto")
    return httpx.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json=body,
        timeout=_timeout(),
    )


def call_groq(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> httpx.Response:
    """One HTTP call to the primary Groq-compatible endpoint, no retry."""
    base_url = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
    return _post_completion(base_url, os.environ["GROQ_API_KEY"], _model(), messages, tools)


def call_provider(
    cfg: ProviderConfig,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
) -> httpx.Response:
    """One HTTP call to a configured provider; routes primary through call_groq for testability."""
    if cfg.name == "primary":
        return call_groq(messages, tools)
    return _post_completion(cfg.base_url, cfg.api_key, cfg.model, messages, tools)


def _wait_seconds(res: httpx.Response) -> float:
    """How long the provider asks us to wait (Retry-After header or 'try again in 1.5s'), capped."""
    header = res.headers.get("retry-after")
    if header and re.fullmatch(r"[\d.]+", header):
        return min(float(header) + 0.5, MAX_WAIT_S)
    hit = re.search(r"try again in ([\d.]+)s", res.text)
    return min(float(hit.group(1)) + 1, MAX_WAIT_S) if hit else 5.0


def _call_with_retries(
    cfg: ProviderConfig,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
) -> tuple[httpx.Response, list[float]]:
    waits: list[float] = []
    for attempt in range(MAX_RETRIES + 1):
        try:
            res = call_provider(cfg, messages, tools)
        except httpx.HTTPError as err:
            if attempt < MAX_RETRIES:
                wait = min(1.5 * (2**attempt), MAX_WAIT_S)
                waits.append(wait)
                time.sleep(wait)
                continue
            raise RuntimeError(f"{cfg.name} transport error: {err}") from err
        if res.status_code == 429 and attempt < MAX_RETRIES:
            wait = _wait_seconds(res)
            waits.append(wait)
            time.sleep(wait)
            continue
        if res.status_code in TRANSIENT_STATUSES and attempt < MAX_RETRIES:
            wait = min(1.5 * (2**attempt), MAX_WAIT_S)
            waits.append(wait)
            time.sleep(wait)
            continue
        return res, waits
    raise RuntimeError(f"{cfg.name} exhausted retries")


def _extract_message(body: dict[str, Any], sp: Any) -> dict[str, Any]:
    u = body.get("usage") or {}
    usage["calls"] += 1
    usage["prompt_tokens"] += u.get("prompt_tokens", 0)
    usage["completion_tokens"] += u.get("completion_tokens", 0)
    message = body["choices"][0]["message"]
    sp.set(output=message, prompt_tokens=u.get("prompt_tokens", 0), completion_tokens=u.get("completion_tokens", 0))
    return message


def complete(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Return the model's reply message. Retries on 429/502-504/network errors and falls back when configured."""
    primary = _primary_config()
    fallback = _fallback_config()
    if not primary and not fallback:
        raise RuntimeError("No LLM provider configured.")

    tool_names = [t["function"]["name"] for t in tools or []]
    model_label = primary.model if primary else fallback.model  # type: ignore[union-attr]
    with span("llm", model_label, input={"messages": messages, "tools_offered": tool_names}) as sp:
        last_err: Exception | None = None

        if primary and not _primary_cb.is_open():
            try:
                res, waits = _call_with_retries(primary, messages, tools)
                sp.set(http_status=res.status_code, rate_limit_waits_s=waits)
                if res.status_code == 200:
                    _primary_cb.record_success()
                    return _extract_message(res.json(), sp)
                _primary_cb.record_failure()
                last_err = RuntimeError(f"Groq {res.status_code}: {res.text[:300]}")
            except Exception as err:
                _primary_cb.record_failure()
                last_err = err
        elif primary and _primary_cb.is_open():
            last_err = RuntimeError("Primary LLM circuit breaker is open")
            sp.set(circuit_open=True)

        if fallback:
            usage["fallbacks"] += 1
            sp.set(fallback=True, fallback_model=fallback.model)
            res, waits = _call_with_retries(fallback, messages, tools)
            sp.set(fallback_http_status=res.status_code, fallback_waits_s=waits)
            if res.status_code == 200:
                return _extract_message(res.json(), sp)
            raise RuntimeError(f"Fallback {res.status_code}: {res.text[:300]}")

        raise last_err or RuntimeError("LLM call failed.")
