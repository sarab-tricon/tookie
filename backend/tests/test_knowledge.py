"""Knowledge base: known questions get a sourced answer, unknown ones are not guessed."""

import json
from pathlib import Path

import pytest

from backend.knowledge import search_docs
from backend.knowledge.store import load_sections
from backend.tools import knowledge_tool

DATA = json.loads((Path(__file__).parent.parent / "knowledge" / "questions.json").read_text(encoding="utf-8"))


def test_sections_keep_doc_name_and_date():
    sections = load_sections()
    assert len(sections) > 20
    assert all(s.doc and s.last_updated and s.section for s in sections)


@pytest.mark.parametrize("item", DATA["answerable"], ids=lambda i: i["q"][:50])
def test_known_question_has_source(item):
    res = search_docs(item["q"])
    assert res["answered"]
    assert (item["doc"], item["section"]) in [(s["docName"], s["section"]) for s in res["sources"]]
    assert all(s["lastUpdated"] for s in res["sources"])


@pytest.mark.parametrize("question", DATA["unanswerable"])
def test_unknown_question_is_not_guessed(question):
    res = search_docs(question)
    assert not res["answered"] and res["sources"] == []


def test_tool_returns_sources_for_router():
    summary, sources = knowledge_tool.run({"question": "Which new columns were added to properties for DSCR?"})
    assert summary["status"] == "found" and sources[0]["docName"]
    assert knowledge_tool.run({"question": "office wifi password"}) == ({"status": "not_found"}, [])
