"""Read-only endpoints and the page for the observability site.

Off unless OBSERVABILITY=1 (then 404). Traces hold prompts and query results, so by default they are served only
to a browser that opened the page on localhost itself:
  - the Host header must be localhost / 127.0.0.1 / ::1 (blocks DNS-rebinding and LAN access),
  - a request that carries an Origin from another site is refused, even though the rest of the API allows any origin
    (CORS) for the demo. Set OBS_ALLOW_REMOTE=1 to switch both checks off (e.g. to share it on a trusted network).
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from . import store, trace

UI = Path(__file__).parent / "ui" / "index.html"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

router = APIRouter()


def _guard(request: Request) -> None:
    if not trace.enabled():
        raise HTTPException(status_code=404)
    if os.environ.get("OBS_ALLOW_REMOTE") == "1":
        return
    host = request.headers.get("host", "")
    if (urlsplit("//" + host).hostname or "") not in LOCAL_HOSTS:
        raise HTTPException(status_code=403, detail="The observability site is local-only.")
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).netloc != host:
        raise HTTPException(status_code=403, detail="The observability site is local-only.")


@router.get("/observability", include_in_schema=False)
def page(request: Request) -> FileResponse:
    _guard(request)
    return FileResponse(UI, media_type="text/html", headers={"Cache-Control": "no-store"})


@router.get("/api/observability/traces", include_in_schema=False)
def traces(request: Request, limit: int = 50, engine: str | None = None, status: str | None = None,
           min_ms: int | None = None, q: str | None = None) -> dict:
    _guard(request)
    s = store.get_store()
    return {"traces": s.list(limit, engine, status, min_ms, q), "db_error": s.last_db_error}


@router.get("/api/observability/traces/{trace_id}", include_in_schema=False)
def one_trace(trace_id: str, request: Request) -> dict:
    _guard(request)
    t = store.get_store().get(trace_id)
    if t is None:
        raise HTTPException(status_code=404)
    return t


@router.get("/api/observability/stats", include_in_schema=False)
def stats(request: Request, hours: int = 24) -> dict:
    _guard(request)
    s = store.get_store()
    return {**s.stats(hours), "db_error": s.last_db_error, "db_configured": bool(s.db_url())}
