"""Application configuration for BugSeverity AI."""
import os
import secrets

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)


def _load_secret_key():
    """Use SECRET_KEY from the environment; otherwise create and reuse a
    random key stored in instance/secret_key.txt (safe for local development)."""
    env_key = os.environ.get("SECRET_KEY")
    if env_key:
        return env_key
    key_file = os.path.join(INSTANCE_DIR, "secret_key.txt")
    if os.path.exists(key_file):
        with open(key_file, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    key = secrets.token_hex(32)
    with open(key_file, "w", encoding="utf-8") as fh:
        fh.write(key)
    return key


def _env_int(name, default):
    try:
        return max(1, int(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


class Config:
    SECRET_KEY = _load_secret_key()
    DATABASE = os.environ.get("DATABASE_PATH", os.path.join(INSTANCE_DIR, "bugseverity.db"))
    MODEL_PATH = os.path.join(BASE_DIR, "models", "severity_model.joblib")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    REMEMBER_COOKIE_HTTPONLY = True
    WTF_CSRF_TIME_LIMIT = None  # token valid for the whole session
    # Upload limits (override with environment variables, e.g. $env:UPLOAD_MAX_MB = "100")
    UPLOAD_MAX_MB = _env_int("UPLOAD_MAX_MB", 50)          # largest CSV/Excel file
    UPLOAD_MAX_ROWS = _env_int("UPLOAD_MAX_ROWS", 5000)    # most bug reports in one uploaded file
    MAX_CONTENT_LENGTH = (UPLOAD_MAX_MB + 1) * 1024 * 1024  # request limit (file + form overhead)
