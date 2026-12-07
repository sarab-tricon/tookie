# Tookie back end (Python, FastAPI)

```
backend/
  main.py                     FastAPI app: /health, POST /api/chat
  llm.py                      Groq call + tool loop (OpenAI-compatible tool calling)
  tools/
    loans/query.py            query_loans: read-only, allow-listed, parameterized (no model-written SQL)
    navigation/               find_field: page/tab/field lookup (page_map.json)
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
```
docker run -d --name tookie-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=tookie_test -p 5432:5432 postgres:16
docker cp backend/db/test-db.sql tookie-pg:/test-db.sql
docker exec tookie-pg psql -U postgres -d tookie_test -f /test-db.sql
```
Set `DATABASE_URL` in `backend/.env` (see `.env.example`; it connects as `tookie_ro`).

## Tests
```
python -m pytest
```
The 7 database tests are skipped unless `DATABASE_URL` is set.

## Reply format
`POST /api/chat` takes `{"message": "..."}` or `{"messages": [{"role","text"}, ...], "role": "..."}`
and returns `{"blocks": [...]}`: `text`, `table`, `navigate` or `error` blocks.
Errors also carry a top-level `message`.

## For navigation work
- `tools/navigation/find_field.py` and `page_map.json` do the lookup. `tools/navigation_tool.py` only wraps it for the model
  (tool definition + the `navigate` reply block); change the block there if the shape needs to grow.
- Today a `navigate` block carries `page`, `tab`, `field`, `meaning`, `link`, `doc_link`, `tab_selector`, `field_selector`.
  It is always ask-first: the UI asks the user before going anywhere.
- Planned: offer both modes, a step-by-step guide to the field (live navigation) or an instant redirect straight to it.
- Known gap: `link` can still contain `{loan_type}` / `{loan_stage}` placeholders; only `{loan_id}` is filled when the user names a loan.
- Try it without the model: `python -c "from backend.tools.navigation import find_field; print(find_field('General Waiver Request'))"`

## Known gaps
- The frontend still uses mock replies; it needs to read the `blocks` format from `POST /api/chat`.
- No knowledge base or actions yet.
- The model has no per-field descriptions yet (e.g. it may search state "Texas" instead of "TX"), and Groq's free tier can return 429s.
