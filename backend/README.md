# Tookie back end (Python, FastAPI)

```
backend/
  main.py                     FastAPI app: /health, POST /api/chat
  contracts/                  shared request models (ChatRequest)
  orchestrator/               llm_client.py (Groq client, 429 retry), session.py (server-side chat memory),
                              router.py (model picks ask_data -> data engine, or find_field)
  data/                       DataEngine interface (engine.py); builder_engine.py (query_loans/count_loans loop),
                              sql_engine.py (sqlgen), hybrid_engine.py (builder, then sqlgen); chosen by the request's "engine"
  eval/                       engine comparison: questions.yaml + gold SQL, run_eval.py, reports/ (see the run_eval.py header)
  data/semantic/model.yaml    semantic layer: tables, columns, meanings, joins, metrics, synonyms (= the allow-list)
  tools/
    loans/query.py            query_loans (list rows), count_loans (counts, optional group_by) and aggregate_loans (sum/avg/min/max): read-only,
                              allow-listed, parameterized (no model-written SQL)
    navigation/               find_field: page/tab/field lookup (page_map.json)
    sqlgen/                   model-written SQL: validator, generator, read-only runner
    navigation_tool.py        model-facing wrapper for find_field -> "navigate" block
  samples/sample_replies.json canned replies for fake mode
  db/test-db.sql              test schema + made-up data (read-only user tookie_ro)
  tests/ + tools/navigation/test_*.py
```

## Setup (from the repo root)
```
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt
copy backend\.env.example backend\.env      # then fill in GROQ_API_KEY
```

## Run
```
uvicorn backend.main:app --port 4400 --reload
```
Port 4400 is what the frontend calls. Without `GROQ_API_KEY` it runs in fake mode (sample replies).

## Test database (Docker)
Full steps, commands and troubleshooting: [`docs/database.md`](../docs/database.md).
Short version: start Postgres in Docker, load `backend/db/test-db.sql`, set `DATABASE_URL` in `backend/.env`.

## Tests
```
python -m pytest
```
The 7 database tests are skipped unless `DATABASE_URL` is set.

## Reply format
The request and the `blocks` response are defined in [`contracts/chat-api.md`](../contracts/chat-api.md),
shared with the frontend. Change it there, in the back end and in the frontend together.

## For navigation work
- `tools/navigation/find_field.py` and `page_map.json` do the lookup. `tools/navigation_tool.py` only wraps it for the model
  (tool definition + the `navigate` reply block); change the block there if the shape needs to grow.
- Today a `navigate` block carries `page`, `tab`, `field`, `meaning`, `link`, `doc_link`, `tab_selector`, `field_selector`.
  It is always ask-first: the UI asks the user before going anywhere.
- Planned: offer both modes, a step-by-step guide to the field (live navigation) or an instant redirect straight to it.
- Known gap: `link` can still contain `{loan_type}` / `{loan_stage}` placeholders; only `{loan_id}` is filled when the user names a loan.
- Try it without the model: `python -c "from backend.tools.navigation import find_field; print(find_field('General Waiver Request'))"`

## Known gaps
- No knowledge base or actions yet.
- The model has no per-field descriptions yet (e.g. it may search state "Texas" instead of "TX"), and Groq's free tier can return 429s.
