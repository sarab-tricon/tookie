"""Generate a synthetic slice of the Toorak warehouse for report development.

Usage (from repo root):
    python -m backend.db.seed_mock_warehouse --dry-run                      # simulate only, print stats
    python -m backend.db.seed_mock_warehouse --dsn postgres://postgres:postgres@localhost:5432/tookie_test
    python -m backend.db.seed_mock_warehouse --loans 10000 --weeks 52 --seed 7 --dsn ...

The DSN must be a superuser/owner (it drops and recreates the gold/reporting/bronze schemas).
Everything is made up. Same --seed gives the same data.

Model: loans are bought over time, then simulated week by week: draws (bridge), amortisation (DSCR),
delinquency roll rates, foreclosure -> REO -> sold, and payoffs with occasional losses. Only the last
--weeks weekly snapshots are written, but history before that is simulated so the book is already
"mature" at the start of the window (AUM does not ramp from zero).
"""
from __future__ import annotations

import argparse
import math
import random
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

DDL = Path(__file__).with_name("mock-warehouse-ddl.sql")

ORIGINATORS = [  # name, weight
    ("Lakeview Funding", 18), ("Summit Bridge Capital", 15), ("Harbor Lending Group", 12),
    ("Pinecrest Capital", 10), ("Redwood Real Estate Finance", 9), ("Bluegrass Lenders", 8),
    ("Ironbridge Credit", 7), ("Cobalt Mortgage Partners", 6), ("Sunbelt Investor Loans", 5),
    ("Meridian Property Finance", 4), ("Northgate Funding", 3), ("Oakline Capital", 3),
]
SERVICERS = [("Fay Servicing", 35), ("FCI Lender Services", 25), ("Shellpoint", 15), ("BSI Financial", 15), ("Situs", 10)]
STATES = [("TX", 14), ("FL", 13), ("GA", 8), ("CA", 8), ("OH", 7), ("NC", 6), ("TN", 6), ("AZ", 5), ("IN", 5),
          ("MI", 5), ("PA", 5), ("IL", 4), ("MO", 4), ("AL", 3), ("NJ", 3), ("NY", 2), ("CO", 2)]
CITIES = {"TX": ["Houston", "Dallas", "San Antonio", "Austin"], "FL": ["Tampa", "Orlando", "Jacksonville", "Miami"],
          "GA": ["Atlanta", "Savannah", "Macon"], "CA": ["Fresno", "Sacramento", "San Diego"],
          "OH": ["Columbus", "Cleveland", "Dayton"], "NC": ["Charlotte", "Raleigh", "Durham"],
          "TN": ["Memphis", "Nashville", "Knoxville"], "AZ": ["Phoenix", "Tucson", "Mesa"],
          "IN": ["Indianapolis", "Fort Wayne"], "MI": ["Detroit", "Grand Rapids"], "PA": ["Philadelphia", "Pittsburgh"],
          "IL": ["Chicago", "Rockford"], "MO": ["St. Louis", "Kansas City"], "AL": ["Birmingham", "Mobile"],
          "NJ": ["Newark", "Camden"], "NY": ["Buffalo", "Rochester"], "CO": ["Denver", "Aurora"]}
STREETS = ["Oak", "Maple", "Cedar", "Pine", "Elm", "Walnut", "Lake", "Hill", "Park", "Main", "Sunset", "River"]
SUFFIX = ["St", "Ave", "Rd", "Dr", "Ln", "Blvd", "Ct"]
FIRST = ["James", "Maria", "Robert", "Linda", "Michael", "Priya", "David", "Susan", "Carlos", "Emily", "Daniel", "Aisha"]
LAST = ["Walker", "Hughes", "Patel", "Nguyen", "Garcia", "Brooks", "Ortiz", "Reed", "Coleman", "Foster", "Khan", "Morgan"]
ENTITY = ["Holdings LLC", "Investments LLC", "Properties LLC", "Capital Group LLC", "Ventures LLC"]

DQ_LABELS = {0: "Current", 1: "30 Days", 2: "60 Days", 3: "90 Days", 4: "120+ Days"}
DQ_OTS = {0: "Current", 1: "30-59", 2: "60-89", 3: "90+", 4: "90+"}


def wchoice(rng, pairs):
    return rng.choices([p[0] for p in pairs], weights=[p[1] for p in pairs])[0]


def clip(x, lo, hi):
    return max(lo, min(hi, x))


class Sink:
    """Buffers rows per table, then loads them with one COPY per table (or just counts them in dry-run)."""

    def __init__(self, conn):
        self.conn = conn
        self.counts = defaultdict(int)
        self.buf = defaultdict(list)

    def open(self, table, cols):
        pass

    def row(self, table, values):
        self.counts[table] += 1
        if self.conn:
            self.buf[table].append(values)

    def close(self):
        if not self.conn:
            return
        with self.conn.cursor() as cur:
            for table, rows in self.buf.items():
                cols = TABLE_COLS[table]
                with cur.copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as cp:
                    for r in rows:
                        cp.write_row(r)
        self.conn.commit()
        self.buf.clear()


TABLE_COLS = {
    "gold.date_index": ["date_index", "date_", "day_", "month_", "week_number", "weekday_name", "year_", "week_checkpoints",
                        "eom_flag", "eoy_flag", "mm_yyyy_wk_dd_dd_format", "us_holiday"],
    "bronze.holiday_calendar": ["holiday_date", "holiday_name"],
    "gold.originator": ["partner_id", "originator"],
    "gold.purchased_loan_latest": ["toorak_loan_id", "originator_loan_number", "loan_type", "loan_structure", "loan_stage",
                                   "loan_fund", "disbursement_date", "original_loan_amount", "original_maximum_loan_amount",
                                   "current_principal_balance", "updated_at"],
    "gold.snapshot_loan_latest": ["toorak_loan_id", "loan_type", "loan_structure", "loan_purpose", "loan_stage", "toorak_product",
                                  "originator", "partner_id", "origination_date", "original_loan_amount", "cut_off_date_loan_amount",
                                  "original_maximum_loan_amount", "cutoff_date_maximum_loan_amount", "original_as_is_ltv",
                                  "original_as_repaired_ltv", "original_interest_rate", "current_interest_rate", "toorak_yield",
                                  "toorakinterests_toorak_yield", "pricing", "updated_at"],
    "reporting.property_level_detail": ["toorak_loan_id", "loan_stage", "property_address", "city", "state", "zip_code",
                                        "property_type", "aggregate_property_type", "purchase_price",
                                        "original_as_is_appraisal_value", "original_as_repaired_appraised_value",
                                        "recent_property_valuation_date", "cost_basis", "expansion_scope", "category",
                                        "us_category", "updated_at"],
    "gold.guideline_loan_test": ["toorak_loan_id", "loan_stage", "riskscores_risk_bucket", "loaneconomics_monthly_qualifying_payment",
                                 "loaneconomics_months_of_qualifying_payment_in_reserves", "multifamilymixeduse_actual_debt_yield",
                                 "updated_at"],
    "gold.borrower_info_result": ["toorak_loan_id", "loan_stage", "partner_id", "original_credit_score_median", "experience"],
    "reporting.loan_level_bg": ["toorak_loan_id", "first_name", "last_name", "borrower_entity_name", "guarantor_name",
                                "borrower_experience", "guarantor_experience"],
    "gold.settlement_statement": ["toorak_loan_id", "maximum_principal_balance", "dry_credit_reserve_holdback"],
    "gold.purchased_loan": ["toorak_loan_id", "originator_loan_number", "servicer", "servicer_loan_number",
                            "unpaid_principal_balance", "data_date"],
    "gold.purchased_loan_status": ["toorak_loan_id", "loan_status", "original_loan_status", "is_end_status",
                                   "pending_remittence_flag", "liquidation_date", "data_date", "updated_at"],
    "gold.delinquency_status": ["toorak_loan_id", "servicer_loan_number", "next_payment_date", "as_of_date", "source_servicer",
                                "days_delinquent", "delinquency_status", "delinquency_status_mba", "delinquency_status_ots",
                                "data_date", "updated_at"],
    "gold.loan_summary": ["toorak_loan_id", "unpaid_principal_balance", "upb_actual_ending", "running_draw_amount",
                          "running_payoff_amount", "running_loss_amount", "data_date"],
    "gold.payoff": ["toorak_loan_id", "payoff_id", "principal_collected", "total_principal_collected", "interest_collected",
                    "gross_cash_to_toorak", "net_cash_to_toorak", "loss", "toorak_payoff_received_date",
                    "borrower_paid_off_date", "loan_payoff_date", "current_status", "data_date", "updated_at"],
}


def us_holidays(y):
    def nth(month, weekday, n):
        d = date(y, month, 1)
        d += timedelta(days=(weekday - d.weekday()) % 7 + 7 * (n - 1))
        return d
    last_mon_may = max(d for d in (date(y, 5, 31) - timedelta(days=i) for i in range(7)) if d.weekday() == 0)
    return {date(y, 1, 1): "New Year's Day", nth(1, 0, 3): "MLK Day", nth(2, 0, 3): "Presidents Day",
            last_mon_may: "Memorial Day", date(y, 7, 4): "Independence Day", nth(9, 0, 1): "Labor Day",
            nth(11, 3, 4): "Thanksgiving", date(y, 12, 25): "Christmas Day"}


def build_calendar(sink, d0, d1):
    hol = {}
    for y in range(d0.year, d1.year + 1):
        hol.update(us_holidays(y))
    for d, n in sorted(hol.items()):
        sink.row("bronze.holiday_calendar", (d, n))
    d, i = d0, 1
    while d <= d1:
        mon = d - timedelta(days=d.weekday())
        nxt = d + timedelta(days=1)
        sink.row("gold.date_index", (
            i, d, d.day, d.strftime("%B"), int(d.strftime("%V")), d.strftime("%A"), d.year, mon,
            nxt.month != d.month, d.month == 12 and d.day == 31,
            f"{d.month:02d}-{d.year} WK {mon:%d}-{mon + timedelta(days=6):%d}", d in hol))
        d += timedelta(days=1)
        i += 1


def simulate(args, sink):
    rng = random.Random(args.seed)
    end = args.end_date
    snap_dates = [end - timedelta(days=7 * k) for k in range(args.weeks - 1, -1, -1)]
    win_start = snap_dates[0]
    warm = 70  # weeks of pre-window history simulated
    sim_dates = [win_start - timedelta(days=7 * k) for k in range(warm, 0, -1)] + snap_dates
    sim_start = sim_dates[0]
    in_window = set(snap_dates)

    # originators
    pids = {}
    for i, (name, _) in enumerate(ORIGINATORS, 1):
        pids[name] = f"P{1000 + i}"
        sink.row("gold.originator", (pids[name], name))

    now = datetime(end.year, end.month, end.day, 12, 0)
    stats = {"aum": 0.0, "active": 0, "payoffs": 0, "loans": 0}
    last_upb = {}
    payoff_seq = 0

    for n in range(args.loans):
        # purchase week: book grows over time (more recent purchases more likely)
        u = rng.random() ** 0.8
        wk = min(len(sim_dates) - 1, int(u * len(sim_dates)))
        start_idx = wk
        disb = sim_dates[wk] - timedelta(days=rng.randint(0, 6))
        tid = f"T-{100000 + n}"
        oid = f"{rng.choice('ABCDEFGH')}{rng.randint(10000, 99999)}"
        originator = wchoice(rng, ORIGINATORS)
        servicer = wchoice(rng, SERVICERS)
        svc_no = f"{rng.randint(10**7, 10**8 - 1)}"
        is_bridge = rng.random() < 0.55
        ltype = "Bridge" if is_bridge else "DSCR"
        structure = rng.choice(["Fix and Flip", "Ground Up", "Rehab"]) if is_bridge else rng.choice(["Rental 30yr", "Rental IO"])
        purpose = rng.choice(["Purchase", "Refinance", "Cash-out Refinance"]) if not is_bridge else rng.choice(["Purchase", "Refinance"])
        orig = round(clip(math.exp(rng.gauss(math.log(340000 if is_bridge else 300000), 0.6)), 75000, 5_000_000), -3)
        max_amt = round(orig * rng.uniform(1.1, 1.7), -3) if is_bridge else orig
        rate = round(rng.uniform(0.090, 0.125) if is_bridge else rng.uniform(0.065, 0.085), 4)
        term_w = rng.choice([52, 78, 104]) if is_bridge else 1560
        as_is_ltv = round(rng.uniform(55, 80), 2)
        arltv = round(clip(as_is_ltv - rng.uniform(-5, 10), 50, 78), 2) if is_bridge else as_is_ltv
        multi = rng.random() < (0.12 if is_bridge else 0.25)
        agg_ptype = "Multiple Units" if multi else "1-4 Units"
        ptype = rng.choice(["2-4 Unit", "Multifamily 5+"]) if multi else rng.choice(["SFR", "Condo", "Townhome", "SFR", "SFR"])
        us_cat = f"Bridge ({'Multi' if multi else '1-4 Units'})" if is_bridge else "DSCR"
        state = wchoice(rng, STATES)
        city = rng.choice(CITIES[state])
        addr = f"{rng.randint(100, 9899)} {rng.choice(STREETS)} {rng.choice(SUFFIX)}"
        zipc = f"{rng.randint(10000, 99899)}"
        price = round(orig / (as_is_ltv / 100) * rng.uniform(0.85, 1.0), -3)
        fico = int(clip(rng.gauss(722, 48), 600, 820))
        exp_ = int(clip(rng.expovariate(1 / 7), 0, 60))
        pid = pids[originator]

        # --- static rows ---
        # ---- weekly simulation ----
        upb = orig if is_bridge else orig
        draw_budget = max_amt - orig
        total_draw = total_payoff = total_loss = 0.0
        dq = 0
        dq_clock = 0
        status = "Active"
        end_week = None
        liquidation = None
        rows = []  # (date, upb, status, dq, end_flag, pending)
        age = 0
        for i in range(start_idx, len(sim_dates)):
            d = sim_dates[i]
            age = i - start_idx
            if age > 0:
                # draws (bridge, first 30 weeks)
                if is_bridge and status == "Active" and age <= 30 and draw_budget - total_draw > 1 and rng.random() < 0.10:
                    amt = min(draw_budget - total_draw, round((max_amt - orig) / 6, -2))
                    upb += amt
                    total_draw += amt
                # amortisation (DSCR, 30yr, weekly approximation)
                if not is_bridge and status == "Active" and dq == 0:
                    r = rate / 12
                    pmt = orig * r / (1 - (1 + r) ** -360)
                    if age % 4 == 0:
                        upb = max(0.0, upb - (pmt - upb * r))
                # monthly delinquency roll
                if age % 4 == 0 and status == "Active":
                    base = 0.022 if is_bridge else 0.012
                    if age >= term_w and is_bridge:
                        base = 0.07  # past maturity
                    if dq == 0:
                        dq = 1 if rng.random() < base else 0
                    else:
                        cure = 0.50 if dq == 1 else 0.30 if dq == 2 else 0.18
                        r_ = rng.random()
                        dq = 0 if r_ < cure else min(4, dq + 1) if r_ < cure + 0.45 else dq
                    if dq == 4 and rng.random() < 0.30:
                        status = "Foreclosure"
                elif status == "Foreclosure" and rng.random() < 0.05:
                    status = "REO"
                elif status == "REO" and rng.random() < 0.06:
                    # sale at a loss
                    loss = upb * rng.uniform(0.05, 0.25)
                    total_loss += loss
                    total_payoff += upb - loss
                    liquidation = d
                    status = "Sold"
                    end_week = i
                    rows.append((d, 0.0, status, 0, True, True))
                    break
                # payoff
                if status == "Active" and age > 8 and (dq == 0 or rng.random() < 0.1):
                    if is_bridge:
                        h = 0.004 + 0.012 * max(0, age - 20) / 30
                        if age >= term_w:
                            h = 0.09
                        h = min(h, 0.12)
                    else:
                        h = 0.0012
                    if rng.random() < h:
                        loss = upb * rng.uniform(0.02, 0.15) if dq >= 3 else 0.0
                        total_loss += loss
                        pay = upb - loss
                        total_payoff += pay
                        payoff_seq += 1
                        stats["payoffs"] += 1
                        sink.row("gold.payoff", (
                            tid, f"PO-{payoff_seq}", round(pay, 2), round(pay, 2), round(upb * rate * rng.uniform(0.05, 0.4), 2),
                            round(pay + upb * rate * 0.2, 2), round(pay + upb * rate * 0.15, 2), round(loss, 2),
                            d, d - timedelta(days=rng.randint(0, 3)), d, "Paid Off", d, datetime(d.year, d.month, d.day, 6, 0)))
                        status = "Paid Off"
                        end_week = i
                        rows.append((d, 0.0, status, 0, True, True))
                        break
            rows.append((d, upb, status, dq, False, False))
        last_upb[tid] = rows[-1][1]

        # --- write weekly history within window ---
        draw_run = payoff_run = loss_run = 0.0
        last = rows[-1]
        for (d, u, st, dqv, endf, pend) in rows:
            if d not in in_window:
                continue
            sink.row("gold.purchased_loan", (tid, oid, servicer, svc_no, round(u, 2), d))
            sink.row("gold.purchased_loan_status", (tid, st, "Active", endf, pend, liquidation if st == "Sold" else None, d,
                                                      datetime(d.year, d.month, d.day, 7, 0)))
            dqv_ = 0 if endf else dqv
            sink.row("gold.delinquency_status", (
                tid, svc_no, d + timedelta(days=30) if dqv_ == 0 else d - timedelta(days=30 * dqv_),
                d, servicer, 0 if dqv_ == 0 else 30 * dqv_ + rng.randint(0, 14), DQ_LABELS[dqv_], DQ_LABELS[dqv_], DQ_OTS[dqv_],
                d, datetime(d.year, d.month, d.day, 7, 0)))
            sink.row("gold.loan_summary", (tid, round(u, 2), round(u, 2), round(total_draw, 2),
                                          round(total_payoff if endf else 0, 2), round(total_loss if endf else 0, 2), d))

        # --- static tables ---
        final_status = last[2]
        cpb = last[1]
        sink.row("gold.purchased_loan_latest", (
            tid, oid, ltype, structure, "Purchased", rng.choice(["Fund I", "Fund II", "Warehouse A"]), disb, orig, max_amt,
            round(cpb, 2), now))
        pricing = round(rng.uniform(0.985, 1.025), 4)
        toorak_yield = round(rate - rng.uniform(0.004, 0.012), 4)
        sink.row("gold.snapshot_loan_latest", (
            tid, ltype, structure, purpose, "Purchased", f"{ltype} {structure}", originator, pid, disb - timedelta(days=rng.randint(7, 40)),
            orig, orig, max_amt, max_amt, as_is_ltv, arltv, rate, rate, toorak_yield, toorak_yield, pricing, now))
        sink.row("reporting.property_level_detail", (
            tid, "Purchased", addr, city, state, zipc, ptype, agg_ptype, price,
            round(price * rng.uniform(0.95, 1.05), -3), round(price * rng.uniform(1.15, 1.5), -3) if is_bridge else None,
            disb - timedelta(days=rng.randint(10, 120)), round(price + (max_amt - orig) * 0.7, -3) if is_bridge else price,
            rng.choice(["Cosmetic", "Moderate", "Heavy"]) if is_bridge else None, "Bridge" if is_bridge else "DSCR", us_cat, now))
        bucket = "Low" if fico >= 740 and as_is_ltv < 70 else "High" if fico < 680 or as_is_ltv > 76 else "Medium"
        sink.row("gold.guideline_loan_test", (tid, "Purchased", bucket, round(orig * rate / 12, 2), round(rng.uniform(2, 12), 1),
                                              round(rng.uniform(0.06, 0.14), 4) if multi else None, now))
        sink.row("gold.borrower_info_result", (tid, "Purchased", pid, fico, exp_))
        fn, ln = rng.choice(FIRST), rng.choice(LAST)
        sink.row("reporting.loan_level_bg", (tid, fn, ln, f"{ln} {rng.choice(ENTITY)}", f"{fn} {ln}", exp_, exp_ + rng.randint(0, 5)))
        sink.row("gold.settlement_statement", (tid, max_amt, round(orig * rng.uniform(0, 0.05), 2) if is_bridge else 0))

        stats["loans"] += 1
        if final_status in ("Active", "Foreclosure", "REO"):
            stats["aum"] += cpb
            stats["active"] += 1
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", help="Postgres URL of an owner/superuser (omit with --dry-run)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--loans", type=int, default=5000)
    ap.add_argument("--weeks", type=int, default=52, help="weekly snapshots to write")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--end-date", type=lambda s: date.fromisoformat(s), default=date(2026, 12, 18),
                    help="last snapshot date (a Friday)")
    args = ap.parse_args()
    if not args.dry_run and not args.dsn:
        ap.error("give --dsn or --dry-run")

    conn = None
    if not args.dry_run:
        import psycopg
        conn = psycopg.connect(args.dsn)
        conn.execute(DDL.read_text(encoding="utf-8"))
        conn.commit()
    sink = Sink(conn)
    for t, cols in TABLE_COLS.items():
        sink.open(t, cols)

    build_calendar(sink, date(2023, 1, 1), args.end_date.replace(month=12, day=31))
    stats = simulate(args, sink)
    sink.close()

    if conn:
        # read-only app user: whole tables, except columns/tables with personal data
        conn.execute("""
            DO $$ BEGIN
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tookie_ro') THEN
                GRANT USAGE ON SCHEMA gold, reporting, bronze TO tookie_ro;
                GRANT SELECT ON ALL TABLES IN SCHEMA gold, reporting, bronze TO tookie_ro;
                REVOKE SELECT ON reporting.loan_level_bg FROM tookie_ro;
                REVOKE SELECT ON gold.borrower_info_result FROM tookie_ro;
                GRANT SELECT (toorak_loan_id, loan_stage, partner_id, experience) ON gold.borrower_info_result TO tookie_ro;
              END IF;
            END $$;""")
        conn.commit()
        conn.autocommit = True
        conn.execute("ANALYZE")
        conn.close()

    print("rows per table:")
    for t in TABLE_COLS:
        print(f"  {t:36s} {sink.counts[t]:>9,}")
    print(f"\nloans: {stats['loans']:,}   active-ish at {args.end_date}: {stats['active']:,}   payoffs: {stats['payoffs']:,}")
    print(f"expected AUM at {args.end_date} (independent total of last-snapshot UPB): {stats['aum']:,.0f}")


if __name__ == "__main__":
    main()
