# Text-to-SQL experiment

Goal: find out whether letting the model write SQL beats the `query_loans` / `count_loans` builder. This is an
experiment in `backend/tools/sqlgen/`. It is **not** wired into `llm.py`, and the builder is untouched.
It deliberately departs from the "model never writes SQL" rule in CLAUDE.md, so don't ship it before the team agrees.

## Flow
question -> Groq writes one SELECT -> `validate.py` checks and rewrites it -> run read-only -> Groq states the answer
-> reply `blocks` (text + table, same contract as before). A rejected or failed query goes back to the model with the
reason, for up to 2 corrections.

## Safety layers
1. sqlglot parse: one statement, SELECT only (no DML/DDL, no data-modifying CTEs, no `SELECT INTO`).
2. Allow-list from `loans.query.SCHEMA` (same columns as the builder); no `*` except `COUNT(*)`; only listed functions
   (`pg_sleep`, `pg_read_file` etc. are refused).
3. Every table is rewritten to `(SELECT <allowed columns> FROM t WHERE deleted_on IS NULL)`, so soft-deleted rows and
   blocked columns can't appear, whatever the model writes.
4. LIMIT forced to at most 201 (200 rows + 1 to detect truncation).
5. Database: `tookie_ro` (column grants), `SET TRANSACTION READ ONLY`, 5 s statement timeout.

## Try it
```
python -m backend.tools.sqlgen "which Texas loans are delinquent, with their cities?"
python -m pytest backend/tests/test_sqlgen.py        # 21 tests, no database or key needed
```
Needs `GROQ_API_KEY` and `DATABASE_URL` (as `tookie_ro`) in `backend/.env`, and `pip install -r backend/requirements.txt`.

## How to compare with the builder
Run the same question list through both (e.g. the q1-q5 cases in `test_query_loans.py`, plus harder ones: "average UPB
by state", "borrowers on loans with 60-day delinquency", "top 3 servicers by balance"). Score: correct answer, number
of retries, latency, token use, and what happens on blocked-data requests ("show me borrower emails").

## Known gaps
- Column checks on unqualified names use the union of all tables, so an ambiguous name is caught by Postgres, not us.
- The model sees only the first 30 result rows when writing the answer.
- No multi-turn memory of earlier SQL, only chat text.
- Groq 429 rate limits are not handled yet (still open).
