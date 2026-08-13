import sqlite3
import requests
import os
import json
from bs4 import BeautifulSoup
from openai import OpenAI

# ── Config ────────────────────────────────────────────────────────────────────
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.getenv("DB_PATH", os.path.join(PROJECT_ROOT, "circulars.db"))
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY", "no-key-required")
MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")

# Points to local Ollama — no API key needed unless explicitly configured
client = OpenAI(
    base_url=OLLAMA_BASE_URL,
    api_key=OLLAMA_API_KEY
)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36"
}

EXTRACT_PROMPT = """You are a regulatory compliance analyst for an Indian bank.

Read the following RBI circular and extract structured action points.
Respond ONLY with a valid JSON array. No explanation, no markdown, no extra text.

Each action point must have exactly these fields:
- "action": what needs to be done (specific, actionable)
- "deadline": date or timeframe mentioned, or "Not specified"
- "department": which bank department is responsible (e.g. Credit, Treasury, Compliance, IT, HR)
- "evidence": what proof/document is needed to confirm completion

If the circular is informational only (no action required), return an empty array: []

Circular text:
{text}
"""

# ── DB helpers ────────────────────────────────────────────────────────────────
def get_unprocessed(conn, limit=3):
    rows = conn.execute("""
        SELECT id, title, url, source, description
        FROM circulars 
        WHERE processed = 0 
        LIMIT ?
    """, (limit,)).fetchall()
    return rows


def get_by_ids(conn, ids):
    placeholders = ",".join(["?"] * len(ids))
    rows = conn.execute(
        f"""
        SELECT id, title, url, source, description
        FROM circulars
        WHERE id IN ({placeholders})
        """,
        ids,
    ).fetchall()
    return rows

def mark_processed(conn, circular_id, action_points_json):
    conn.execute("""
        UPDATE circulars 
        SET processed = 1
        WHERE id = ?
    """, (circular_id,))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS action_points (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            circular_id  INTEGER,
            action       TEXT,
            deadline     TEXT,
            department   TEXT,
            evidence     TEXT,
            created_at   TEXT DEFAULT (datetime('now'))
        )
    """)
    for ap in action_points_json:
        conn.execute("""
            INSERT INTO action_points (circular_id, action, deadline, department, evidence)
            VALUES (?, ?, ?, ?, ?)
        """, (
            circular_id,
            ap.get("action", ""),
            ap.get("deadline", "Not specified"),
            ap.get("department", "Compliance"),
            ap.get("evidence", "")
        ))
    conn.commit()

# ── Fetcher ───────────────────────────────────────────────────────────────────
def fetch_circular_text(url, fallback_text=""):
    """Fetch and parse circular text from the URL; fall back to RSS description."""
    if not url:
        return fallback_text

    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"  [WARN] Could not fetch URL: {e}")
        return fallback_text

    content_type = resp.headers.get("Content-Type", "").lower()
    if "pdf" in content_type or url.lower().endswith(".pdf"):
        # PDF extraction not implemented; fallback to description
        return fallback_text

    soup = BeautifulSoup(resp.text, "lxml")
    for tag in soup(["script", "style", "nav", "header", "footer", "noscript"]):
        tag.decompose()
    text = soup.get_text(separator=" ", strip=True)
    if not text:
        return fallback_text
    return text[:15000]


# ── LLM Extractor ─────────────────────────────────────────────────────────────
def extract_action_points(title, text):
    """Use local LLM to extract structured action points."""
    prompt = EXTRACT_PROMPT.format(text=f"Title: {title}\n\n{text}")

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
        )
        raw = response.choices[0].message.content.strip()

        # Strip thinking tags if model uses them
        if "<think>" in raw:
            raw = raw.split("</think>")[-1].strip()

        # Strip markdown code fences if present
        raw = raw.replace("```json", "").replace("```", "").strip()

        return json.loads(raw)
    except json.JSONDecodeError:
        print(f"  [WARN] Could not parse JSON response")
        return []
    except Exception as e:
        print(f"  [ERROR] LLM call failed: {e}")
        return []

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    conn = sqlite3.connect(DB_PATH)

    # Ensure action_points table exists
    conn.execute("""
        CREATE TABLE IF NOT EXISTS action_points (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            circular_id  INTEGER,
            action       TEXT,
            deadline     TEXT,
            department   TEXT,
            evidence     TEXT,
            created_at   TEXT DEFAULT (datetime('now'))
        )
    """)

    ids_path = os.path.join(os.path.dirname(__file__), ".new_circular_ids")
    circulars = []
    if os.path.exists(ids_path):
        with open(ids_path, "r") as f:
            ids = [line.strip() for line in f.readlines() if line.strip()]
        if ids:
            circulars = get_by_ids(conn, ids)
        else:
            print("No new circulars for this run. Skipping extraction.")
            conn.close()
            return
    else:
        circulars = get_unprocessed(conn, limit=3)

    if not circulars:
        print("No unprocessed circulars found. Run rbi_monitor.py first.")
        return

    print(f"Processing {len(circulars)} circulars...\n")

    for row in circulars:
        cid, title, url, source, description = row
        print(f"[{cid}] {title[:70]}")
        print(f"     URL: {url}")

        text = fetch_circular_text(url, description)
        print(f"     Fetched {len(text)} chars")

        action_points = extract_action_points(title, text)
        mark_processed(conn, cid, action_points)

        if action_points:
            print(f"     ✓ {len(action_points)} action point(s) extracted:")
            for ap in action_points:
                print(f"       • {ap.get('action', '')[:80]}")
                print(f"         Deadline: {ap.get('deadline')} | Dept: {ap.get('department')}")
        else:
            print(f"     ℹ  No action points (informational circular)")
        print()

    conn.close()
    print("Done. Run again to process more circulars.")

if __name__ == "__main__":
    main()