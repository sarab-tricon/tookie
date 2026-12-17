"""Observability: trace every chat request end to end (model calls, tools, SQL, retrieval) and show it on /observability.

Enable with OBSERVABILITY=1 (traces are kept in memory; set OBS_DATABASE_URL to also save them to Postgres,
see backend/db/observability.sql). See docs/observability.md.
"""

from .trace import enabled, finish_trace, span, start_trace

__all__ = ["enabled", "finish_trace", "span", "start_trace"]
