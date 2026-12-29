"""Shared model client (429 retry), session memory, and follow-up context. No database, no network."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.orchestrator import llm_client, session

client = TestClient(main.app)


def resp(status: int, body: dict | None = None, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(status, json=body or {}, headers=headers, request=httpx.Request("POST", "http://x"))


OK = resp(200, {"choices": [{"message": {"role": "assistant", "content": "hi"}}]})


@pytest.fixture
def groq(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.delenv("LLM_FALLBACK_MODEL", raising=False)
    monkeypatch.delenv("LLM_FALLBACK_API_KEY", raising=False)
    monkeypatch.delenv("LLM_FALLBACK_BASE_URL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    llm_client._primary_cb.reset()
    llm_client._primary_cb.threshold = 5
    sleeps: list[float] = []
    monkeypatch.setattr(llm_client.time, "sleep", sleeps.append)
    yield sleeps
    llm_client._primary_cb.reset()
    llm_client._primary_cb.threshold = 5


def test_429_is_retried_after_the_wait_groq_asks_for(monkeypatch, groq):
    replies = iter([resp(429, headers={"retry-after": "2"}), OK])
    monkeypatch.setattr(llm_client, "call_groq", lambda m, t=None: next(replies))
    assert llm_client.complete([])["content"] == "hi"
    assert groq == [2.5]


def test_429_wait_is_read_from_the_message_and_capped(monkeypatch, groq):
    body = {"error": {"message": "Rate limit. Please try again in 90.0s."}}
    replies = iter([resp(429, body), OK])
    monkeypatch.setattr(llm_client, "call_groq", lambda m, t=None: next(replies))
    llm_client.complete([])
    assert groq == [llm_client.MAX_WAIT_S]


def test_gives_up_after_the_retries_and_hides_nothing_from_the_log(monkeypatch, groq):
    monkeypatch.setattr(llm_client, "call_groq", lambda m, t=None: resp(429))
    with pytest.raises(RuntimeError, match="429"):
        llm_client.complete([])
    assert len(groq) == llm_client.MAX_RETRIES


def test_other_errors_are_not_retried(monkeypatch, groq):
    monkeypatch.setattr(llm_client, "call_groq", lambda m, t=None: resp(500))
    with pytest.raises(RuntimeError, match="500"):
        llm_client.complete([])
    assert groq == []


def test_session_store_keeps_turns_caps_them_and_expires():
    now = [0.0]
    store = session.SessionStore(clock=lambda: now[0])
    store.add_turn("s", "q1", "a1", note="query_loans {}")
    assert store.history("s") == [{"role": "user", "content": "q1"}, {"role": "assistant", "content": "a1\n[context: query_loans {}]"}]
    for i in range(30):
        store.add_turn("s", f"q{i}", "a")
    assert len(store.history("s")) == session.MAX_MESSAGES
    now[0] = session.TTL_SECONDS + 1
    assert store.history("s") == []
    assert store.history("never-seen") == []


def test_session_store_evicts_the_oldest_session(monkeypatch):
    monkeypatch.setattr(session, "MAX_SESSIONS", 2)
    store = session.SessionStore()
    for sid in ("a", "b", "c"):
        store.add_turn(sid, "q", "a")
    assert store.history("a") == [] and store.history("c")


def tool_call(name, args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def test_server_remembers_the_chat_and_the_filters_used(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    replies = iter([
        tool_call("ask_data", {"question": "loans in TX"}),
        tool_call("query_loans", {"filters": [{"field": "state", "op": "=", "value": "TX"}]}),
        {"role": "assistant", "content": "Here are the Texas loans."},
        {"role": "assistant", "content": "second answer"},
    ])
    seen = []
    monkeypatch.setattr(llm_client, "complete", lambda messages, tools=None: (seen.append(list(messages)), next(replies))[1])
    monkeypatch.setattr("backend.tools.loans.query._run_sql", lambda sql, params: [])

    first = client.post("/api/chat", json={"message": "loans in Texas"}).json()
    sid = first["session_id"]
    assert sid
    client.post("/api/chat", json={"message": "now only Florida", "session_id": sid})

    history = seen[-1][1:-1]  # between the system prompt and the new question
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[0]["content"] == "loans in Texas"
    assert "Here are the Texas loans." in history[1]["content"] and '"value": "TX"' in history[1]["content"]


def test_server_memory_wins_over_client_history(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    session.store.add_turn("fixed", "remembered", "yes")
    seen = []
    monkeypatch.setattr(llm_client, "complete", lambda messages, tools=None: (seen.append(messages), {"role": "assistant", "content": "ok"})[1])
    client.post("/api/chat", json={"session_id": "fixed", "messages": [{"role": "user", "text": "client says"}, {"role": "bot", "text": "x"}, {"role": "user", "text": "next"}]})
    assert [m["content"] for m in seen[0][1:-1]] == ["remembered", "yes"]


def test_ask_data_without_a_question_falls_back_to_the_users_words(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    asked = []

    class Spy:
        name = "builder"

        def run(self, question, history):
            asked.append(question)
            from backend.data import EngineReply

            return EngineReply(blocks=[{"type": "text", "text": "done"}], meta={"engine": "builder"})

    from backend.orchestrator import router

    monkeypatch.setattr(llm_client, "complete", lambda messages, tools=None: tool_call("ask_data", {}))
    reply = router.respond("how many loans", [], Spy())
    assert asked == ["how many loans"] and reply.blocks[0]["text"] == "done"


def test_token_usage_is_counted(monkeypatch, groq):
    body = {"choices": [{"message": {"role": "assistant", "content": "hi"}}], "usage": {"prompt_tokens": 120, "completion_tokens": 8}}
    monkeypatch.setattr(llm_client, "call_groq", lambda m, t=None: resp(200, body))
    llm_client.reset_usage()
    llm_client.complete([])
    llm_client.complete([])
    assert llm_client.usage == {"calls": 2, "prompt_tokens": 240, "completion_tokens": 16, "fallbacks": 0}


def test_navigation_tool_resolves_loan_type_and_stage_from_db(monkeypatch):
    from backend.tools import navigation_tool

    calls = []

    def fake_query(req):
        calls.append(req)
        if req["filters"][0]["field"] == "toorak_loan_id" and req["filters"][0]["value"] == "L-1001":
            return {"columns": ["loan_type", "loan_status"], "rows": [["DSCR (30 Year)", "Funded"]], "truncated": False}
        if req["filters"][0]["field"] == "loan_id" and req["filters"][0]["value"] == 42:
            return {"columns": ["loan_type", "loan_status"], "rows": [["Bridge", "Pending"]], "truncated": False}
        return {"columns": ["loan_type", "loan_status"], "rows": [], "truncated": False}

    monkeypatch.setattr(navigation_tool, "query_loans", fake_query)

    summary, blocks = navigation_tool.run({"query": "General Waiver Request", "loan_id": "L-1001"})
    assert summary["missing_params"] == []
    assert blocks[0]["link"] == "/loan/createLoan/InvestorDSCR/POST/L-1001"
    assert blocks[0]["missing_params"] == []

    summary2, blocks2 = navigation_tool.run({"query": "General Waiver Request", "loan_id": "42"})
    assert blocks2[0]["link"] == "/loan/createLoan/BridgeLoan/PRE/42"
    assert len(calls) == 3  # L-1001 (1) + 42 toorak_loan_id miss (1) + 42 loan_id hit (1)


def test_navigation_tool_handles_db_error_gracefully(monkeypatch):
    from backend.tools import navigation_tool

    def boom(_req):
        raise RuntimeError("db down")

    monkeypatch.setattr(navigation_tool, "query_loans", boom)
    summary, blocks = navigation_tool.run({"query": "General Waiver Request", "loan_id": "L-1001"})
    assert summary["missing_params"] == ["loan_type", "loan_stage"]
    assert blocks[0]["link"] == "/loan/createLoan/{loan_type}/{loan_stage}/L-1001"


def test_503_is_retried_with_backoff(monkeypatch, groq):
    replies = iter([resp(503), OK])
    monkeypatch.setattr(llm_client, "call_groq", lambda m, t=None: next(replies))
    assert llm_client.complete([])["content"] == "hi"
    assert groq == [1.5]


def test_fallback_provider_used_when_primary_fails(monkeypatch, groq):
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "llama-3.1-8b-instant")
    llm_client.reset_usage()
    seen = []

    def fake_call(cfg, messages, tools=None):
        seen.append((cfg.name, cfg.model))
        if cfg.name == "primary":
            return resp(500)
        return resp(200, {"choices": [{"message": {"role": "assistant", "content": "from fallback"}}]})

    monkeypatch.setattr(llm_client, "call_provider", fake_call)
    out = llm_client.complete([])
    assert out["content"] == "from fallback"
    assert seen == [("primary", llm_client._model()), ("fallback", "llama-3.1-8b-instant")]
    assert llm_client.usage["fallbacks"] == 1


def test_circuit_breaker_skips_primary_when_open(monkeypatch, groq):
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "llama-3.1-8b-instant")
    llm_client._primary_cb.threshold = 2
    seen = []

    def fake_call(cfg, messages, tools=None):
        seen.append(cfg.name)
        if cfg.name == "primary":
            return resp(500)
        return resp(200, {"choices": [{"message": {"role": "assistant", "content": "fb"}}]})

    monkeypatch.setattr(llm_client, "call_provider", fake_call)
    llm_client.complete([])  # failure 1 -> fallback
    llm_client.complete([])  # failure 2 (trips breaker) -> fallback
    seen.clear()
    llm_client.complete([])  # primary skipped, goes straight to fallback
    assert seen == ["fallback"]
