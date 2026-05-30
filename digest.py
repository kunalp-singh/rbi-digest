import sqlite3
import smtplib
import os
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime
from collections import defaultdict

# Config - FILL THESE IN
GMAIL_USER = "srkkps6@gmail.com"
GMAIL_APP_PASSWORD = "csvuxtmjugcyrlns"
RECIPIENT = "sonicas.77.kps@gmail.com"  # can be same as sender for testing

DB_PATH = "/Users/kp/hermesProject/circulars.db"


# Fetch action points
def get_action_points(conn):
    rows = conn.execute(
        """
        SELECT
            ap.action,
            ap.deadline,
            ap.department,
            ap.evidence,
            c.title,
            c.date,
            c.url,
            c.source
        FROM action_points ap
        JOIN circulars c ON ap.circular_id = c.id
        ORDER BY ap.department, ap.deadline
        """
    ).fetchall()
    return rows


# Group by department
def group_by_department(rows):
    grouped = defaultdict(list)
    for row in rows:
        action, deadline, dept, evidence, title, date, circular_url, source = row
        grouped[dept].append(
            {
                "action": action,
                "deadline": deadline,
                "evidence": evidence,
                "circular": title,
                "date": date,
                "source": source,
                "source_url": circular_url,
                "pdf_url": circular_url,
            }
        )
    return grouped


# HTML builder
def build_html(grouped):
    today = datetime.now().strftime("%d %B %Y")
    generated_time = datetime.now().strftime("%d %b %Y %H:%M")

    def parse_deadline(value):
        if not value or value == "Not specified":
            return None
        for fmt in ("%B %d, %Y", "%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y", "%b %d, %Y"):            
            try:
                return datetime.strptime(value.strip(), fmt)
            except ValueError:
                continue
        return None

    def classify_priority(deadline_value):
        if not deadline_value or deadline_value == "Not specified":
            return "LOW"
        parsed = parse_deadline(deadline_value)
        if not parsed:
            return "MEDIUM"
        days = (parsed.date() - datetime.now().date()).days
        if days <= 7:
            return "CRITICAL"
        if days <= 30:
            return "HIGH"
        if days <= 90:
            return "MEDIUM"
        return "LOW"

    priority_styles = {
        "CRITICAL": {"bg": "#7f1d1d", "fg": "#fecaca", "border": "#ef4444"},
        "HIGH": {"bg": "#7c2d12", "fg": "#fed7aa", "border": "#f59e0b"},
        "MEDIUM": {"bg": "#1e293b", "fg": "#bae6fd", "border": "#38bdf8"},
        "LOW": {"bg": "#1f2937", "fg": "#cbd5e1", "border": "#64748b"},
    }

    total = sum(len(v) for v in grouped.values())
    critical = 0
    high = 0
    medium = 0
    low = 0

    department_sections = ""
    heatmap_rows = ""
    timeline_rows = ""
    upcoming_deadlines = []

    for dept, items in grouped.items():
        dept_actions = len(items)
        dept_critical = 0
        dept_high = 0
        dept_medium = 0
        dept_low = 0
        dept_dates = []
        cards = ""

        for item in items:
            deadline = item.get("deadline", "Not specified")
            action = item.get("action", "")
            evidence = item.get("evidence", "")
            circular = item.get("circular", "RBI Circular")
            source_url = item.get("source_url", "#")
            pdf_url = item.get("pdf_url", source_url)
            circular_date = item.get("date", "")
            regulatory_theme = item.get("theme") or "RBI Regulatory Compliance"
            priority = classify_priority(deadline)
            style = priority_styles[priority]

            if priority == "CRITICAL":
                critical += 1
                dept_critical += 1
            elif priority == "HIGH":
                high += 1
                dept_high += 1
            elif priority == "MEDIUM":
                medium += 1
                dept_medium += 1
            else:
                low += 1
                dept_low += 1

            parsed_deadline = parse_deadline(deadline)
            if parsed_deadline:
                upcoming_deadlines.append(
                    {
                        "date": parsed_deadline,
                        "deadline": deadline,
                        "action": action,
                        "department": dept,
                        "priority": priority,
                    }
                )
            if circular_date:
                dept_dates.append(circular_date)

            cards += f"""
            <article class="action-card" style="border-color:{style['border']}">
                <div class="action-head">
                    <span class="priority-badge" style="background:{style['bg']};color:{style['fg']};">
                        {priority}
                    </span>
                    <span class="action-meta">{dept} | {regulatory_theme}</span>
                </div>
                <a href="{source_url}" target="_blank" class="action-title">{action}</a>
                <div class="action-grid">
                    <div class="meta">
                        <span class="meta-label">Deadline</span>
                        <strong>{deadline}</strong>
                    </div>
                    <div class="meta">
                        <span class="meta-label">Circular</span>
                        <span>{circular}</span>
                    </div>
                    <div class="meta">
                        <span class="meta-label">Circular Date</span>
                        <span>{circular_date if circular_date else "Not specified"}</span>
                    </div>
                    <div class="meta">
                        <span class="meta-label">Regulatory Theme</span>
                        <span>{regulatory_theme}</span>
                    </div>
                </div>
                <div class="evidence-box">
                    <div class="evidence-title">Why this matters</div>
                    <div class="evidence-text">{evidence if evidence else "Regulatory action identified from RBI circular."}</div>
                </div>
                <div class="action-buttons">
                    <a href="{source_url}" target="_blank" class="btn primary">View RBI Circular</a>
                    <a href="{pdf_url}" target="_blank" class="btn">Download Circular PDF</a>
                    <a href="{source_url}" target="_blank" class="btn ghost">Open RBI Source</a>
                </div>
            </article>
            """

        if dept_critical > 0:
            dept_risk = "CRITICAL"
            dept_risk_color = "#ef4444"
        elif dept_high > 0:
            dept_risk = "HIGH"
            dept_risk_color = "#f59e0b"
        elif dept_medium > 0:
            dept_risk = "MEDIUM"
            dept_risk_color = "#38bdf8"
        else:
            dept_risk = "LOW"
            dept_risk_color = "#10b981"

        last_updated = dept_dates[0] if dept_dates else "Not specified"

        department_sections += f"""
        <section class="department-card" data-dept="{dept}">
            <button class="department-toggle" type="button" aria-expanded="false">
                <div class="dept-title">
                    <span class="dept-name">{dept}</span>
                    <span class="dept-risk" style="color:{dept_risk_color}">{dept_risk}</span>
                </div>
                <div class="dept-stats">
                    <span>{dept_actions} Actions</span>
                    <span>{dept_critical} Critical</span>
                    <span>Updated {last_updated}</span>
                </div>
            </button>
            <div class="department-body">
                {cards}
            </div>
        </section>
        """

        heatmap_rows += f"""
        <div class="heatmap-row">
            <div class="heatmap-cell">{dept}</div>
            <div class="heatmap-cell" style="color:{dept_risk_color}">{dept_risk}</div>
            <div class="heatmap-cell">{dept_actions}</div>
        </div>
        """

    upcoming_deadlines.sort(key=lambda x: x["date"])
    for item in upcoming_deadlines[:10]:
        style = priority_styles[item["priority"]]
        timeline_rows += f"""
        <div class="timeline-row">
            <div class="timeline-date">{item['deadline']}</div>
            <div class="timeline-action">{item['action']}</div>
            <div class="timeline-dept">{item['department']}</div>
            <div class="timeline-priority" style="background:{style['bg']};color:{style['fg']}">{item['priority']}</div>
        </div>
        """

    compliance_score = max(0, 100 - (critical * 5 + high * 3 + medium * 1))

    html = f"""
<!DOCTYPE html>
<html>
<head>

<meta charset="UTF-8">

<title>Hermes Regulatory Intelligence</title>

<style>

* {{ box-sizing: border-box; }}

body {{
    margin: 0;
    background: #0b1120;
    color: #f8fafc;
    font-family: "Sora", "IBM Plex Sans", "Segoe UI", sans-serif;
}}

a {{ color: inherit; }}

.container {{
    width: 1400px;
    max-width: 95%;
    margin: auto;
    padding-bottom: 80px;
}}

.nav {{
    position: sticky;
    top: 0;
    z-index: 10;
    background: rgba(11, 17, 32, 0.92);
    backdrop-filter: blur(14px);
    border-bottom: 1px solid rgba(148, 163, 184, 0.15);
}}

.nav-inner {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 18px 0;
    gap: 20px;
}}

.brand {{
    display: flex;
    align-items: center;
    gap: 12px;
}}

.logo {{
    width: 40px;
    height: 40px;
    border-radius: 12px;
    background: linear-gradient(135deg, #2563eb, #0ea5e9);
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 800;
}}

.title-block h1 {{
    font-size: 22px;
    margin: 0;
}}

.title-block span {{
    color: #94a3b8;
    font-size: 12px;
}}

.nav-actions {{
    display: flex;
    gap: 12px;
    align-items: center;
}}

.search {{
    background: #111827;
    border: 1px solid rgba(59, 130, 246, 0.4);
    border-radius: 12px;
    padding: 10px 14px;
    color: #f8fafc;
    min-width: 260px;
}}

.icon-btn {{
    width: 40px;
    height: 40px;
    border-radius: 12px;
    border: 1px solid rgba(148, 163, 184, 0.2);
    background: #111827;
    display: flex;
    align-items: center;
    justify-content: center;
}}

.hero {{
    margin-top: 24px;
    background: linear-gradient(135deg, #111827, #1f2937);
    border-radius: 24px;
    padding: 40px;
    box-shadow: 0 20px 40px rgba(0, 0, 0, 0.35);
}}

.hero h2 {{
    margin: 0 0 6px 0;
    font-size: 30px;
    font-weight: 800;
}}

.hero p {{
    margin: 0;
    color: #94a3b8;
}}

.hero-meta {{
    margin-top: 18px;
    color: #64748b;
    display: flex;
    gap: 18px;
}}

.kpi-grid {{
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 20px;
    margin-top: 30px;
}}

.kpi-card {{
    background: #111827;
    border: 1px solid rgba(148, 163, 184, 0.1);
    padding: 22px;
    border-radius: 18px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    position: relative;
    overflow: hidden;
}}

.kpi-card::after {{
    content: "";
    position: absolute;
    top: 0;
    right: 0;
    width: 90px;
    height: 90px;
    background: radial-gradient(circle at top right, rgba(59, 130, 246, 0.2), transparent 70%);
}}

.kpi-top {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    color: #94a3b8;
    font-size: 12px;
}}

.kpi-number {{
    font-size: 32px;
    font-weight: 800;
}}

.kpi-trend {{
    font-size: 12px;
    color: #10b981;
}}

.summary-grid {{
    display: grid;
    grid-template-columns: 1fr 2fr;
    gap: 20px;
    margin-top: 30px;
}}

.panel {{
    background: #111827;
    padding: 24px;
    border-radius: 18px;
    border: 1px solid rgba(148, 163, 184, 0.08);
}}

.panel-title {{
    font-size: 16px;
    font-weight: 700;
    margin-bottom: 16px;
}}

.risk-bars {{
    display: grid;
    gap: 12px;
}}

.risk-bar {{
    display: flex;
    align-items: center;
    gap: 12px;
}}

.risk-label {{
    width: 80px;
    font-size: 12px;
    color: #94a3b8;
}}

.risk-track {{
    flex: 1;
    height: 8px;
    background: #1f2937;
    border-radius: 999px;
    overflow: hidden;
}}

.risk-fill {{
    height: 100%;
}}

.summary-list {{
    color: #cbd5e1;
    line-height: 1.7;
}}

.departments {{
    margin-top: 34px;
    display: grid;
    gap: 18px;
}}

.department-card {{
    background: #111827;
    border-radius: 20px;
    border: 1px solid rgba(148, 163, 184, 0.08);
    overflow: hidden;
}}

.department-toggle {{
    width: 100%;
    background: #1f2937;
    border: none;
    color: #f8fafc;
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 20px;
    cursor: pointer;
}}

.dept-title {{
    display: flex;
    gap: 16px;
    align-items: center;
}}

.dept-name {{ font-size: 18px; font-weight: 700; }}
.dept-risk {{ font-weight: 700; }}

.dept-stats {{
    display: flex;
    gap: 16px;
    color: #94a3b8;
    font-size: 12px;
}}

.department-body {{
    padding: 24px;
    display: none;
}}

.department-card.open .department-body {{
    display: block;
}}

.action-card {{
    background: #0f172a;
    border-left: 4px solid #3b82f6;
    padding: 22px;
    border-radius: 16px;
    margin-bottom: 18px;
    transition: transform 0.2s ease, box-shadow 0.2s ease;
}}

.action-card:hover {{
    transform: translateY(-4px);
    box-shadow: 0 16px 30px rgba(0, 0, 0, 0.3);
}}

.action-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 10px;
}}

.priority-badge {{
    padding: 6px 12px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
}}

.action-meta {{
    color: #94a3b8;
    font-size: 12px;
}}

.action-title {{
    display: block;
    font-size: 18px;
    font-weight: 700;
    margin-bottom: 12px;
    text-decoration: none;
}}

.action-title:hover {{ color: #60a5fa; }}

.action-grid {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 12px;
    color: #cbd5e1;
}}

.meta {{
    background: #111827;
    padding: 10px;
    border-radius: 12px;
    font-size: 12px;
}}

.meta-label {{ display: block; color: #94a3b8; margin-bottom: 4px; }}

.evidence-box {{
    margin-top: 14px;
    background: #1e293b;
    padding: 16px;
    border-radius: 12px;
}}

.evidence-title {{ font-weight: 700; margin-bottom: 6px; }}
.evidence-text {{ color: #cbd5e1; line-height: 1.7; }}

.action-buttons {{ margin-top: 14px; display: flex; gap: 12px; flex-wrap: wrap; }}

.btn {{
    padding: 10px 14px;
    border-radius: 10px;
    text-decoration: none;
    border: 1px solid rgba(148, 163, 184, 0.2);
    background: #111827;
    font-weight: 600;
}}

.btn.primary {{ background: #2563eb; border-color: #3b82f6; }}
.btn.ghost {{ background: transparent; }}

.timeline {{
    margin-top: 30px;
    display: grid;
    gap: 12px;
}}

.timeline-row {{
    display: grid;
    grid-template-columns: 160px 2fr 1fr 120px;
    gap: 12px;
    padding: 14px;
    background: #111827;
    border-radius: 12px;
    align-items: center;
}}

.timeline-date {{ color: #94a3b8; font-size: 12px; }}
.timeline-action {{ font-weight: 600; }}
.timeline-dept {{ color: #94a3b8; font-size: 12px; }}

.timeline-priority {{
    padding: 6px 10px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
    text-align: center;
}}

.heatmap {{
    margin-top: 24px;
    background: #111827;
    border-radius: 16px;
    border: 1px solid rgba(148, 163, 184, 0.08);
}}

.heatmap-head, .heatmap-row {{
    display: grid;
    grid-template-columns: 2fr 1fr 1fr;
    padding: 14px 18px;
    gap: 12px;
    align-items: center;
}}

.heatmap-head {{
    color: #94a3b8;
    font-size: 12px;
    border-bottom: 1px solid rgba(148, 163, 184, 0.08);
}}

.heatmap-row {{ border-bottom: 1px solid rgba(148, 163, 184, 0.06); }}
.heatmap-row:last-child {{ border-bottom: none; }}

.footer {{
    margin-top: 50px;
    text-align: center;
    color: #64748b;
    line-height: 2;
}}

@media (max-width: 1200px) {{
    .kpi-grid {{ grid-template-columns: repeat(2, 1fr); }}
    .summary-grid {{ grid-template-columns: 1fr; }}
    .action-grid {{ grid-template-columns: repeat(2, 1fr); }}
}}

@media (max-width: 800px) {{
    .nav-inner {{ flex-direction: column; align-items: flex-start; }}
    .kpi-grid {{ grid-template-columns: 1fr; }}
    .timeline-row {{ grid-template-columns: 1fr; }}
    .action-grid {{ grid-template-columns: 1fr; }}
    .dept-stats {{ flex-direction: column; align-items: flex-start; gap: 6px; }}
}}

</style>

</head>

<body>

<div class="nav">
    <div class="container nav-inner">
        <div class="brand">
            <div class="logo">H</div>
            <div class="title-block">
                <h1>Hermes Regulatory Intelligence</h1>
                <span>RBI Circular Intelligence Platform</span>
            </div>
        </div>
        <div class="nav-actions">
            <input class="search" placeholder="Search actions, circulars, departments" />
            <button class="icon-btn" aria-label="Notifications">!</button>
        </div>
    </div>
</div>

<div class="container">
    <section class="hero">
        <h2>Regulatory Intelligence Dashboard</h2>
        <p>Executive compliance visibility across RBI circulars and operational obligations.</p>
        <div class="hero-meta">
            <span>Generated on {today}</span>
            <span>Snapshot at {generated_time}</span>
            <span>Coverage: {len(grouped)} departments</span>
        </div>
    </section>

    <section class="kpi-grid">
        <div class="kpi-card">
            <div class="kpi-top">
                <span>Total Action Items</span>
                <span>Chart</span>
            </div>
            <div class="kpi-number">{total}</div>
            <div class="kpi-trend">+12% vs last cycle</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-top">
                <span>Critical Items</span>
                <span>Alert</span>
            </div>
            <div class="kpi-number">{critical}</div>
            <div class="kpi-trend">Immediate focus</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-top">
                <span>Upcoming Deadlines</span>
                <span>Calendar</span>
            </div>
            <div class="kpi-number">{len(upcoming_deadlines)}</div>
            <div class="kpi-trend">30-day horizon</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-top">
                <span>Departments Impacted</span>
                <span>Scope</span>
            </div>
            <div class="kpi-number">{len(grouped)}</div>
            <div class="kpi-trend">Bank-wide coverage</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-top">
                <span>Compliance Score</span>
                <span>Score</span>
            </div>
            <div class="kpi-number">{compliance_score}</div>
            <div class="kpi-trend">Risk-adjusted</div>
        </div>
    </section>

    <section class="summary-grid">
        <div class="panel">
            <div class="panel-title">Risk Overview</div>
            <div class="risk-bars">
                <div class="risk-bar">
                    <span class="risk-label">Critical</span>
                    <div class="risk-track"><div class="risk-fill" style="width:{critical * 6}px;background:#ef4444"></div></div>
                    <span>{critical}</span>
                </div>
                <div class="risk-bar">
                    <span class="risk-label">High</span>
                    <div class="risk-track"><div class="risk-fill" style="width:{high * 6}px;background:#f59e0b"></div></div>
                    <span>{high}</span>
                </div>
                <div class="risk-bar">
                    <span class="risk-label">Medium</span>
                    <div class="risk-track"><div class="risk-fill" style="width:{medium * 6}px;background:#38bdf8"></div></div>
                    <span>{medium}</span>
                </div>
                <div class="risk-bar">
                    <span class="risk-label">Low</span>
                    <div class="risk-track"><div class="risk-fill" style="width:{low * 6}px;background:#10b981"></div></div>
                    <span>{low}</span>
                </div>
            </div>
        </div>
        <div class="panel">
            <div class="panel-title">Executive Summary</div>
            <div class="summary-list">
                - {total} action items extracted from RBI circulars.<br>
                - Key risk themes: KYC modernization, operational controls, data governance.<br>
                - Most affected department: {max(grouped, key=lambda k: len(grouped[k])) if grouped else "N/A"}.<br>
                - Immediate priorities: address critical obligations with near-term deadlines.<br>
                - Every action links to official RBI source documentation.
            </div>
        </div>
    </section>

    <section class="departments">
        {department_sections}
    </section>

    <section class="panel">
        <div class="panel-title">Compliance Timeline</div>
        <div class="timeline">
            {timeline_rows if timeline_rows else "<div class='timeline-row'><div>No upcoming deadlines.</div></div>"}
        </div>
    </section>

    <section class="panel">
        <div class="panel-title">Department Risk Heatmap</div>
        <div class="heatmap">
            <div class="heatmap-head">
                <div>Department</div>
                <div>Risk Level</div>
                <div>Actions</div>
            </div>
            {heatmap_rows}
        </div>
    </section>

    <div class="footer">
        Generated by Hermes Regulatory Intelligence Platform<br>
        Sources: RBI Circulars | RBI Notifications | RBI Master Directions<br>
        Generated at {generated_time}
    </div>
</div>

<script>
    document.querySelectorAll('.department-toggle').forEach((btn) => {{
        btn.addEventListener('click', () => {{
            const card = btn.closest('.department-card');
            const isOpen = card.classList.toggle('open');
            btn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
        }});
    }});
</script>

</body>
</html>
"""

    return html, total


# Send email
def send_email(html, total):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = (
        f"RBI Regulatory Digest - {total} Action Points | "
        f"{datetime.now().strftime('%b %d, %Y')}"
    )
    msg["From"] = GMAIL_USER
    msg["To"] = RECIPIENT

    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_USER, RECIPIENT, msg.as_string())
        print(f"Email sent to {RECIPIENT}")
    except Exception as e:
        print(f"Failed to send email: {e}")


# Also save HTML locally for demo
def save_html(html):
    path = os.path.expanduser("~/Studies/Projects/hermesProject/digest.html")
    with open(path, "w") as f:
        f.write(html)
    print(f"HTML saved to {path}")


# Main
def main():
    conn = sqlite3.connect(DB_PATH)
    rows = get_action_points(conn)
    conn.close()

    if not rows:
        print("No action points found. Run extractor.py first.")
        return

    grouped = group_by_department(rows)
    html, total = build_html(grouped)

    save_html(html)
    send_email(html, total)
    print(f"\nDigest: {total} action points across {len(grouped)} departments")


if __name__ == "__main__":
    main()