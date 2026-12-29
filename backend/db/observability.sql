-- Observability: one row per chat request (with its full span tree as JSON).
-- Own schema and own login so it never touches the loan tables and tookie_ro cannot read it
-- (traces hold prompts and query results). Safe to run more than once.
--
--   docker cp backend/db/observability.sql tookie-pg:/observability.sql
--   docker exec tookie-pg psql -U postgres -d tookie_test -v ON_ERROR_STOP=1 -f /observability.sql
--
-- Then in backend/.env:  OBSERVABILITY=1  and
--   OBS_DATABASE_URL=postgres://tookie_obs:change-me-locally@localhost:5432/tookie_test
-- Change the password below for anything that is not a throwaway local database.

CREATE SCHEMA IF NOT EXISTS observability;

CREATE TABLE IF NOT EXISTS observability.llm_traces (
    trace_id          uuid PRIMARY KEY,
    started_at        timestamptz NOT NULL,
    duration_ms       integer     NOT NULL,
    session_id        text,
    engine            text,               -- engine asked for (builder | sqlgen | hybrid)
    route             text,               -- hybrid only: which engine answered
    user_message      text,
    status            text        NOT NULL,   -- ok | error
    error             text,
    llm_calls         integer     NOT NULL DEFAULT 0,
    prompt_tokens     integer     NOT NULL DEFAULT 0,
    completion_tokens integer     NOT NULL DEFAULT 0,
    db_queries        integer     NOT NULL DEFAULT 0,
    blocks            jsonb,              -- the reply sent to the user
    spans             jsonb       NOT NULL DEFAULT '[]'::jsonb,  -- model calls, tools, SQL, retrieval: see backend/observability/trace.py
    meta              jsonb,
    feedback          smallint,           -- 1 = thumbs up, -1 = thumbs down, NULL = none
    feedback_comment  text,
    feedback_at       timestamptz
);
ALTER TABLE observability.llm_traces ADD COLUMN IF NOT EXISTS feedback smallint;
ALTER TABLE observability.llm_traces ADD COLUMN IF NOT EXISTS feedback_comment text;
ALTER TABLE observability.llm_traces ADD COLUMN IF NOT EXISTS feedback_at timestamptz;
CREATE INDEX IF NOT EXISTS llm_traces_started_at_idx ON observability.llm_traces (started_at DESC);
CREATE INDEX IF NOT EXISTS llm_traces_status_idx     ON observability.llm_traces (status, started_at DESC);

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'tookie_obs') THEN
        CREATE ROLE tookie_obs LOGIN PASSWORD 'change-me-locally';
    END IF;
END $$;

REVOKE ALL ON SCHEMA observability FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA observability FROM PUBLIC;
GRANT USAGE ON SCHEMA observability TO tookie_obs;
GRANT SELECT, INSERT, UPDATE (feedback, feedback_comment, feedback_at), DELETE ON observability.llm_traces TO tookie_obs;   -- DELETE is for retention pruning
