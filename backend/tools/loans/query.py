"""query_loans: structured, read-only loan queries. The model never writes SQL.

Input:  {"columns": [...], "filters": [{"field", "op", "value"}], "sort": [{"field", "direction"}], "limit": n}
Output: {"columns", "rows", "truncated"}  ->  to_blocks() turns it into reply blocks.

Fields are "table.column" or just "column" (an unqualified name means the first table
that has it, in the order of the semantic model: loan, loan_property, loan_user).
Everything comes from the semantic model (backend/data/semantic/model.yaml). Anything else is refused.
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

from backend.data import semantic
from backend.observability import span

log = logging.getLogger(__name__)

# ---- Allow-list: comes from the semantic model (backend/data/semantic/model.yaml) -------------
# Blocked columns are simply not in the model.
_MODEL = semantic.load()
SCHEMA: dict[str, dict[str, str]] = _MODEL.schema
TABLE_ORDER = _MODEL.table_order  # "loan" is always the base table
AGGREGATABLE = set(_MODEL.aggregatable)  # "table.column" fields that SUM/AVG/MIN/MAX may be applied to
AGG_FUNCS = {"sum": "SUM", "avg": "AVG", "min": "MIN", "max": "MAX"}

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
def _check_limit(limit: Any) -> int:
    if isinstance(limit, float) and limit.is_integer():
        limit = int(limit)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise QueryError("The limit must be a whole number of 1 or more.")
    return min(limit, MAX_LIMIT)


def _output_names(selected: list[tuple[str, str, str]]) -> list[str]:
    """Output column names; a name used twice gets its table as a prefix."""
    counts: dict[str, int] = {}
    for _, column, _ in selected:
        counts[column] = counts.get(column, 0) + 1
    return [f"{t}_{c}" if counts[c] > 1 else c for t, c, _ in selected]


def _where_clauses(filters: list[Any], used: set[str]) -> tuple[list[str], list[Any]]:
    """Validate filters. Returns (WHERE parts, parameters). Adds the tables they touch to `used`."""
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
    return where, params


def _joins_sql(used: set[str]) -> str:
    """LEFT JOINs for the related tables that are actually used."""
    return " ".join(
        f'LEFT JOIN public."{t}" AS "{t}" ON "{t}"."loan_id" = "loan"."loan_id" AND "{t}"."deleted_on" IS NULL'
        for t in TABLE_ORDER
        if t != "loan" and t in used
    )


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

    limit = _check_limit(request.get("limit", DEFAULT_LIMIT))

    used = {"loan"}

    # SELECT
    selected = [_resolve_field(c) for c in columns]
    used.update(t for t, _, _ in selected)
    out_columns = _output_names(selected)
    select_sql = ", ".join(f'{_q(t, c)} AS "{out_columns[i]}"' for i, (t, c, _) in enumerate(selected))

    # WHERE
    where, params = _where_clauses(filters, used)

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
    joins = _joins_sql(used)

    # Fetch one extra row so we can tell the user the list was cut off.
    sql = (
        f'SELECT {select_sql} FROM public."loan" AS "loan" {joins} '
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


def build_count_query(request: Any) -> dict[str, Any]:
    """Count loans, optionally broken down by up to 2 fields (group_by).

    Counts DISTINCT loans, never joined rows: a loan with two borrowers still counts once.
    Returns the same shape as build_query.
    """
    if not isinstance(request, dict):
        raise QueryError("The request is empty.")
    filters = request.get("filters") or []
    group_by = request.get("group_by") or []
    if not isinstance(filters, list) or len(filters) > 20:
        raise QueryError("Too many filters (max 20).")
    if not isinstance(group_by, list) or len(group_by) > 2:
        raise QueryError("Too many group_by fields (max 2).")
    limit = _check_limit(request.get("limit", DEFAULT_LIMIT))

    used = {"loan"}
    groups = [_resolve_field(g) for g in group_by]
    used.update(t for t, _, _ in groups)
    where, params = _where_clauses(filters, used)
    joins = _joins_sql(used)
    count_sql = 'COUNT(DISTINCT "loan"."loan_id") AS "loan_count"'
    base = f'FROM public."loan" AS "loan" {joins} WHERE {" AND ".join(where)}'

    if not groups:
        return {"sql": f"SELECT {count_sql} {base}", "params": params, "limit": 1,
                "out_columns": ["loan_count"], "types": ["number"]}

    names = _output_names(groups)
    select_sql = ", ".join(f'{_q(t, c)} AS "{names[i]}"' for i, (t, c, _) in enumerate(groups))
    group_sql = ", ".join(_q(t, c) for t, c, _ in groups)
    order_sql = ", ".join(f"{_q(t, c)} ASC NULLS LAST" for t, c, _ in groups)
    # Biggest groups first. One extra group is fetched so we can say the list was cut off.
    sql = (
        f"SELECT {select_sql}, {count_sql} {base} GROUP BY {group_sql} "
        f'ORDER BY "loan_count" DESC, {order_sql} LIMIT {limit + 1}'
    )
    return {"sql": sql, "params": params, "limit": limit,
            "out_columns": [*names, "loan_count"], "types": [ftype for _, _, ftype in groups] + ["number"]}


def build_aggregate_query(request: Any) -> dict[str, Any]:
    """SUM / AVG / MIN / MAX of loan amounts, optionally per group (up to 2 fields), plus the loan count.

    Each loan counts once per group however many properties or borrowers it has: the measures are
    taken from a DISTINCT (loan, group values, measures) subquery, so joins cannot inflate a sum.
    Same return shape as build_query.
    """
    if not isinstance(request, dict):
        raise QueryError("The request is empty.")
    metrics = request.get("metrics")
    filters = request.get("filters") or []
    group_by = request.get("group_by") or []
    if not isinstance(metrics, list) or not 1 <= len(metrics) <= 3:
        raise QueryError("Choose 1 to 3 metrics, e.g. sum of current_upb.")
    if not isinstance(filters, list) or len(filters) > 20:
        raise QueryError("Too many filters (max 20).")
    if not isinstance(group_by, list) or len(group_by) > 2:
        raise QueryError("Too many group_by fields (max 2).")
    limit = _check_limit(request.get("limit", DEFAULT_LIMIT))

    used = {"loan"}
    measures: list[tuple[str, str, str]] = []  # (function name, table, column)
    for m in metrics:
        if not isinstance(m, dict) or str(m.get("fn")).lower() not in AGG_FUNCS:
            raise QueryError(f'A metric needs "fn" (one of {", ".join(AGG_FUNCS)}) and "field".')
        table, column, _ = _resolve_field(m.get("field"))
        if f"{table}.{column}" not in AGGREGATABLE:
            raise QueryError(f'"{column}" can\'t be summed or averaged. Amounts available: '
                             f'{", ".join(sorted(AGGREGATABLE))}.')
        measures.append((str(m["fn"]).lower(), table, column))
    metric_names = [f"{fn}_{c}" for fn, _, c in measures]
    if len(set(metric_names)) != len(metric_names):
        raise QueryError("The same metric was asked for twice.")

    groups = [_resolve_field(g) for g in group_by]
    used.update(t for t, _, _ in groups)
    where, params = _where_clauses(filters, used)
    joins = _joins_sql(used)

    inner_cols = ['"loan"."loan_id" AS "_loan"']
    inner_cols += [f'{_q(t, c)} AS "g{i}"' for i, (t, c, _) in enumerate(groups)]
    inner_cols += [f'{_q(t, c)} AS "m{i}"' for i, (_, t, c) in enumerate(measures)]
    inner = (f'SELECT DISTINCT {", ".join(inner_cols)} FROM public."loan" AS "loan" {joins} '
             f'WHERE {" AND ".join(where)}')

    group_names = _output_names(groups)
    out = [f'"g{i}" AS "{n}"' for i, n in enumerate(group_names)]
    for i, (fn, _, _) in enumerate(measures):
        expr = f'{AGG_FUNCS[fn]}("m{i}")'
        out.append(f'ROUND({expr}::numeric, 2) AS "{metric_names[i]}"' if fn == "avg" else f'{expr} AS "{metric_names[i]}"')
    out.append('COUNT(*) AS "loan_count"')
    tail = ""
    if groups:
        group_sql = ", ".join(f'"g{i}"' for i in range(len(groups)))
        tail = f' GROUP BY {group_sql} ORDER BY "{metric_names[0]}" DESC NULLS LAST, {group_sql}'
    sql = f'SELECT {", ".join(out)} FROM ({inner}) AS "t"{tail} LIMIT {limit + 1}'
    return {"sql": sql, "params": params, "limit": limit if groups else 1,
            "out_columns": [*group_names, *metric_names, "loan_count"],
            "types": [ftype for _, _, ftype in groups] + ["number"] * (len(measures) + 1)}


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
    with span("db", "sql", input={"sql": sql, "params": params}) as sp:
        with _get_pool().connection() as conn:
            rows = conn.execute(sql, params).fetchall()
        sp.set(rows=len(rows))
        return rows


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


def _tidy(built: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    truncated = len(rows) > built["limit"]
    out = [
        [_clean_value(r[c], built["types"][i]) for i, c in enumerate(built["out_columns"])]
        for r in rows[: built["limit"]]
    ]
    return {"columns": built["out_columns"], "rows": out, "truncated": truncated}


def query_loans(request: Any, run: Callable[[str, list[Any]], list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """Validate, run and tidy a loan query. `run(sql, params)` can be swapped out in tests."""
    built = build_query(request)
    return _tidy(built, (run or _run_sql)(built["sql"], built["params"]))


def count_loans(request: Any, run: Callable[[str, list[Any]], list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """Count loans (optionally per group). Same result shape as query_loans."""
    built = build_count_query(request)
    return _tidy(built, (run or _run_sql)(built["sql"], built["params"]))


def aggregate_loans(request: Any, run: Callable[[str, list[Any]], list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """Sums / averages (optionally per group). Same result shape as query_loans."""
    built = build_aggregate_query(request)
    return _tidy(built, (run or _run_sql)(built["sql"], built["params"]))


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
            "Related tables join automatically on loan_id. Deleted loans are always excluded. Never write SQL.\n"
            "Field meanings:\n" + _MODEL.glossary()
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


COUNT_TOOL_DEFINITION: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "count_loans",
        "description": (
            'Count loans. Use for "how many" questions. Optional filters (same fields and operators as query_loans). '
            'Optional group_by (up to 2 fields) breaks the count down, e.g. group_by ["loan_property.state"] gives '
            "loans per state. Each loan is counted once. Deleted loans are excluded. Never write SQL."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "filters": TOOL_DEFINITION["function"]["parameters"]["properties"]["filters"],
                "group_by": {"type": "array", "items": {"type": "string", "enum": _ALL_FIELDS}, "maxItems": 2},
                "limit": {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT},
            },
        },
    },
}


AGGREGATE_TOOL_DEFINITION: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "aggregate_loans",
        "description": (
            "Totals and averages of loan amounts (sum, avg, min, max), optionally per group, plus the loan count. "
            'Use for "total", "average", "highest", "lowest" questions, e.g. average current_upb per state. '
            "Filters work as in query_loans. Each loan is counted once. Amounts available: "
            + ", ".join(sorted(AGGREGATABLE)) + ". Never write SQL."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "metrics": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 3,
                    "items": {
                        "type": "object",
                        "properties": {
                            "fn": {"type": "string", "enum": list(AGG_FUNCS)},
                            "field": {"type": "string", "enum": sorted(AGGREGATABLE)},
                        },
                        "required": ["fn", "field"],
                    },
                },
                "filters": TOOL_DEFINITION["function"]["parameters"]["properties"]["filters"],
                "group_by": {"type": "array", "items": {"type": "string", "enum": _ALL_FIELDS}, "maxItems": 2},
                "limit": {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT},
            },
            "required": ["metrics"],
        },
    },
}
