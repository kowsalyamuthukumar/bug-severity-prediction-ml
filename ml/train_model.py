"""Training pipeline for BugSeverity AI.

Trains a scikit-learn TF-IDF + Logistic Regression classifier on the
demonstration dataset (data/bug_reports_dataset.csv) and saves the trained
pipeline to models/severity_model.joblib along with evaluation metadata in
models/model_metrics.json.
"""
import csv
import json
import os
import re
from collections import Counter

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_DATASET_PATH = os.path.join(BASE_DIR, "data", "bug_reports_dataset.csv")
DEFAULT_MODEL_PATH = os.path.join(BASE_DIR, "models", "severity_model.joblib")
DEFAULT_METRICS_PATH = os.path.join(BASE_DIR, "models", "model_metrics.json")

SEVERITY_LABELS = ("Critical", "Major", "Minor")


def clean_text(text):
    """Normalize whitespace and trim raw bug report text."""
    if not isinstance(text, str):
        return ""
    text = re.sub(r"\s+", " ", text).strip()
    return text


def build_pipeline():
    """Construct the scikit-learn TF-IDF + LogisticRegression pipeline."""
    return Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(
                    lowercase=True,
                    stop_words="english",
                    ngram_range=(1, 2),
                    sublinear_tf=True,
                    min_df=1,
                    max_features=6000,
                ),
            ),
            (
                "clf",
                LogisticRegression(
                    max_iter=1000,
                    C=2.5,
                    class_weight="balanced",
                    random_state=42,
                ),
            ),
        ]
    )


def train_and_save(
    dataset_path=DEFAULT_DATASET_PATH,
    model_path=DEFAULT_MODEL_PATH,
    metrics_path=DEFAULT_METRICS_PATH,
):
    """Load dataset, evaluate with stratified split + CV, fit on full dataset, and save."""
    texts = []
    labels = []
    with open(dataset_path, "r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        required_cols = {"title", "description", "severity"}
        if not reader.fieldnames or not required_cols.issubset(set(reader.fieldnames)):
            raise ValueError(f"Dataset must contain columns {required_cols}")
        for row in reader:
            title = (row.get("title") or "").strip()
            description = (row.get("description") or "").strip()
            severity = (row.get("severity") or "").strip()
            if not title or not description or severity not in SEVERITY_LABELS:
                continue
            texts.append(clean_text(f"{title}. {description}"))
            labels.append(severity)

    if len(texts) < 15:
        raise ValueError("Dataset is too small to train and evaluate.")

    X_train, X_test, y_train, y_test = train_test_split(
        texts,
        labels,
        test_size=0.2,
        stratify=labels,
        random_state=42,
    )

    eval_pipeline = build_pipeline()
    eval_pipeline.fit(X_train, y_train)
    y_pred = eval_pipeline.predict(X_test)
    test_accuracy = float(accuracy_score(y_test, y_pred))
    report = classification_report(y_test, y_pred, output_dict=True, zero_division=0)

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_scores = cross_val_score(build_pipeline(), texts, labels, cv=cv, scoring="accuracy")

    # Fit final production pipeline on all demonstration samples
    final_pipeline = build_pipeline()
    final_pipeline.fit(texts, labels)

    os.makedirs(os.path.dirname(model_path), exist_ok=True)
    joblib.dump(final_pipeline, model_path)

    class_counts = Counter(labels)
    metrics = {
        "algorithm": "TF-IDF (1-2 n-grams) + Logistic Regression",
        "dataset_samples": int(len(labels)),
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "test_accuracy": round(test_accuracy, 4),
        "cv_accuracy_mean": round(float(cv_scores.mean()), 4),
        "cv_accuracy_std": round(float(cv_scores.std()), 4),
        "class_distribution": {k: int(class_counts.get(k, 0)) for k in SEVERITY_LABELS},
        "per_class_f1": {
            k: round(float(report.get(k, {}).get("f1-score", 0.0)), 4)
            for k in SEVERITY_LABELS
        },
    }
    with open(metrics_path, "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, indent=2)

    return metrics


if __name__ == "__main__":
    results = train_and_save()
    print("Trained BugSeverity AI model successfully:")
    print(json.dumps(results, indent=2))
