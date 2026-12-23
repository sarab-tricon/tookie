"""Tests for the text-to-SQL experiment. No database and no model needed (the model is faked)."""

from __future__ import annotations

import pytest

from backend.tools.sqlgen import SqlRejected, answer_question, validate_and_rewrite
from backend.tools.sqlgen.generate import generate_sql


def rejected(sql: str, pattern: str) -> None:
    with pytest.raises(SqlRejected, match=pattern):
        validate_and_rewrite(sql)


# ---- Refusals --------------------------------------------------------------------------------
@pytest.mark.parametrize("sql", [
    "DELETE FROM loan",
    "UPDATE loan SET loan_status = 'x'",
    "DROP TABLE loan",
    "INSERT INTO loan (loan_id) VALUES (1)",
    "SELECT loan_id FROM loan; DROP TABLE loan",
    "WITH x AS (DELETE FROM loan RETURNING loan_id) SELECT loan_id FROM x",
    "SELECT loan_id INTO newtable FROM loan",
])
def test_non_select_and_multi_statements_are_refused(sql):
    with pytest.raises(SqlRejected):
        validate_and_rewrite(sql)


def test_blocked_columns_and_tables_are_refused():
    rejected("SELECT billing_email FROM loan_user", "billing_email")
    rejected("SELECT loan_user.original_credit_score_median FROM loan_user", "not available")
    rejected("SELECT loan_details FROM loan", "loan_details")
    rejected("SELECT x FROM pg_catalog.pg_user", "not allowed")
    rejected("SELECT x FROM pg_shadow", "not available")
    rejected("SELECT loan_id FROM loan WHERE original_credit_score_median > 700", "original_credit_score_median")


def test_star_is_refused_but_count_star_is_fine():
    rejected("SELECT * FROM loan", r"Do not use \*")
    rejected("SELECT l.* FROM loan l", r"Do not use \*")
    validate_and_rewrite("SELECT COUNT(*) FROM loan")


def test_dangerous_functions_are_refused():
    rejected("SELECT pg_sleep(10) FROM loan", "pg_sleep")
    rejected("SELECT pg_read_file('/etc/passwd') FROM loan", "pg_read_file")
    rejected("SELECT loan_id FROM loan WHERE loan_id = (SELECT 1 FROM pg_sleep(5))", "not available|pg_sleep")


def test_garbage_is_refused():
    rejected("show me the loans", "parse|SELECT")


# ---- Hardening -------------------------------------------------------------------------------
def test_soft_delete_filter_is_added_to_every_table():
    sql = validate_and_rewrite(
        "SELECT l.toorak_loan_id, p.city FROM loan l JOIN loan_property p ON p.loan_id = l.loan_id WHERE p.state = 'TX'"
    )
    assert sql.count("deleted_on IS NULL") == 2
    assert "billing_email" not in sql
    assert " l " in sql or "AS l" in sql  # the model's aliases still work


def test_soft_delete_filter_applies_inside_subqueries_and_ctes():
    sql = validate_and_rewrite(
        "WITH t AS (SELECT loan_id FROM loan_property WHERE state = 'FL') "
        "SELECT toorak_loan_id FROM loan WHERE loan_id IN (SELECT loan_id FROM t)"
    )
    assert sql.count("deleted_on IS NULL") == 2


def test_inner_select_lists_only_allowed_columns():
    sql = validate_and_rewrite("SELECT loan_id FROM loan_user")
    assert "billing_email" not in sql and "original_credit_score_median" not in sql


def test_limit_is_forced_and_capped():
    assert validate_and_rewrite("SELECT loan_id FROM loan").rstrip().endswith("LIMIT 201")
    assert validate_and_rewrite("SELECT loan_id FROM loan LIMIT 5").rstrip().endswith("LIMIT 5")  # a smaller limit is kept exactly
    assert validate_and_rewrite("SELECT loan_id FROM loan LIMIT 100000").rstrip().endswith("LIMIT 201")
    assert validate_and_rewrite("SELECT loan_id FROM loan LIMIT 200").rstrip().endswith("LIMIT 201")


def test_aggregates_and_output_aliases_work():
    sql = validate_and_rewrite(
        "SELECT p.state, COUNT(DISTINCT l.loan_id) AS n, SUM(l.current_upb) AS upb FROM loan l "
        "JOIN loan_property p ON p.loan_id = l.loan_id GROUP BY p.state ORDER BY n DESC"
    )
    assert "ORDER BY n DESC" in sql


# ---- Generation loop (fake model) ------------------------------------------------------------
class FakeLLM:
    def __init__(self, *replies: str):
        self.replies = list(replies)
        self.seen: list[list[dict[str, str]]] = []

    def __call__(self, messages):
        self.seen.append(messages)
        return self.replies.pop(0)


def test_model_corrects_itself_after_a_rejection():
    llm = FakeLLM("SELECT billing_email FROM loan_user", "SELECT toorak_loan_id FROM loan LIMIT 3")
    out = generate_sql("emails please", llm=llm, execute=lambda sql: [{"toorak_loan_id": "L-1001"}])
    assert out["attempts"] == 2
    assert "billing_email" in llm.seen[1][-1]["content"]  # the model was told why it failed


def test_fences_are_stripped_and_cannot_answer_is_handled():
    llm = FakeLLM("```sql\nSELECT toorak_loan_id FROM loan\n```")
    assert generate_sql("q", llm=llm)["attempts"] == 1
    with pytest.raises(SqlRejected, match="cannot be answered"):
        generate_sql("what's the weather", llm=FakeLLM("CANNOT_ANSWER"))


def test_gives_up_after_three_bad_attempts():
    llm = FakeLLM("DROP TABLE loan", "DROP TABLE loan", "DROP TABLE loan")
    with pytest.raises(SqlRejected, match="could not build"):
        generate_sql("q", llm=llm)


def test_answer_question_returns_contract_blocks():
    llm = FakeLLM("SELECT toorak_loan_id, loan_status FROM loan", "There are 2 loans.")
    rows = [{"toorak_loan_id": "L-1001", "loan_status": "Funded"}, {"toorak_loan_id": "L-1002", "loan_status": "Funded"}]
    out = answer_question("list loans", llm=llm, execute=lambda sql: rows)
    assert [b["type"] for b in out["blocks"]] == ["text", "table"]
    assert out["blocks"][1]["columns"] == ["toorak_loan_id", "loan_status"]


def test_answer_question_reports_rejection_as_error_block():
    out = answer_question("x", llm=FakeLLM("CANNOT_ANSWER"), execute=lambda sql: [])
    assert out["blocks"][0]["type"] == "error"


# ---- Reporting (warehouse) tables -------------------------------------------------------------
def test_reporting_tables_are_readable_when_schema_qualified():
    out = validate_and_rewrite("SELECT servicer, SUM(unpaid_principal_balance) FROM gold.purchased_loan "
                               "WHERE data_date = '2026-12-18' GROUP BY servicer")
    assert "FROM gold.purchased_loan" in out and "deleted_on" not in out  # allow-listed columns, no soft-delete filter


def test_reporting_tables_need_their_schema_and_must_exist():
    rejected("SELECT payoff_id FROM payoff", "not available")           # bare name is not a public table
    rejected("SELECT payoff_id FROM gold.nope", "not allowed")
    rejected("SELECT payoff_id FROM silver.payoff", "not allowed")      # other schemas stay closed
    rejected("SELECT table_name FROM information_schema.tables", "not allowed")


def test_reporting_blocked_columns_and_tables_are_refused():
    rejected("SELECT original_credit_score_median FROM gold.borrower_info_result", "original_credit_score_median")
    rejected("SELECT first_name FROM reporting.loan_level_bg", "not allowed")
    rejected("SELECT * FROM gold.payoff", r"Do not use \*")
    rejected("SELECT pg_sleep(5) FROM gold.payoff", "not allowed")
