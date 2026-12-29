# Chat API contract

The one format the back end sends and the frontend renders. If you change it, change this file, the back end and the
frontend in the same pull request.

## Request
`POST /api/chat` (back end: `backend/main.py`, port 4400)

```json
{
  "messages": [
    { "role": "user", "text": "Show loans above 500k" },
    { "role": "assistant", "text": "Found 3 loans." },
    { "role": "user", "text": "Only Servicer A" }
  ],
  "role": "employee"
}
```
Optional `session_id`: copy it from the previous reply and the server remembers the chat (including which filters the last answer used), so follow-ups like "now only Florida" work. With a known `session_id` the server's memory is used and `messages` earlier than the last item are ignored. Without one, `messages` is used as before and a new `session_id` is returned.

Optional `engine`: `"builder"` (default), `"sqlgen"` (model-written SQL, see `docs/sqlgen-test.md`) or `"hybrid"` (builder first, sqlgen when the builder has no table; `meta.route` says which answered). An unknown engine is a 400.
Engines live in `backend/data/` (interface: `engine.py`). Every reply from a model-backed engine carries `meta`, e.g. `{"engine": "sqlgen", "sql": "...", "attempts": 1}`; the frontend ignores it for now. A `sqlgen` reply also keeps the older top-level `engine` and `sql` fields.

`messages` is the chat so far, newest last. The last item is the question being asked. (`{"message": "..."}` also works
for a single question.)

## Response
Model-backed replies also carry `session_id` and `meta` (see above). Fake mode returns neither.
```json
{ "blocks": [ { "type": "text", "text": "..." }, { "type": "table", "columns": [], "rows": [] } ] }
```
`blocks` is an ordered list. The frontend renders each block as a card. A `text` block placed directly before a `table`
or `navigate` block is shown as that card's caption.

| type | fields | notes |
|---|---|---|
| `text` | `text`, optional `sources: [{ docName, section, lastUpdated }]` | `sources` is for knowledge-base answers (shown as source badges) |
| `table` | `columns: string[]`, `rows: any[][]` | loan data; at most 200 rows |
| `navigate` | `page`, `tab`, `field`, `meaning`, `link`; optional `doc_link`, `tab_selector`, `field_selector` | always ask-first: the UI asks before going anywhere |
| `error` | `text`, optional `errorType: "not_found" \| "api_error"` | |

## Errors
Non-2xx responses use the same shape, plus a top-level `message`:
```json
{ "message": "The assistant is unavailable right now.", "blocks": [ { "type": "error", "text": "The assistant is unavailable right now." } ] }
```

## Streaming (`POST /api/chat/stream`)
Accepts the same request body as `POST /api/chat` and returns `text/event-stream` (SSE) events:
- `event: status` — `{"message": "Querying loan data…"}` (live progress updates)
- `event: done` — standard reply payload (`{"blocks": [...], "session_id": "...", "meta": {...}}`)
- `event: error` — `{"message": "...", "blocks": [{"type": "error", "text": "..."}]}`

## Feedback (`POST /api/feedback`)
Records user feedback for a reply trace:
```json
{ "trace_id": "...", "rating": "up", "comment": "optional", "session_id": "optional" }
```
`rating` is `"up"` or `"down"`. Returns `{"ok": true}`.
