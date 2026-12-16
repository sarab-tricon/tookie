"""Engine registry and the /api/chat engine routing. No database, no network."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.orchestrator import llm_client
from backend.data import UnknownEngine, get_engine

client = TestClient(main.app)


def test_default_engine_is_builder():
    assert get_engine(None).name == "builder"


def test_engines_are_found_by_name_case_insensitive():
    assert get_engine("SqlGen").name == "sqlgen"


def test_unknown_engine_raises():
    with pytest.raises(UnknownEngine):
        get_engine("nope")


def test_unknown_engine_is_a_400(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    res = client.post("/api/chat", json={"message": "hi", "engine": "nope"})
    assert res.status_code == 400 and res.json()["blocks"][0]["type"] == "error"


def test_reply_carries_meta(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(llm_client, "complete", lambda messages, tools=None: {"role": "assistant", "content": "hi"})
    body = client.post("/api/chat", json={"message": "hello"}).json()
    assert body["meta"] == {"engine": "builder"} and "sql" not in body
