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


def test_sync_confluence_and_rules_dir(tmp_path, monkeypatch):
    from backend.knowledge import sync

    fake_page = {
        "title": "DSCR Policy Update",
        "version": {"when": "2026-12-20T10:00:00.000Z"},
        "_links": {"webui": "/spaces/MP/pages/999"},
        "body": {"storage": {"value": "<h2>Minimum DSCR</h2><p>Minimum ratio is 1.05.</p>"}},
    }
    monkeypatch.setattr(sync, "fetch_confluence_page", lambda base, pid, tok, email=None: fake_page)

    docs_out = tmp_path / "docs"
    docs_out.mkdir()
    written = sync.sync_confluence("https://wiki.example.com/wiki", ["999"], "tok", docs_dir=docs_out)
    assert len(written) == 1
    content = written[0].read_text(encoding="utf-8")
    assert "doc: DSCR Policy Update" in content
    assert "last_updated: 2026-12-20" in content
    assert "## Minimum DSCR" in content and "1.05" in content

    rules_src = tmp_path / "rules"
    rules_src.mkdir()
    (rules_src / "bridge-extra.md").write_text("Max points is 5%.", encoding="utf-8")
    synced_rules = sync.sync_rules_dir(rules_src, docs_dir=docs_out)
    assert len(synced_rules) == 1
    rule_text = synced_rules[0].read_text(encoding="utf-8")
    assert "doc: Bridge Extra" in rule_text and "## Bridge Extra" in rule_text
