"""The data-engine interface: one way to answer a data question, with swappable implementations.

Engines: "builder" (typed tools, the model never writes SQL), "sqlgen" (model-written SQL, validated),
and "hybrid" (builder first, sqlgen when the builder cannot answer). Each takes the question plus earlier chat and returns reply blocks and metadata,
so engines can be compared on the same questions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

DEFAULT_ENGINE = "builder"


@dataclass
class EngineReply:
    blocks: list[dict[str, Any]]  # reply blocks, see contracts/chat-api.md
    meta: dict[str, Any] = field(default_factory=dict)  # e.g. {"engine": "sqlgen", "sql": "...", "attempts": 2}


class DataEngine(Protocol):
    name: str

    def run(self, question: str, history: list[dict[str, str]]) -> EngineReply: ...


class UnknownEngine(ValueError):
    pass


def get_engine(name: str | None) -> DataEngine:
    """Look an engine up by name. Imports are lazy so an optional engine costs nothing when unused."""
    key = (name or DEFAULT_ENGINE).lower()
    if key == "builder":
        from .builder_engine import BuilderEngine

        return BuilderEngine()
    if key == "sqlgen":
        from .sql_engine import SqlEngine

        return SqlEngine()
    if key == "hybrid":
        from .hybrid_engine import HybridEngine

        return HybridEngine()
    raise UnknownEngine(f'Unknown engine "{name}".')
