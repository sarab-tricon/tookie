"""API and model-loop tests. No database and no network: the model call is replaced."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend import llm, main

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def fake_mode(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)


def tool_call(name: str, args: dict, id_: str = "c1") -> dict:
    return {"role": "assistant", "content": None, "tool_calls": [{"id": id_, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def test_health():
    assert client.get("/health").json() == {"ok": True}


def test_fake_mode_answers_from_samples():
    res = client.post("/api/chat", json={"message": "Show loans with current UPB above 500,000"})
    assert res.status_code == 200
    assert [b["type"] for b in res.json()["blocks"]] == ["text", "table"]


def test_fake_mode_unknown_question():
    res = client.post("/api/chat", json={"message": "zzz"})
    assert res.json()["blocks"][0]["type"] == "text"


def test_frontend_request_shape_is_accepted():
    body = {"messages": [{"role": "user", "text": "hi"}, {"role": "bot", "text": "hello"}, {"role": "user", "text": "Show loans with UPB above 500,000"}], "role": "employee"}
    assert client.post("/api/chat", json=body).status_code == 200


def test_old_chat_path_still_works():
    assert client.post("/chat", json={"message": "zzz"}).status_code == 200


def test_missing_message_and_bad_json_use_the_error_format():
    for res in (client.post("/api/chat", json={}), client.post("/api/chat", content="{nope", headers={"Content-Type": "application/json"})):
        assert res.status_code == 400
        assert res.json()["blocks"][0]["type"] == "error"
        assert res.json()["message"]


def test_unknown_route_is_404_in_the_error_format():
    res = client.get("/nope")
    assert res.status_code == 404
    assert res.json()["blocks"][0] == {"type": "error", "text": "Not found."}


def test_cors_allows_the_frontend_origin():
    res = client.options("/api/chat", headers={"Origin": "http://localhost:4410", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert res.headers["access-control-allow-origin"] == "http://localhost:4410"


# ---- Model loop (call_groq replaced) ---------------------------------------------------------
def test_loan_question_returns_text_and_table(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    replies = iter([tool_call("query_loans", {"columns": ["toorak_loan_id", "city"], "limit": 2}), {"role": "assistant", "content": "Here are the loans."}])
    seen = []
    monkeypatch.setattr(llm, "call_groq", lambda messages: (seen.append(list(messages)), next(replies))[1])
    monkeypatch.setattr("backend.tools.loans.query._run_sql", lambda sql, params: [{"toorak_loan_id": "L-1", "city": "Austin"}])

    res = client.post("/api/chat", json={"message": "loans please"})
    assert res.json()["blocks"] == [
        {"type": "text", "text": "Here are the loans."},
        {"type": "table", "columns": ["toorak_loan_id", "city"], "rows": [["L-1", "Austin"]]},
    ]
    tool_msg = seen[1][-1]
    assert tool_msg["role"] == "tool" and json.loads(tool_msg["content"])["row_count"] == 1  # model sees a summary, not the rows


def test_navigation_question_returns_a_navigate_block(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    replies = iter([tool_call("find_field", {"query": "General Waiver Request"}), {"role": "assistant", "content": "Found it. Want me to open it?"}])
    monkeypatch.setattr(llm, "call_groq", lambda messages: next(replies))

    blocks = client.post("/api/chat", json={"message": "where is the general waiver request"}).json()["blocks"]
    assert [b["type"] for b in blocks] == ["text", "navigate"]
    nav = blocks[1]
    assert (nav["page"], nav["tab"], nav["field"]) == ("Loan Detail", "Loan Details", "General Waiver Request")
    assert nav["link"].startswith("/")


def test_bad_tool_arguments_are_fed_back_to_the_model(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    replies = iter([tool_call("query_loans", {"columns": ["billing_email"]}), {"role": "assistant", "content": "I can't show that."}])
    seen = []
    monkeypatch.setattr(llm, "call_groq", lambda messages: (seen.append(list(messages)), next(replies))[1])

    blocks = client.post("/api/chat", json={"message": "show emails"}).json()["blocks"]
    assert blocks == [{"type": "text", "text": "I can't show that."}]
    assert "isn't available" in seen[1][-1]["content"]


def test_history_is_passed_to_the_model(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    seen = []
    monkeypatch.setattr(llm, "call_groq", lambda messages: (seen.append(messages), {"role": "assistant", "content": "ok"})[1])
    client.post("/api/chat", json={"messages": [{"role": "user", "text": "first"}, {"role": "bot", "text": "reply"}, {"role": "user", "text": "second"}]})
    assert [m["role"] for m in seen[0]] == ["system", "user", "assistant", "user"]
    assert seen[0][-1]["content"] == "second"


def test_model_failure_returns_502_without_details(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")

    def boom(messages):
        raise RuntimeError("Groq 429: secret details")

    monkeypatch.setattr(llm, "call_groq", boom)
    res = client.post("/api/chat", json={"message": "hi"})
    assert res.status_code == 502
    assert "secret" not in res.text
