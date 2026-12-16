PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS analysis_sessions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_uid      TEXT    NOT NULL UNIQUE,
    request_token     TEXT    UNIQUE,
    user_id           INTEGER NOT NULL,
    submission_method TEXT    NOT NULL,
    source_filename   TEXT,
    total_reports     INTEGER NOT NULL DEFAULT 0,
    critical_count    INTEGER NOT NULL DEFAULT 0,
    major_count       INTEGER NOT NULL DEFAULT 0,
    minor_count       INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS bug_reports (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id            INTEGER NOT NULL,
    session_id         INTEGER,
    title              TEXT    NOT NULL,
    description        TEXT    NOT NULL,
    steps_to_reproduce TEXT    NOT NULL,
    expected_result    TEXT    NOT NULL,
    actual_result      TEXT    NOT NULL,
    platform           TEXT    NOT NULL,
    additional_info    TEXT,
    predicted_severity TEXT,
    created_at         TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at         TEXT,
    status             TEXT    NOT NULL DEFAULT 'Open',
    resolution_notes   TEXT,
    resolved_at        TEXT,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY (session_id) REFERENCES analysis_sessions (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_bug_reports_user ON bug_reports (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_analysis_sessions_user ON analysis_sessions (user_id, created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS user_preferences (
    user_id          INTEGER PRIMARY KEY,
    default_platform TEXT    NOT NULL DEFAULT 'Web (any browser)',
    page_size        INTEGER NOT NULL DEFAULT 20,
    recent_sessions  INTEGER NOT NULL DEFAULT 5,
    default_tab      TEXT    NOT NULL DEFAULT 'Critical',
    updated_at       TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);
