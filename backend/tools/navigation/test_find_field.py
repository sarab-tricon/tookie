"""Unit tests for backend.tools.navigation.find_field (FR-C01 through FR-C06)."""

from __future__ import annotations

import json
from pathlib import Path

from backend.tools.navigation import find_field

PAGE_MAP_PATH = Path(__file__).with_name("page_map.json")


def test_page_map_structure_and_size() -> None:
    """page_map.json contains 3-4 pages and 15-25 fields with required keys."""
    data = json.loads(PAGE_MAP_PATH.read_text(encoding="utf-8"))
    pages = data["pages"]
    fields = data["fields"]

    assert 3 <= len(pages) <= 4
    assert 15 <= len(fields) <= 25

    for entry in fields:
        assert "page" in entry and entry["page"]
        assert "tab" in entry
        assert "field" in entry and entry["field"]
        assert "meaning" in entry
        assert "doc_link" in entry
        assert "url_template" in entry and entry["url_template"].startswith("/")
        assert "tab_selector" in entry
        assert "field_selector" in entry and entry["field_selector"]


def test_fr_c01_locate_field_exact_and_conversational() -> None:
    """FR-C01: Locate exact page, tab, and field name."""
    res = find_field("General Waiver Request")
    assert res["status"] == "found"
    assert res["page"] == "Loan Detail"
    assert res["tab"] == "Loan Details"
    assert res["field"] == "General Waiver Request"

    conv = find_field("Where is the OFAC screening tab?")
    assert conv["status"] == "found"
    assert conv["page"] == "Loan Detail"
    assert conv["tab"] == "Sanctions Screening"
    assert conv["field"] == "Sanctions Screening Tab"


def test_fr_c01_locate_page_directly() -> None:
    """FR-C01: Locate a top-level page when queried by page name."""
    res = find_field("Loans")
    assert res["status"] == "found"
    assert res["page"] == "Loans"
    assert res["tab"] is None
    assert res["field"] is None
    assert res["url"] == "/loans/list?tab=1&subTab=detailView"


def test_fr_c02_explain_field_with_meaning() -> None:
    """FR-C02: Return plain-English meaning when available."""
    res = find_field("What does Sanctions Status mean?")
    assert res["status"] == "found"
    assert res["field"] == "Sanctions Status"
    assert isinstance(res["meaning"], str) and len(res["meaning"]) > 10


def test_fr_c03_never_auto_navigate_always_ask_confirmation() -> None:
    """FR-C03: Always return ask_confirmation=True on matched fields/pages."""
    res = find_field("Dashboard Search")
    assert res["status"] == "found"
    assert res["ask_confirmation"] is True
    assert res["confirmation_prompt"] == "Want me to open it?"


def test_fr_c04_url_resolution_and_selectors() -> None:
    """FR-C04: Return url/url_template, tab_selector, and field selector."""
    res_template = find_field("General Waiver Request")
    assert res_template["url_template"] == "/loan/createLoan/{loan_type}/{loan_stage}/{loan_id}"
    assert res_template["url"] == "/loan/createLoan/{loan_type}/{loan_stage}/{loan_id}"
    assert res_template["tab_selector"] == '[id$="-T-loanDetails"]'
    assert res_template["field_selector"] == '[data-testid="request-waiver-btn"]'
    assert res_template["selector"] == '[data-testid="request-waiver-btn"]'

    res_resolved = find_field(
        "General Waiver Request",
        loan_id="123456",
        loan_type="BridgeLoan",
        loan_stage="POST",
    )
    assert res_resolved["url"] == "/loan/createLoan/BridgeLoan/POST/123456"
    assert res_resolved["url_template"] == "/loan/createLoan/{loan_type}/{loan_stage}/{loan_id}"

    res_investor = find_field(
        "General Waiver Request",
        loan_id="789012",
        loan_type="InvestorDSCR",
        loan_stage="pre",
    )
    assert res_investor["url"] == "/loan/createLoan/InvestorDSCR/PRE/789012"


def test_fr_c05_no_definition_field() -> None:
    """FR-C05: Fields with meaning=null return status='no_definition' and never hallucinate."""
    res = find_field(
        "Failed Logic Tests",
        loan_id="123456",
        loan_type="InvestorDSCR",
        loan_stage="PRE",
    )
    assert res["status"] == "no_definition"
    assert res["page"] == "Loan Detail"
    assert res["tab"] == "Loan Details"
    assert res["field"] == "Failed Logic Tests"
    assert res["meaning"] is None
    assert res["ask_confirmation"] is True
    assert res["url"] == "/loan/createLoan/InvestorDSCR/PRE/123456"
    assert res["selector"] == '[data-testid="failed-section-wrapper"]'


def test_fr_c06_unknown_and_empty_queries_return_not_found() -> None:
    """FR-C06: Unknown/out-of-scope or empty queries return status='not_found'."""
    for bad_query in ["", "   ", "Crypto Wallet Address", "Bitcoin Price", "Where is Mars?"]:
        res = find_field(bad_query)
        assert res["status"] == "not_found"
        assert res["page"] is None
        assert res["tab"] is None
        assert res["field"] is None
        assert res["meaning"] is None
        assert res["ask_confirmation"] is False
        assert res["url"] is None
        assert res["selector"] is None


def test_fuzzy_typo_matching() -> None:
    """Minor typos still resolve to the intended field without breaking FR-C06."""
    res = find_field("Sanctions Screning Tab")
    assert res["status"] == "found"
    assert res["page"] == "Loan Detail"
    assert res["tab"] == "Sanctions Screening"
    assert res["field"] == "Sanctions Screening Tab"


def test_loan_type_and_stage_normalization() -> None:
    """DB/user loan_type and loan_status values map to expected LOS URL segments."""
    dscr_funded = find_field(
        "General Waiver Request",
        loan_id="L-1001",
        loan_type="DSCR (30 Year)",
        loan_stage="Funded",
    )
    assert dscr_funded["url"] == "/loan/createLoan/InvestorDSCR/POST/L-1001"

    bridge_pending = find_field(
        "General Waiver Request",
        loan_id="L-1002",
        loan_type="Bridge",
        loan_stage="Pending",
    )
    assert bridge_pending["url"] == "/loan/createLoan/BridgeLoan/PRE/L-1002"

    other_type_fes = find_field(
        "General Waiver Request",
        loan_id="L-1003",
        loan_type="Fix & Flip",
        loan_stage="fes",
    )
    assert other_type_fes["url"] == "/loan/createLoan/BridgeLoan/FES/L-1003"
