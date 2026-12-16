"""Server-side conversation memory, kept in process (a POC needs nothing more; it resets on restart).

A session holds the chat as model messages. Each assistant turn can carry a short "[context: ...]" note
saying which tool and filters produced it, so a follow-up like "now only Florida" can build on them.
"""

from __future__ import annotations

import time
import uuid
from collections import OrderedDict
from typing import Any

MAX_MESSAGES = 20  # per session
MAX_SESSIONS = 500
TTL_SECONDS = 2 * 60 * 60
NOTE_LIMIT = 300


class SessionStore:
    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._data: OrderedDict[str, tuple[float, list[dict[str, str]]]] = OrderedDict()

    def new_id(self) -> str:
        return uuid.uuid4().hex

    def history(self, session_id: str) -> list[dict[str, str]]:
        """Earlier messages for this session ([] if unknown or expired)."""
        entry = self._data.get(session_id)
        if entry is None:
            return []
        if self._clock() - entry[0] > TTL_SECONDS:
            del self._data[session_id]
            return []
        return list(entry[1])

    def add_turn(self, session_id: str, user_text: str, assistant_text: str, note: str = "") -> None:
        messages = self.history(session_id)
        reply = assistant_text + (f"\n[context: {note[:NOTE_LIMIT]}]" if note else "")
        messages += [{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}]
        self._data[session_id] = (self._clock(), messages[-MAX_MESSAGES:])
        self._data.move_to_end(session_id)
        while len(self._data) > MAX_SESSIONS:
            self._data.popitem(last=False)


def note_from_meta(meta: dict[str, Any]) -> str:
    """A compact description of what the engine ran, for the next turn's context."""
    if meta.get("sql"):
        return f"sql: {meta['sql']}"
    calls = meta.get("tool_calls") or []
    return "; ".join(f"{c['tool']} {c['args']}" for c in calls)


store = SessionStore()
