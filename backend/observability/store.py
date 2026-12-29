"""Where traces go: the last 200 in memory, and (if OBS_DATABASE_URL is set) the observability.llm_traces table.

Writes to Postgres happen on a background thread, so a slow or broken database can never slow down or fail a chat.
If the queue is full the trace is dropped (and counted). Reads prefer the database and fall back to memory.
"""

from __future__ import annotations

import logging
import os
import queue
import statistics
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any

log = logging.getLogger(__name__)

MEMORY_TRACES = 200
QUEUE_SIZE = 1000
RETENTION_DAYS = 14
SUMMARY_COLUMNS = ("trace_id, started_at, duration_ms, session_id, engine, route, user_message, status, error, "
                   "llm_calls, prompt_tokens, completion_tokens, db_queries, feedback, feedback_comment")
INSERT_SQL = """
INSERT INTO observability.llm_traces
  (trace_id, started_at, duration_ms, session_id, engine, route, user_message, status, error,
   llm_calls, prompt_tokens, completion_tokens, db_queries, blocks, spans, meta)
VALUES (%(trace_id)s, %(started_at)s, %(duration_ms)s, %(session_id)s, %(engine)s, %(route)s, %(user_message)s,
        %(status)s, %(error)s, %(llm_calls)s, %(prompt_tokens)s, %(completion_tokens)s, %(db_queries)s,
        %(blocks)s, %(spans)s, %(meta)s)
ON CONFLICT (trace_id) DO NOTHING
"""


def _summary(t: dict[str, Any]) -> dict[str, Any]:
    keys = [k.strip() for k in SUMMARY_COLUMNS.split(",")]
    return {k: t.get(k) for k in keys}


class TraceStore:
    def __init__(self) -> None:
        self._mem: deque[dict[str, Any]] = deque(maxlen=MEMORY_TRACES)
        self._lock = threading.Lock()
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue(QUEUE_SIZE)
        self._worker: threading.Thread | None = None
        self.dropped = 0
        self.last_db_error: str | None = None

    # ---- config ----------------------------------------------------------------------------
    @staticmethod
    def db_url() -> str | None:
        return os.environ.get("OBS_DATABASE_URL") or None

    # ---- writing ---------------------------------------------------------------------------
    def save(self, record: dict[str, Any]) -> None:
        with self._lock:
            self._mem.append(record)
        if not self.db_url():
            return
        self._ensure_worker()
        try:
            self._queue.put_nowait(record)
        except queue.Full:
            self.dropped += 1

    def _ensure_worker(self) -> None:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._run_worker, name="tookie-trace-writer", daemon=True)
            self._worker.start()

    def _run_worker(self) -> None:
        import psycopg

        conn = None
        pruned = False
        while True:
            record = self._queue.get()
            try:
                if conn is None or conn.closed:
                    conn = psycopg.connect(self.db_url(), autocommit=True, connect_timeout=5)
                if not pruned:
                    conn.execute("DELETE FROM observability.llm_traces WHERE started_at < now() - make_interval(days => %s)",
                                 (int(os.environ.get("OBS_RETENTION_DAYS", RETENTION_DAYS)),))
                    pruned = True
                conn.execute(INSERT_SQL, self._db_params(record))
                self.last_db_error = None
            except Exception as err:  # keep the record in memory only; never disturb the app
                self.last_db_error = f"{type(err).__name__}: {str(err)[:200]}"
                log.warning("trace not saved to the database: %s", self.last_db_error)
                try:
                    if conn is not None:
                        conn.close()
                except Exception:
                    pass
                conn = None
                time.sleep(1)  # do not spin if the database is down

    @staticmethod
    def _db_params(record: dict[str, Any]) -> dict[str, Any]:
        from psycopg.types.json import Jsonb

        return {**record, "blocks": Jsonb(record.get("blocks")), "spans": Jsonb(record.get("spans") or []),
                "meta": Jsonb(record.get("meta") or {})}

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until queued traces are written (for tests and shutdown). True if the queue drained."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self._queue.unfinished_tasks == 0 or self._queue.empty():
                time.sleep(0.2)  # let the in-flight insert finish
                return True
            time.sleep(0.05)
        return False

    # ---- reading ---------------------------------------------------------------------------
    def _query(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]] | None:
        """Rows from the database, or None when it is not configured or not reachable."""
        if not self.db_url():
            return None
        try:
            import psycopg
            from psycopg.rows import dict_row

            with psycopg.connect(self.db_url(), row_factory=dict_row, connect_timeout=5) as conn:
                return conn.execute(sql, params).fetchall()
        except Exception as err:
            self.last_db_error = f"{type(err).__name__}: {str(err)[:200]}"
            return None

    @staticmethod
    def _jsonable(row: dict[str, Any]) -> dict[str, Any]:
        out = dict(row)
        for k, v in out.items():
            if isinstance(v, datetime):
                out[k] = v.isoformat()
            elif hasattr(v, "hex") and k == "trace_id":
                out[k] = str(v)
        return out

    def list(self, limit: int = 50, engine: str | None = None, status: str | None = None,
             min_ms: int | None = None, search: str | None = None) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 200))
        where, params = [], {"limit": limit}
        for col, val in (("engine", engine), ("status", status)):
            if val:
                where.append(f"{col} = %({col})s")
                params[col] = val
        if min_ms:
            where.append("duration_ms >= %(min_ms)s")
            params["min_ms"] = int(min_ms)
        if search:
            where.append("user_message ILIKE %(search)s")
            params["search"] = "%" + search.replace("%", "\\%").replace("_", "\\_") + "%"
        rows = self._query(
            f"SELECT {SUMMARY_COLUMNS} FROM observability.llm_traces"
            + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY started_at DESC LIMIT %(limit)s", params)
        if rows is not None:
            return [self._jsonable(r) for r in rows]
        with self._lock:
            items = list(self._mem)[::-1]
        items = [t for t in items
                 if (not engine or t["engine"] == engine) and (not status or t["status"] == status)
                 and (not min_ms or t["duration_ms"] >= int(min_ms))
                 and (not search or search.lower() in (t["user_message"] or "").lower())]
        return [_summary(t) for t in items[:limit]]

    def get(self, trace_id: str) -> dict[str, Any] | None:
        rows = self._query("SELECT * FROM observability.llm_traces WHERE trace_id::text = %s", (trace_id,))
        if rows:
            return self._jsonable(rows[0])
        with self._lock:
            return next((t for t in self._mem if t["trace_id"] == trace_id), None)

    def save_feedback(self, trace_id: str, rating: str, comment: str | None = None) -> bool:
        """Record user feedback (rating: 'up' | 'down') for a trace_id in memory and Postgres if configured."""
        score = 1 if rating == "up" else -1
        clean_comment = comment.strip()[:1000] if comment and comment.strip() else None
        fb_at = datetime.now(timezone.utc).isoformat()
        with self._lock:
            for item in self._mem:
                if item.get("trace_id") == trace_id:
                    item["feedback"] = score
                    item["feedback_comment"] = clean_comment
                    item["feedback_at"] = fb_at
                    break
        if self.db_url():
            try:
                import psycopg

                with psycopg.connect(self.db_url(), autocommit=True, connect_timeout=5) as conn:
                    conn.execute(
                        "UPDATE observability.llm_traces SET feedback = %s, feedback_comment = %s, feedback_at = now() WHERE trace_id::text = %s",
                        (score, clean_comment, trace_id),
                    )
            except Exception as err:
                self.last_db_error = f"{type(err).__name__}: {str(err)[:200]}"
                log.warning("feedback not saved to the database: %s", self.last_db_error)
        return True

    def stats(self, hours: int = 24) -> dict[str, Any]:
        hours = max(1, min(int(hours), 24 * 14))
        rows = self._query(
            """SELECT count(*)::int AS requests,
                      count(*) FILTER (WHERE status = 'error')::int AS errors,
                      coalesce(percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms), 0)::int AS p50_ms,
                      coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms), 0)::int AS p95_ms,
                      coalesce(sum(llm_calls), 0)::int AS llm_calls,
                      coalesce(sum(prompt_tokens), 0)::int AS prompt_tokens,
                      coalesce(sum(completion_tokens), 0)::int AS completion_tokens,
                      count(*) FILTER (WHERE feedback = 1)::int AS feedback_up,
                      count(*) FILTER (WHERE feedback = -1)::int AS feedback_down
               FROM observability.llm_traces WHERE started_at >= now() - make_interval(hours => %s)""", (hours,))
        if rows is not None:
            by_engine = self._query(
                "SELECT coalesce(engine, 'unknown') AS engine, count(*)::int AS requests FROM observability.llm_traces "
                "WHERE started_at >= now() - make_interval(hours => %s) GROUP BY 1 ORDER BY 2 DESC", (hours,)) or []
            return {**rows[0], "by_engine": by_engine, "hours": hours, "source": "database", "dropped": self.dropped}
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        with self._lock:
            items = [t for t in self._mem if datetime.fromisoformat(t["started_at"]) >= cutoff]
        durations = sorted(t["duration_ms"] for t in items)
        engines: dict[str, int] = {}
        for t in items:
            engines[t["engine"] or "unknown"] = engines.get(t["engine"] or "unknown", 0) + 1
        return {
            "requests": len(items), "errors": sum(t["status"] == "error" for t in items),
            "p50_ms": int(statistics.median(durations)) if durations else 0,
            "p95_ms": durations[min(len(durations) - 1, int(len(durations) * 0.95))] if durations else 0,
            "llm_calls": sum(t["llm_calls"] for t in items), "prompt_tokens": sum(t["prompt_tokens"] for t in items),
            "completion_tokens": sum(t["completion_tokens"] for t in items),
            "feedback_up": sum(1 for t in items if t.get("feedback") == 1),
            "feedback_down": sum(1 for t in items if t.get("feedback") == -1),
            "by_engine": [{"engine": e, "requests": n} for e, n in sorted(engines.items(), key=lambda x: -x[1])],
            "hours": hours, "source": "memory", "dropped": self.dropped,
        }


_store: TraceStore | None = None


def get_store() -> TraceStore:
    global _store
    if _store is None:
        _store = TraceStore()
    return _store


def reset_store() -> None:
    """Forget everything (tests)."""
    global _store
    _store = None
