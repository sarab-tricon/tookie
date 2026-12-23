"""Text-to-SQL generation with Groq, a validate-and-retry loop, and a final answer in plain language."""

from __future__ import annotations

import re
from typing import Any, Callable

from backend.data import semantic
from backend.observability import span
from backend.orchestrator import llm_client

from .validate import MAX_ROWS, SqlRejected, validate_and_rewrite

MAX_ATTEMPTS = 3  # first try + 2 corrections


def schema_prompt() -> str:
    """Tables, meanings, joins, metrics and wording hints, from the semantic model (backend/data/semantic/model.yaml)."""
    return semantic.load().schema_prompt()


SQL_SYSTEM = (
    "You translate questions about loans into one PostgreSQL SELECT statement.\n"
    "Use ONLY these tables and columns:\n{schema}\n\n"
    "Rules: one SELECT only; no SELECT * (list columns); do not filter on deleted rows (handled for you); "
    f"always add a LIMIT (max {MAX_ROWS}); prefer toorak_loan_id over loan_id for display; "
    "use ILIKE for text matching; count loans with COUNT(DISTINCT loan.loan_id) when you join; "
    "a loan can have several properties and borrowers, so never SUM or AVG a loan amount over a join directly: "
    "aggregate over a subquery of DISTINCT loans (or avoid the join). "
    "Use the METRICS and WORDING lines above for business terms. "
    "Reporting tables must be written schema-qualified exactly as listed (e.g. gold.payoff); public tables are bare names. "
    "Follow the NOTE lines for the weekly history tables (always pin one data_date unless asked for a trend). "
    "For any series over time, ORDER BY the date ASCENDING (oldest first). "
    "For reports, return readable columns (names, dates, rounded amounts) and an ORDER BY. "
    "If the question cannot be answered from these tables, reply exactly: CANNOT_ANSWER\n"
    "Reply with the SQL only, no explanation and no markdown fences."
)

ANSWER_SYSTEM = (
    "You are Tookie, an assistant for Toorak staff. Answer the question in one or two short sentences using only "
    "the query result you are given. State numbers exactly. If the result is empty, say no loans matched. "
    "For a series over time, compare the EARLIEST date to the LATEST date (not the row order) and say rose or fell "
    "accordingly; do not claim a steady trend unless every step moves the same way."
)


def _groq(messages: list[dict[str, str]]) -> str:
    return (llm_client.complete(messages).get("content") or "").strip()


def _strip_fences(text: str) -> str:
    return re.sub(r"^```(?:sql)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)


def generate_sql(
    question: str,
    history: list[dict[str, str]] | None = None,
    llm: Callable[[list[dict[str, str]]], str] = _groq,
    execute: Callable[[str], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Ask the model for SQL, validate it, and (if `execute` is given) run it. Corrects itself on errors.

    Returns {"sql", "rows", "attempts", "log"}; `sql` is the hardened statement that actually ran.
    Raises SqlRejected if the question cannot be answered or every attempt failed.
    """
    messages = [{"role": "system", "content": SQL_SYSTEM.format(schema=schema_prompt())}]
    messages += (history or [])[-6:]
    messages.append({"role": "user", "content": question})
    attempts: list[dict[str, str]] = []

    for n in range(1, MAX_ATTEMPTS + 1):
        raw = _strip_fences(llm(messages))
        if raw.upper().startswith("CANNOT_ANSWER"):
            raise SqlRejected("That cannot be answered from the loan data I can access.")
        with span("sqlgen", f"attempt {n}", input={"generated": raw}) as sp:
            try:
                safe = validate_and_rewrite(raw)
                sp.set(validated_sql=safe)
                rows = execute(safe) if execute else []
                sp.set(output={"rows": len(rows)})
                attempts.append({"generated": raw, "result": "ok"})
                return {"sql": safe, "generated": raw, "rows": rows, "attempts": n, "log": attempts}
            except SqlRejected as err:
                problem = str(err)
                sp.fail(problem)
            except Exception as err:  # database error text (syntax, type mismatch) helps the model fix its query
                problem = f"Database error: {str(err)[:200]}"
                sp.fail(problem)
        attempts.append({"generated": raw, "result": problem})
        messages += [{"role": "assistant", "content": raw},
                     {"role": "user", "content": f"That failed: {problem}\nReturn a corrected SQL statement only."}]
    raise SqlRejected("I could not build a valid query for that question.")


def summarize(question: str, sql: str, rows: list[dict[str, Any]], llm: Callable[[list[dict[str, str]]], str] = _groq) -> str:
    shown = rows[:30]
    body = f"Question: {question}\nSQL: {sql}\nRows returned: {len(rows)}\nFirst rows: {shown}"
    return llm([{"role": "system", "content": ANSWER_SYSTEM}, {"role": "user", "content": body}])
