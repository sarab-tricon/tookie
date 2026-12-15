"""Text-to-SQL generation with Groq, a validate-and-retry loop, and a final answer in plain language."""

from __future__ import annotations

import os
import re
import time
from typing import Any, Callable

import httpx

from backend.tools.loans.query import SCHEMA

from .validate import MAX_ROWS, SqlRejected, validate_and_rewrite

MAX_ATTEMPTS = 3  # first try + 2 corrections

COLUMN_NOTES = {
    "loan.toorak_loan_id": "business loan id like 'L-1001' (show this to users, not loan_id)",
    "loan.loan_id": "internal integer key; joins to loan_property.loan_id and loan_user.loan_id",
    "loan.loan_type": "e.g. 'DSCR', 'Bridge'",
    "loan.loan_status": "e.g. 'Funded', 'Pending'",
    "loan.delinquency_status": "e.g. 'Current', '30 days', '60 days'",
    "loan.source": "'TC' or 'DW'",
    "loan.current_upb": "current unpaid principal balance, dollars",
    "loan_property.state": "two-letter code only: 'TX', 'FL' (convert state names; never map codes to names)",
    "loan_property.property_type": "e.g. 'SFR', 'Condo', '2-4 Unit', 'Multifamily'",
    "loan_user.loan_user_type": "'PB' primary borrower, 'CB' co-borrower, 'SB' secondary borrower, 'CG' guarantor",
}


def schema_prompt() -> str:
    lines = []
    for table, cols in SCHEMA.items():
        lines.append(f"TABLE {table} (")
        for col, ftype in cols.items():
            note = COLUMN_NOTES.get(f"{table}.{col}")
            lines.append(f"  {col} {ftype}" + (f"  -- {note}" if note else ""))
        lines.append(")")
    lines.append("JOINS: loan_property.loan_id = loan.loan_id ; loan_user.loan_id = loan.loan_id")
    return "\n".join(lines)


SQL_SYSTEM = (
    "You translate questions about loans into one PostgreSQL SELECT statement.\n"
    "Use ONLY these tables and columns:\n{schema}\n\n"
    "Rules: one SELECT only; no SELECT * (list columns); do not filter on deleted rows (handled for you); "
    f"always add a LIMIT (max {MAX_ROWS}); prefer toorak_loan_id over loan_id for display; "
    "use ILIKE for text matching; count loans with COUNT(DISTINCT loan.loan_id) when you join. "
    "If the question cannot be answered from these tables, reply exactly: CANNOT_ANSWER\n"
    "Reply with the SQL only, no explanation and no markdown fences."
)

ANSWER_SYSTEM = (
    "You are Tookie, an assistant for Toorak staff. Answer the question in one or two short sentences using only "
    "the query result you are given. State numbers exactly. If the result is empty, say no loans matched."
)


def _groq(messages: list[dict[str, str]]) -> str:
    base_url = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    model = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
    for attempt in range(4):
        res = httpx.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
            json={"model": model, "messages": messages, "temperature": 0},
            timeout=60,
        )
        if res.status_code == 429 and attempt < 3:  # free-tier rate limit: wait as long as Groq asks, then retry
            wait = re.search(r"try again in ([\d.]+)s", res.text)
            time.sleep(min(float(wait.group(1)) + 1 if wait else 5, 30))
            continue
        break
    if res.status_code != 200:
        raise RuntimeError(f"Groq {res.status_code}: {res.text[:300]}")
    return (res.json()["choices"][0]["message"]["content"] or "").strip()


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
        try:
            safe = validate_and_rewrite(raw)
            rows = execute(safe) if execute else []
            attempts.append({"generated": raw, "result": "ok"})
            return {"sql": safe, "generated": raw, "rows": rows, "attempts": n, "log": attempts}
        except SqlRejected as err:
            problem = str(err)
        except Exception as err:  # database error text (syntax, type mismatch) helps the model fix its query
            problem = f"Database error: {str(err)[:200]}"
        attempts.append({"generated": raw, "result": problem})
        messages += [{"role": "assistant", "content": raw},
                     {"role": "user", "content": f"That failed: {problem}\nReturn a corrected SQL statement only."}]
    raise SqlRejected("I could not build a valid query for that question.")


def summarize(question: str, sql: str, rows: list[dict[str, Any]], llm: Callable[[list[dict[str, str]]], str] = _groq) -> str:
    shown = rows[:30]
    body = f"Question: {question}\nSQL: {sql}\nRows returned: {len(rows)}\nFirst rows: {shown}"
    return llm([{"role": "system", "content": ANSWER_SYSTEM}, {"role": "user", "content": body}])
