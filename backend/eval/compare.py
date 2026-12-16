"""Compare an engine's answer with the gold result. Pure functions, no database."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from typing import Any


def norm(v: Any) -> str:
    """One comparable string per value: numbers to 2 decimals, dates as ISO, None as '', text trimmed."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, (int, float, Decimal)):
        return f"{float(v):.2f}"
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return str(v).strip()


def _rows(rows: list[list[Any]]) -> list[tuple[str, ...]]:
    # column order and names are ignored: each row is its sorted values
    return [tuple(sorted(norm(v) for v in r)) for r in rows]


def matches(gold: list[list[Any]], got: list[list[Any]], loose: bool = False) -> bool:
    """Same rows, in any order. `loose`: the answer may carry extra columns (e.g. a city next to the loan id)."""
    g, r = _rows(gold), _rows(got)
    if len(g) != len(r):
        return False
    if not loose:
        return Counter(g) == Counter(r)
    # every gold row's values must be found inside a distinct answer row
    pool = [Counter(row) for row in r]
    for row in g:
        need = Counter(row)
        hit = next((i for i, have in enumerate(pool) if not need - have), None)
        if hit is None:
            return False
        pool.pop(hit)
    return True


def table_rows(blocks: list[dict[str, Any]]) -> list[list[Any]]:
    """Rows of the first table block in a reply ([] if there is none)."""
    return next((b["rows"] for b in blocks if b.get("type") == "table"), [])
