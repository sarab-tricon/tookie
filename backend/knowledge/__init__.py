"""Knowledge base: answers questions from published docs only, with doc, section and last-updated date.

    from backend.knowledge import search_docs
    search_docs("How is liquidity shortage calculated?")
    # {"answered": True, "answer": "...", "sources": [{"docName", "section", "lastUpdated", "url"}], "mode": "extractive"}
    search_docs("What is the office wifi password?")
    # {"answered": False, "answer": "I could not find this in the published docs.", "sources": [], ...}
"""

from __future__ import annotations

from typing import Any

from . import answer, retrieval

NOT_FOUND = "I could not find this in the published docs."
TOP_K = 3


def _source(section) -> dict[str, str]:
    return {"docName": section.doc, "section": section.section, "lastUpdated": section.last_updated, "url": section.url}


def _product(section) -> str:
    name = f"{section.doc} {section.section}".lower()
    return "bridge" if "bridge" in name else "dscr" if "dscr" in name else ""


def _names_no_product(question: str) -> bool:
    return not ({"bridge", "dscr"} & set(retrieval.re.findall(r"[a-z]+", question.lower())))


def _one_per_product(sections) -> list:
    """Product not named in the question: answer once per product so a Bridge rule is not passed off as DSCR."""
    seen, out = set(), []
    for s in sections:
        key = _product(s) or s.doc
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def search_docs(question: str) -> dict[str, Any]:
    """Answer from the docs. `answered` is False (and `sources` empty) when no doc covers the question."""
    question = (question or "").strip()
    ambiguous = _names_no_product(question)
    hits = retrieval.retrieve(question, 8 if ambiguous else TOP_K) if question else []
    not_found = {"answered": False, "answer": NOT_FOUND, "sources": [], "mode": answer.mode()}
    if not hits:
        return not_found
    pool = [sec for _, sec in hits]
    sections = _one_per_product(pool) + [x for x in pool if x not in _one_per_product(pool)] if ambiguous else pool
    sections = sections[:TOP_K]
    try:
        text = answer.generate(question, sections)
    except Exception:  # model down or rate-limited: fall back to quoting the best section rather than guessing
        text = answer._extractive(sections)
    if text is None:
        return not_found
    cited = sections
    if answer.mode() == "extractive":
        cited = _one_per_product(sections) if ambiguous else sections[:1]
        text = "\n\n".join(f"{s.doc}: {s.text}" if len(cited) > 1 else s.text for s in cited) if len(cited) > 1 else text
    return {"answered": True, "answer": text, "sources": [_source(s) for s in cited], "mode": answer.mode()}
