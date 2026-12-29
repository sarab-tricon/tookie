from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class ChatMessage(BaseModel):
    role: str
    text: str = ""


class ChatRequest(BaseModel):
    message: str | None = None  # a single message, or...
    messages: list[ChatMessage] | None = None  # ...the chat so far, newest last (what the frontend sends)
    session_id: str | None = None  # from an earlier reply; the server then remembers the chat
    role: str | None = None  # the user's role, e.g. "employee"
    engine: str | None = None  # data engine name, see backend/data/engine.py (default "builder")


class FeedbackRequest(BaseModel):
    trace_id: str
    rating: Literal["up", "down"]
    comment: str | None = None
    session_id: str | None = None
