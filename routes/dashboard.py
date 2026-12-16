"""Module 2: dashboard with real database values only."""
from flask import Blueprint, render_template
from flask_login import current_user, login_required

from services import database, prediction

bp = Blueprint("dashboard", __name__)


@bp.route("/dashboard")
@login_required
def dashboard():
    uid = current_user.id
    counts = database.severity_counts(uid)
    return render_template(
        "dashboard.html",
        total=database.count_reports(uid),
        counts=counts,
        predicted_total=sum(counts.values()),
        sessions=database.recent_session_summaries(uid, database.get_preferences(uid)["recent_sessions"]),
        session_total=database.count_analysis_sessions(uid),
        model=prediction.model_status(),
        queue=database.status_counts(uid),
        next_bug=(database.search_reports(uid, status="active", sort="priority", per_page=1)[0] or [None])[0],
    )
