"""Request tracing: a tree of spans (model calls, tools, SQL, retrieval) for one chat request.

Usage (only where something is worth seeing):

    with span("tool", "query_loans", input=args) as sp:
        ...
        sp.set(output=summary, rows=n)

Tracing is off unless OBSERVABILITY=1. With no active trace (tests, the eval harness) span() does nothing, so
instrumented code needs no `if` around it. Nothing here may ever break a request: failures are swallowed.
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Iterator

log = logging.getLogger(__name__)

MAX_STRING = 8000          # characters kept per string value
MAX_SPAN_BYTES = 60_000    # JSON size kept per span input/output
SECRET_KEYS = {"authorization", "api_key", "apikey", "password", "secret", "access_token", "x-api-key"}


def enabled() -> bool:
    return os.environ.get("OBSERVABILITY") == "1"


def clip(value: Any, _depth: int = 0) -> Any:
    """A JSON-safe copy: secrets masked, long strings cut, oversized values replaced by a preview."""
    if _depth > 12:
        return "[too deep]"
    if isinstance(value, str):
        return value if len(value) <= MAX_STRING else value[:MAX_STRING] + f"... [{len(value) - MAX_STRING} more characters]"
    if isinstance(value, dict):
        return {str(k): ("[redacted]" if str(k).lower() in SECRET_KEYS else clip(v, _depth + 1)) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [clip(v, _depth + 1) for v in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return clip(str(value), _depth + 1)  # dates, Decimals, exceptions...


def _bounded(value: Any) -> Any:
    out = clip(value)
    try:
        text = json.dumps(out, default=str)
    except (TypeError, ValueError):
        return {"_unserializable": True}
    if len(text) > MAX_SPAN_BYTES:
        return {"_truncated": True, "preview": text[:2000]}
    return out


class Span:
    def __init__(self, kind: str, name: str, parent_id: str | None, t0: float, input: Any = None) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.parent_id = parent_id
        self.kind = kind
        self.name = name
        self.start_ms = int((time.monotonic() - t0) * 1000)
        self._begin = time.monotonic()
        self.duration_ms = 0
        self.status = "ok"
        self.error: str | None = None
        self.input = input
        self.output: Any = None
        self.attrs: dict[str, Any] = {}

    def set(self, output: Any = None, **attrs: Any) -> None:
        if output is not None:
            self.output = output
        self.attrs.update(attrs)

    def fail(self, error: BaseException | str) -> None:
        self.status = "error"
        self.error = str(error)[:500]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "parent_id": self.parent_id, "kind": self.kind, "name": self.name,
            "start_ms": self.start_ms, "duration_ms": self.duration_ms, "status": self.status, "error": self.error,
            "input": _bounded(self.input), "output": _bounded(self.output), "attrs": clip(self.attrs),
        }


class _NoSpan:
    """Stands in when there is no active trace."""

    def set(self, *a: Any, **k: Any) -> None: ...
    def fail(self, *a: Any, **k: Any) -> None: ...


class Trace:
    def __init__(self, **fields: Any) -> None:
        self.id = str(uuid.uuid4())
        self.started_at = datetime.now(timezone.utc)
        self.t0 = time.monotonic()
        self.fields = fields
        self.spans: list[Span] = []


_current: ContextVar[Trace | None] = ContextVar("tookie_trace", default=None)
_stack: ContextVar[tuple[str, ...]] = ContextVar("tookie_span_stack", default=())


def start_trace(**fields: Any) -> Trace | None:
    """Begin tracing the current request (session_id, engine, user_message, ...). None when tracing is off."""
    if not enabled():
        return None
    trace = Trace(**fields)
    _current.set(trace)
    _stack.set(())
    return trace


def current() -> Trace | None:
    return _current.get()


@contextmanager
def span(kind: str, name: str, input: Any = None) -> Iterator[Span | _NoSpan]:
    trace = _current.get()
    if trace is None:
        yield _NoSpan()
        return
    stack = _stack.get()
    sp = Span(kind, name, stack[-1] if stack else None, trace.t0, input)
    trace.spans.append(sp)
    token = _stack.set(stack + (sp.id,))
    try:
        yield sp
    except BaseException as err:
        sp.fail(err)
        raise
    finally:
        sp.duration_ms = int((time.monotonic() - sp._begin) * 1000)
        _stack.reset(token)


def finish_trace(trace: Trace | None, *, blocks: Any = None, meta: dict[str, Any] | None = None,
                 error: BaseException | str | None = None) -> dict[str, Any] | None:
    """Close the trace, hand it to the store, and return it (None if tracing is off). Never raises."""
    if trace is None:
        return None
    try:
        from . import store

        meta = dict(meta or {})
        spans = [s.to_dict() for s in trace.spans]
        llm = [s for s in spans if s["kind"] == "llm"]
        record = {
            "trace_id": trace.id,
            "started_at": trace.started_at.isoformat(),
            "duration_ms": int((time.monotonic() - trace.t0) * 1000),
            "session_id": trace.fields.get("session_id"),
            "engine": trace.fields.get("engine"),
            "route": meta.get("route"),
            "user_message": clip(trace.fields.get("user_message")),
            "status": "error" if error else "ok",
            "error": str(error)[:500] if error else None,
            "llm_calls": len(llm),
            "prompt_tokens": sum(int(s["attrs"].get("prompt_tokens") or 0) for s in llm),
            "completion_tokens": sum(int(s["attrs"].get("completion_tokens") or 0) for s in llm),
            "db_queries": sum(1 for s in spans if s["kind"] == "db"),
            "blocks": _bounded(blocks),
            "spans": spans,
            "meta": clip({k: v for k, v in meta.items() if k != "tool_calls"}),
        }
        store.get_store().save(record)
        return record
    except Exception:
        log.warning("could not record trace", exc_info=True)
        return None
    finally:
        _current.set(None)
        _stack.set(())
