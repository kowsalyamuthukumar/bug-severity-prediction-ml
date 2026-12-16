"""Module 3: bug report submission (Manual batch entry + File Upload) and ML analysis."""
import io
import os
import re

import pandas as pd
from flask import Blueprint, current_app, jsonify, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from services import database, prediction

bp = Blueprint("bug_reports", __name__)

PLATFORMS = ["Windows", "macOS", "Linux", "Android", "iOS", "Web (any browser)", "Other"]
ALLOWED_EXTENSIONS = {".xlsx", ".xls", ".csv"}
MAX_BATCH_REPORTS = 500        # manual batch size (upload limits live in config.py)
MIN_REPORT_TEXT_CHARS = 5      # shortest report text that is considered meaningful
MIN_REPORT_ALPHA_CHARS = 3     # ...and it must contain real words, not just digits/symbols
TITLE_MAX = 150
TEXT_MAX = 5000

# Column-name aliases (matched case-insensitively; '_', '-', '.' and repeated spaces are ignored).
TITLE_ALIASES = (
    "bug title", "title", "summary", "issue title", "short description", "subject",
    "bug summary", "issue summary", "bug name",
)
DESCRIPTION_ALIASES = (
    "bug description", "description", "issue details", "problem statement",
    "long description", "details", "bug details", "issue description", "body", "desc",
)


def _validate_single_manual_item(raw, idx=None):
    prefix = f"Report #{idx}: " if idx is not None else ""
    title = str(raw.get("title") or "").strip()
    description = str(raw.get("description") or "").strip()
    steps = str(raw.get("steps") or "").strip()
    expected = str(raw.get("expected") or "").strip()
    actual = str(raw.get("actual") or "").strip()
    platform = str(raw.get("platform") or "").strip() or "Web (any browser)"
    additional = str(raw.get("additional") or "").strip()

    errors = {}
    if not title:
        errors["title"] = f"{prefix}Bug title is required."
    elif len(title) < 5:
        errors["title"] = f"{prefix}Bug title must be at least 5 characters."
    elif len(title) > 150:
        errors["title"] = f"{prefix}Bug title cannot exceed 150 characters."

    if not description:
        errors["description"] = f"{prefix}Bug description is required."
    elif len(description) < 10:
        errors["description"] = f"{prefix}Bug description must be at least 10 characters."
    elif len(description) > 5000:
        errors["description"] = f"{prefix}Bug description cannot exceed 5000 characters."

    if len(steps) > 5000:
        errors["steps"] = f"{prefix}Steps to reproduce cannot exceed 5000 characters."
    if len(expected) > 2000:
        errors["expected"] = f"{prefix}Expected result cannot exceed 2000 characters."
    if len(actual) > 2000:
        errors["actual"] = f"{prefix}Actual result cannot exceed 2000 characters."
    if platform not in PLATFORMS:
        platform = "Other"
    if len(additional) > 3000:
        errors["additional"] = f"{prefix}Additional information cannot exceed 3000 characters."

    item = {
        "title": title,
        "description": description,
        "steps": steps or "Not specified",
        "expected": expected or "Not specified",
        "actual": actual or "Not specified",
        "platform": platform,
        "additional": additional or None,
    }
    return item, errors


def _normalise_name(name):
    """'Bug_Title ' -> 'bug title' (case, underscores, dashes, dots and spacing ignored)."""
    return re.sub(r"\s+", " ", re.sub(r"[_\-.]+", " ", str(name).lower())).strip()


def _decode_csv_bytes(raw):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _detect_delimiter(text):
    """Choose , ; tab or | by counting them in the header line (outside quotes).

    A header with none of them (e.g. a single-column file) uses the default comma,
    so single-column files are never split by accident.
    """
    header = text.lstrip("\ufeff").split("\n", 1)[0]
    counts = {d: 0 for d in (",", ";", "\t", "|")}
    in_quotes = False
    for ch in header:
        if ch == '"':
            in_quotes = not in_quotes
        elif not in_quotes and ch in counts:
            counts[ch] += 1
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else ","


def _read_csv(raw):
    text = _decode_csv_bytes(raw)
    return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, sep=_detect_delimiter(text))


def _read_uploaded_dataframe(file_storage):
    """Validate and parse an uploaded .xlsx, .xls, or .csv file using Pandas."""
    if not file_storage or not file_storage.filename:
        raise ValueError("Please choose an Excel (.xlsx, .xls) or CSV (.csv) file to upload.")

    filename = secure_filename(file_storage.filename) or "uploaded_reports"
    ext = os.path.splitext(file_storage.filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            "Unsupported file format. Please upload an Excel (.xlsx, .xls) or CSV (.csv) file."
        )

    raw = file_storage.stream.read()
    if len(raw) == 0:
        raise ValueError("The uploaded file is empty.")
    max_mb = current_app.config["UPLOAD_MAX_MB"]
    if len(raw) > max_mb * 1024 * 1024:
        raise ValueError(f"The file exceeds the {max_mb} MB size limit.")

    try:
        if ext == ".csv":
            df = _read_csv(raw)
        elif ext == ".xlsx":
            df = pd.read_excel(io.BytesIO(raw), dtype=str, keep_default_na=False, engine="openpyxl")
        else:
            df = pd.read_excel(io.BytesIO(raw), dtype=str, keep_default_na=False, engine="xlrd")
    except Exception as exc:
        raise ValueError(f"Could not read '{filename}'. Make sure it is a valid spreadsheet ({exc}).")

    if len(df.columns) < 1:
        raise ValueError("The uploaded file has no columns.")
    df.columns = [str(c).strip() or f"Column {i + 1}" for i, c in enumerate(df.columns)]

    # Normalise every cell to a stripped string and drop completely empty rows
    cleaned_df = df.apply(lambda col: col.map(lambda v: "" if v is None else str(v).strip()))
    non_empty_mask = cleaned_df.apply(lambda row: any(bool(v) for v in row), axis=1)
    cleaned_df = cleaned_df[non_empty_mask].reset_index(drop=True)

    if cleaned_df.empty:
        raise ValueError("The uploaded file contains no data rows.")
    max_rows = current_app.config["UPLOAD_MAX_ROWS"]
    if len(cleaned_df) > max_rows:
        raise ValueError(f"This file has {len(cleaned_df):,} rows. Please upload at most {max_rows:,} bug reports per file.")

    return filename, cleaned_df


def _is_meaningful_text(value):
    """A usable bug-report text: long enough and made of real words (not digits/symbols)."""
    value = (value or "").strip()
    return len(value) >= MIN_REPORT_TEXT_CHARS and sum(ch.isalpha() for ch in value) >= MIN_REPORT_ALPHA_CHARS


def _looks_numeric(value):
    try:
        float(value.replace(",", ""))
        return True
    except ValueError:
        return False


def _column_profile(series):
    """Describe one column so the UI can tell text columns from numbers/IDs/dates."""
    values = [v for v in series.tolist() if v != ""]
    n = len(values)
    if n == 0:
        return {"non_empty": 0, "valid_count": 0, "avg_length": 0, "numeric_share": 0.0, "text_like": False}
    numeric_share = sum(_looks_numeric(v) for v in values) / n
    multiword_share = sum(len(v.split()) >= 2 for v in values) / n
    alpha_ratio = sum(
        (sum(ch.isalpha() for ch in v) / max(1, len(v.replace(" ", "")))) for v in values
    ) / n
    valid_count = sum(_is_meaningful_text(v) for v in series.tolist())
    text_like = numeric_share < 0.3 and multiword_share >= 0.6 and alpha_ratio >= 0.5 and valid_count > 0
    return {
        "non_empty": n,
        "valid_count": int(valid_count),
        "avg_length": round(sum(len(v) for v in values) / n, 1),
        "numeric_share": round(numeric_share, 2),
        "text_like": bool(text_like),
    }


def _first_alias_match(columns, aliases, exclude=()):
    """Return the first column whose normalised name equals an alias (alias order = priority)."""
    lookup = {}
    for col in columns:
        if col in exclude:
            continue
        lookup.setdefault(_normalise_name(col), col)
    for alias in aliases:
        if alias in lookup:
            return lookup[alias]
    return ""


def _suggest_mapping(columns, profiles):
    """Pick a starting column mapping. The user can always change it.

    Returns (title_col, text_col, note). title_col may be '' (no separate title);
    text_col is the column used as the bug description / complete report text.
    """
    text_like = [c for c in columns if profiles[c]["text_like"]]
    title_alias = _first_alias_match(columns, TITLE_ALIASES)
    desc_alias = _first_alias_match(columns, DESCRIPTION_ALIASES, exclude=(title_alias,) if title_alias else ())

    if title_alias and desc_alias:
        return title_alias, desc_alias, "Both a title column and a description column were detected."

    if desc_alias:
        return "", desc_alias, ("No separate title column was found. The description column will be used "
                                "as the complete bug report text.")

    if title_alias:
        others = [c for c in text_like if c != title_alias]
        if others:
            best = max(others, key=lambda c: profiles[c]["avg_length"])
            return title_alias, best, ("A title-like column and another text column were detected. "
                                       "Check the mapping below and change it if needed.")
        return "", title_alias, ("Only one text column was found (" + title_alias + "). It will be used as "
                                 "the complete bug report text.")

    if len(text_like) == 1:
        return "", text_like[0], ("Only one suitable text column was found (" + text_like[0] + "). It will be "
                                  "used as the complete bug report text.")
    if len(text_like) > 1:
        best = max(text_like, key=lambda c: profiles[c]["avg_length"])
        return "", best, ("No standard title/description column names were found. The longest text column was "
                          "suggested as the report text. Please check the mapping.")
    return "", "", ""


def _build_upload_items(df, title_col, text_col, platform_col=None):
    """Turn mapped columns into report items. Returns (items, skipped_rows, title_fallbacks).

    Rows whose report text is empty/meaningless are skipped (never invented).
    If a row has no title, the report's own text (shortened) is shown as its title.
    """
    items, skipped, fallbacks = [], 0, 0
    for row in df.to_dict(orient="records"):
        text = str(row.get(text_col, "") or "").strip()
        title = str(row.get(title_col, "") or "").strip() if title_col else ""
        if not _is_meaningful_text(text):
            skipped += 1
            continue
        if not title:
            fallbacks += 1
            title = text if len(text) <= TITLE_MAX else text[: TITLE_MAX - 1].rstrip() + "…"
        platform = str(row.get(platform_col, "") or "").strip() if platform_col else ""
        items.append({
            "title": title[:TITLE_MAX],
            "description": text[:TEXT_MAX],
            "platform": platform if platform in PLATFORMS else "Other",
        })
    return items, skipped, fallbacks


def _classify_items(items):
    """Shared prediction workflow for manual entry and file upload.

    Each item needs title/description (and optionally actual). Returns
    (items_with_severity, error_message_or_None).
    """
    texts = [
        prediction.compose_report_text(i["title"], i["description"], i.get("actual"))
        for i in items
    ]
    results = prediction.predict_many(texts)
    for item, res in zip(items, results):
        if not res.get("available") or not res.get("severity"):
            return None, res.get("message") or "ML prediction failed."
        item["predicted_severity"] = res["severity"]
    return items, None


def _session_payload(session_row, duplicate=False, skipped_rows=0, title_fallbacks=0):
    return {
        "ok": True,
        "duplicate": duplicate,
        "analysis_uid": session_row["analysis_uid"],
        "submission_method": session_row["submission_method"],
        "total_reports": session_row["total_reports"],
        "critical_count": session_row["critical_count"],
        "major_count": session_row["major_count"],
        "minor_count": session_row["minor_count"],
        "skipped_rows": skipped_rows,
        "title_fallbacks": title_fallbacks,
        "message": "Analysis Completed Successfully!",
        "redirect_url": url_for("predictions.predict_severity"),
    }


@bp.route("/bugs/new", methods=["GET"])
@login_required
def submit_bug():
    return render_template("submit_bug.html", platforms=PLATFORMS,
                           default_platform=database.get_preferences(current_user.id)["default_platform"],
                           upload_max_mb=current_app.config["UPLOAD_MAX_MB"],
                           upload_max_rows=current_app.config["UPLOAD_MAX_ROWS"])


@bp.route("/bugs/analyse-manual", methods=["POST"])
@login_required
def analyse_manual_batch():
    payload = request.get_json(silent=True) or {}
    request_token = str(payload.get("request_token") or "").strip() or None

    if request_token:
        existing = database.get_session_by_request_token(current_user.id, request_token)
        if existing is not None:
            return jsonify(_session_payload(existing, duplicate=True)), 200

    raw_reports = payload.get("reports")
    if not isinstance(raw_reports, list) or not raw_reports:
        return jsonify({"ok": False, "message": "Add at least one bug report before starting analysis."}), 400
    if len(raw_reports) > MAX_BATCH_REPORTS:
        return jsonify({"ok": False, "message": f"Maximum {MAX_BATCH_REPORTS} reports per batch."}), 400

    if not prediction.is_model_available():
        status = prediction.model_status()
        return jsonify({"ok": False, "message": status["message"]}), 503

    validated_items = []
    for idx, raw in enumerate(raw_reports, start=1):
        if not isinstance(raw, dict):
            return jsonify({"ok": False, "message": f"Report #{idx} format is invalid."}), 400
        item, errors = _validate_single_manual_item(raw, idx=idx)
        if errors:
            first_err = next(iter(errors.values()))
            return jsonify({"ok": False, "message": first_err, "errors": errors}), 400
        validated_items.append(item)

    validated_items, ml_error = _classify_items(validated_items)
    if ml_error:
        return jsonify({"ok": False, "message": ml_error}), 503

    try:
        session_row, duplicate = database.create_analysis_session_with_reports(
            user_id=current_user.id,
            submission_method="Manual",
            items=validated_items,
            request_token=request_token,
        )
    except Exception:
        return jsonify({"ok": False, "message": "Could not save analysis results. Please try again."}), 500

    return jsonify(_session_payload(session_row, duplicate=duplicate)), (200 if duplicate else 201)


@bp.route("/bugs/upload/preview", methods=["POST"])
@login_required
def preview_upload():
    try:
        filename, df = _read_uploaded_dataframe(request.files.get("file"))
    except ValueError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 400

    columns = list(df.columns)
    profiles = {c: _column_profile(df[c]) for c in columns}

    if not any(p["text_like"] for p in profiles.values()):
        shown = ", ".join(columns[:8]) + (" …" if len(columns) > 8 else "")
        return jsonify({
            "ok": False,
            "code": "no_text_columns",
            "message": (
                "No bug report text was found in this file. Its columns (" + shown + ") contain numbers, "
                "IDs, dates or very short values. BugSeverity AI classifies severity from written bug "
                "report text (a title and/or description), so it cannot directly analyse numerical "
                "software-metrics datasets. Upload a file that has a column with bug summaries or descriptions."
            ),
        }), 422

    title_col, text_col, note = _suggest_mapping(columns, profiles)
    preview_rows = [
        {c: (v if len(v) <= 400 else v[:397] + "...") for c, v in row.items()}
        for row in df.head(8).to_dict(orient="records")
    ]

    return jsonify({
        "ok": True,
        "filename": filename,
        "columns": columns,
        "column_info": profiles,
        "suggested_title": title_col,
        "suggested_description": text_col,
        "mapping_note": note,
        "total_rows": int(len(df)),
        "preview_rows": preview_rows,
    })


@bp.route("/bugs/upload/analyse", methods=["POST"])
@login_required
def analyse_uploaded_file():
    request_token = (request.form.get("request_token") or "").strip() or None
    if request_token:
        existing = database.get_session_by_request_token(current_user.id, request_token)
        if existing is not None:
            return jsonify(_session_payload(existing, duplicate=True)), 200

    try:
        filename, df = _read_uploaded_dataframe(request.files.get("file"))
    except ValueError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 400

    title_col = (request.form.get("title_col") or "").strip()          # optional
    text_col = (request.form.get("description_col") or "").strip()     # required
    if not text_col:
        return jsonify({"ok": False, "message": "Select the column that contains the bug description (or the complete bug report text)."}), 400
    if text_col not in df.columns or (title_col and title_col not in df.columns):
        return jsonify({"ok": False, "message": "Selected column names were not found in the uploaded file."}), 400
    if title_col and title_col == text_col:
        return jsonify({"ok": False, "message": "Bug Title and Bug Description must be different columns. To use a single column as the whole report, set the Bug Title column to “None”."}), 400

    if not prediction.is_model_available():
        status = prediction.model_status()
        return jsonify({"ok": False, "message": status["message"]}), 503

    platform_col = next((c for c in df.columns if _normalise_name(c) in ("platform", "os", "operating system")), None)
    items, skipped, fallbacks = _build_upload_items(df, title_col, text_col, platform_col)
    if not items:
        return jsonify({"ok": False, "message": "No valid bug reports were found in the selected column. Rows need real text (at least 5 characters including letters). Choose a different column."}), 400

    for item in items:
        item["steps"] = "Imported from file"
        item["expected"] = "Not specified"
        item["actual"] = "Not specified"
        item["additional"] = f"Imported from {filename}"

    items, ml_error = _classify_items(items)
    if ml_error:
        return jsonify({"ok": False, "message": ml_error}), 503

    try:
        session_row, duplicate = database.create_analysis_session_with_reports(
            user_id=current_user.id,
            submission_method="File Upload",
            items=items,
            source_filename=filename,
            request_token=request_token,
        )
    except Exception:
        return jsonify({"ok": False, "message": "Could not save uploaded analysis results. Please try again."}), 500

    return jsonify(_session_payload(session_row, duplicate=duplicate,
                                    skipped_rows=skipped, title_fallbacks=fallbacks)), (200 if duplicate else 201)
