import requests
import sqlite3
import os
from datetime import datetime
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

# ── Config ───────────────────────────────────────────────────────────────────
DB_PATH = "/Users/kp/hermesProject/circulars.db"

FEEDS = [
    {
        "name": "RBI Press Releases",
        "url": "https://www.rbi.org.in/pressreleases_rss.xml",
        "source": "RBI"
    },
    {
        "name": "RBI Notifications",
        "url": "https://www.rbi.org.in/notifications_rss.xml",
        "source": "RBI"
    },
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36"
}

# ── Database setup ────────────────────────────────────────────────────────────
def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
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
    """)
    conn.commit()
    return conn

# ── RSS Parser ────────────────────────────────────────────────────────────────
class _HTMLStripper(HTMLParser):
    def __init__(self):
        super().__init__()
        self._chunks = []

    def handle_data(self, data):
        if data:
            self._chunks.append(data)

    def get_text(self):
        return " ".join(self._chunks)


def strip_html(text):
    if not text:
        return ""
    parser = _HTMLStripper()
    parser.feed(text)
    return " ".join(parser.get_text().split())


def fetch_rss_feed(feed):
    try:
        resp = requests.get(feed["url"], headers=HEADERS, timeout=15)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"[WARN] Could not fetch {feed['name']}: {e}")
        return []

    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError as e:
        print(f"[WARN] Could not parse RSS XML for {feed['name']}: {e}")
        return []

    items = root.findall(".//item")

    circulars = []
    for item in items:
        title = item.find("title")
        link = item.find("link")
        date = item.find("pubDate")
        desc = item.find("description")

        if title and link:
            desc_text = strip_html(desc.text)[:3000] if desc is not None else ""

            circulars.append({
                "title": title.text.strip(),
                "url": link.text.strip(),
                "date": date.text.strip() if date is not None else "",
                "description": desc_text,
                "source": feed["source"],
            })

    return circulars

# ── Save ──────────────────────────────────────────────────────────────────────
def save_new_circulars(conn, circulars):
    new = []
    for c in circulars:
        try:
            cursor = conn.execute(
                "INSERT INTO circulars (title, url, date, description, source) VALUES (?, ?, ?, ?, ?)",
                (c["title"], c["url"], c["date"], c["description"], c["source"])
            )
            c_with_id = dict(c)
            c_with_id["id"] = cursor.lastrowid
            new.append(c_with_id)
        except sqlite3.IntegrityError:
            pass
    conn.commit()
    return new

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M')}] Checking RBI feeds...")
    conn = init_db()

    total_new = []
    for feed in FEEDS:
        print(f"\n  Fetching: {feed['name']}")
        circulars = fetch_rss_feed(feed)
        print(f"  Found {len(circulars)} items.")
        new = save_new_circulars(conn, circulars)
        print(f"  New: {len(new)}")
        for c in new:
            print(f"    ✓ {c['title'][:80]}")
        total_new.extend(new)

    print(f"\n  Total new circulars saved: {len(total_new)}")
    new_ids = [str(c["id"]) for c in total_new if c.get("id")]
    ids_path = os.path.join(os.path.dirname(__file__), ".new_circular_ids")
    with open(ids_path, "w") as f:
        f.write("\n".join(new_ids))
    print(f"  New IDs saved to {ids_path}")
    conn.close()
    return total_new

if __name__ == "__main__":
    main()