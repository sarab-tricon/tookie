"""Tookie back end (FastAPI).

With GROQ_API_KEY set, /api/chat calls Groq with the loan and navigation tools.
Without it the server runs in fake mode and answers from samples/sample_replies.json.

Run from the repo root:  uvicorn backend.main:app --port 4400 --reload
"""

from __future__ import annotations

import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

HERE = Path(__file__).parent
load_dotenv(HERE / ".env")  # before importing modules that read the environment

from backend import llm  # noqa: E402

log = logging.getLogger("tookie")

SAMPLES = json.loads((HERE / "samples" / "sample_replies.json").read_text(encoding="utf-8"))["samples"]

@asynccontextmanager
async def lifespan(_: FastAPI):
    log.warning("Tookie back end (%s mode)", "Groq" if llm.enabled() else "fake")
    yield


app = FastAPI(title="Tookie back end", lifespan=lifespan)

# CORS: the frontend dev server by default. Set CORS_ORIGINS (comma-separated) to change.
_origins = os.environ.get("CORS_ORIGINS", "http://localhost:4410,http://127.0.0.1:4410")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _origins.split(",") if o.strip()],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)


class ChatMessage(BaseModel):
    role: str
    text: str = ""


class ChatRequest(BaseModel):
    message: str | None = None  # a single message, or...
    messages: list[ChatMessage] | None = None  # ...the chat so far, newest last (what the frontend sends)
    role: str | None = None  # the user's role, e.g. "employee"
    engine: str | None = None  # "builder" (default) or "sqlgen" (experiment: model-written SQL, see docs/sqlgen-experiment.md)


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


@app.post("/api/chat")
@app.post("/chat")  # older path, kept as an alias
def chat(req: ChatRequest) -> Any:
    text, history = _split_chat(req)
    if not text:
        raise HTTPException(status_code=400, detail='Missing "message".')

    if llm.enabled():
        try:
            if req.engine == "sqlgen":
                from backend.tools.sqlgen import answer_question  # imported here: the experiment is optional

                result = answer_question(text, history)
                log.info("sqlgen sql=%s attempts=%s", result["sql"], result["attempts"])
                return {"blocks": result["blocks"], "engine": "sqlgen", "sql": result["sql"]}
            return llm.chat(text, history)
        except Exception as err:
            log.error("Model call failed", exc_info=err)  # details stay in the server log
            return _error(502, "The assistant is unavailable right now.")

    return _pick_sample(text) or {"blocks": [{"type": "text", "text": "I don't have a sample answer for that yet."}]}


