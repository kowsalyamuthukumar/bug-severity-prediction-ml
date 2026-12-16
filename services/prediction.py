"""Severity prediction service.

Loads the trained scikit-learn TF-IDF + Logistic Regression pipeline from
``models/severity_model.joblib`` (training automatically from the demonstration
dataset if the model artifact is missing) and exposes prediction + model
status helpers to the Flask routes.
"""
import json
import os
import re

SEVERITY_LABELS = ("Critical", "Major", "Minor")

_model = None
_model_path = None
_model_metrics = None
_load_error = None


def _metrics_path_for(model_path):
    return os.path.join(os.path.dirname(model_path), "model_metrics.json")


def _clean_text(text):
    return re.sub(r"\s+", " ", (text or "")).strip()


def configure(model_path):
    global _model_path
    _model_path = model_path
    _load_model()


def _load_model():
    """Load the trained pipeline if the file exists (auto-training if missing)."""
    global _model, _model_metrics, _load_error
    _model, _model_metrics, _load_error = None, None, None
    if not _model_path:
        return

    if not os.path.isfile(_model_path):
        try:
            from ml.train_model import DEFAULT_DATASET_PATH, train_and_save

            if os.path.isfile(DEFAULT_DATASET_PATH):
                train_and_save(
                    dataset_path=DEFAULT_DATASET_PATH,
                    model_path=_model_path,
                    metrics_path=_metrics_path_for(_model_path),
                )
        except Exception as exc:
            _load_error = str(exc)
            return

    try:
        import joblib

        _model = joblib.load(_model_path)
    except Exception as exc:  # corrupt/incompatible file must not crash the app
        _load_error = str(exc)
        return

    metrics_path = _metrics_path_for(_model_path)
    if os.path.isfile(metrics_path):
        try:
            with open(metrics_path, "r", encoding="utf-8") as fh:
                _model_metrics = json.load(fh)
        except Exception:
            _model_metrics = None


def is_model_available():
    return _model is not None


def model_status():
    if _model is not None:
        return {
            "available": True,
            "message": "Trained TF-IDF + Logistic Regression model loaded.",
            "metrics": _model_metrics,
        }
    if _load_error:
        return {
            "available": False,
            "message": "A model file was found but could not be loaded.",
            "metrics": None,
        }
    return {
        "available": False,
        "message": "ML integration is pending. No trained model has been added yet.",
        "metrics": None,
    }


_PLACEHOLDER_VALUES = {"", "not specified", "n/a", "none"}


def compose_report_text(title, description, actual=None):
    """Build the single text string fed to the model.

    Both manual entry and file upload use this, so they share one workflow.
    Parts that were not supplied are left out (never padded with placeholders).
    Format matches the training data: "<title>. <description>".
    """
    title = _clean_text(title)
    description = _clean_text(description)
    actual = _clean_text(actual)
    if actual.lower() in _PLACEHOLDER_VALUES:
        actual = ""
    if title and description:
        text = f"{title}. {description}"
    else:
        text = title or description
    if actual:
        text = f"{text} {actual}".strip()
    return text


def predict_many(texts):
    """Classify many texts with one model call. Returns one result dict per text.

    Result dicts have the same shape as ``predict``. Nothing is invented:
    if the model is unavailable every result says so.
    """
    texts = [_clean_text(t) for t in texts]
    if _model is None:
        msg = model_status()["message"]
        return [{"available": False, "severity": None, "confidence": None,
                 "probabilities": None, "message": msg} for _ in texts]
    if not texts:
        return []

    labels = [str(x) for x in _model.predict(texts)]
    prob_rows = None
    if hasattr(_model, "predict_proba"):
        try:
            prob_rows = _model.predict_proba(texts)
        except Exception:
            prob_rows = None

    results = []
    for i, label in enumerate(labels):
        if label not in SEVERITY_LABELS:
            results.append({"available": False, "severity": None, "confidence": None,
                            "probabilities": None,
                            "message": "The loaded model returned an unsupported label."})
            continue
        confidence = probabilities = None
        if prob_rows is not None:
            class_map = {str(c): float(pr) for c, pr in zip(_model.classes_, prob_rows[i])}
            probabilities = {sev: class_map.get(sev, 0.0) for sev in SEVERITY_LABELS}
            confidence = float(max(prob_rows[i]))
        results.append({"available": True, "severity": label, "confidence": confidence,
                        "probabilities": probabilities, "message": "Prediction complete."})
    return results


def predict(text):
    """Return prediction dictionary including severity, confidence, and probabilities."""
    status = model_status()
    if _model is None:
        return {
            "available": False,
            "severity": None,
            "confidence": None,
            "probabilities": None,
            "message": status["message"],
        }

    cleaned = _clean_text(text)
    if not cleaned:
        return {
            "available": False,
            "severity": None,
            "confidence": None,
            "probabilities": None,
            "message": "Bug description cannot be empty.",
        }

    label = str(_model.predict([cleaned])[0])
    if label not in SEVERITY_LABELS:
        return {
            "available": False,
            "severity": None,
            "confidence": None,
            "probabilities": None,
            "message": "The loaded model returned an unsupported label.",
        }

    confidence = None
    probabilities = None
    if hasattr(_model, "predict_proba"):
        try:
            raw_probs = _model.predict_proba([cleaned])[0]
            class_map = {
                str(cls): float(prob)
                for cls, prob in zip(_model.classes_, raw_probs)
            }
            probabilities = {
                sev: class_map.get(sev, 0.0) for sev in SEVERITY_LABELS
            }
            confidence = float(max(raw_probs))
        except Exception:
            confidence = None
            probabilities = None

    return {
        "available": True,
        "severity": label,
        "confidence": confidence,
        "probabilities": probabilities,
        "message": "Prediction complete.",
    }
