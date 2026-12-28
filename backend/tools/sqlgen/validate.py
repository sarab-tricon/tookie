"""Validate and harden model-written SQL before it touches the database.

Layers (the database is the last one, so a hole here is not the only defence):
  1. Parse with sqlglot (Postgres dialect): exactly one statement, and it must be a SELECT.
  2. Allow-list: only the tables/columns in loans.query.SCHEMA plus the reporting tables (schema-qualified), only allow-listed functions, no `*` (except COUNT(*)).
  3. Rewrite: every base table becomes a subquery that selects only allowed columns and filters `deleted_on IS NULL`,
     so soft-deleted rows can never appear, however the model writes the query.
  4. Row cap: LIMIT is forced to at most MAX_ROWS + 1 (the extra row tells us the result was cut); a smaller LIMIT is kept as is.
  5. (in run.py) tookie_ro user, read-only transaction, statement timeout.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from backend.data import semantic
from backend.tools.loans.query import SCHEMA

# Reporting (warehouse) tables, schema-qualified ("gold.payoff"). Only sqlgen may read these.
REPORT_SCHEMA = semantic.load().report_schema
_ALLOWED = {**SCHEMA, **REPORT_SCHEMA}  # key -> {column: type}; public tables by bare name, reporting by "schema.name"

MAX_ROWS = 200

ALLOWED_FUNCTIONS = {
    "count", "sum", "avg", "min", "max", "lower", "upper", "coalesce", "round", "nullif",
    "date_trunc", "extract", "abs", "length", "trim", "concat", "greatest", "least", "now", "current_date",
}
_ALL_COLUMNS = {c for cols in _ALLOWED.values() for c in cols}


class SqlRejected(Exception):
    """The generated SQL broke a rule. The message is safe to show the model (so it can correct itself)."""


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise SqlRejected(msg)


def validate_and_rewrite(sql: str) -> str:
    """Return hardened SQL, or raise SqlRejected."""
    try:
        statements = [s for s in sqlglot.parse(sql.strip().rstrip(";"), read="postgres") if s is not None]
    except SqlglotError as err:
        raise SqlRejected(f"SQL does not parse: {str(err)[:200]}") from err
    _check(len(statements) == 1, "Write exactly one SELECT statement.")
    root = statements[0]
    _check(isinstance(root, exp.Select), "Only SELECT statements are allowed.")

    # Anything that writes or does DDL anywhere in the tree (e.g. a data-modifying CTE).
    banned = (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Alter, exp.Command, exp.Into,
              exp.Set, exp.Copy, exp.Lock)
    _check(not list(root.find_all(*banned)), "Only read-only SELECT queries are allowed.")

    # `*` is refused (it would pull blocked columns), except inside COUNT(*).
    for star in root.find_all(exp.Star):
        _check(isinstance(star.parent, exp.Count), "Do not use *; list the columns you need.")

    # Functions: unknown ones (pg_sleep, pg_read_file, ...) parse as Anonymous.
    for fn in root.find_all(exp.Anonymous):
        _check(fn.name.lower() in ALLOWED_FUNCTIONS, f"Function {fn.name}() is not allowed.")

    cte_names = {cte.alias_or_name for cte in root.find_all(exp.CTE)}
    alias_to_table: dict[str, str] = {}
    base_tables: list[exp.Table] = []
    for t in root.find_all(exp.Table):
        if t.name in cte_names and not t.db:
            continue
        _check(not t.catalog, f"Table {t.sql()} is not allowed.")
        key = t.name if t.db in ("", "public") else f"{t.db}.{t.name}"
        _check(t.db in ("", "public") or key in REPORT_SCHEMA, f"Table {t.sql()} is not allowed.")
        _check(key in _ALLOWED, f"Table {t.sql()} is not available. Tables: {', '.join(_ALLOWED)}.")
        alias_to_table[t.alias_or_name] = key
        base_tables.append((t, key))
    _check(bool(base_tables), "The query must read from at least one table.")

    output_aliases = {a.alias for a in root.find_all(exp.Alias)}
    for col in root.find_all(exp.Column):
        if col.table:
            table = alias_to_table.get(col.table)
            if table is not None:  # qualified by a base-table alias; CTE/subquery aliases are checked at the source
                _check(col.name in _ALLOWED[table], f"Column {table}.{col.name} is not available.")
        elif col.name not in output_aliases:
            _check(col.name in _ALL_COLUMNS, f"Column {col.name} is not available.")

    # Rewrite each base table into an allow-listed, soft-delete-filtered subquery.
    # Reporting tables have no soft-delete column: allow-listed columns only.
    for t, key in base_tables:
        cols = ", ".join(_ALLOWED[key])
        if key in REPORT_SCHEMA:
            inner = sqlglot.parse_one(f"SELECT {cols} FROM {key}", read="postgres")
        else:
            inner = sqlglot.parse_one(f"SELECT {cols} FROM public.{key} WHERE deleted_on IS NULL", read="postgres")
        t.replace(inner.subquery(alias=t.alias_or_name))

    limit = root.args.get("limit")
    current = None
    if limit is not None and isinstance(limit.expression, exp.Literal) and limit.expression.is_int:
        current = int(limit.expression.name)
    root.set("limit", None)
    # A smaller LIMIT than the cap is the model's (or user's) request: keep it exactly. Only the cap itself gets
    # the extra row, which tells the caller the result was cut.
    root = root.limit(current if current is not None and current < MAX_ROWS else MAX_ROWS + 1)
    return root.sql(dialect="postgres")
