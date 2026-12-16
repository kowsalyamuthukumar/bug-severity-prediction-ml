"""BugSeverity AI - application entry point."""
from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import CSRFError

from config import Config
from extensions import csrf, login_manager
from services import database, prediction
from services.user import load_user


def create_app(config_overrides=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    csrf.init_app(app)
    login_manager.user_loader(load_user)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please sign in to continue."
    login_manager.login_message_category = "warning"

    database.init_app(app)
    prediction.configure(app.config["MODEL_PATH"])

    from routes.auth import bp as auth_bp
    from routes.dashboard import bp as dashboard_bp
    from routes.bug_reports import bp as bug_bp
    from routes.predictions import bp as pred_bp
    from routes.history import bp as history_bp
    from routes.reports import bp as reports_bp
    for bp in (auth_bp, dashboard_bp, bug_bp, pred_bp, history_bp, reports_bp):
        app.register_blueprint(bp)

    @app.errorhandler(413)
    def file_too_large(_e):
        msg = f"The uploaded file exceeds the {app.config['UPLOAD_MAX_MB']} MB limit."
        if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.accept_mimetypes.best == "application/json":
            return jsonify({"ok": False, "message": msg}), 413
        return render_template("error.html", code=413, message=msg), 413

    @app.context_processor
    def inject_preferences():
        """Make the signed-in user's preferences available to every template as `prefs`."""
        from flask_login import current_user
        if current_user.is_authenticated:
            return {"prefs": database.get_preferences(current_user.id),
                    "queue_active": database.status_counts(current_user.id)["active"]}
        return {"prefs": database.PREFERENCE_DEFAULTS, "queue_active": 0}

    @app.errorhandler(CSRFError)
    def csrf_error(_e):
        return render_template("error.html", code=400,
                               message="Your session expired or the form was invalid. Go back, refresh the page and try again."), 400

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("error.html", code=404, message="That page does not exist."), 404

    @app.errorhandler(500)
    def server_error(_e):
        return render_template("error.html", code=500, message="Something went wrong on our side. Please try again."), 500

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Cache-Control", "no-store" if resp.mimetype == "text/html" else "public, max-age=300")
        return resp

    return app


app = create_app()

if __name__ == "__main__":
    print("\n  BugSeverity AI is running at  http://127.0.0.1:5000\n")
    app.run(host="127.0.0.1", port=5000, debug=False)
