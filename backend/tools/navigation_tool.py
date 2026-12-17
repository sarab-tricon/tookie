"""Model-facing wrapper around the navigation lookup (backend.tools.navigation.find_field).

find_field itself is unchanged; this only gives the model a tool definition and turns
the result into a reply block. Navigation is always ask-first: the block carries the
details and the UI asks the user before going anywhere.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from backend.tools.loans.query import query_loans
from backend.tools.navigation import find_field

log = logging.getLogger(__name__)
_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")

TOOL_DEFINITION: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "find_field",
        "description": (
            "Find where a field or page lives in the Toorak loan portal (page, tab, field) and what it means. "
            'Use for questions like "where is the funding date?" or "what does Waiver mean?". '
            "Pass the user's wording as the query. Add loan_id, loan_type and loan_stage only if the user gave them."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "loan_id": {"type": "string"},
                "loan_type": {"type": "string"},
                "loan_stage": {"type": "string"},
            },
            "required": ["query"],
        },
    },
}


def _lookup_loan(loan_id: str) -> tuple[str | None, str | None]:
    """Look up (loan_type, loan_status) for a loan_id or toorak_loan_id; returns (None, None) on miss or DB error."""
    filters_to_try: list[dict[str, Any]] = [{"field": "toorak_loan_id", "op": "=", "value": loan_id}]
    if loan_id.isdigit():
        filters_to_try.append({"field": "loan_id", "op": "=", "value": int(loan_id)})
    for flt in filters_to_try:
        try:
            res = query_loans({"columns": ["loan_type", "loan_status"], "filters": [flt], "limit": 1})
        except Exception as err:
            log.debug("navigation loan lookup skipped (%s): %s", loan_id, err)
            return None, None
        rows = res.get("rows") or []
        if rows:
            ltype, lstatus = rows[0]
            return (ltype or "BridgeLoan"), (lstatus or "PRE")
    return None, None


def run(args: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return (result for the model, reply blocks)."""
    query = args.get("query")
    loan_id = (args.get("loan_id") or "").strip() or None
    loan_type = (args.get("loan_type") or "").strip() or None
    loan_stage = (args.get("loan_stage") or "").strip() or None

    if loan_id and (not loan_type or not loan_stage):
        db_type, db_status = _lookup_loan(loan_id)
        loan_type = loan_type or db_type
        loan_stage = loan_stage or db_status

    result = find_field(
        query if isinstance(query, str) else "",
        loan_id=loan_id,
        loan_type=loan_type,
        loan_stage=loan_stage,
    )
    link = result.get("url") or result.get("url_template")
    missing_params = list(dict.fromkeys(_PLACEHOLDER_RE.findall(link))) if link else []
    for_model = {
        **{k: result.get(k) for k in ("status", "page", "tab", "field", "meaning")},
        "missing_params": missing_params,
    }
    if result["status"] == "not_found":
        return for_model, []
    block = {
        "type": "navigate",
        "page": result.get("page"),
        "tab": result.get("tab"),
        "field": result.get("field"),
        "meaning": result.get("meaning"),
        "link": link,
        "missing_params": missing_params,
        "doc_link": result.get("doc_link"),
        "tab_selector": result.get("tab_selector"),
        "field_selector": result.get("field_selector"),
        "confirmation_prompt": result.get("confirmation_prompt"),
    }
    return for_model, [block]
