# Mock data warehouse (for report questions)

Tookie's loan database has three tables. The real Toorak warehouse has the data that reports are built from
(AUM, delinquency, payoffs, weekly trends). This is a **synthetic slice of that warehouse** in the same Postgres
database, so we can ask report-style questions ("AUM by servicer", "payoff volume by month") and check the answers.

All data is made up. Same `--seed`, same data.

## What you get
Three new schemas next to `public` (your `loan`, `loan_property`, `loan_user` tables are not touched):

| Schema | Tables |
|---|---|
| `gold` | `purchased_loan_latest`, `snapshot_loan_latest`, `guideline_loan_test`, `borrower_info_result`, `settlement_statement`, `originator`, `payoff`, `date_index`, and **weekly history**: `purchased_loan`, `purchased_loan_status`, `delinquency_status`, `loan_summary`; views `purchased_loan_status_latest`, `delinquency_status_latest` |
| `reporting` | `property_level_detail`, `loan_level_bg` (borrower names, kept away from the app user) |
| `bronze` | `holiday_calendar` |

Column names follow the real warehouse, so report SQL ports with little change. Only the columns the first reports
need are included (Daily Highlight: AUM, DQ, payoffs, WAC; Purchased Loan Weekly; part of PST).

Default size: 5,000 loans, 52 weekly snapshots (about 158k rows in each weekly table), 1,194 payoffs.
Loan ids look like `T-100000`. They are **not** the ids in `public.loan` (`L-1001`); the two sets do not join.

## Run it
You need the Postgres container from [`database.md`](database.md) running, with `backend/db/test-db.sql` already loaded
(that creates the read-only user `tookie_ro`). From the repo root, in your Python environment (needs `psycopg`, in `backend/requirements.txt`):

```powershell
# 1. Try it without a database: simulates and prints row counts + the expected AUM
python -m backend.db.seed_mock_warehouse --dry-run

# 2. Load it (use the superuser, not tookie_ro: the script drops and recreates the three schemas)
python -m backend.db.seed_mock_warehouse --dsn postgres://postgres:postgres@localhost:5432/tookie_test
```

Options: `--loans 5000`, `--weeks 52`, `--seed 42`, `--end-date 2026-12-18` (the last snapshot; a Friday).
Re-running replaces the three schemas completely. It never touches `public` or the observability schema.

The script ends by granting `SELECT` to `tookie_ro` on the new schemas, except the personal-data table
(`reporting.loan_level_bg`) and the credit-score column of `gold.borrower_info_result`.

## Check it worked
The script prints an **expected AUM**, computed separately from SQL. The same figure from the database should match
(to within rounding) for the default seed, 1,534,252,174:

```powershell
docker exec tookie-pg psql -U postgres -d tookie_test -c "SELECT SUM(p.unpaid_principal_balance) FROM gold.purchased_loan p JOIN gold.purchased_loan_status_latest s USING (toorak_loan_id) WHERE p.data_date = (SELECT MAX(data_date) FROM gold.purchased_loan) AND NOT (s.is_end_status AND s.pending_remittence_flag = false)"
```

Other reference numbers (default seed): 3,765 active loans; statuses Active 3,700 / Paid Off 930 / Foreclosure 42 /
REO 23 / Sold 38; delinquency (all loans) Current 4,527, 30 Days 63, 60 Days 37, 90 Days 21, 120+ Days 85.

## How the data is made
Loans are bought over time and simulated week by week: bridge loans draw and then pay off (faster near maturity),
DSCR loans amortize, delinquency rolls month to month (with cures), bad loans go to foreclosure, then REO, then are sold
at a loss, and some payoffs carry a loss. About 70 weeks before the 52-week window are simulated too, so the book is
already mature at the start (AUM does not ramp from zero). Originators, servicers and states are skewed, loan sizes are log-normal.
The simulation lives in `backend/db/seed_mock_warehouse.py`; the tables in `backend/db/mock-warehouse-ddl.sql`.

## How Tookie uses it
- The tables are listed in `report_tables` in `backend/data/semantic/model.yaml` (columns, meanings, business metrics
  such as `aum`, wording like "DQ" or "PIF"). A column that is not listed does not exist for the model.
- **Only the `sqlgen` engine reads them.** The builder engine does not see them. In the chat, set `engine` to `sqlgen`
  for report questions (the default `hybrid` tries the builder first).
- sqlgen accepts a warehouse table only when it is schema-qualified (`gold.payoff`) and listed. Everything else is
  refused: other schemas, `information_schema`, `SELECT *`, blocked columns, anything but a single SELECT.
- Test questions with reference answers: `backend/eval/report_questions.yaml`.

## Known limits
- Not included yet: `pst_historical`, comments/notes, `paystring`, the UK and Breezeway tables, so PST and UK reports cannot be answered yet.
- "Delinquent" is ambiguous: Active loans only gives 141 loans 30+ days past due; adding Foreclosure and REO gives 206. To confirm with the business.
- The 120+ day bucket is larger than the 90-day one (stuck loans); a tuning choice in the simulation.
