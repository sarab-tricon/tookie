"""Validate and harden model-written SQL before it touches the database.

Layers (the database is the last one, so a hole here is not the only defence):
  1. Parse with sqlglot (Postgres dialect): exactly one statement, and it must be a SELECT.
  2. Allow-list: only the tables/columns in loans.query.SCHEMA, only allow-listed functions, no `*` (except COUNT(*)).
  3. Rewrite: every base table becomes a subquery that selects only allowed columns and filters `deleted_on IS NULL`,
     so soft-deleted rows can never appear, however the model writes the query.
  4. Row cap: LIMIT is forced to at most MAX_ROWS + 1 (the extra row tells us the result was cut).
  5. (in run.py) tookie_ro user, read-only transaction, statement timeout.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from backend.tools.loans.query import SCHEMA

MAX_ROWS = 200

ALLOWED_FUNCTIONS = {
    "count", "sum", "avg", "min", "max", "lower", "upper", "coalesce", "round", "nullif",
    "date_trunc", "extract", "abs", "length", "trim", "concat", "greatest", "least", "now", "current_date",
}
_ALL_COLUMNS = {c for cols in SCHEMA.values() for c in cols}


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
        _check(t.db in ("", "public") and not t.catalog, f"Table {t.sql()} is not allowed.")
        _check(t.name in SCHEMA, f"Table {t.name} is not available. Tables: {', '.join(SCHEMA)}.")
        alias_to_table[t.alias_or_name] = t.name
        base_tables.append(t)
    _check(bool(base_tables), "The query must read from at least one table.")

    output_aliases = {a.alias for a in root.find_all(exp.Alias)}
    for col in root.find_all(exp.Column):
        if col.table:
            table = alias_to_table.get(col.table)
            if table is not None:  # qualified by a base-table alias; CTE/subquery aliases are checked at the source
                _check(col.name in SCHEMA[table], f"Column {table}.{col.name} is not available.")
        elif col.name not in output_aliases:
            _check(col.name in _ALL_COLUMNS, f"Column {col.name} is not available.")

    # Rewrite each base table into an allow-listed, soft-delete-filtered subquery.
    for t in base_tables:
        name = t.name
        cols = ", ".join(SCHEMA[name])
        inner = sqlglot.parse_one(f"SELECT {cols} FROM public.{name} WHERE deleted_on IS NULL", read="postgres")
        t.replace(inner.subquery(alias=t.alias_or_name))

    limit = root.args.get("limit")
    current = None
    if limit is not None and isinstance(limit.expression, exp.Literal) and limit.expression.is_int:
        current = int(limit.expression.name)
    root.set("limit", None)
    root = root.limit(min(current, MAX_ROWS) + 1 if current is not None else MAX_ROWS + 1)
    return root.sql(dialect="postgres")
