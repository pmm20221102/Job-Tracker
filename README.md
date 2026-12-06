# JobTracker

[简体中文](README.zh-CN.md) · English

JobTracker is a Windows desktop app for finding jobs, tracking applications, and searching saved listings. It uses a German-language interface and stores application data in a local SQLite database.

## Current status

- **Job list** keeps search and filters above the list. Use **Neue Stelle** to add a job, **Stellen fragen** for Q&A, and **Mehr** for Excel export or actions on checked jobs. Opening a saved job shows its description first.
- **LinkedIn search** puts filters above a full-width results table. It uses a signed-in ego lite profile named `JobTracker` and LinkedIn's own location suggestions and publication-date controls. It follows the result list across pages and deduplicates results by LinkedIn job ID.
- **Importieren** saves results to the local job library. Choose **Ausgewählte Stelle** for the selected result or **Alle Treffer** for all results. Re-importing the same LinkedIn job ID skips the existing entry, even when the URL has a different slug or tracking parameters.
- **Post-import processing** fetches job descriptions one at a time. If a default résumé is configured, it runs match analysis after each successful fetch. For large batches, this can take several minutes. The progress window lists completed and failed items. Cancelling stops after the current item and keeps saved records.
- **Saved-job search and Q&A (RAG)** use the job library. Titles, companies, and locations are searchable as soon as they are saved. The latest valid description and extracted requirements become searchable when available. Keyword search works offline. Semantic search uses local Ollama embeddings generated on demand. **Stellen fragen** answers questions about saved listings with quotes linked to the source records.
- **Application tracking** covers job records, application statuses, notes, cover letters, résumé matching, and Excel export. Résumés can be uploaded as PDF or TXT.

## Install and run

Use Windows 10 or 11 and Python 3.11+. Run these commands in PowerShell.

```powershell
git clone https://github.com/pmm20221102/Job-Tracker.git
cd Job-Tracker
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m playwright install chromium
.\venv\Scripts\python.exe main.py
```

The repository also includes `install.ps1`. Chromium is used to fetch descriptions from job boards other than LinkedIn.

## Connect LinkedIn

1. Install and open [ego lite](https://github.com/citrolabs/ego-lite). Create one browser profile named `JobTracker`.
2. In JobTracker, open **LinkedIn-Suche** and select **Anmelden / Konto wechseln**. Complete sign-in or verification in ego lite.
3. Enter a keyword and location, choose a **Zeitraum** (date range) and **Max. Treffer** (25, 50, or 100), then select **Suchen**. Use **Importieren** to save the selected job or all results.

The application uses the session stored in the dedicated browser profile. The location radius is determined by LinkedIn.

## Enable local semantic search and Q&A

Install and run [Ollama](https://ollama.com/). Pull an embedding model for semantic search and a generation model for Q&A.

```powershell
ollama pull bge-m3
ollama pull mistral
```

In **Stellenangebote**, use the search box for queries such as `Python ROS2` or `Deutsch B2`. Select **Stellen fragen** for questions such as “Which robotics roles require Python and are based near Karlsruhe?” The embedding cache stores at most one vector per local job ID and refreshes it when indexed text changes.

## Local data

The default database is `%USERPROFILE%\job-tracker\data\jobtracker.db`. It stores jobs, cover letters, job descriptions, résumés, match results, and the semantic embedding cache. The database, browser profile, and build outputs are local files.

## Build and test

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m pip install pyinstaller
.\venv\Scripts\python.exe -m PyInstaller build.spec
```

The Windows build produces `dist\JobTracker.exe`. The repository also includes `build.ps1`.

## Project layout

| Path | Purpose |
| --- | --- |
| `main.py`, `ui/` | CustomTkinter desktop app |
| `linkedin_searcher.py`, `ego_browser.py` | LinkedIn search and signed-in browser integration |
| `database.py`, `models.py` | Local SQLite store and data models |
| `job_search.py`, `job_qa.py` | Saved-job retrieval, semantic cache, and Q&A |
| `scraper.py`, `automation.py` | Description retrieval and job processing |
| `resume_matcher.py`, `exporter.py` | Résumé matching and Excel export |
| `tests/` | Automated tests |
