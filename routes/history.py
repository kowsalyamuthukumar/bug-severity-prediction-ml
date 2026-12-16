"""Module 4b: History of past analysis sessions and per-session exports."""
from datetime import datetime

from flask import Blueprint, abort, flash, render_template, request
from flask_login import current_user, login_required

from services import database, exporter

bp = Blueprint("history", __name__)


def _valid_date(value):
    value = (value or "").strip()
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return value
    except ValueError:
        return ""


@bp.route("/history")
@login_required
def history_list():
    args = request.args
    filters = {
        "date_from": _valid_date(args.get("date_from")),
        "date_to": _valid_date(args.get("date_to")),
        "severity": args.get("severity") if args.get("severity") in database.SEVERITIES else "",
        "method": args.get("method") if args.get("method") in ("Manual", "File Upload") else "",
        "q": (args.get("q") or "").strip()[:100],
    }
    if filters["date_from"] and filters["date_to"] and filters["date_from"] > filters["date_to"]:
        flash("The “From” date is after the “To” date, so the date filter was ignored.", "warning")
        filters["date_from"] = filters["date_to"] = ""

    sessions = database.search_analysis_sessions(current_user.id, **filters)
    latest = database.latest_analysis_session(current_user.id)
    return render_template(
        "history.html",
        sessions=sessions,
        latest_uid=latest["analysis_uid"] if latest else None,
        filters=filters,
        active_filters=any(filters.values()),
        all_total=database.count_analysis_sessions(current_user.id),
    )


@bp.route("/history/<analysis_uid>")
@login_required
def history_detail(analysis_uid):
    session_row = database.get_analysis_session_by_uid(analysis_uid, current_user.id)
    if session_row is None:
        abort(404)

    grouped = database.grouped_session_reports(session_row["id"], current_user.id)
    latest = database.latest_analysis_session(current_user.id)
    is_latest = bool(latest and latest["analysis_uid"] == session_row["analysis_uid"])
    return render_template(
        "history_detail.html",
        session=session_row,
        grouped=grouped,
        is_latest=is_latest,
    )


@bp.route("/history/<analysis_uid>/export/<fmt>")
@login_required
def export_history_session(analysis_uid, fmt):
    if fmt.lower() not in ("pdf", "docx", "xlsx", "csv"):
        abort(404)
    session_row = database.get_analysis_session_by_uid(analysis_uid, current_user.id)
    if session_row is None:
        abort(404)
    reports = database.session_reports(session_row["id"], current_user.id)
    return exporter.export_session_response(session_row, reports, fmt)
