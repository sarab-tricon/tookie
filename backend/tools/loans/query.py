"""query_loans: structured, read-only loan queries. The model never writes SQL.

Input:  {"columns": [...], "filters": [{"field", "op", "value"}], "sort": [{"field", "direction"}], "limit": n}
Output: {"columns", "rows", "truncated"}  ->  to_blocks() turns it into reply blocks.

Fields are "table.column" or just "column" (an unqualified name means the first table
that has it, in the order loan, loan_property, loan_user).
Everything comes from the allow-list below. Anything else is refused.
Soft-deleted rows are always excluded. Related tables are joined on loan_id.
"""

from __future__ import annotations

import logging
import math
import os
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable

log = logging.getLogger(__name__)

# ---- Allow-list (blocked columns are simply not listed) -------------------------------------
SCHEMA: dict[str, dict[str, str]] = {
    "loan": {
        "loan_id": "number", "primary_loan_id": "string", "toorak_loan_id": "string", "loan_type": "string",
        "loan_status": "string", "purchased_date": "date", "current_upb": "number", "originator_name": "string",
        "seller_name": "string", "loan_structure": "string", "loan_purpose": "string", "toorak_product": "string",
        "funding_channel": "string", "servicer": "string", "servicer_loan_number": "string",
        "delinquency_status": "string", "boarded_at_servicer": "string", "source": "string",
        "created_on": "date", "updated_on": "date",
    },
    "loan_property": {
        "loan_property_id": "number", "loan_id": "number", "property_address": "string",
        "property_address_display": "string", "city": "string", "state": "string", "postal_code": "string",
        "property_type": "string", "loan_property_order": "number", "created_on": "date", "updated_on": "date",
    },
    "loan_user": {
        "loan_user_id": "number", "loan_id": "number", "party_id": "string", "name": "string",
        "first_name": "string", "last_name": "string", "entity_name": "string", "loan_user_type": "string",
        "is_primary": "boolean", "borrowing_type": "string", "created_on": "date", "updated_on": "date",
    },
}
TABLE_ORDER = ["loan", "loan_property", "loan_user"]  # "loan" is always the base table

OPS_BY_TYPE: dict[str, list[str]] = {
    "number": ["=", "!=", ">", ">=", "<", "<=", "in", "is_null", "is_not_null"],
    "date": ["=", "!=", ">", ">=", "<", "<=", "is_null", "is_not_null"],
    "string": ["=", "!=", "in", "contains", "is_null", "is_not_null"],
    "boolean": ["=", "!=", "is_null", "is_not_null"],
}
SQL_OPS = {"=": "=", "!=": "<>", ">": ">", ">=": ">=", "<": "<", "<=": "<="}

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
MAX_IN_VALUES = 50
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}([T ][\d:.]+Z?)?")


class QueryError(Exception):
    """A problem with the request that is safe to show to the user."""


# ---- Field resolution -----------------------------------------------------------------------
def _resolve_field(field: Any) -> tuple[str, str, str]:
    if not isinstance(field, str) or not field:
        raise QueryError("A field name is missing.")
    if "." in field:
        table, column = field.split(".", 1)
        if table not in SCHEMA or column not in SCHEMA[table]:
            raise QueryError(f'The field "{field}" isn\'t available.')
    else:
        column = field
        table = next((t for t in TABLE_ORDER if column in SCHEMA[t]), None)
        if table is None:
            raise QueryError(f'The field "{field}" isn\'t available.')
    return table, column, SCHEMA[table][column]


def _check_value(column: str, ftype: str, value: Any) -> Any:
    def bad() -> QueryError:
        return QueryError(f'The value for "{column}" must be a {ftype}.')

    if ftype == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise bad()
    elif ftype == "boolean":
        if not isinstance(value, bool):
            raise bad()
    elif ftype == "date":
        if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
            raise QueryError(f'The value for "{column}" must be a date like 2026-01-31.')
    elif not isinstance(value, str):
        raise bad()
    return value


def _q(table: str, column: str) -> str:
    return f'"{table}"."{column}"'


# ---- Build the SQL (pure function, no database needed) --------------------------------------
def build_query(request: Any) -> dict[str, Any]:
    """Validate the request and return {"sql", "params", "limit", "out_columns", "types"}.

    SQL uses %s placeholders (psycopg style); values are always passed as parameters.
    """
    if not isinstance(request, dict):
        raise QueryError("The request is empty.")
    columns = request.get("columns")
    filters = request.get("filters") or []
    sort = request.get("sort") or []

    if not isinstance(columns, list) or len(columns) == 0:
        raise QueryError('Choose at least one column. "All columns" is not allowed.')
    if len(columns) > 30:
        raise QueryError("Too many columns requested (max 30).")
    if not isinstance(filters, list) or len(filters) > 20:
        raise QueryError("Too many filters (max 20).")
    if not isinstance(sort, list) or len(sort) > 3:
        raise QueryError("Too many sort fields (max 3).")

    limit = request.get("limit", DEFAULT_LIMIT)
    if isinstance(limit, float) and limit.is_integer():
        limit = int(limit)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise QueryError("The limit must be a whole number of 1 or more.")
    limit = min(limit, MAX_LIMIT)

    used = {"loan"}

    # SELECT
    selected = [_resolve_field(c) for c in columns]
    used.update(t for t, _, _ in selected)
    counts: dict[str, int] = {}
    for _, column, _ in selected:
        counts[column] = counts.get(column, 0) + 1
    out_columns = [f"{t}_{c}" if counts[c] > 1 else c for t, c, _ in selected]
    select_sql = ", ".join(f'{_q(t, c)} AS "{out_columns[i]}"' for i, (t, c, _) in enumerate(selected))

    # WHERE
    params: list[Any] = []
    where = ['"loan"."deleted_on" IS NULL']
    for flt in filters:
        if not isinstance(flt, dict):
            raise QueryError("A field name is missing.")
        table, column, ftype = _resolve_field(flt.get("field"))
        used.add(table)
        op = flt.get("op")
        if op not in OPS_BY_TYPE[ftype]:
            raise QueryError(f'"{op}" can\'t be used on "{column}" (a {ftype} field).')
        col = _q(table, column)
        if op == "is_null":
            where.append(f"{col} IS NULL")
        elif op == "is_not_null":
            where.append(f"{col} IS NOT NULL")
        elif op == "in":
            values = flt.get("value")
            if not isinstance(values, list) or not 0 < len(values) <= MAX_IN_VALUES:
                raise QueryError(f'"in" needs a list of 1 to {MAX_IN_VALUES} values.')
            for v in values:
                params.append(_check_value(column, ftype, v))
            where.append(f"{col} IN ({', '.join(['%s'] * len(values))})")
        elif op == "contains":
            v = _check_value(column, ftype, flt.get("value"))
            params.append("%" + re.sub(r"([\\%_])", r"\\\1", v) + "%")
            where.append(f"{col} ILIKE %s")
        else:
            params.append(_check_value(column, ftype, flt.get("value")))
            where.append(f"{col} {SQL_OPS[op]} %s")

    # ORDER BY
    order_parts = []
    for s in sort:
        if not isinstance(s, dict):
            raise QueryError("A field name is missing.")
        table, column, _ = _resolve_field(s.get("field"))
        used.add(table)
        direction = str(s.get("direction") or "asc").lower()
        if direction not in ("asc", "desc"):
            raise QueryError("Sort direction must be asc or desc.")
        order_parts.append(f"{_q(table, column)} {direction.upper()} NULLS LAST")

    # FROM + JOINs (only tables that are actually used)
    joins = [
        f'LEFT JOIN public."{t}" AS "{t}" ON "{t}"."loan_id" = "loan"."loan_id" AND "{t}"."deleted_on" IS NULL'
        for t in TABLE_ORDER
        if t != "loan" and t in used
    ]

    # Fetch one extra row so we can tell the user the list was cut off.
    sql = (
        f'SELECT {select_sql} FROM public."loan" AS "loan" {" ".join(joins)} '
        f'WHERE {" AND ".join(where)}'
        + (f' ORDER BY {", ".join(order_parts)}' if order_parts else "")
        + f" LIMIT {limit + 1}"
    )
    return {
        "sql": sql,
        "params": params,
        "limit": limit,
        "out_columns": out_columns,
        "types": [ftype for _, _, ftype in selected],
    }


# ---- Run it ---------------------------------------------------------------------------------
_pool = None


def _get_pool():
    global _pool
    if _pool is None:
        from psycopg.rows import dict_row  # imported here so build_query works without the package
        from psycopg_pool import ConnectionPool

        url = os.environ.get("DATABASE_URL")
        if not url:
            raise RuntimeError("DATABASE_URL is not set.")
        # Use the tookie_ro user: read-only, column-level grants.
        _pool = ConnectionPool(url, min_size=1, max_size=5, timeout=5, kwargs={"row_factory": dict_row}, open=True)
    return _pool


def _run_sql(sql: str, params: list[Any]) -> list[dict[str, Any]]:
    with _get_pool().connection() as conn:
        return conn.execute(sql, params).fetchall()


def _clean_value(v: Any, ftype: str) -> Any:
    if v is None:
        return None
    if isinstance(v, Decimal):  # NUMERIC comes back as Decimal
        return int(v) if v == v.to_integral_value() else float(v)
    if ftype == "date":
        if isinstance(v, datetime):
            return v.date().isoformat()
        if isinstance(v, date):
            return v.isoformat()
    return v


def query_loans(request: Any, run: Callable[[str, list[Any]], list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """Validate, run and tidy a loan query. `run(sql, params)` can be swapped out in tests."""
    built = build_query(request)
    rows = (run or _run_sql)(built["sql"], built["params"])
    truncated = len(rows) > built["limit"]
    out = [
        [_clean_value(r[c], built["types"][i]) for i, c in enumerate(built["out_columns"])]
        for r in rows[: built["limit"]]
    ]
    return {"columns": built["out_columns"], "rows": out, "truncated": truncated}


# ---- Reply blocks ---------------------------------------------------------------------------
def to_blocks(result: dict[str, Any]) -> list[dict[str, Any]]:
    if not result["rows"]:
        return [{"type": "text", "text": "No loans match those filters."}]
    n = len(result["rows"])
    plus = "+" if result["truncated"] else ""
    note = f" Showing the first {n}; narrow the filters to see fewer." if result["truncated"] else ""
    return [
        {"type": "text", "text": f"Found {n}{plus} matching rows.{note}"},
        {"type": "table", "columns": result["columns"], "rows": result["rows"]},
    ]


def error_blocks(err: Exception) -> list[dict[str, Any]]:
    if isinstance(err, QueryError):
        return [{"type": "error", "text": str(err)}]
    log.error("query_loans failed", exc_info=err)  # details stay in the server log, not in the chat
    return [{"type": "error", "text": "I could not run that query."}]


# ---- Tool definition to give the model (OpenAI function-calling format; Groq uses the same) --
_ALL_FIELDS = [f"{t}.{c}" for t in TABLE_ORDER for c in SCHEMA[t]]

TOOL_DEFINITION: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "query_loans",
        "description": (
            'Read loan records. Choose columns, optional filters, sort and limit. Fields are "table.column". '
            "Tables: loan (base), loan_property (city, state...), loan_user (borrowers; loan_user_type PB = "
            "primary borrower, CB co-borrower, CG guarantor). "
            "Related tables join automatically on loan_id. Deleted loans are always excluded. Never write SQL."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "columns": {"type": "array", "items": {"type": "string", "enum": _ALL_FIELDS}, "minItems": 1},
                "filters": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "field": {"type": "string", "enum": _ALL_FIELDS},
                            "op": {
                                "type": "string",
                                "enum": ["=", "!=", ">", ">=", "<", "<=", "in", "contains", "is_null", "is_not_null"],
                            },
                            "value": {},
                        },
                        "required": ["field", "op"],
                    },
                },
                "sort": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "field": {"type": "string", "enum": _ALL_FIELDS},
                            "direction": {"type": "string", "enum": ["asc", "desc"]},
                        },
                        "required": ["field"],
                    },
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT},
            },
            "required": ["columns"],
        },
    },
}
