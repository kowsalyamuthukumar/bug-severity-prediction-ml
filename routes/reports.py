"""Module 5: bug report management - list/search/filter, view, edit and delete reports."""
from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from routes.bug_reports import PLATFORMS, _validate_single_manual_item
from services import database, prediction, similarity

bp = Blueprint("reports", __name__)

STATUS_FILTERS = ("active",) + database.STATUSES
SORT_LABELS = {
    "newest": "Newest first",
    "oldest": "Oldest first",
    "severity": "Severity (Critical first)",
    "title": "Title (A to Z)",
}


def _valid_date(value):
    """Return value if it is a real YYYY-MM-DD date, else ''."""
    value = (value or "").strip()
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return value
    except ValueError:
        return ""


@bp.route("/reports")
@login_required
def reports_list():
    prefs = database.get_preferences(current_user.id)
    args = request.args
    filters = {
        "q": (args.get("q") or "").strip()[:100],
        "severity": args.get("severity") if args.get("severity") in database.SEVERITIES else "",
        "session": (args.get("session") or "").strip(),
        "platform": args.get("platform") if args.get("platform") in PLATFORMS else "",
        "date_from": _valid_date(args.get("date_from")),
        "date_to": _valid_date(args.get("date_to")),
        "sort": args.get("sort") if args.get("sort") in SORT_LABELS else "newest",
        "status": args.get("status") if args.get("status") in STATUS_FILTERS else "",
    }
    if filters["date_from"] and filters["date_to"] and filters["date_from"] > filters["date_to"]:
        flash("The “From” date is after the “To” date, so the date filter was ignored.", "warning")
        filters["date_from"] = filters["date_to"] = ""
    # A session id that does not belong to this user simply matches nothing
    try:
        page = max(1, int(args.get("page", 1)))
    except ValueError:
        page = 1

    per_page = prefs["page_size"]
    rows, total = database.search_reports(
        current_user.id, q=filters["q"], severity=filters["severity"], session_uid=filters["session"],
        platform=filters["platform"], date_from=filters["date_from"], date_to=filters["date_to"],
        sort=filters["sort"], page=page, per_page=per_page, status=filters["status"],
    )
    pages = max(1, -(-total // per_page))
    if page > pages:
        page = pages
        rows, total = database.search_reports(
            current_user.id, q=filters["q"], severity=filters["severity"], session_uid=filters["session"],
            platform=filters["platform"], date_from=filters["date_from"], date_to=filters["date_to"],
            sort=filters["sort"], page=page, per_page=per_page, status=filters["status"],
        )

    # query string for the pagination links (everything except page)
    keep = {k: v for k, v in filters.items() if v and not (k == "sort" and v == "newest")}
    active = any(v for k, v in filters.items() if k != "sort")
    return render_template(
        "reports.html",
        reports=rows, total=total, page=page, pages=pages, per_page=per_page,
        filters=filters, keep=keep, active_filters=active,
        sessions=database.list_analysis_sessions(current_user.id),
        platforms=PLATFORMS, sort_labels=SORT_LABELS, statuses=database.STATUSES,
        all_total=database.count_reports(current_user.id),
    )


def _get_or_404(report_id):
    report = database.get_bug_report_with_session(report_id, current_user.id)
    if report is None:
        abort(404)
    return report


@bp.route("/reports/<int:report_id>")
@login_required
def report_detail(report_id):
    report = _get_or_404(report_id)
    return render_template("report_detail.html", report=report, statuses=database.STATUSES,
                           similar=similarity.find_similar(report_id, current_user.id))


@bp.route("/reports/<int:report_id>/edit", methods=["GET", "POST"])
@login_required
def edit_report(report_id):
    report = _get_or_404(report_id)
    form = {
        "title": report["title"], "description": report["description"],
        "steps": "" if report["steps_to_reproduce"] == "Not specified" else report["steps_to_reproduce"],
        "expected": "" if report["expected_result"] == "Not specified" else report["expected_result"],
        "actual": "" if report["actual_result"] == "Not specified" else report["actual_result"],
        "platform": report["platform"], "additional": report["additional_info"] or "",
    }
    errors = {}

    if request.method == "POST":
        for key in form:
            form[key] = (request.form.get(key) or "").strip()
        if form["platform"] not in PLATFORMS:
            errors["platform"] = "Choose a platform from the list."
        item, item_errors = _validate_single_manual_item(form)
        errors.update(item_errors)

        if not errors:
            # Re-classify with the same workflow as new reports when the text that
            # the model reads has changed; otherwise keep the stored severity.
            old_text = prediction.compose_report_text(
                report["title"], report["description"], report["actual_result"])
            new_text = prediction.compose_report_text(item["title"], item["description"], item["actual"])
            new_severity, note = None, None
            if new_text != old_text:
                if prediction.is_model_available():
                    result = prediction.predict_many([new_text])[0]
                    if result.get("available") and result.get("severity"):
                        new_severity = result["severity"]
                        if new_severity != report["predicted_severity"]:
                            note = f"Severity re-evaluated: {report['predicted_severity'] or 'none'} → {new_severity}."
                        else:
                            note = f"Severity re-evaluated and unchanged ({new_severity})."
                else:
                    flash("The ML model is not available, so the stored severity was kept.", "warning")
            database.update_bug_report(report_id, current_user.id, item, predicted_severity=new_severity)
            flash("Bug report updated." + (f" {note}" if note else ""), "success")
            return redirect(url_for("reports.report_detail", report_id=report_id))

        flash("Please fix the highlighted fields and save again.", "danger")
        return render_template("report_edit.html", report=report, form=form, errors=errors,
                               platforms=PLATFORMS), 400

    return render_template("report_edit.html", report=report, form=form, errors=errors, platforms=PLATFORMS)


@bp.route("/reports/<int:report_id>/delete", methods=["POST"])
@login_required
def delete_report(report_id):
    deleted, session_removed = database.delete_bug_report(report_id, current_user.id)
    if not deleted:
        abort(404)
    msg = "Bug report deleted."
    if session_removed:
        msg += " Its analysis session had no other reports, so the empty session was removed too."
    flash(msg, "success")
    return redirect(url_for("reports.reports_list"))


def _safe_next(target, fallback):
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return fallback


@bp.route("/reports/<int:report_id>/status", methods=["POST"])
@login_required
def change_status(report_id):
    _get_or_404(report_id)
    status = request.form.get("status", "")
    notes = (request.form.get("resolution_notes") or "").strip()
    if status not in database.STATUSES:
        flash("Choose a valid status.", "danger")
    elif len(notes) > 2000:
        flash("Resolution notes are too long (maximum 2000 characters).", "danger")
    else:
        database.set_report_status(report_id, current_user.id, status, notes)
        flash(f"Bug #{report_id} marked as {status}.", "success")
    return redirect(_safe_next(request.form.get("next"), url_for("reports.report_detail", report_id=report_id)))


@bp.route("/fix-queue")
@login_required
def fix_queue():
    """Open and in-progress bugs, most severe first, oldest first within a severity."""
    prefs = database.get_preferences(current_user.id)
    severity = request.args.get("severity") if request.args.get("severity") in database.SEVERITIES else ""
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    per_page = prefs["page_size"]
    rows, total = database.search_reports(current_user.id, severity=severity, status="active",
                                          sort="priority", page=page, per_page=per_page)
    pages = max(1, -(-total // per_page))
    if page > pages:
        page = pages
        rows, total = database.search_reports(current_user.id, severity=severity, status="active",
                                              sort="priority", page=page, per_page=per_page)
    return render_template("fix_queue.html", items=rows, total=total, page=page, pages=pages,
                           severity=severity, counts=database.status_counts(current_user.id),
                           offset=(page - 1) * per_page)
