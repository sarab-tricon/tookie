# Tookie back end

Python 3 and FastAPI. It takes a chat message, decides whether it is a data question or a navigation question, answers it,
and returns the reply as `blocks` (the format shared with the frontend, see [`contracts/chat-api.md`](../contracts/chat-api.md)).

## How a message is handled

```
POST /api/chat
  -> orchestrator/router.py     the model picks a tool
       ask_data   -> a data engine (builder | sqlgen | hybrid), chosen by the request's "engine"
       find_field -> navigation lookup -> a "navigate" block (always ask-first)
  -> orchestrator/session.py    remembers the chat (and the filters last used) per session_id
  -> {"blocks": [...], "session_id": "...", "meta": {...}}
```

Data engines (all in `data/`, all read-only, all limited to what `data/semantic/model.yaml` lists):

| engine | how it answers | when to use it |
|---|---|---|
| `builder` (default) | the model calls `query_loans`, `count_loans` or `aggregate_loans`; the model never writes SQL | predictable, safest |
| `sqlgen` | the model writes one SELECT; it is parsed, allow-listed, rewritten (soft-delete filter, row cap) and run read-only | questions the typed tools cannot express (e.g. per year) |
| `hybrid` | builder first; sqlgen only if the builder returns no table | best coverage, `meta.route` says which answered |

## Folder map

```
backend/
  main.py                     FastAPI app: GET /health, POST /api/chat (alias /chat)
  contracts/                  shared request models
  orchestrator/
    llm_client.py             the one Groq client: 429 retry, token counts
    router.py                 tools offered to the model: ask_data, find_field
    session.py                in-memory chat memory (20 messages, 2 h, 500 sessions)
  data/
    engine.py                 DataEngine interface, get_engine(name)
    builder_engine.py  sql_engine.py  hybrid_engine.py
    semantic/model.yaml       the semantic layer (see below)
  tools/
    loans/query.py            query_loans, count_loans, aggregate_loans (parameterized SQL, no model-written SQL)
    sqlgen/                   validator, generator, read-only runner for the sqlgen engine
    navigation/               find_field + page_map.json (navigation owner)
    navigation_tool.py        wraps find_field for the model, builds the navigate block
  eval/                       engine comparison harness
  samples/sample_replies.json canned replies for fake mode
  db/test-db.sql              older hand-written test schema and data
  tests/                      pytest (plus tools/navigation/test_*.py)
```

## Set up and run

From the repo root:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt
copy backend\.env.example backend\.env       # fill in GROQ_API_KEY (never commit it)
uvicorn backend.main:app --port 4400 --reload
```

Port 4400 is what the frontend calls. With no `GROQ_API_KEY` the server runs in **fake mode** and answers from
`samples/sample_replies.json`, so the UI can be built without a key.

### Database

Postgres 16 in Docker (container `tookie-pg`, database `tookie_test`). Steps, commands and troubleshooting:
[`docs/database.md`](../docs/database.md). The app connects as `tookie_ro`, a read-only user with column-level grants, through
`DATABASE_URL` in `backend/.env`.

## The semantic layer

`data/semantic/model.yaml` says what the data is: tables, columns, types, meanings, example values, joins, named metrics, wording
hints ("Texas" means state `TX`) and which amounts may be summed. It is also the allow-list, so one file drives the builder's
tools, the sqlgen validator and the sqlgen prompt.

- A column that is not in the file does not exist for the model. Contact details, credit score and JSONB fields are left out on
  purpose. Do not add them.
- To teach the model something (a synonym, an example value, a meaning), edit the YAML, not Python.
- It was checked against the real schema in `tookie-pg`: every listed column exists with a matching type.

## Tests

```
python -m pytest                                  # everything; 13 tests need DATABASE_URL
```

Without `DATABASE_URL` those 13 fail at connection time (one more test skips). Tests never call the model; it is scripted.

## Comparing the engines

```
python -m backend.eval.run_eval --check-gold                                  # database only: do all gold queries run?
python -m backend.eval.run_eval --engines builder,sqlgen,hybrid --cache       # needs the Groq key
python -m backend.eval.run_eval --engines hybrid --category aggregate --cache # a smaller run
```

`eval/questions.yaml` holds 35 questions in 7 categories; each has gold SQL that is run against the database at eval time.
An engine passes a question when its table has the same rows as the gold result (row and column order ignored). The report
(`eval/reports/<date>.md`) shows passes by engine and category, average time and average tokens.

**Warning:** the runner loads `backend/.env` like the app does, so it uses the real Groq key and spends quota (the free tier
returns 429s, which the client waits out). `--cache` stores replies in `eval/.cache.json` so re-runs are free; delete it to
refresh. `--check-gold` is the only mode that never calls the model.

## Navigation notes (owner: navigation teammate)

- `tools/navigation/find_field.py` and `page_map.json` do the lookup. `navigation_tool.py` only wraps it for the model (tool
  definition and the `navigate` block); change the block there if its shape needs to grow.
- A `navigate` block carries `page`, `tab`, `field`, `meaning`, `link`, `doc_link`, `tab_selector`, `field_selector`. It is always
  ask-first: the UI asks the user before going anywhere.
- Planned: two modes, a step-by-step guide to the field or an instant redirect.
- Link resolution: when `loan_id` is provided, `navigation_tool.py` looks up `loan_type` and `loan_status` in the DB and normalizes them (`DSCR` -> `InvestorDSCR`, otherwise `BridgeLoan`; `Funded` -> `POST`, otherwise `PRE`) to fill `{loan_type}` and `{loan_stage}`. Without a matching `loan_id`, placeholders stay in `missing_params` for the UI to prompt.
- Try it without the model: `python -c "from backend.tools.navigation import find_field; print(find_field('General Waiver Request'))"`

## Knowledge base

`backend/knowledge/` is a plain function, no server: `from backend.knowledge import search_docs`. Docs in `knowledge/docs/*.md` (front matter: doc, url, last_updated) are split by `##` section; keyword (BM25) search picks sections, then an answer is built from them only. Returns `{answered, answer, sources: [{docName, section, lastUpdated, url}]}`; if nothing matches, `answered` is false and nothing is guessed.

- Answer model: set `OLLAMA_MODEL` (and optionally `OLLAMA_URL`) to answer with a local Ollama model, so no data leaves the machine; else `GROQ_API_KEY`; with neither it quotes the best section (extractive).
- Test questions (known and unknown) are in `knowledge/questions.json`. Run `python -m backend.knowledge`, or `python -m backend.knowledge "your question"`.
- The router exposes it as the `ask_knowledge_base` tool (`tools/knowledge_tool.py`).

## Known gaps

- No actions yet.
- The knowledge base answers from 5 Confluence pages (Merchants Platform space) plus two rules docs (DSCR Core `v-09-26-Core`, Bridge `v-05-26`, written from `tc-rules-knowledge-base`), all in `backend/knowledge/docs/`; refresh by hand when the pages or rules change. A question that names no product (Bridge or DSCR) is answered once per product.
- The frontend does not send `session_id` yet, so the server's chat memory is unused until it does.
- Each data question costs one extra small model call (routing), which matters on Groq's free tier.
- There is no portal-API engine; `builder` is the API-style stand-in.
- No real engine comparison has been run yet.
