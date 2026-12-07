-- Section 6 of DESIGN.md: saved state for the monitoring prototype.
-- Running this file drops and recreates every table (used before each test run).

DROP TABLE IF EXISTS flags, processed_events, outbox, events CASCADE;

-- One row per accepted event. Owner: intake API. Never updated after insert.
CREATE TABLE events (
    event_id     TEXT PRIMARY KEY CHECK (length(event_id) BETWEEN 1 AND 64),
    student_id   TEXT NOT NULL CHECK (length(student_id) BETWEEN 1 AND 32),
    session_id   TEXT NOT NULL CHECK (length(session_id) BETWEEN 1 AND 32),
    occurred_at  TIMESTAMPTZ NOT NULL,
    event_type   TEXT NOT NULL CHECK (event_type IN ('question', 'full_solution_request')),
    text         TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 2000),
    content_hash CHAR(64) NOT NULL,
    received_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX events_student_time ON events (student_id, session_id, event_type, occurred_at);

-- Delivery state of each accepted event. Owner: intake program (publisher + reconciler).
CREATE TABLE outbox (
    event_id     TEXT PRIMARY KEY REFERENCES events(event_id),
    published_at TIMESTAMPTZ,
    last_sent_at TIMESTAMPTZ,
    resend_count INTEGER NOT NULL DEFAULT 0 CHECK (resend_count >= 0),
    stuck        BOOLEAN NOT NULL DEFAULT false,
    CHECK (NOT stuck OR resend_count >= 5)
);

-- Existence of a row means "analysis finished". Owner: worker.
CREATE TABLE processed_events (
    event_id     TEXT PRIMARY KEY REFERENCES events(event_id),
    processed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Rule R1 results. At most one per student, session and rule. Owner: worker.
CREATE TABLE flags (
    flag_id          BIGSERIAL PRIMARY KEY,
    student_id       TEXT NOT NULL,
    session_id       TEXT NOT NULL,
    rule_id          TEXT NOT NULL,
    trigger_event_id TEXT NOT NULL REFERENCES events(event_id),
    reason           TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (student_id, session_id, rule_id)
);
