# BugSeverity AI

**Machine Learning Based Bug Software Severity Prediction Using Bug Report**
College mini project - Flask, SQLite, Bootstrap 5, scikit-learn (model integration planned).

## Features (all seven modules)

| # | Module | What it does |
|---|--------|--------------|
| 1 | User registration and login | Register, sign in/out, hashed passwords, CSRF protection, protected pages |
| 2 | Dashboard | Totals, severity cards and one row per recent analysis session |
| 3 | Bug report submission | Manual batch entry or CSV/Excel upload with column mapping |
| 4 | Severity prediction | TF-IDF + Logistic Regression results with tabs, search, report cards and downloads |
| 5 | Bug report management | Search and filter all reports across sessions, view, edit (severity is re-evaluated) and delete |
| 6 | Analysis history | Past sessions with filters (date range, severity, method, search), viewing and PDF/Word/Excel/CSV downloads |
| 7 | Profile and settings | Edit name/email, change password, preferences (default platform, default severity tab, reports per page, dashboard sessions) |

### Machine Learning Pipeline
The project includes a labelled demonstration dataset in `data/bug_reports_dataset.csv` (`Critical`, `Major`, `Minor`), a training script (`ml/train_model.py`), and a trained scikit-learn `TfidfVectorizer` + `LogisticRegression` pipeline saved at `models/severity_model.joblib`.
- Manual entries and uploaded files go through the same workflow (`services/prediction.py`): the report text is built from the title and description, classified once per batch, and saved as one analysis session.
- To retrain the model after updating the dataset: `.\venv\Scripts\python.exe ml\train_model.py`

### File upload (CSV / .xlsx / .xls)
Default limits: 50 MB and 5,000 bug reports per file. To change them before starting the app (PowerShell): `$env:UPLOAD_MAX_MB = "100"; $env:UPLOAD_MAX_ROWS = "20000"`. Very large Excel files take longer to read than CSV.
Column names do not have to match. Common names are detected automatically (Bug Title, Title, Summary, Issue Title, Short Description, Subject; Bug Description, Description, Issue Details, Problem Statement, Long Description, Details), matching ignores case, spaces and underscores, and you can change the mapping before analysing.
- Title + description columns: both are used.
- Only one text column (for example Summary): choose it as the report text and set the title column to "None".
- Files with only numbers, IDs or dates (software-metrics datasets) are rejected with a clear message because the model needs written bug report text.
- Rows with empty or non-text values are skipped and counted; titles and descriptions are never invented.

## Run on Windows (easiest)
1. Install Python 3.10+ from python.org (tick **Add python.exe to PATH**).
2. Extract the ZIP, open the folder.
3. Double-click **START_WINDOWS.bat**. It creates a virtual environment, installs dependencies (first run needs internet) and opens the browser.
4. Open: http://127.0.0.1:5000 and click **Create an account**.

## Run manually in PowerShell (VS Code terminal)
```powershell
cd path\to\bug-severity-predictor
py -3 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```
If PowerShell blocks activation, run once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
Then open http://127.0.0.1:5000

The database (`instance/bugseverity.db`) and a local secret key are created automatically on first start.
To set your own secret key: `$env:SECRET_KEY = "a-long-random-string"` before `python app.py`.

**Internet note:** Bootstrap, Bootstrap Icons and the Inter font load from CDNs, so the browser needs internet access for the full styling.

## Project structure
```
app.py            application factory and entry point
config.py         configuration (secret key, database path, model path)
extensions.py     Flask-Login and CSRF instances
database/         schema.sql (users, analysis_sessions, bug_reports)
routes/           auth.py, dashboard.py, bug_reports.py, predictions.py, history.py
services/         database.py, prediction.py, exporter.py, user.py
ml/               train_model.py
data/             bug_reports_dataset.csv
templates/        Jinja2 pages
static/           css/style.css, js/script.js, images/
models/           severity_model.joblib, model_metrics.json
```

## Security
Werkzeug password hashing, Flask-Login sessions, CSRF protection on every form (Flask-WTF), server-side validation,
parameterised SQL, every report query filtered by the logged-in user id, logout via POST, open-redirect protection.

## Solving bugs (workflow features)
BugSeverity AI does not write code fixes. It helps you decide what to fix first and keeps track of the work:
- **Fix Queue:** open and in-progress bugs ordered by predicted severity, then by how long they have waited. The top item is marked "Fix this first". The sidebar badge and the dashboard card show how many bugs are waiting.
- **Status workflow:** each report is Open, In Progress or Resolved. Resolving a bug lets you record how it was fixed; reopening keeps the notes.
- **Similar bugs:** every report page lists the most similar reports of the same user (TF-IDF cosine similarity from scikit-learn), flags possible duplicates, and shows the resolution notes of similar bugs that were already fixed.

## Notes on editing and deleting
- Editing a report re-runs the model only when the title, description or actual result changed. If the model is unavailable the old severity is kept.
- Deleting the last report of an analysis session also removes the empty session. Session totals are recalculated after every edit or delete.
- Changing your email requires your current password.
