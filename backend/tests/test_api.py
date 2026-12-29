"""API and model-loop tests. No database and no network: the model call is replaced."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.data import builder_engine
from backend.orchestrator import llm_client, router

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def fake_mode(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)


def tool_call(name: str, args: dict, id_: str = "c1") -> dict:
    return {"role": "assistant", "content": None, "tool_calls": [{"id": id_, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def ask_data(question: str = "q") -> dict:
    return tool_call("ask_data", {"question": question}, "o1")


def script(monkeypatch, replies):
    """Replace the model with a scripted sequence of replies; returns the list of message lists it was shown."""
    it, seen = iter(replies), []
    monkeypatch.setattr(llm_client, "complete", lambda messages, tools=None: (seen.append(list(messages)), next(it))[1])
    return seen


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


def preflight(origin, **extra):
    return client.options("/api/chat", headers={"Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type", **extra})


def test_cors_allows_any_origin_for_now():
    for origin in ("http://localhost:4410", "https://qa.toorakcapital.info"):
        assert preflight(origin).headers["access-control-allow-origin"] == "*"


def test_preflight_from_a_public_page_to_localhost_is_allowed():
    res = preflight("https://qa.toorakcapital.info", **{"Access-Control-Request-Private-Network": "true"})
    assert res.headers["access-control-allow-private-network"] == "true"
    assert "access-control-allow-private-network" not in preflight("http://localhost:4410").headers


# ---- Model loop (llm_client.complete replaced) ---------------------------------------------------------
def test_loan_question_returns_text_and_table(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    seen = script(monkeypatch, [ask_data("loans please"), tool_call("query_loans", {"columns": ["toorak_loan_id", "city"], "limit": 2}), {"role": "assistant", "content": "Here are the loans."}])
    monkeypatch.setattr("backend.tools.loans.query._run_sql", lambda sql, params: [{"toorak_loan_id": "L-1", "city": "Austin"}])

    res = client.post("/api/chat", json={"message": "loans please"})
    assert res.json()["blocks"] == [
        {"type": "text", "text": "Here are the loans."},
        {"type": "table", "columns": ["toorak_loan_id", "city"], "rows": [["L-1", "Austin"]]},
    ]
    tool_msg = seen[2][-1]
    assert tool_msg["role"] == "tool" and json.loads(tool_msg["content"])["row_count"] == 1  # model sees a summary, not the rows


def test_navigation_question_returns_a_navigate_block(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    script(monkeypatch, [tool_call("find_field", {"query": "General Waiver Request"}), {"role": "assistant", "content": "Found it. Want me to open it?"}])

    blocks = client.post("/api/chat", json={"message": "where is the general waiver request"}).json()["blocks"]
    assert [b["type"] for b in blocks] == ["text", "navigate"]
    nav = blocks[1]
    assert (nav["page"], nav["tab"], nav["field"]) == ("Loan Detail", "Loan Details", "General Waiver Request")
    assert nav["link"].startswith("/")


def test_bad_tool_arguments_are_fed_back_to_the_model(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    seen = script(monkeypatch, [ask_data(), tool_call("query_loans", {"columns": ["billing_email"]}), {"role": "assistant", "content": "I can't show that."}])

    blocks = client.post("/api/chat", json={"message": "show emails"}).json()["blocks"]
    assert blocks == [{"type": "text", "text": "I can't show that."}]
    assert "isn't available" in seen[2][-1]["content"]


def test_history_is_passed_to_the_model(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    seen = script(monkeypatch, [{"role": "assistant", "content": "ok"}])
    client.post("/api/chat", json={"messages": [{"role": "user", "text": "first"}, {"role": "bot", "text": "reply"}, {"role": "user", "text": "second"}]})
    assert [m["role"] for m in seen[0]] == ["system", "user", "assistant", "user"]
    assert seen[0][-1]["content"] == "second"


def test_model_failure_returns_502_without_details(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")

    def boom(messages, tools=None):
        raise RuntimeError("Groq 429: secret details")

    monkeypatch.setattr(llm_client, "complete", boom)
    res = client.post("/api/chat", json={"message": "hi"})
    assert res.status_code == 502
    assert "secret" not in res.text


def test_how_many_question_runs_count_loans_and_the_model_sees_the_number(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    args = {"filters": [{"field": "state", "op": "=", "value": "TX"}]}
    seen = script(monkeypatch, [ask_data(), tool_call("count_loans", args), {"role": "assistant", "content": "There are 2 loans in Texas."}])
    sql_seen = []
    monkeypatch.setattr("backend.tools.loans.query._run_sql", lambda sql, params: (sql_seen.append((sql, params)), [{"loan_count": 2}])[1])

    blocks = client.post("/api/chat", json={"message": "how many loans in Texas"}).json()["blocks"]
    assert blocks == [
        {"type": "text", "text": "There are 2 loans in Texas."},
        {"type": "table", "columns": ["loan_count"], "rows": [[2]]},
    ]
    assert json.loads(seen[2][-1]["content"])["rows"] == [[2]]  # the model is given the number to quote
    assert "COUNT(DISTINCT" in sql_seen[0][0] and sql_seen[0][1] == ["TX"]


def test_count_tool_is_offered_to_the_model():
    assert [t["function"]["name"] for t in builder_engine.TOOLS] == ["query_loans", "count_loans", "aggregate_loans"]
    assert [t["function"]["name"] for t in router.TOOLS] == ["ask_data", "find_field", "ask_knowledge_base"]  # one data tool, plus navigation and the knowledge base


def test_engine_sqlgen_routes_to_the_sql_generator(monkeypatch):
    import backend.tools.sqlgen as sqlgen

    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(llm_client, "complete", lambda messages, tools=None: ask_data("how many loans?") if tools else pytest.fail("builder must not run"))
    seen = {}

    def fake_answer(text, history=None):
        seen["text"], seen["history"] = text, history
        return {"blocks": [{"type": "text", "text": "9 loans"}], "sql": "SELECT 1", "attempts": 1}

    monkeypatch.setattr(sqlgen, "answer_question", fake_answer)
    res = client.post("/api/chat", json={"messages": [{"role": "user", "text": "hi"}, {"role": "bot", "text": "yo"}, {"role": "user", "text": "how many loans?"}], "engine": "sqlgen"})
    assert res.status_code == 200
    body = res.json()
    assert body["blocks"][0]["text"] == "9 loans" and body["engine"] == "sqlgen"
    assert seen["text"] == "how many loans?" and len(seen["history"]) == 2


def test_default_engine_is_the_builder(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    script(monkeypatch, [ask_data(), {"role": "assistant", "content": "builder answer"}])
    res = client.post("/api/chat", json={"message": "hello"})
    assert res.json()["blocks"][0]["text"] == "builder answer"


def test_chat_stream_emits_status_and_done_events(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    script(monkeypatch, [ask_data("loans"), {"role": "assistant", "content": "streamed answer"}])
    res = client.post("/api/chat/stream", json={"message": "loans"})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    assert "event: status" in res.text
    assert "Querying loan data" in res.text
    assert "event: done" in res.text
    assert "streamed answer" in res.text
