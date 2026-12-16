"""Eval harness pieces and the hybrid engine. No model and no database, except one test that skips without DATABASE_URL."""

from __future__ import annotations

import os
from decimal import Decimal

import pytest

from backend.data import EngineReply, get_engine
from backend.data.hybrid_engine import HybridEngine
from backend.eval import run_eval
from backend.eval.compare import matches, norm, table_rows


# ---- comparison -----------------------------------------------------------------------------
def test_norm_makes_numbers_and_dates_comparable():
    assert norm(Decimal("725000")) == norm(725000) == norm(725000.0) == "725000.00"
    assert norm(None) == "" and norm(" TX ") == "TX"


def test_rows_match_in_any_order_and_column_order():
    assert matches([["L-1", 5], ["L-2", 7]], [[7, "L-2"], [5, "L-1"]])


def test_wrong_values_or_counts_do_not_match():
    assert not matches([["L-1"]], [["L-2"]])
    assert not matches([["L-1"], ["L-2"]], [["L-1"]])
    assert not matches([["L-1"]], [["L-1"], ["L-1"]])


def test_extra_columns_only_pass_when_loose():
    assert not matches([["L-1"]], [["L-1", "Austin"]])
    assert matches([["L-1"]], [["L-1", "Austin"]], loose=True)
    assert not matches([["L-1"], ["L-1"]], [["L-1", "a"], ["L-2", "b"]], loose=True)  # each gold row needs its own answer row


def test_table_rows_takes_the_first_table():
    assert table_rows([{"type": "text", "text": "x"}, {"type": "table", "columns": ["a"], "rows": [[1]]}]) == [[1]]
    assert table_rows([{"type": "error", "text": "no"}]) == []


# ---- the question set -------------------------------------------------------------------------
def test_question_set_is_well_formed():
    qs = run_eval.load_questions()
    assert len(qs) >= 30
    assert {q["category"] for q in qs} == set(run_eval.CATEGORIES)  # every category is covered
    assert all(q["question"].strip() and q["gold_sql"].strip() for q in qs)


def test_a_bad_question_file_is_refused(tmp_path):
    f = tmp_path / "q.yaml"
    f.write_text("questions:\n  - {id: a, category: simple, question: q, gold_sql: 'SELECT 1'}\n  - {id: a, category: simple, question: q, gold_sql: 'SELECT 1'}\n")
    with pytest.raises(ValueError, match="duplicate"):
        run_eval.load_questions(f)
    f.write_text("questions:\n  - {id: a, category: nope, question: q, gold_sql: 'SELECT 1'}\n")
    with pytest.raises(ValueError, match="category"):
        run_eval.load_questions(f)
    f.write_text("questions:\n  - {id: a, category: simple, question: q, gold_sql: \"SELECT 'a%'\"}\n")
    with pytest.raises(ValueError, match="%"):
        run_eval.load_questions(f)


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL")
def test_every_gold_query_runs_and_returns_rows():
    assert run_eval.check_gold(run_eval.load_questions()) == 0


# ---- running and reporting ------------------------------------------------------------------
class Fake:
    name = "fake"

    def __init__(self, reply):
        self.reply, self.asked = reply, []

    def run(self, question, history):
        self.asked.append((question, history))
        return self.reply


def table(rows):
    return EngineReply(blocks=[{"type": "text", "text": "ok"}, {"type": "table", "columns": ["x"], "rows": rows}], meta={"sql": "SELECT 1"})


def test_run_question_scores_against_gold(monkeypatch):
    monkeypatch.setattr(run_eval, "gold_rows", lambda sql: [["L-1"]])
    q = {"id": "q1", "category": "simple", "question": "list", "gold_sql": "x"}
    assert run_eval.run_question(Fake(table([["L-1"]])), q, {})["pass"] is True
    wrong = run_eval.run_question(Fake(table([["L-9"]])), q, {})
    assert wrong["pass"] is False and wrong["got_rows"] == 1


def test_a_crashing_engine_is_a_failure_not_a_crash(monkeypatch):
    monkeypatch.setattr(run_eval, "gold_rows", lambda sql: [[1]])

    class Boom:
        def run(self, question, history):
            raise RuntimeError("down")

    r = run_eval.run_question(Boom(), {"id": "q", "category": "simple", "question": "?", "gold_sql": "x"}, {})
    assert r["pass"] is False and "crashed" in r["note"]


def test_follow_up_gets_the_earlier_question_and_answer_as_history(monkeypatch):
    monkeypatch.setattr(run_eval, "gold_rows", lambda sql: [[2]])
    prior = {"id": "p", "category": "aggregate", "question": "how many loans?", "gold_sql": "x"}
    q = {"id": "f", "category": "follow_up", "question": "how many funded?", "gold_sql": "x", "after": "p"}
    eng = Fake(EngineReply(blocks=[{"type": "text", "text": "9 loans"}, {"type": "table", "columns": ["n"], "rows": [[2]]}],
                           meta={"tool_calls": [{"tool": "count_loans", "args": "{}"}]}))
    r = run_eval.run_question(eng, q, {"p": prior, "f": q})
    question, history = eng.asked[-1]
    assert question == "how many funded?" and r["pass"]
    assert history[0]["content"] == "how many loans?" and "count_loans" in history[1]["content"]


def test_report_has_a_table_and_lists_failures():
    results = {"builder": [{"id": "a", "category": "simple", "question": "q1", "pass": True, "ms": 100, "tokens": 50},
                           {"id": "b", "category": "trend", "question": "q2", "pass": False, "ms": 300, "tokens": 70, "note": "cannot help"}]}
    text = run_eval.report(results, "m")
    assert "| builder | 1/1 | 0/1 | 1/2 | 200 | 60 |" in text
    assert "`b` q2 — cannot help" in text


# ---- hybrid engine ------------------------------------------------------------------------------
def error(text="no"):
    return EngineReply(blocks=[{"type": "error", "text": text}], meta={"engine": "x"})


def test_hybrid_keeps_the_builder_answer_when_it_has_a_table():
    first, second = Fake(table([[1]])), Fake(table([[2]]))
    reply = HybridEngine(first, second).run("q", [])
    assert reply.meta["route"] == "builder" and reply.meta["engine"] == "hybrid" and not second.asked


def test_hybrid_falls_back_to_sql_when_the_builder_has_no_table():
    reply = HybridEngine(Fake(error()), Fake(table([[2]]))).run("q", [])
    assert reply.meta["route"] == "sqlgen" and reply.meta["sql"] == "SELECT 1"


def test_hybrid_returns_the_builders_explanation_if_sql_fails_too():
    class Boom:
        def run(self, q, h):
            raise RuntimeError("x")

    first = Fake(EngineReply(blocks=[{"type": "text", "text": "I cannot help with that yet."}], meta={"engine": "builder"}))
    assert HybridEngine(first, Boom()).run("q", []).blocks[0]["text"] == "I cannot help with that yet."
    assert HybridEngine(first, Fake(error("also no"))).run("q", []).meta["route"] == "builder"


def test_hybrid_is_registered():
    assert get_engine("hybrid").name == "hybrid"
