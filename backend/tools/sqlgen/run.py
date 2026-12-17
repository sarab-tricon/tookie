"""Execute validated SQL safely and expose answer_question(), the experiment's entry point."""

from __future__ import annotations

import logging
from typing import Any, Callable

from backend.observability import span
from backend.tools.loans.query import _clean_value, _get_pool

from . import generate
from .validate import MAX_ROWS, SqlRejected

log = logging.getLogger(__name__)
TIMEOUT_MS = 5000


def execute_readonly(sql: str) -> list[dict[str, Any]]:
    """Run hardened SQL in a read-only transaction with a timeout (DATABASE_URL should be the tookie_ro user)."""
    with span("db", "sql (sqlgen, read-only)", input={"sql": sql}) as sp:
        with _get_pool().connection() as conn:
            with conn.transaction():
                conn.execute("SET TRANSACTION READ ONLY")
                conn.execute(f"SET LOCAL statement_timeout = {TIMEOUT_MS}")
                rows = conn.execute(sql).fetchall()
        sp.set(rows=len(rows))
    return [{k: _clean_value(v, "date" if hasattr(v, "isoformat") else "") for k, v in r.items()} for r in rows]


def answer_question(
    question: str,
    history: list[dict[str, str]] | None = None,
    llm: Callable[[list[dict[str, str]]], str] = generate._groq,
    execute: Callable[[str], list[dict[str, Any]]] = execute_readonly,
) -> dict[str, Any]:
    """Question -> SQL -> rows -> answer. Returns {"blocks": [...], "sql": ..., "attempts": n} (blocks follow the chat contract)."""
    try:
        out = generate.generate_sql(question, history, llm=llm, execute=execute)
    except SqlRejected as err:
        return {"blocks": [{"type": "error", "text": str(err)}], "sql": None, "attempts": 0}
    except Exception:
        log.error("sqlgen failed", exc_info=True)
        return {"blocks": [{"type": "error", "text": "I could not run that query."}], "sql": None, "attempts": 0}

    rows = out["rows"]
    truncated = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]
    text = generate.summarize(question, out["sql"], rows, llm=llm)
    blocks: list[dict[str, Any]] = [{"type": "text", "text": text}]
    if rows:
        cols = list(rows[0].keys())
        blocks.append({"type": "table", "columns": cols, "rows": [[r[c] for c in cols] for r in rows]})
    if truncated:
        blocks.append({"type": "text", "text": f"Showing the first {MAX_ROWS} rows; narrow the question to see fewer."})
    return {"blocks": blocks, "sql": out["sql"], "attempts": out["attempts"]}
