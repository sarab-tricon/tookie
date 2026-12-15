"""Run from the repo root: python -m pytest

Unit tests need no database. The integration tests run only if DATABASE_URL is set
(point it at the test database as tookie_ro, with backend/db/test-db.sql loaded).
"""

from __future__ import annotations

import os

import pytest

from backend.tools.loans import QueryError, build_count_query, build_query, count_loans, query_loans


def refused(request, pattern: str) -> None:
    with pytest.raises(QueryError, match=pattern):
        build_query(request)


# ---- Refusals --------------------------------------------------------------------------------
def test_blocked_columns_are_refused():
    refused({"columns": ["loan_user.billing_email"]}, "isn't available")
    refused({"columns": ["billing_email"]}, "isn't available")
    refused({"columns": ["loan_id"], "filters": [{"field": "original_credit_score_median", "op": ">", "value": 700}]}, "isn't available")
    refused({"columns": ["loan_id"], "sort": [{"field": "loan_details", "direction": "asc"}]}, "isn't available")


def test_blocked_and_unknown_tables_are_refused():
    refused({"columns": ["loan_notes.loan_notes"]}, "isn't available")
    refused({"columns": ["pg_shadow.passwd"]}, "isn't available")


def test_select_all_is_refused():
    refused({"columns": []}, "at least one column")
    refused({"columns": ["*"]}, "isn't available")
    refused({}, "at least one column")
    refused(None, "request is empty")


def test_injection_attempts_end_up_as_parameters_or_refusals_never_sql():
    refused({"columns": ["loan_id; DROP TABLE loan"]}, "isn't available")
    refused({"columns": ['loan.loan_id"']}, "isn't available")
    refused({"columns": ["loan.loan_id.x"]}, "isn't available")
    refused({"columns": ["__proto__.x"]}, "isn't available")
    refused({"columns": ["constructor"]}, "isn't available")
    b = build_query({"columns": ["loan_id"], "filters": [{"field": "servicer", "op": "=", "value": "x' OR '1'='1"}]})
    assert "OR '1'" not in b["sql"]
    assert b["params"] == ["x' OR '1'='1"]


def test_wrong_operators_and_value_types_are_refused():
    refused({"columns": ["loan_id"], "filters": [{"field": "servicer", "op": ">", "value": "A"}]}, "can't be used")
    refused({"columns": ["loan_id"], "filters": [{"field": "current_upb", "op": ">", "value": "500000"}]}, "must be a number")
    refused({"columns": ["loan_id"], "filters": [{"field": "current_upb", "op": ">", "value": True}]}, "must be a number")
    refused({"columns": ["loan_id"], "filters": [{"field": "purchased_date", "op": ">=", "value": "last year"}]}, "date like")
    refused({"columns": ["loan_id"], "filters": [{"field": "loan_id", "op": "DROP", "value": 1}]}, "can't be used")
    refused({"columns": ["loan_id"], "filters": ["servicer"]}, "field name is missing")


def test_limits_are_checked():
    refused({"columns": ["loan_id"], "limit": 0}, "limit")
    refused({"columns": ["loan_id"], "limit": "ten"}, "limit")
    refused({"columns": ["loan_id"], "limit": True}, "limit")
    assert build_query({"columns": ["loan_id"], "limit": 100000})["sql"].endswith("LIMIT 201")  # capped at 200
    assert build_query({"columns": ["loan_id"], "limit": 5.0})["sql"].endswith("LIMIT 6")  # whole floats are fine
    assert build_query({"columns": ["loan_id"]})["sql"].endswith("LIMIT 51")  # default 50


# ---- What gets built -------------------------------------------------------------------------
def test_deleted_loans_always_excluded_related_tables_only_when_used():
    a = build_query({"columns": ["toorak_loan_id"]})
    assert '"loan"."deleted_on" IS NULL' in a["sql"]
    assert "JOIN" not in a["sql"]
    b = build_query({"columns": ["toorak_loan_id", "city"]})
    assert 'LEFT JOIN public."loan_property"' in b["sql"]
    assert '"loan_property"."deleted_on" IS NULL' in b["sql"]
    assert '"loan_user"' not in b["sql"]


def test_duplicate_column_names_get_a_table_prefix():
    b = build_query({"columns": ["loan.created_on", "loan_property.created_on"]})
    assert b["out_columns"] == ["loan_created_on", "loan_property_created_on"]


def test_values_are_always_parameters():
    b = build_query({
        "columns": ["toorak_loan_id"],
        "filters": [
            {"field": "current_upb", "op": ">", "value": 500000},
            {"field": "servicer", "op": "in", "value": ["Servicer A", "Servicer B"]},
        ],
    })
    assert b["params"] == [500000, "Servicer A", "Servicer B"]
    assert "500000" not in b["sql"] and "Servicer" not in b["sql"]


def test_contains_escapes_like_wildcards():
    b = build_query({"columns": ["loan_id"], "filters": [{"field": "servicer", "op": "contains", "value": "50%_x"}]})
    assert b["params"] == ["%50\\%\\_x%"]
    assert "ILIKE %s" in b["sql"]


# ---- Counting: what gets built ----------------------------------------------------------------
def test_count_counts_distinct_loans_not_joined_rows():
    b = build_count_query({"filters": [{"field": "name", "op": "is_not_null"}]})
    assert 'COUNT(DISTINCT "loan"."loan_id") AS "loan_count"' in b["sql"]
    assert "GROUP BY" not in b["sql"]
    assert 'LEFT JOIN public."loan_user"' in b["sql"] and '"loan_property"' not in b["sql"]
    assert b["out_columns"] == ["loan_count"]


def test_count_excludes_deleted_loans_and_parameterizes_values():
    b = build_count_query({"filters": [{"field": "state", "op": "=", "value": "TX' OR '1'='1"}]})
    assert '"loan"."deleted_on" IS NULL' in b["sql"]
    assert b["params"] == ["TX' OR '1'='1"]
    assert "OR '1'" not in b["sql"]


def test_count_group_by_builds_group_order_and_extra_row():
    b = build_count_query({"group_by": ["loan_property.state"], "limit": 5})
    assert 'GROUP BY "loan_property"."state"' in b["sql"]
    assert 'ORDER BY "loan_count" DESC, "loan_property"."state" ASC NULLS LAST' in b["sql"]
    assert b["sql"].endswith("LIMIT 6")
    assert b["out_columns"] == ["state", "loan_count"]


def test_count_group_by_duplicate_names_get_a_table_prefix():
    b = build_count_query({"group_by": ["loan.created_on", "loan_property.created_on"]})
    assert b["out_columns"] == ["loan_created_on", "loan_property_created_on", "loan_count"]


def test_count_requests_are_checked_like_any_other():
    for bad, pattern in [
        (None, "request is empty"),
        ({"group_by": ["credit_score"]}, "isn't available"),
        ({"group_by": ["loan_user.billing_email"]}, "isn't available"),
        ({"group_by": ["state", "city", "servicer"]}, "Too many group_by"),
        ({"group_by": "state"}, "Too many group_by"),
        ({"filters": [{"field": "servicer", "op": ">", "value": "A"}]}, "can't be used"),
        ({"filters": [{"field": "current_upb", "op": ">", "value": "5"}]}, "must be a number"),
        ({"limit": 0}, "limit"),
    ]:
        with pytest.raises(QueryError, match=pattern):
            build_count_query(bad)


def test_count_loans_tidies_a_single_number_and_groups():
    one = count_loans({}, run=lambda sql, params: [{"loan_count": 9}])
    assert one == {"columns": ["loan_count"], "rows": [[9]], "truncated": False}
    groups = count_loans(
        {"group_by": ["state"], "limit": 1},
        run=lambda sql, params: [{"state": "TX", "loan_count": 2}, {"state": "FL", "loan_count": 2}],
    )
    assert groups["rows"] == [["TX", 2]] and groups["truncated"] is True


# ---- query_loans with a stand-in database ------------------------------------------------------
def test_query_loans_tidies_values_and_flags_truncation():
    from datetime import datetime
    from decimal import Decimal

    rows = [
        {"toorak_loan_id": "L-1", "current_upb": Decimal("725000.00"), "purchased_date": datetime(2026, 11, 18, 9, 30)},
        {"toorak_loan_id": "L-2", "current_upb": Decimal("10.50"), "purchased_date": None},
    ]
    r = query_loans(
        {"columns": ["toorak_loan_id", "current_upb", "purchased_date"], "limit": 1},
        run=lambda sql, params: rows,
    )
    assert r["truncated"] is True
    assert r["rows"] == [["L-1", 725000, "2026-11-18"]]


# ---- Integration (needs DATABASE_URL, test database loaded) ----------------------------------
needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="set DATABASE_URL to run")


def ids(r):
    return [x[0] for x in r["rows"]]


@pytest.fixture(autouse=True)
def _load_env():
    # backend/.env is read by backend.main; do the same here so DATABASE_URL is picked up if set there.
    from dotenv import load_dotenv
    from pathlib import Path

    load_dotenv(Path(__file__).parents[1] / ".env")


@needs_db
def test_q1_upb_above_500000():
    r = query_loans({"columns": ["toorak_loan_id", "current_upb"], "filters": [{"field": "current_upb", "op": ">", "value": 500000}], "sort": [{"field": "current_upb", "direction": "desc"}]})
    assert ids(r) == ["L-1001", "L-1004", "L-1009"]


@needs_db
def test_q2_delinquent_loans_for_servicer_a():
    r = query_loans({"columns": ["toorak_loan_id"], "filters": [{"field": "servicer", "op": "=", "value": "Servicer A"}, {"field": "delinquency_status", "op": "!=", "value": "Current"}], "sort": [{"field": "toorak_loan_id"}]})
    assert ids(r) == ["L-1002", "L-1007"]


@needs_db
def test_q3_texas_loans_with_city_join():
    r = query_loans({"columns": ["toorak_loan_id", "city"], "filters": [{"field": "state", "op": "=", "value": "TX"}], "sort": [{"field": "toorak_loan_id"}]})
    assert r["rows"] == [["L-1003", "Austin"], ["L-1006", "Dallas"]]


@needs_db
def test_q4_primary_borrower_on_l1001():
    r = query_loans({"columns": ["toorak_loan_id", "name", "loan_user_type"], "filters": [{"field": "toorak_loan_id", "op": "=", "value": "L-1001"}, {"field": "loan_user_type", "op": "=", "value": "PB"}]})
    assert r["rows"] == [["L-1001", "Jordan Example", "PB"]]


@needs_db
def test_q5_purchased_in_2026_newest_first():
    r = query_loans({"columns": ["toorak_loan_id", "purchased_date"], "filters": [{"field": "purchased_date", "op": ">=", "value": "2026-01-01"}], "sort": [{"field": "purchased_date", "direction": "desc"}]})
    assert ids(r) == ["L-1009", "L-1004", "L-1001"]
    assert r["rows"][0][1] == "2026-11-18"


@needs_db
def test_soft_deleted_loan_l1010_never_appears():
    r = query_loans({"columns": ["toorak_loan_id"], "limit": 200})
    assert len(r["rows"]) == 9
    assert "L-1010" not in ids(r)


@needs_db
def test_limit_cuts_the_list_and_says_so():
    r = query_loans({"columns": ["toorak_loan_id"], "limit": 3})
    assert len(r["rows"]) == 3
    assert r["truncated"] is True


# ---- Counting: integration ----------------------------------------------------------------------
@needs_db
def test_count_all_live_loans():
    assert count_loans({})["rows"] == [[9]]  # 10 exist, 1 is soft-deleted


@needs_db
def test_count_in_texas():
    r = count_loans({"filters": [{"field": "state", "op": "=", "value": "TX"}]})
    assert r["rows"] == [[2]]


@needs_db
def test_count_does_not_inflate_when_a_loan_has_several_borrowers():
    # 11 joined rows but 9 distinct loans
    r = count_loans({"filters": [{"field": "name", "op": "is_not_null"}]})
    assert r["rows"] == [[9]]


@needs_db
def test_count_with_no_matches_is_zero_not_empty():
    r = count_loans({"filters": [{"field": "state", "op": "=", "value": "ZZ"}]})
    assert r["rows"] == [[0]]


@needs_db
def test_count_per_state_biggest_first():
    r = count_loans({"group_by": ["state"]})
    assert r["columns"] == ["state", "loan_count"]
    assert r["rows"] == [["FL", 2], ["TX", 2], ["AZ", 1], ["CO", 1], ["GA", 1], ["OH", 1], ["WA", 1]]
    assert sum(n for _, n in r["rows"]) == 9


@needs_db
def test_count_group_by_with_a_filter_across_tables():
    r = count_loans({"group_by": ["loan_status"], "filters": [{"field": "state", "op": "=", "value": "TX"}]})
    assert sum(n for _, n in r["rows"]) == 2
