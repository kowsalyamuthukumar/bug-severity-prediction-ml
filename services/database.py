"""SQLite helpers: connection handling, safe migrations, sessions and data access."""
import os
import re
import secrets
import sqlite3
from datetime import datetime, timezone

from flask import current_app, g

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "database", "schema.sql")
VALID_SEVERITIES = ("Critical", "Major", "Minor")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _column_names(db, table_name):
    rows = db.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {r["name"] for r in rows}


def _generate_analysis_uid():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"ANA-{stamp}-{secrets.token_hex(2).upper()}"


def init_db():
    """Create tables if missing and safely migrate existing databases."""
    db = get_db()
    with open(SCHEMA_PATH, "r", encoding="utf-8") as fh:
        db.executescript(fh.read())

    # Safe column migration for existing bug_reports tables
    bug_cols = _column_names(db, "bug_reports")
    if "session_id" not in bug_cols:
        db.execute(
            "ALTER TABLE bug_reports ADD COLUMN session_id INTEGER "
            "REFERENCES analysis_sessions(id) ON DELETE CASCADE"
        )
    if "updated_at" not in bug_cols:
        db.execute("ALTER TABLE bug_reports ADD COLUMN updated_at TEXT")
    if "status" not in bug_cols:
        db.execute("ALTER TABLE bug_reports ADD COLUMN status TEXT NOT NULL DEFAULT 'Open'")
    if "resolution_notes" not in bug_cols:
        db.execute("ALTER TABLE bug_reports ADD COLUMN resolution_notes TEXT")
    if "resolved_at" not in bug_cols:
        db.execute("ALTER TABLE bug_reports ADD COLUMN resolved_at TEXT")
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_bug_reports_session ON bug_reports (session_id, id)"
    )

    # Preserve any legacy pre-migration analysed reports into an initial session per user
    legacy_users = db.execute(
        """SELECT user_id, MAX(created_at) AS latest_dt
           FROM bug_reports
           WHERE session_id IS NULL AND predicted_severity IN ('Critical', 'Major', 'Minor')
           GROUP BY user_id"""
    ).fetchall()
    for lu in legacy_users:
        uid = lu["user_id"]
        legacy_rows = db.execute(
            """SELECT id, predicted_severity FROM bug_reports
               WHERE user_id = ? AND session_id IS NULL
                 AND predicted_severity IN ('Critical', 'Major', 'Minor')""",
            (uid,),
        ).fetchall()
        counts = {"Critical": 0, "Major": 0, "Minor": 0}
        for lr in legacy_rows:
            counts[lr["predicted_severity"]] += 1
        cur = db.execute(
            """INSERT INTO analysis_sessions
               (analysis_uid, user_id, submission_method, total_reports,
                critical_count, major_count, minor_count, created_at)
               VALUES (?, ?, 'Manual', ?, ?, ?, ?, ?)""",
            (
                _generate_analysis_uid(),
                uid,
                len(legacy_rows),
                counts["Critical"],
                counts["Major"],
                counts["Minor"],
                lu["latest_dt"],
            ),
        )
        sid = cur.lastrowid
        db.execute(
            """UPDATE bug_reports SET session_id = ?
               WHERE user_id = ? AND session_id IS NULL
                 AND predicted_severity IN ('Critical', 'Major', 'Minor')""",
            (sid, uid),
        )

    db.commit()


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()


# ---------- Users ----------
def create_user(name, email, password_hash):
    db = get_db()
    cur = db.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        (name, email, password_hash),
    )
    db.commit()
    return cur.lastrowid


def get_user_by_id(user_id):
    return get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def get_user_by_email(email):
    return get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()


# ---------- Analysis Sessions & Batch Persistence ----------
def get_session_by_request_token(user_id, request_token):
    if not request_token:
        return None
    return get_db().execute(
        "SELECT * FROM analysis_sessions WHERE user_id = ? AND request_token = ?",
        (user_id, request_token),
    ).fetchone()


def create_analysis_session_with_reports(
    user_id,
    submission_method,
    items,
    source_filename=None,
    request_token=None,
):
    """Persist a completed analysis session and all of its bug reports atomically."""
    db = get_db()
    if request_token:
        existing = get_session_by_request_token(user_id, request_token)
        if existing is not None:
            return existing, True

    counts = {"Critical": 0, "Major": 0, "Minor": 0}
    for item in items:
        sev = item.get("predicted_severity")
        if sev in counts:
            counts[sev] += 1

    analysis_uid = _generate_analysis_uid()
    try:
        cur = db.execute(
            """INSERT INTO analysis_sessions
               (analysis_uid, request_token, user_id, submission_method, source_filename,
                total_reports, critical_count, major_count, minor_count)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                analysis_uid,
                request_token or None,
                user_id,
                submission_method,
                source_filename or None,
                len(items),
                counts["Critical"],
                counts["Major"],
                counts["Minor"],
            ),
        )
    except sqlite3.IntegrityError:
        # Two identical requests raced (double click / retry): reuse the session
        # that already won instead of creating a duplicate or failing.
        db.rollback()
        existing = get_session_by_request_token(user_id, request_token)
        if existing is not None:
            return existing, True
        raise
    session_id = cur.lastrowid

    for item in items:
        db.execute(
            """INSERT INTO bug_reports
               (user_id, session_id, title, description, steps_to_reproduce,
                expected_result, actual_result, platform, additional_info, predicted_severity)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                user_id,
                session_id,
                item["title"],
                item["description"],
                item.get("steps") or "Not specified",
                item.get("expected") or "Not specified",
                item.get("actual") or "Not specified",
                item.get("platform") or "Other",
                item.get("additional") or None,
                item["predicted_severity"],
            ),
        )

    db.commit()
    session_row = db.execute(
        "SELECT * FROM analysis_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    return session_row, False


def latest_analysis_session(user_id):
    return get_db().execute(
        """SELECT * FROM analysis_sessions
           WHERE user_id = ?
           ORDER BY created_at DESC, id DESC
           LIMIT 1""",
        (user_id,),
    ).fetchone()


def list_analysis_sessions(user_id):
    return get_db().execute(
        """SELECT * FROM analysis_sessions
           WHERE user_id = ?
           ORDER BY created_at DESC, id DESC""",
        (user_id,),
    ).fetchall()


def recent_session_summaries(user_id, limit=5):
    """One row per analysis session with counts computed from the stored
    predictions of that session's reports (not from cached totals)."""
    return get_db().execute(
        """SELECT s.id, s.analysis_uid, s.submission_method, s.source_filename, s.created_at,
                  COUNT(b.id) AS total_reports,
                  COALESCE(SUM(b.predicted_severity = 'Critical'), 0) AS critical_count,
                  COALESCE(SUM(b.predicted_severity = 'Major'), 0)    AS major_count,
                  COALESCE(SUM(b.predicted_severity = 'Minor'), 0)    AS minor_count
           FROM analysis_sessions s
           LEFT JOIN bug_reports b ON b.session_id = s.id AND b.user_id = s.user_id
           WHERE s.user_id = ?
           GROUP BY s.id
           ORDER BY s.created_at DESC, s.id DESC
           LIMIT ?""",
        (user_id, limit),
    ).fetchall()


def count_analysis_sessions(user_id):
    return get_db().execute(
        "SELECT COUNT(*) FROM analysis_sessions WHERE user_id = ?", (user_id,)
    ).fetchone()[0]


def get_analysis_session_by_uid(analysis_uid, user_id):
    return get_db().execute(
        """SELECT * FROM analysis_sessions
           WHERE analysis_uid = ? AND user_id = ?""",
        (analysis_uid, user_id),
    ).fetchone()


def session_reports(session_id, user_id):
    return get_db().execute(
        """SELECT id, session_id, title, description, steps_to_reproduce,
                  expected_result, actual_result, platform, additional_info,
                  predicted_severity, created_at
           FROM bug_reports
           WHERE session_id = ? AND user_id = ?
           ORDER BY id ASC""",
        (session_id, user_id),
    ).fetchall()


def grouped_session_reports(session_id, user_id):
    groups = {"Critical": [], "Major": [], "Minor": []}
    for row in session_reports(session_id, user_id):
        sev = row["predicted_severity"]
        if sev in groups:
            groups[sev].append(row)
    return groups


# ---------- Dashboard & Single-Report Helpers (always scoped to a user) ----------
def create_bug_report(user_id, data, predicted_severity=None, session_id=None):
    db = get_db()
    cur = db.execute(
        """INSERT INTO bug_reports
           (user_id, session_id, title, description, steps_to_reproduce, expected_result,
            actual_result, platform, additional_info, predicted_severity)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            user_id, session_id, data["title"], data["description"],
            data.get("steps") or "Not specified",
            data.get("expected") or "Not specified",
            data.get("actual") or "Not specified",
            data.get("platform") or "Other",
            data.get("additional") or None, predicted_severity,
        ),
    )
    db.commit()
    return cur.lastrowid


def count_reports(user_id):
    return get_db().execute(
        "SELECT COUNT(*) FROM bug_reports WHERE user_id = ?", (user_id,)
    ).fetchone()[0]


def severity_counts(user_id):
    """Counts of real stored predictions across all user reports."""
    rows = get_db().execute(
        """SELECT predicted_severity, COUNT(*) AS n FROM bug_reports
           WHERE user_id = ? AND predicted_severity IS NOT NULL
           GROUP BY predicted_severity""",
        (user_id,),
    ).fetchall()
    counts = {"Critical": 0, "Major": 0, "Minor": 0}
    for r in rows:
        if r["predicted_severity"] in counts:
            counts[r["predicted_severity"]] = r["n"]
    return counts


def recent_reports(user_id, limit=5):
    return get_db().execute(
        """SELECT id, title, platform, predicted_severity, created_at
           FROM bug_reports WHERE user_id = ?
           ORDER BY created_at DESC, id DESC LIMIT ?""",
        (user_id, limit),
    ).fetchall()


def get_bug_report(report_id, user_id):
    return get_db().execute(
        """SELECT id, user_id, session_id, title, description, steps_to_reproduce,
                  expected_result, actual_result, platform, additional_info,
                  predicted_severity, created_at
           FROM bug_reports
           WHERE id = ? AND user_id = ?""",
        (report_id, user_id),
    ).fetchone()


def update_predicted_severity(report_id, user_id, severity):
    db = get_db()
    db.execute(
        """UPDATE bug_reports
           SET predicted_severity = ?
           WHERE id = ? AND user_id = ?""",
        (severity, report_id, user_id),
    )
    db.commit()


# ======================================================================
# Module 5: report management (always scoped to the logged-in user)
# ======================================================================
SEVERITIES = ("Critical", "Major", "Minor")
_SORTS = {
    "newest": "b.created_at DESC, b.id DESC",
    "oldest": "b.created_at ASC, b.id ASC",
    "severity": ("CASE b.predicted_severity WHEN 'Critical' THEN 0 WHEN 'Major' THEN 1 "
                 "WHEN 'Minor' THEN 2 ELSE 3 END, b.created_at DESC, b.id DESC"),
    "title": "LOWER(b.title) ASC, b.id ASC",
    # fix queue order: most severe first, then the one waiting longest
    "priority": ("CASE b.predicted_severity WHEN 'Critical' THEN 0 WHEN 'Major' THEN 1 "
                 "WHEN 'Minor' THEN 2 ELSE 3 END, b.created_at ASC, b.id ASC"),
}
STATUSES = ("Open", "In Progress", "Resolved")


def _like_escape(text):
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_reports(user_id, q="", severity="", session_uid="", platform="",
                   date_from="", date_to="", sort="newest", page=1, per_page=20, status=""):
    """Search / filter every report of a user across all sessions.

    Returns (rows, total_matches). All filters are optional and parameterised.
    """
    where, params = ["b.user_id = ?"], [user_id]
    q = (q or "").strip()
    if q:
        like = f"%{_like_escape(q.lower())}%"
        clause = ("(LOWER(b.title) LIKE ? ESCAPE '\\' OR LOWER(b.description) LIKE ? ESCAPE '\\' "
                  "OR LOWER(COALESCE(s.analysis_uid, '')) LIKE ? ESCAPE '\\'")
        params += [like, like, like]
        m = re.fullmatch(r"#?\s*(\d+)", q)
        if m:
            clause += " OR b.id = ?"
            params.append(int(m.group(1)))
        where.append(clause + ")")
    if severity in SEVERITIES:
        where.append("b.predicted_severity = ?"); params.append(severity)
    if session_uid:
        where.append("s.analysis_uid = ?"); params.append(session_uid)
    if status == "active":
        where.append("b.status IN ('Open', 'In Progress')")
    elif status in STATUSES:
        where.append("b.status = ?"); params.append(status)
    if platform:
        where.append("b.platform = ?"); params.append(platform)
    if date_from:
        where.append("date(b.created_at) >= date(?)"); params.append(date_from)
    if date_to:
        where.append("date(b.created_at) <= date(?)"); params.append(date_to)

    base = ("FROM bug_reports b LEFT JOIN analysis_sessions s "
            "ON s.id = b.session_id AND s.user_id = b.user_id WHERE " + " AND ".join(where))
    db = get_db()
    total = db.execute("SELECT COUNT(*) " + base, params).fetchone()[0]
    order = _SORTS.get(sort, _SORTS["newest"])
    per_page = max(1, int(per_page))
    offset = max(0, (int(page) - 1) * per_page)
    rows = db.execute(
        "SELECT b.id, b.title, b.description, b.platform, b.predicted_severity, b.created_at, "
        "b.updated_at, b.status, b.resolved_at, s.analysis_uid " + base + f" ORDER BY {order} LIMIT ? OFFSET ?",
        params + [per_page, offset],
    ).fetchall()
    return rows, total


def get_bug_report_with_session(report_id, user_id):
    return get_db().execute(
        """SELECT b.*, s.analysis_uid, s.submission_method, s.source_filename
           FROM bug_reports b
           LEFT JOIN analysis_sessions s ON s.id = b.session_id AND s.user_id = b.user_id
           WHERE b.id = ? AND b.user_id = ?""",
        (report_id, user_id),
    ).fetchone()


def refresh_session_counts(session_id, user_id):
    """Recompute the stored totals of a session from its reports (call after edits/deletes)."""
    db = get_db()
    row = db.execute(
        """SELECT COUNT(*) AS t,
                  COALESCE(SUM(predicted_severity = 'Critical'), 0) AS c,
                  COALESCE(SUM(predicted_severity = 'Major'), 0) AS m,
                  COALESCE(SUM(predicted_severity = 'Minor'), 0) AS n
           FROM bug_reports WHERE session_id = ? AND user_id = ?""",
        (session_id, user_id),
    ).fetchone()
    db.execute(
        """UPDATE analysis_sessions
           SET total_reports = ?, critical_count = ?, major_count = ?, minor_count = ?
           WHERE id = ? AND user_id = ?""",
        (row["t"], row["c"], row["m"], row["n"], session_id, user_id),
    )
    return row["t"]


def update_bug_report(report_id, user_id, item, predicted_severity=None):
    """Save edited fields (and the freshly predicted severity, if one was made)."""
    db = get_db()
    report = get_bug_report(report_id, user_id)
    if report is None:
        return False
    severity = predicted_severity or report["predicted_severity"]
    db.execute(
        """UPDATE bug_reports
           SET title = ?, description = ?, steps_to_reproduce = ?, expected_result = ?,
               actual_result = ?, platform = ?, additional_info = ?, predicted_severity = ?,
               updated_at = datetime('now')
           WHERE id = ? AND user_id = ?""",
        (item["title"], item["description"], item["steps"], item["expected"], item["actual"],
         item["platform"], item["additional"], severity, report_id, user_id),
    )
    if report["session_id"]:
        refresh_session_counts(report["session_id"], user_id)
    db.commit()
    return True


def delete_bug_report(report_id, user_id):
    """Delete one report. Returns (deleted, session_removed).

    The session totals are refreshed; a session left with no reports is removed too.
    """
    db = get_db()
    report = get_bug_report(report_id, user_id)
    if report is None:
        return False, False
    db.execute("DELETE FROM bug_reports WHERE id = ? AND user_id = ?", (report_id, user_id))
    session_removed = False
    if report["session_id"]:
        remaining = refresh_session_counts(report["session_id"], user_id)
        if remaining == 0:
            db.execute("DELETE FROM analysis_sessions WHERE id = ? AND user_id = ?",
                       (report["session_id"], user_id))
            session_removed = True
    db.commit()
    return True, session_removed


# ======================================================================
# Module 6: history filters
# ======================================================================
def search_analysis_sessions(user_id, date_from="", date_to="", severity="", method="", q=""):
    """Sessions of a user, newest first, with counts computed from their reports.

    severity: keep only sessions that contain at least one report of that severity.
    """
    where, params, having = ["s.user_id = ?"], [user_id], []
    if date_from:
        where.append("date(s.created_at) >= date(?)"); params.append(date_from)
    if date_to:
        where.append("date(s.created_at) <= date(?)"); params.append(date_to)
    if method in ("Manual", "File Upload"):
        where.append("s.submission_method = ?"); params.append(method)
    q = (q or "").strip().lower()
    if q:
        like = f"%{_like_escape(q)}%"
        where.append("(LOWER(s.analysis_uid) LIKE ? ESCAPE '\\' OR LOWER(COALESCE(s.source_filename, '')) LIKE ? ESCAPE '\\')")
        params += [like, like]
    if severity in SEVERITIES:
        having.append(f"SUM(b.predicted_severity = '{severity}') > 0")  # severity is whitelisted above
    sql = (
        """SELECT s.id, s.analysis_uid, s.submission_method, s.source_filename, s.created_at,
                  COUNT(b.id) AS total_reports,
                  COALESCE(SUM(b.predicted_severity = 'Critical'), 0) AS critical_count,
                  COALESCE(SUM(b.predicted_severity = 'Major'), 0)    AS major_count,
                  COALESCE(SUM(b.predicted_severity = 'Minor'), 0)    AS minor_count
           FROM analysis_sessions s
           LEFT JOIN bug_reports b ON b.session_id = s.id AND b.user_id = s.user_id
           WHERE """ + " AND ".join(where) + " GROUP BY s.id"
        + ((" HAVING " + " AND ".join(having)) if having else "")
        + " ORDER BY s.created_at DESC, s.id DESC"
    )
    return get_db().execute(sql, params).fetchall()


# ======================================================================
# Module 7: profile, password and preferences
# ======================================================================
PREFERENCE_DEFAULTS = {
    "default_platform": "Web (any browser)",
    "page_size": 20,
    "recent_sessions": 5,
    "default_tab": "Critical",
}
PAGE_SIZE_CHOICES = (10, 20, 50)
RECENT_SESSION_CHOICES = (5, 10, 20)


def get_preferences(user_id):
    """Stored preferences merged over the defaults (never raises, always valid)."""
    prefs = dict(PREFERENCE_DEFAULTS)
    row = get_db().execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()
    if row:
        prefs["default_platform"] = row["default_platform"] or prefs["default_platform"]
        if row["page_size"] in PAGE_SIZE_CHOICES:
            prefs["page_size"] = row["page_size"]
        if row["recent_sessions"] in RECENT_SESSION_CHOICES:
            prefs["recent_sessions"] = row["recent_sessions"]
        if row["default_tab"] in SEVERITIES:
            prefs["default_tab"] = row["default_tab"]
    return prefs


def save_preferences(user_id, prefs):
    db = get_db()
    db.execute(
        """INSERT INTO user_preferences (user_id, default_platform, page_size, recent_sessions, default_tab, updated_at)
           VALUES (?, ?, ?, ?, ?, datetime('now'))
           ON CONFLICT(user_id) DO UPDATE SET
               default_platform = excluded.default_platform,
               page_size = excluded.page_size,
               recent_sessions = excluded.recent_sessions,
               default_tab = excluded.default_tab,
               updated_at = datetime('now')""",
        (user_id, prefs["default_platform"], prefs["page_size"], prefs["recent_sessions"], prefs["default_tab"]),
    )
    db.commit()


def update_user_profile(user_id, name, email):
    db = get_db()
    db.execute("UPDATE users SET name = ?, email = ? WHERE id = ?", (name, email, user_id))
    db.commit()


def update_user_password(user_id, password_hash):
    db = get_db()
    db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user_id))
    db.commit()


# ======================================================================
# Bug solving workflow: status, resolution notes, fix queue, similar bugs
# ======================================================================
def set_report_status(report_id, user_id, status, notes=None):
    """Move a report through Open -> In Progress -> Resolved (and back)."""
    if status not in STATUSES:
        return False
    db = get_db()
    report = get_bug_report(report_id, user_id)
    if report is None:
        return False
    notes = (notes or "").strip() or None
    if status == "Resolved":
        db.execute("""UPDATE bug_reports SET status = 'Resolved', resolution_notes = COALESCE(?, resolution_notes),
                      resolved_at = datetime('now') WHERE id = ? AND user_id = ?""", (notes, report_id, user_id))
    else:
        db.execute("""UPDATE bug_reports SET status = ?, resolved_at = NULL,
                      resolution_notes = COALESCE(?, resolution_notes) WHERE id = ? AND user_id = ?""",
                   (status, notes, report_id, user_id))
    db.commit()
    return True


def status_counts(user_id):
    """{'Open': n, 'In Progress': n, 'Resolved': n, 'active_by_severity': {...}}"""
    db = get_db()
    counts = {s: 0 for s in STATUSES}
    for r in db.execute("SELECT status, COUNT(*) n FROM bug_reports WHERE user_id = ? GROUP BY status", (user_id,)):
        if r["status"] in counts:
            counts[r["status"]] = r["n"]
    by_sev = {s: 0 for s in SEVERITIES}
    for r in db.execute("""SELECT predicted_severity sev, COUNT(*) n FROM bug_reports
                           WHERE user_id = ? AND status IN ('Open','In Progress') AND predicted_severity IS NOT NULL
                           GROUP BY predicted_severity""", (user_id,)):
        if r["sev"] in by_sev:
            by_sev[r["sev"]] = r["n"]
    counts["active"] = counts["Open"] + counts["In Progress"]
    counts["active_by_severity"] = by_sev
    return counts


def reports_for_similarity(user_id, limit=3000):
    return get_db().execute(
        """SELECT id, title, description, predicted_severity, status, resolution_notes, created_at
           FROM bug_reports WHERE user_id = ? ORDER BY id DESC LIMIT ?""", (user_id, limit)).fetchall()
