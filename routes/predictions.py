"""Module 4: Severity Prediction (Latest Analysis Session) and multi-format export."""
from flask import Blueprint, abort, flash, render_template, request
from flask_login import current_user, login_required

from services import database, exporter, prediction

bp = Blueprint("predictions", __name__)


@bp.route("/predict", methods=["GET", "POST"])
@login_required
def predict_severity():
    uid = current_user.id
    session_row = database.latest_analysis_session(uid)

    if session_row is not None:
        grouped = database.grouped_session_reports(session_row["id"], uid)
        counts = {
            "Critical": len(grouped["Critical"]),
            "Major": len(grouped["Major"]),
            "Minor": len(grouped["Minor"]),
        }
        total_analysed = sum(counts.values())
    else:
        grouped = {"Critical": [], "Major": [], "Minor": []}
        counts = {"Critical": 0, "Major": 0, "Minor": 0}
        total_analysed = 0

    quick_text, quick_result, status_code = "", None, 200
    if request.method == "POST":
        quick_text = request.form.get("description", "").strip()
        if len(quick_text) < 10:
            flash("Enter a bug description of at least 10 characters.", "danger")
            status_code = 400
        elif len(quick_text) > 5000:
            flash("The description is too long (maximum 5000 characters).", "danger")
            status_code = 400
        else:
            quick_result = prediction.predict(quick_text)

    return (
        render_template(
            "predict_severity.html",
            session=session_row,
            grouped=grouped,
            counts=counts,
            total_analysed=total_analysed,
            model=prediction.model_status(),
            quick_text=quick_text,
            quick_result=quick_result,
        ),
        status_code,
    )


@bp.route("/predict/export/<fmt>")
@login_required
def export_current_report(fmt):
    if fmt.lower() not in ("pdf", "docx", "xlsx", "csv"):
        abort(404)
    session_row = database.latest_analysis_session(current_user.id)
    if session_row is None:
        abort(404)
    reports = database.session_reports(session_row["id"], current_user.id)
    return exporter.export_session_response(session_row, reports, fmt)
