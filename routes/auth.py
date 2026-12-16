"""Module 1: registration, login, logout."""
import re
from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from services import database
from services.user import User

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _safe_next(target):
    """Only allow relative redirects (prevents open-redirect attacks)."""
    if not target:
        return None
    parsed = urlparse(target)
    if parsed.netloc or parsed.scheme or not target.startswith("/") or target.startswith("//"):
        return None
    return target


@bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.dashboard"))
    return redirect(url_for("auth.login"))


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.dashboard"))

    form = {"name": "", "email": ""}
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        form.update(name=name, email=email)

        errors = []
        if len(name) < 2 or len(name) > 80:
            errors.append("Enter your full name (2 to 80 characters).")
        if not EMAIL_RE.match(email) or len(email) > 120:
            errors.append("Enter a valid email address.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        elif not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
            errors.append("Password must contain at least one letter and one number.")
        if password != confirm:
            errors.append("Passwords do not match.")
        if not errors and database.get_user_by_email(email):
            errors.append("An account with this email already exists. Try signing in instead.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("register.html", form=form), 400

        database.create_user(name, email, generate_password_hash(password))
        flash("Account created. Sign in with your new credentials.", "success")
        return redirect(url_for("auth.login"))

    return render_template("register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.dashboard"))

    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Enter both your email and password.", "danger")
            return render_template("login.html", email=email), 400

        row = database.get_user_by_email(email)
        if row is None or not check_password_hash(row["password_hash"], password):
            flash("Incorrect email or password.", "danger")
            return render_template("login.html", email=email), 401

        login_user(User(row))
        flash(f"Welcome back, {row['name'].split()[0]}.", "success")
        return redirect(_safe_next(request.args.get("next")) or url_for("dashboard.dashboard"))

    return render_template("login.html", email=email)


def _password_errors(password, confirm):
    errors = []
    if len(password) < 8:
        errors.append("New password must be at least 8 characters long.")
    elif not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
        errors.append("New password must contain at least one letter and one number.")
    if password != confirm:
        errors.append("New password and confirmation do not match.")
    return errors


def _render_profile(status=200, **overrides):
    """Render the profile & settings page (forms keep what the user typed on errors)."""
    from routes.bug_reports import PLATFORMS
    user_row = database.get_user_by_id(current_user.id)
    ctx = {
        "user": user_row or current_user,
        "profile_form": {"name": user_row["name"], "email": user_row["email"]},
        "report_total": database.count_reports(current_user.id),
        "session_total": database.count_analysis_sessions(current_user.id),
        "platforms": PLATFORMS,
        "page_size_choices": database.PAGE_SIZE_CHOICES,
        "recent_session_choices": database.RECENT_SESSION_CHOICES,
        "severities": database.SEVERITIES,
        "active_section": "profile",
    }
    ctx.update(overrides)
    return render_template("profile.html", **ctx), status


@bp.route("/profile")
@login_required
def profile():
    return _render_profile()


@bp.route("/profile/update", methods=["POST"])
@login_required
def update_profile():
    user_row = database.get_user_by_id(current_user.id)
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    current_password = request.form.get("current_password", "")

    errors = []
    if len(name) < 2 or len(name) > 80:
        errors.append("Enter your full name (2 to 80 characters).")
    if not EMAIL_RE.match(email) or len(email) > 120:
        errors.append("Enter a valid email address.")
    email_changed = email != user_row["email"]
    if not errors and email_changed:
        owner = database.get_user_by_email(email)
        if owner is not None and owner["id"] != user_row["id"]:
            errors.append("That email address is already used by another account.")
        elif not current_password or not check_password_hash(user_row["password_hash"], current_password):
            errors.append("Enter your current password to change your email address.")

    if errors:
        for e in errors:
            flash(e, "danger")
        return _render_profile(400, profile_form={"name": name, "email": email}, active_section="profile")

    if name == user_row["name"] and not email_changed:
        flash("No changes to save.", "info")
        return redirect(url_for("auth.profile"))
    try:
        database.update_user_profile(user_row["id"], name, email)
    except Exception:
        flash("Your profile could not be saved. Please try again.", "danger")
        return _render_profile(500, profile_form={"name": name, "email": email})
    flash("Profile updated.", "success")
    return redirect(url_for("auth.profile"))


@bp.route("/profile/password", methods=["POST"])
@login_required
def change_password():
    user_row = database.get_user_by_id(current_user.id)
    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")

    errors = []
    if not check_password_hash(user_row["password_hash"], current_password):
        errors.append("Your current password is incorrect.")
    errors += _password_errors(new_password, confirm)
    if not errors and check_password_hash(user_row["password_hash"], new_password):
        errors.append("Choose a new password that is different from the current one.")

    if errors:
        for e in errors:
            flash(e, "danger")
        return _render_profile(400, active_section="password")

    database.update_user_password(user_row["id"], generate_password_hash(new_password))
    flash("Password changed successfully.", "success")
    return redirect(url_for("auth.profile"))


@bp.route("/profile/preferences", methods=["POST"])
@login_required
def update_preferences():
    from routes.bug_reports import PLATFORMS
    try:
        prefs = {
            "default_platform": request.form.get("default_platform", ""),
            "page_size": int(request.form.get("page_size", "")),
            "recent_sessions": int(request.form.get("recent_sessions", "")),
            "default_tab": request.form.get("default_tab", ""),
        }
    except ValueError:
        prefs = None
    if (prefs is None or prefs["default_platform"] not in PLATFORMS
            or prefs["page_size"] not in database.PAGE_SIZE_CHOICES
            or prefs["recent_sessions"] not in database.RECENT_SESSION_CHOICES
            or prefs["default_tab"] not in database.SEVERITIES):
        flash("One of the preference values was not valid. Nothing was changed.", "danger")
        return _render_profile(400, active_section="preferences")

    database.save_preferences(current_user.id, prefs)
    flash("Preferences saved.", "success")
    return redirect(url_for("auth.profile"))


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))
