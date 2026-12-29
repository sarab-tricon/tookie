"""Shared request/reply models. Depends on nothing else in the repo; everyone may import it.

The wire format is documented in contracts/chat-api.md (repo root). Change both together.
"""

from .chat import ChatMessage, ChatRequest, FeedbackRequest

__all__ = ["ChatMessage", "ChatRequest", "FeedbackRequest"]
