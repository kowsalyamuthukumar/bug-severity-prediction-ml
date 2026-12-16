"""Find similar / duplicate bug reports with TF-IDF cosine similarity (scikit-learn).

Real computation on the user's own reports: nothing is invented. Similar reports that were
already resolved show how they were fixed, which helps with new bugs.
"""
from services import database

DUPLICATE_THRESHOLD = 0.45   # at or above this the pair is flagged "possible duplicate"
MIN_SCORE = 0.20             # below this a report is not shown as similar


def find_similar(report_id, user_id, limit=5):
    rows = database.reports_for_similarity(user_id)
    if len(rows) < 2 or not any(r["id"] == report_id for r in rows):
        return []
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import linear_kernel

        texts = [f"{r['title']}. {r['description']}" for r in rows]
        matrix = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True).fit_transform(texts)
        idx = next(i for i, r in enumerate(rows) if r["id"] == report_id)
        scores = linear_kernel(matrix[idx], matrix).ravel()
    except ValueError:      # empty vocabulary (e.g. only stop words)
        return []

    ranked = sorted(
        ((float(scores[i]), rows[i]) for i in range(len(rows)) if rows[i]["id"] != report_id),
        key=lambda t: t[0], reverse=True,
    )
    out = []
    for score, r in ranked[:limit]:
        if score < MIN_SCORE:
            break
        out.append({
            "id": r["id"], "title": r["title"], "severity": r["predicted_severity"],
            "status": r["status"], "resolution_notes": r["resolution_notes"],
            "score": score, "percent": round(score * 100),
            "possible_duplicate": score >= DUPLICATE_THRESHOLD,
        })
    return out
