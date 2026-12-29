"""Tracing, the trace store, the local-only endpoints, and a traced chat request. No model, no network."""

from __future__ import annotations

import json
import os
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.observability import api as obs_api
from backend.observability import finish_trace, span, start_trace, store, trace
from backend.orchestrator import llm_client

client = TestClient(main.app, base_url="http://localhost")


@pytest.fixture(autouse=True)
def obs(monkeypatch):
    monkeypatch.setenv("OBSERVABILITY", "1")
    monkeypatch.delenv("OBS_DATABASE_URL", raising=False)  # .env may define it; tests stay in memory
    monkeypatch.delenv("OBS_ALLOW_REMOTE", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "x")
    store.reset_store()
    llm_client._primary_cb.reset()
    yield
    store.reset_store()
    llm_client._primary_cb.reset()


def tool_call(name, args, id_="c1"):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": id_, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


# ---- tracer ---------------------------------------------------------------------------------
def test_spans_do_nothing_without_a_trace():
    with span("tool", "x", input={"a": 1}) as sp:
        sp.set(output=1)  # must not raise


def test_tracing_is_off_unless_enabled(monkeypatch):
    monkeypatch.delenv("OBSERVABILITY")
    assert start_trace(user_message="hi") is None and finish_trace(None) is None


def test_spans_nest_time_and_record_errors():
    t = start_trace(session_id="s", engine="builder", user_message="hello")
    with span("request", "chat") as outer:
        with span("llm", "model", input={"messages": []}) as sp:
            sp.set(output={"content": "x"}, prompt_tokens=10, completion_tokens=2)
        with pytest.raises(ValueError):
            with span("tool", "boom"):
                raise ValueError("bad")
        outer.set(done=True)
    rec = finish_trace(t, blocks=[{"type": "text", "text": "x"}], meta={"route": "builder"})
    by_name = {s["name"]: s for s in rec["spans"]}
    assert by_name["model"]["parent_id"] == by_name["chat"]["id"] and by_name["chat"]["parent_id"] is None
    assert by_name["boom"]["status"] == "error" and by_name["boom"]["error"] == "bad"
    assert (rec["llm_calls"], rec["prompt_tokens"], rec["completion_tokens"], rec["status"], rec["route"]) == (1, 10, 2, "ok", "builder")
    assert trace.current() is None  # the request's trace is closed


def test_secrets_are_masked_and_big_values_are_cut():
    clipped = trace.clip({"Authorization": "Bearer abc", "api_key": "k", "note": "x" * (trace.MAX_STRING + 50), "ok": [1, {"password": "p"}]})
    assert clipped["Authorization"] == "[redacted]" and clipped["api_key"] == "[redacted]" and clipped["ok"][1]["password"] == "[redacted]"
    assert "more characters" in clipped["note"] and len(clipped["note"]) < trace.MAX_STRING + 60
    t = start_trace(user_message="q")
    with span("tool", "huge", input={"rows": ["y" * 1000] * 200}):
        pass
    assert finish_trace(t)["spans"][0]["input"].get("_truncated") is True


# ---- store ---------------------------------------------------------------------------------
def record(i, **kw):
    t = start_trace(session_id="s", engine=kw.pop("engine", "builder"), user_message=f"question {i}")
    return finish_trace(t, error="boom" if kw.get("fail") else None)


def test_store_lists_newest_first_and_filters():
    for i in range(3):
        record(i)
    record(9, engine="sqlgen", fail=True)
    s = store.get_store()
    assert [t["user_message"] for t in s.list()][:2] == ["question 9", "question 2"]
    assert [t["engine"] for t in s.list(engine="sqlgen")] == ["sqlgen"]
    assert len(s.list(status="error")) == 1 and len(s.list(search="QUESTION 1")) == 1
    assert s.get(s.list()[0]["trace_id"])["spans"] == []
    assert s.get("nope") is None


def test_store_keeps_only_recent_traces_in_memory(monkeypatch):
    monkeypatch.setattr(store, "MEMORY_TRACES", 5)
    store.reset_store()
    for i in range(8):
        record(i)
    assert len(store.get_store().list(limit=100)) == 5


def test_stats_summarize_requests():
    record(1)
    record(2, fail=True)
    stats = store.get_store().stats()
    assert (stats["requests"], stats["errors"], stats["source"]) == (2, 1, "memory")
    assert stats["by_engine"] == [{"engine": "builder", "requests": 2}]


# ---- endpoints: off by default, local only --------------------------------------------------------
def test_endpoints_are_404_unless_enabled(monkeypatch):
    monkeypatch.delenv("OBSERVABILITY")
    assert client.get("/api/observability/stats").status_code == 404
    assert client.get("/observability").status_code == 404


def test_page_and_api_work_on_localhost():
    record(1)
    page = client.get("/observability")
    assert page.status_code == 200 and "Tookie observability" in page.text
    listing = client.get("/api/observability/traces").json()["traces"]
    assert len(listing) == 1 and client.get(f"/api/observability/traces/{listing[0]['trace_id']}").json()["user_message"] == "question 1"
    assert client.get("/api/observability/stats").json()["requests"] == 1


def test_other_hosts_and_other_sites_are_refused():
    record(1)
    lan = TestClient(main.app, base_url="http://192.168.1.20:4400")
    assert lan.get("/api/observability/traces").status_code == 403  # LAN / DNS-rebinding
    evil = client.get("/api/observability/traces", headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403  # a web page on another site, even though CORS allows any origin elsewhere
    same = client.get("/api/observability/traces", headers={"Origin": "http://localhost"})
    assert same.status_code == 200


def test_remote_access_can_be_allowed_explicitly(monkeypatch):
    monkeypatch.setenv("OBS_ALLOW_REMOTE", "1")
    lan = TestClient(main.app, base_url="http://192.168.1.20:4400")
    assert lan.get("/api/observability/traces").status_code == 200


# ---- a traced chat request ------------------------------------------------------------------------
class FakePool:
    @contextmanager
    def connection(self):
        class Cur:
            def fetchall(self):
                return [{"toorak_loan_id": "L-1", "city": "Austin"}]

        class Conn:
            def execute(self, sql, params=None):
                return Cur()

        yield Conn()


def test_a_chat_request_produces_the_full_lifecycle(monkeypatch):
    replies = iter([tool_call("ask_data", {"question": "loans in Texas"}), tool_call("query_loans", {"columns": ["toorak_loan_id", "city"], "limit": 2}),
                    {"role": "assistant", "content": "Here are the loans."}])

    def fake_http(messages, tools=None):
        import httpx

        msg = next(replies)
        body = {"choices": [{"message": msg}], "usage": {"prompt_tokens": 100, "completion_tokens": 5}}
        return httpx.Response(200, json=body, request=httpx.Request("POST", "http://x"))

    monkeypatch.setattr(llm_client, "call_groq", fake_http)
    monkeypatch.setattr("backend.tools.loans.query._get_pool", lambda: FakePool())

    res = client.post("/api/chat", json={"message": "loans in Texas", "engine": "builder"}).json()
    trace_id = res["meta"]["trace_id"]
    t = client.get(f"/api/observability/traces/{trace_id}").json()

    kinds = [(s["kind"], s["name"]) for s in t["spans"]]
    assert ("request", "chat") in kinds and ("engine", "builder") in kinds and ("tool", "query_loans") in kinds
    assert [k for k, _ in kinds].count("llm") == 3 and [k for k, _ in kinds].count("db") == 1
    assert (t["llm_calls"], t["prompt_tokens"], t["completion_tokens"], t["db_queries"], t["status"]) == (3, 300, 15, 1, "ok")
    llm_span = next(s for s in t["spans"] if s["kind"] == "llm")
    assert llm_span["input"]["tools_offered"] == ["ask_data", "find_field", "ask_knowledge_base"] and llm_span["attrs"]["http_status"] == 200
    db = next(s for s in t["spans"] if s["kind"] == "db")
    assert "SELECT" in db["input"]["sql"] and db["attrs"]["rows"] == 1
    tool = next(s for s in t["spans"] if s["kind"] == "tool")
    parent = {s["id"]: s for s in t["spans"]}[tool["parent_id"]]
    assert parent["name"] == "builder"  # the tool ran inside the builder engine, which ran inside the request
    assert t["blocks"][0]["text"] == "Here are the loans."
    assert "GROQ" not in json.dumps(t) and "Bearer" not in json.dumps(t)  # no keys or headers in traces


def test_a_failed_request_is_recorded_as_an_error(monkeypatch):
    def boom(messages, tools=None):
        raise RuntimeError("Groq 500: down")

    monkeypatch.setattr(llm_client, "complete", boom)
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 502
    t = store.get_store().list()[0]
    assert t["status"] == "error" and "down" in t["error"]


def test_a_tracing_failure_never_breaks_chat(monkeypatch):
    monkeypatch.setattr(llm_client, "complete", lambda m, tools=None: {"role": "assistant", "content": "hello"})
    monkeypatch.setattr(store.TraceStore, "save", lambda self, rec: (_ for _ in ()).throw(RuntimeError("disk full")))
    res = client.post("/api/chat", json={"message": "hi"})
    assert res.status_code == 200 and res.json()["blocks"][0]["text"] == "hello"


def test_chat_replies_carry_no_trace_id_when_tracing_is_off(monkeypatch):
    monkeypatch.delenv("OBSERVABILITY")
    monkeypatch.setattr(llm_client, "complete", lambda m, tools=None: {"role": "assistant", "content": "hello"})
    assert "trace_id" not in client.post("/api/chat", json={"message": "hi"}).json()["meta"]


def test_feedback_records_rating_and_updates_stats(monkeypatch):
    monkeypatch.setattr(llm_client, "complete", lambda m, tools=None: {"role": "assistant", "content": "hello"})
    chat_res = client.post("/api/chat", json={"message": "hi"}).json()
    trace_id = chat_res["meta"]["trace_id"]

    fb_res = client.post("/api/feedback", json={"trace_id": trace_id, "rating": "up", "comment": "accurate"})
    assert fb_res.status_code == 200 and fb_res.json() == {"ok": True}

    s = store.get_store()
    saved = s.get(trace_id)
    assert saved["feedback"] == 1 and saved["feedback_comment"] == "accurate"
    stats = s.stats(1)
    assert stats["feedback_up"] == 1 and stats["feedback_down"] == 0


# ---- the database sink (needs the table from backend/db/observability.sql) ---------------------------------
@pytest.mark.skipif(not os.environ.get("OBS_TEST_DATABASE_URL"), reason="needs OBS_TEST_DATABASE_URL (the tookie_obs login)")
def test_traces_are_saved_to_and_read_from_postgres(monkeypatch):
    monkeypatch.setenv("OBS_DATABASE_URL", os.environ["OBS_TEST_DATABASE_URL"])
    store.reset_store()
    t = start_trace(session_id="s", engine="hybrid", user_message="db sink test")
    with span("db", "sql", input={"sql": "SELECT 1", "params": []}):
        pass
    rec = finish_trace(t, blocks=[{"type": "text", "text": "ok"}], meta={"route": "sqlgen"})
    s = store.get_store()
    assert s.flush()
    got = s.get(rec["trace_id"])
    assert got["user_message"] == "db sink test" and got["route"] == "sqlgen" and got["spans"][0]["kind"] == "db"
    assert any(r["trace_id"] == rec["trace_id"] for r in s.list(limit=5))
    assert s.stats(1)["source"] == "database"
