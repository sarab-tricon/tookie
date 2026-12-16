"""The semantic model (model.yaml) and the aggregate tool. No database needed."""

from __future__ import annotations

import pytest

from backend.data import semantic
from backend.data.semantic import SemanticModel, SemanticModelError
from backend.tools.loans import AGGREGATE_TOOL_DEFINITION, TOOL_DEFINITION, QueryError, aggregate_loans, build_aggregate_query
from backend.tools.loans.query import SCHEMA
from backend.tools.sqlgen import SqlRejected, validate_and_rewrite
from backend.tools.sqlgen.generate import SQL_SYSTEM, schema_prompt

BLOCKED = ("email", "phone", "contact", "credit", "ssn", "details")  # contact details, credit score, JSONB


def test_model_is_the_allow_list():
    assert list(SCHEMA) == ["loan", "loan_property", "loan_user"]
    assert SCHEMA["loan"]["current_upb"] == "number"


def test_blocked_columns_are_not_in_the_model():
    for table, cols in SCHEMA.items():
        for col in cols:
            assert not any(b in col for b in BLOCKED), f"{table}.{col} looks sensitive"
    with pytest.raises(SqlRejected):
        validate_and_rewrite("SELECT billing_email FROM loan_user")


def test_joins_point_at_real_columns():
    m = semantic.load()
    assert {j["child"] for j in m.joins} == {"loan_property.loan_id", "loan_user.loan_id"}


def test_bad_models_are_rejected():
    ok = {"tables": {"t": {"columns": {"a": "number"}}}}
    SemanticModel(ok)
    with pytest.raises(SemanticModelError):
        SemanticModel({"tables": {"t": {"columns": {"a": "text"}}}})
    with pytest.raises(SemanticModelError):
        SemanticModel({"tables": {"t": {"columns": {"a": {"type": "string", "aggregatable": True}}}}})
    with pytest.raises(SemanticModelError):
        SemanticModel({**ok, "joins": [{"child": "t.nope", "parent": "t.a"}]})
    with pytest.raises(SemanticModelError):
        SemanticModel({"tables": {}})


def test_meanings_reach_both_engines():
    prompt = schema_prompt()
    assert "two-letter code" in prompt and "'TX'" in prompt  # state codes, from model.yaml
    assert "METRICS:" in prompt and "WORDING:" in prompt
    assert "loan_property.loan_id = loan.loan_id" in prompt
    assert "{schema}" in SQL_SYSTEM
    assert "two-letter code" in TOOL_DEFINITION["function"]["description"]  # the builder sees it too


# ---- aggregate_loans ----------------------------------------------------------------------
def test_average_per_state_counts_each_loan_once_per_group():
    built = build_aggregate_query({"metrics": [{"fn": "avg", "field": "current_upb"}], "group_by": ["state"]})
    assert "SELECT DISTINCT" in built["sql"] and 'GROUP BY "g0"' in built["sql"]
    assert built["out_columns"] == ["state", "avg_current_upb", "loan_count"]
    assert built["params"] == []


def test_filters_are_parameterized():
    built = build_aggregate_query({"metrics": [{"fn": "sum", "field": "loan.current_upb"}], "filters": [{"field": "state", "op": "=", "value": "TX"}]})
    assert built["params"] == ["TX"] and "TX" not in built["sql"]
    assert built["limit"] == 1 and built["out_columns"] == ["sum_current_upb", "loan_count"]


@pytest.mark.parametrize("req", [
    {},
    {"metrics": []},
    {"metrics": [{"fn": "sum", "field": "loan_id"}]},  # an id is not an amount
    {"metrics": [{"fn": "sum", "field": "billing_email"}]},
    {"metrics": [{"fn": "median", "field": "current_upb"}]},
    {"metrics": [{"fn": "sum", "field": "current_upb"}, {"fn": "sum", "field": "current_upb"}]},
    {"metrics": [{"fn": "sum", "field": "current_upb"}], "group_by": ["state", "city", "loan_type"]},
])
def test_bad_aggregate_requests_are_refused(req):
    with pytest.raises(QueryError):
        build_aggregate_query(req)


def test_aggregate_result_is_tidied():
    rows = [{"state": "TX", "avg_current_upb": 295000.5, "loan_count": 2}]
    out = aggregate_loans({"metrics": [{"fn": "avg", "field": "current_upb"}], "group_by": ["state"]}, run=lambda sql, params: rows)
    assert out == {"columns": ["state", "avg_current_upb", "loan_count"], "rows": [["TX", 295000.5, 2]], "truncated": False}


def test_model_only_gets_aggregatable_amounts():
    enum = AGGREGATE_TOOL_DEFINITION["function"]["parameters"]["properties"]["metrics"]["items"]["properties"]["field"]["enum"]
    assert enum == ["loan.current_upb"]
