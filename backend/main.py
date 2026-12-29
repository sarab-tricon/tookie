"""Tookie back end (FastAPI).

With GROQ_API_KEY set, /api/chat runs the orchestrator (Groq): ask_data -> the selected data engine, or find_field.
Without it the server runs in fake mode and answers from samples/sample_replies.json.

Run from the repo root:  uvicorn backend.main:app --port 4400 --reload
"""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

HERE = Path(__file__).parent
load_dotenv(HERE / ".env")  # before importing modules that read the environment

from backend import observability, orchestrator  # noqa: E402
from backend.contracts import ChatRequest, FeedbackRequest  # noqa: E402
from backend.data import UnknownEngine, get_engine  # noqa: E402
from backend.observability.api import router as observability_router  # noqa: E402
from backend.orchestrator.session import note_from_meta  # noqa: E402

log = logging.getLogger("tookie")

SAMPLES = json.loads((HERE / "samples" / "sample_replies.json").read_text(encoding="utf-8"))["samples"]

@asynccontextmanager
async def lifespan(_: FastAPI):
    log.warning("Tookie back end (%s mode)", "Groq" if orchestrator.enabled() else "fake")
    yield


app = FastAPI(title="Tookie back end", lifespan=lifespan)
app.include_router(observability_router)  # /observability and /api/observability/* (off unless OBSERVABILITY=1)

# CORS: ALLOW ALL ORIGINS for now (demo: the extension calls from the portal's origin). Tighten before real use by
# setting CORS_ORIGINS to a comma-separated list, e.g. https://qa.toorakcapital.info,http://localhost:4410
# No cookies or credentials are used, so "*" is only as open as the API itself.
_origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def _allow_private_network(request: Request, call_next):
    """Chrome asks permission when a public https page (the portal) calls localhost; answer yes on the preflight."""
    response = await call_next(request)
    if request.method == "OPTIONS" and request.headers.get("access-control-request-private-network") == "true":
        response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response


def _error(status: int, text: str) -> JSONResponse:
    # "message" is for the frontend's error handling; "blocks" is the standard reply format.
    return JSONResponse(status_code=status, content={"message": text, "blocks": [{"type": "error", "text": text}]})


@app.exception_handler(RequestValidationError)
async def _bad_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    return _error(400, "Request was not valid.")


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return _error(exc.status_code, "Not found." if exc.status_code == 404 else str(exc.detail))


@app.exception_handler(Exception)
async def _server_error(request: Request, exc: Exception) -> JSONResponse:
    log.error("Unhandled error", exc_info=exc)
    return _error(500, "Something went wrong.")


def _pick_sample(message: str) -> dict[str, Any] | None:
    """Fake routing: first sample with any keyword found in the message."""
    text = message.lower()
    hit = next((s for s in SAMPLES if any(k in text for k in s["keywords"])), None)
    return hit["reply"] if hit else None


def _split_chat(req: ChatRequest) -> tuple[str, list[dict[str, str]]]:
    """Return (latest user message, earlier messages in model format)."""
    if req.messages:
        *earlier, last = req.messages
        text = last.text
        history = [
            {"role": "user" if m.role == "user" else "assistant", "content": m.text} for m in earlier if m.text.strip()
        ]
        return text.strip(), history
    return (req.message or "").strip(), []


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.post("/api/feedback")
def feedback(req: FeedbackRequest) -> dict[str, bool]:
    observability.store.get_store().save_feedback(req.trace_id, req.rating, req.comment)
    return {"ok": True}


def _run_chat(req: ChatRequest, on_status: Callable[[str], None] | None = None) -> dict[str, Any]:
    text, history = _split_chat(req)
    if not text:
        raise HTTPException(status_code=400, detail='Missing "message".')

    if orchestrator.enabled():
        try:
            engine = get_engine(req.engine)
        except UnknownEngine:
            raise HTTPException(status_code=400, detail="Unknown engine.")
        session_id = req.session_id or orchestrator.store.new_id()
        history = orchestrator.store.history(session_id) or history  # server memory wins over what the client sent
        trace = observability.start_trace(session_id=session_id, engine=engine.name, user_message=text)
        try:
            with observability.span("request", "chat", input={"message": text, "history_messages": len(history)}):
                reply = orchestrator.respond(text, history, engine, on_status=on_status)
        except Exception as err:
            log.error("Model call failed", exc_info=err)  # details stay in the server log
            observability.finish_trace(trace, error=err)
            raise RuntimeError("The assistant is unavailable right now.") from err
        answer = next((b["text"] for b in reply.blocks if b["type"] == "text"), "")
        orchestrator.store.add_turn(session_id, text, answer, note_from_meta(reply.meta))
        out: dict[str, Any] = {"blocks": reply.blocks, "session_id": session_id}
        if reply.meta.get("engine") == "sqlgen" and "sql" in reply.meta:  # top-level fields kept for older clients
            out["engine"], out["sql"] = "sqlgen", reply.meta["sql"]
        out["meta"] = {k: v for k, v in reply.meta.items() if k != "tool_calls"}
        observability.finish_trace(trace, blocks=reply.blocks, meta=reply.meta)
        if trace is not None:
            out["meta"]["trace_id"] = trace.id
        return out

    if on_status:
        on_status("Looking up sample reply…")
    return _pick_sample(text) or {"blocks": [{"type": "text", "text": "I don't have a sample answer for that yet."}]}


@app.post("/api/chat")
@app.post("/chat")  # older path, kept as an alias
def chat(req: ChatRequest) -> Any:
    try:
        return _run_chat(req)
    except RuntimeError as err:
        return _error(502, str(err))


def _sse_event(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@app.post("/api/chat/stream")
def chat_stream(req: ChatRequest) -> StreamingResponse:
    text, _ = _split_chat(req)
    if not text:
        raise HTTPException(status_code=400, detail='Missing "message".')
    if orchestrator.enabled():
        try:
            get_engine(req.engine)
        except UnknownEngine:
            raise HTTPException(status_code=400, detail="Unknown engine.")

    events: queue.Queue[tuple[str, dict[str, Any]] | None] = queue.Queue()

    def worker() -> None:
        try:
            result = _run_chat(req, on_status=lambda msg: events.put(("status", {"message": msg})))
            events.put(("done", result))
        except RuntimeError as err:
            events.put(("error", {"message": str(err), "blocks": [{"type": "error", "text": str(err)}]}))
        except Exception:
            events.put(("error", {"message": "Something went wrong.", "blocks": [{"type": "error", "text": "Something went wrong."}]}))
        finally:
            events.put(None)

    threading.Thread(target=worker, daemon=True).start()

    def generate():
        while True:
            item = events.get()
            if item is None:
                break
            yield _sse_event(item[0], item[1])

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


