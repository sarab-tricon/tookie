# Observability: seeing every LLM call end to end

A small site that shows the full life of each chat request: the question, every model call (exactly what was sent and
what came back, tokens, time, rate-limit waits), which tool ran, the SQL and its parameters, knowledge-base lookups,
the engine chosen (and the hybrid fallback), and the reply the user got.

## Turn it on
1. Create the table (once). It lives in its own `observability` schema with its own login, so it never touches the loan
   tables and the read-only `tookie_ro` user cannot see it:
   ```powershell
   docker cp backend/db/observability.sql tookie-pg:/observability.sql
   docker exec tookie-pg psql -U postgres -d tookie_test -v ON_ERROR_STOP=1 -f /observability.sql
   ```
   (Git Bash rewrites `/observability.sql`; set `MSYS_NO_PATHCONV=1` or use PowerShell.) Change the `tookie_obs` password in
   the script for anything that is not a throwaway local database.
2. In `backend/.env`:
   ```
   OBSERVABILITY=1
   OBS_DATABASE_URL=postgres://tookie_obs:change-me-locally@localhost:5432/tookie_test
   ```
   Without `OBS_DATABASE_URL` traces are kept in memory only (the last 200, lost on restart).
3. Restart the back end and open <http://localhost:4400/observability>.

## What you see
- **Top:** requests, errors, median and p95 time, model calls, tokens, requests per engine.
- **List:** newest first; filter by question text, engine, status, or slow requests.
- **Detail:** a timeline of the whole request. Click a step: a model call shows the messages sent and the model's reply,
  a SQL step shows the statement and parameters, a tool step shows its arguments and result. The reply sent to the user is at
  the bottom.
- Chat replies also carry `meta.trace_id` when tracing is on, so a reply can be matched to its trace
  (`/observability#<trace_id>` opens it).

## Settings
| variable | meaning |
|---|---|
| `OBSERVABILITY=1` | turns tracing and the site on (off = zero overhead, endpoints answer 404) |
| `OBS_DATABASE_URL` | where to save traces (the `tookie_obs` login); unset = memory only |
| `OBS_RETENTION_DAYS` | traces older than this are deleted when the back end starts saving (default 14) |
| `OBS_ALLOW_REMOTE=1` | allow viewing from other machines (default: this machine only) |

## Safety
- Traces contain **prompts and query results**, i.e. loan data. Fine with the current test data; do not turn this on against
  real data without deciding who may see it and for how long it is kept.
- The site is local-only by default: the `Host` header must be localhost, and a request carrying an `Origin` from another
  site is refused. This matters because the rest of the API currently allows any origin (CORS `*`) for the demo.
- Keys and request headers are never recorded; long values are cut, and secret-looking field names are masked.
- Saving happens on a background thread. If the database is down or slow the chat is unaffected (the site shows the
  database error and falls back to what is in memory).

## How it works (for developers)
`backend/observability/trace.py` keeps a tree of spans for the current request (a context variable, so no function
signatures changed). Code adds a step with `with span("tool", "query_loans", input=args) as sp: ... sp.set(output=...)`.
With no active trace (tests, the eval harness) `span()` does nothing. Hook points: `llm_client.complete` (model calls),
the router (navigation, knowledge base), the three engines and their tool calls, the sqlgen attempts, and the two SQL
runners. `store.py` keeps recent traces in memory and writes to `observability.llm_traces` (one row per request, spans as
JSON). `api.py` serves `/observability` and `/api/observability/{stats,traces,traces/<id>}`.
