# Hermes RBI Digest

A lightweight Python automation pipeline for monitoring RBI circulars, extracting compliance action items with a local LLM, and generating a prioritized HTML digest for email delivery.

This project is a personal automation tool rather than a production service. It is designed to keep the monitoring loop simple: fetch RBI circulars, detect new items, extract likely action points, group them by department, and surface urgent deadlines in a digest.

## What it does

The workflow is:

1. Poll RBI RSS feeds for press releases and notifications
2. Detect newly-added circulars
3. Store the circular metadata in SQLite
4. Fetch the original circular page and strip HTML to plain text
5. Send the text to a local Ollama model for action-point extraction
6. Save extracted action points in SQLite
7. Group actions by department and prioritize by deadline
8. Render an HTML compliance digest
9. Email the digest via Gmail SMTP

## Project structure

- `rbi_monitor.py` — fetches RSS feeds and saves incoming circulars to SQLite
- `extractor.py` — fetches circular pages, cleans text, calls the local LLM, and stores structured action points
- `digest.py` — groups action points, prioritizes deadlines, renders HTML, and sends email
- `hermes_run.sh` — shell wrapper used to run the full pipeline by invoking the Hermes CLI
- `hermes_prompt.txt` — operational prompt that instructs the automation to run monitor -> extract -> digest in order
- `digest.html` — generated HTML report
- `circulars.db` — SQLite database storing circulars and action points
- `.new_circular_ids` — queue file used to pass newly-added circular IDs to the extractor run

## Architecture overview

```text
RBI RSS feeds
    ↓
rbi_monitor.py
    ↓
SQLite circulars table
    ↓
.new_circular_ids
    ↓
extractor.py
    ↓
local Ollama LLM (qwen3:8b)
    ↓
SQLite action_points table
    ↓
digest.py
    ↓
HTML digest + Gmail email
```

## Requirements

- Python 3.x
- `pip` for installing Python dependencies
- Ollama running locally with a model available
- Access to the RBI RSS feeds
- A Gmail account and app password for SMTP send

Install dependencies:

```bash
cd ~/Studies/Projects/hermesProject
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

The repo expects a local Ollama service at:

```text
http://localhost:11434/v1
```

and the model configured in `extractor.py` is:

```python
MODEL = "qwen3:8b"
```

If Ollama is not running, the extraction step will fail or return empty results for the affected circular.

## Running the pipeline

From the project root:

```bash
source venv/bin/activate
python3 rbi_monitor.py
python3 extractor.py
python3 digest.py
```

Or run the full orchestration wrapper:

```bash
./hermes_run.sh
```

The wrapper invokes the Hermes CLI with an instruction prompt that tells the automation to run the monitor, then the extractor, then the digest builder.

## Configuration notes

This project uses environment variables for configuration so local runs stay flexible without hardcoded secrets or machine-specific paths.

Set the variables before running the pipeline:

```bash
export DB_PATH="/absolute/path/to/circulars.db"
export DIGEST_HTML_PATH="/absolute/path/to/digest.html"
export GMAIL_USER="your-email@example.com"
export GMAIL_APP_PASSWORD="your-gmail-app-password"
export RECIPIENT="recipient@example.com"
export OLLAMA_BASE_URL="http://localhost:11434/v1"
export OLLAMA_API_KEY="no-key-required"
export OLLAMA_MODEL="qwen3:8b"
```

A sample `.env.example` file is included at the project root for convenience. The code falls back to local defaults when env vars are not set, but production use should always inject secrets and paths explicitly.

## Database schema

The `circulars` table stores fetched RBI circular metadata:

```sql
CREATE TABLE IF NOT EXISTS circulars (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT NOT NULL,
    url          TEXT UNIQUE NOT NULL,
    date         TEXT,
    description  TEXT,
    source       TEXT DEFAULT 'RBI',
    fetched_at   TEXT DEFAULT (datetime('now')),
    processed    INTEGER DEFAULT 0
)
```

The `action_points` table stores derived compliance actions extracted from each circular:

```sql
CREATE TABLE IF NOT EXISTS action_points (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    circular_id  INTEGER,
    action       TEXT,
    deadline     TEXT,
    department   TEXT,
    evidence     TEXT,
    created_at   TEXT DEFAULT (datetime('now'))
)
```

## How extraction works

The extractor fetches the circular page, strips non-content HTML tags, and sends the clean text to the local model. The prompt asks for a JSON array of objects with:

- `action`
- `deadline`
- `department`
- `evidence`

If the circular is informational and has no action items, the prompt instructs the model to return `[]`.

The code then does a `json.loads(raw)` parse after removing markdown fences and any `<think>` content. There is basic error handling for malformed JSON, but there is no retry loop or schema validation beyond parsing.

## Priority logic

`digest.py` classifies urgency based on the extracted deadline string:

- Missing / not specified -> LOW
- "Immediate" -> CRITICAL
- <= 7 days -> CRITICAL
- <= 30 days -> HIGH
- <= 90 days -> MEDIUM
- > 90 days -> LOW

This is a deterministic, rule-based prioritization strategy rather than a model-driven one.

## Limitations

This is a useful personal workflow, but it is not production-grade yet.

### Known issues

- No automated test suite
- Hardcoded Gmail credentials and database path
- Local Ollama dependency with no fallback model
- LLM output parsing is simple and can silently fail on malformed JSON
- Fed data is dependent on RSS availability and feed format stability
- User experience and operational monitoring are minimal

This project does not currently include formal validation of extraction quality against labeled examples or ground truth.

## Security and configuration reminder

Before treating this as anything beyond a local prototype, move at least the following to environment variables or a secrets manager:

- Gmail username and app password
- local SQLite DB path
- Ollama endpoint/model configuration
- any other sensitive runtime configuration

## Future improvement ideas

- Add config files and environment-variable loading
- Add retry and validation logic around LLM output
- Add unit tests for parsing and prioritization
- Use structured-output or schema-validated model calls
- Add monitoring and alerting for workflow failures
- Containerize or deploy with a scheduler/service wrapper instead of a local script

## Current status

This project is a functional prototype for RBI monitoring and action extraction in a local environment. It is well-suited for experimentation and personal operational use, but it needs configuration hardening and reliability work before it is suitable as a production service.
