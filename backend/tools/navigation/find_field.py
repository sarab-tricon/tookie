"""Navigation and field dictionary lookup for Tookie (Milestone 1)."""

from __future__ import annotations

from difflib import SequenceMatcher
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any

DEFAULT_PAGE_MAP_PATH = Path(__file__).with_name("page_map.json")

_FILLER_WORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "where",
        "is",
        "are",
        "can",
        "i",
        "find",
        "locate",
        "show",
        "me",
        "open",
        "go",
        "to",
        "what",
        "does",
        "do",
        "mean",
        "means",
        "meaning",
        "of",
        "explain",
        "define",
        "definition",
        "for",
        "in",
        "on",
        "app",
        "page",
        "tab",
        "field",
        "please",
    }
)

_FIELD_MATCH_THRESHOLD = 0.72
_PAGE_MATCH_THRESHOLD = 0.80


def _normalize(text: str) -> str:
    """Lowercase and collapse non-alphanumeric characters to single spaces."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return " ".join(cleaned.split())


def _strip_filler(normalized: str) -> str:
    """Remove conversational filler words while preserving meaningful tokens."""
    tokens = [tok for tok in normalized.split() if tok not in _FILLER_WORDS]
    return " ".join(tokens)


def _similarity(a: str, b: str) -> float:
    """Compute normalized string similarity in [0.0, 1.0]."""
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _score_candidate(query_variants: list[str], entry: dict[str, Any]) -> float:
    """Score how well a field entry matches any normalized query variant."""
    field_norm = _normalize(entry.get("field", ""))
    tab_norm = _normalize(entry.get("tab") or "")
    page_norm = _normalize(entry.get("page") or "")
    aliases_norm = [_normalize(a) for a in entry.get("aliases", []) if a]

    targets = [field_norm, *aliases_norm]
    if tab_norm:
        targets.append(f"{tab_norm} {field_norm}")
    if page_norm:
        targets.append(f"{page_norm} {field_norm}")
    if page_norm and tab_norm:
        targets.append(f"{page_norm} {tab_norm} {field_norm}")

    best = 0.0
    for q in query_variants:
        if not q:
            continue
        q_tokens = set(q.split())
        if q == field_norm:
            return 1.0
        if q in aliases_norm:
            best = max(best, 0.98)
            continue

        for idx, target in enumerate(targets):
            if not target:
                continue
            if q == target:
                best = max(best, 0.97)
                continue

            target_tokens = set(target.split())
            # All query tokens appear in target tokens (e.g. "funding date" -> "funded date" or "loan status")
            if q_tokens and q_tokens.issubset(target_tokens):
                coverage = len(q_tokens) / max(len(target_tokens), 1)
                score = 0.84 + (0.12 * coverage)
                best = max(best, score)
                continue

            # Only fuzzy-match against primary field name and aliases to avoid page-name false positives
            if idx <= len(aliases_norm):
                sim = _similarity(q, target)
                if len(q_tokens) > 1 and len(target_tokens) > 1:
                    overlap = len(q_tokens & target_tokens) / len(q_tokens | target_tokens)
                    sim = max(sim, 0.5 * sim + 0.5 * overlap)
                best = max(best, sim)

    return best


def _score_page(query_variants: list[str], page_entry: dict[str, Any]) -> float:
    """Score how well a top-level page entry matches the query."""
    page_norm = _normalize(page_entry.get("page", ""))
    best = 0.0
    for q in query_variants:
        if not q:
            continue
        if q == page_norm:
            return 1.0
        best = max(best, _similarity(q, page_norm))
    return best


@lru_cache(maxsize=4)
def _load_page_map(path_str: str) -> dict[str, Any]:
    """Load and cache page_map.json from disk."""
    with Path(path_str).open("r", encoding="utf-8") as fh:
        return json.load(fh)


def normalize_loan_type(value: str) -> str:
    """Map a loan type or DB value to the LOS URL segment ('InvestorDSCR' or 'BridgeLoan')."""
    if "dscr" in str(value).strip().lower():
        return "InvestorDSCR"
    return "BridgeLoan"


def normalize_loan_stage(value: str) -> str:
    """Map a loan stage or DB loan_status to the LOS URL stage ('POST' for Funded, else 'PRE')."""
    cleaned = str(value).strip().upper()
    if cleaned in {"PRE", "POST", "FES", "TV"}:
        return cleaned
    if cleaned == "FUNDED":
        return "POST"
    return "PRE"


def _resolve_url(
    url_template: str | None,
    *,
    loan_id: str | None = None,
    loan_type: str | None = None,
    loan_stage: str | None = None,
) -> str | None:
    """Substitute route placeholders in url_template when values are provided."""
    if not url_template:
        return None
    resolved = url_template
    if loan_id and "{loan_id}" in resolved:
        resolved = resolved.replace("{loan_id}", str(loan_id).strip())
    if loan_type and "{loan_type}" in resolved:
        resolved = resolved.replace("{loan_type}", normalize_loan_type(loan_type))
    if loan_stage and "{loan_stage}" in resolved:
        resolved = resolved.replace("{loan_stage}", normalize_loan_stage(loan_stage))
    return resolved


def _not_found_response(query: str) -> dict[str, Any]:
    """Return a clean not_found payload (FR-C06)."""
    return {
        "status": "not_found",
        "query": query,
        "page": None,
        "tab": None,
        "field": None,
        "meaning": None,
        "doc_link": None,
        "ask_confirmation": False,
        "confirmation_prompt": None,
        "url": None,
        "url_template": None,
        "tab_selector": None,
        "field_selector": None,
        "selector": None,
        "matches": [],
    }


def _build_found_response(
    query: str,
    entry: dict[str, Any],
    *,
    loan_id: str | None = None,
    loan_type: str | None = None,
    loan_stage: str | None = None,
    is_page_only: bool = False,
    alternatives: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a structured response for a matched field or page (FR-C01 to FR-C05)."""
    meaning = entry.get("meaning")
    status = "no_definition" if meaning is None else "found"
    url_template = entry.get("url_template")
    field_selector = None if is_page_only else entry.get("field_selector")

    return {
        "status": status,
        "query": query,
        "page": entry.get("page"),
        "tab": None if is_page_only else entry.get("tab"),
        "field": None if is_page_only else entry.get("field"),
        "meaning": meaning,
        "doc_link": entry.get("doc_link"),
        "ask_confirmation": True,
        "confirmation_prompt": "Want me to open it?",
        "url": _resolve_url(
            url_template,
            loan_id=loan_id,
            loan_type=loan_type,
            loan_stage=loan_stage,
        ),
        "url_template": url_template,
        "tab_selector": None if is_page_only else entry.get("tab_selector"),
        "field_selector": field_selector,
        "selector": field_selector,
        "matches": alternatives or [],
    }


def find_field(
    query: str,
    *,
    loan_id: str | None = None,
    loan_type: str | None = None,
    loan_stage: str | None = None,
    page_map_path: str | Path | None = None,
) -> dict[str, Any]:
    """Locate a LOS field or page and return its meaning, route, and DOM selectors.

    Satisfies FR-C01 through FR-C06:
    - Returns exact ``page``, ``tab``, and ``field`` name.
    - Returns plain-English ``meaning`` and ``doc_link`` when available.
    - Always sets ``ask_confirmation=True`` on matches (never auto-navigates).
    - Returns ``url``, ``url_template``, ``tab_selector``, ``field_selector``, and ``selector``.
    - Returns ``status="no_definition"`` when ``meaning`` is ``null``.
    - Returns ``status="not_found"`` when no field or page matches.
    """
    if not isinstance(query, str) or not query.strip():
        return _not_found_response(query if isinstance(query, str) else "")

    map_path = Path(page_map_path) if page_map_path else DEFAULT_PAGE_MAP_PATH
    data = _load_page_map(str(map_path.resolve()))

    raw_norm = _normalize(query)
    stripped_norm = _strip_filler(raw_norm)
    query_variants = [v for v in dict.fromkeys([raw_norm, stripped_norm]) if v]

    if not query_variants:
        return _not_found_response(query)

    scored_pages: list[tuple[float, dict[str, Any]]] = []
    for page_entry in data.get("pages", []):
        score = _score_page(query_variants, page_entry)
        if score == 1.0:
            return _build_found_response(
                query,
                page_entry,
                loan_id=loan_id,
                loan_type=loan_type,
                loan_stage=loan_stage,
                is_page_only=True,
            )
        if score >= _PAGE_MATCH_THRESHOLD:
            scored_pages.append((score, page_entry))

    scored_fields: list[tuple[float, dict[str, Any]]] = []
    for entry in data.get("fields", []):
        score = _score_candidate(query_variants, entry)
        if score >= _FIELD_MATCH_THRESHOLD:
            scored_fields.append((score, entry))

    if scored_fields:
        scored_fields.sort(key=lambda item: item[0], reverse=True)
        _, best_entry = scored_fields[0]
        alternatives = [
            {
                "page": item["page"],
                "tab": item.get("tab"),
                "field": item["field"],
                "score": round(score, 3),
            }
            for score, item in scored_fields[1:4]
        ]
        return _build_found_response(
            query,
            best_entry,
            loan_id=loan_id,
            loan_type=loan_type,
            loan_stage=loan_stage,
            alternatives=alternatives,
        )

    if scored_pages:
        scored_pages.sort(key=lambda item: item[0], reverse=True)
        _, best_page = scored_pages[0]
        return _build_found_response(
            query,
            best_page,
            loan_id=loan_id,
            loan_type=loan_type,
            loan_stage=loan_stage,
            is_page_only=True,
        )

    return _not_found_response(query)
