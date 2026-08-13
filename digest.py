import sqlite3
import smtplib
import os
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime
from collections import defaultdict

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.getenv("DB_PATH", os.path.join(PROJECT_ROOT, "circulars.db"))
GMAIL_USER = os.getenv("GMAIL_USER", "")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "")
RECIPIENT = os.getenv("RECIPIENT", "")
DIGEST_HTML_PATH = os.getenv("DIGEST_HTML_PATH", os.path.join(PROJECT_ROOT, "digest.html"))

def get_action_points(conn):
    rows = conn.execute("""
        SELECT ap.action, ap.deadline, ap.department, ap.evidence,
               c.title, c.date, c.url, c.source
        FROM action_points ap
        JOIN circulars c ON ap.circular_id = c.id
        ORDER BY ap.department, ap.deadline
    """).fetchall()
    return rows

def group_by_department(rows):
    grouped = defaultdict(list)
    for row in rows:
        action, deadline, dept, evidence, title, date, url, source = row
        grouped[dept].append({
            "action": action, "deadline": deadline, "evidence": evidence,
            "circular": title, "date": date, "source_url": url,
        })
    return grouped

def parse_deadline(value):
    if not value or value in ("Not specified", ""):
        return None
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y"):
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
        if "immediate" in str(deadline_value).lower():
            return "CRITICAL"
        return "MEDIUM"
    days = (parsed.date() - datetime.now().date()).days
    if days <= 7:   return "CRITICAL"
    if days <= 30:  return "HIGH"
    if days <= 90:  return "MEDIUM"
    return "LOW"

def build_html(grouped):
    today          = datetime.now().strftime("%d %B %Y")
    generated_time = datetime.now().strftime("%d %b %Y %H:%M")
    total          = sum(len(v) for v in grouped.values())
    critical = high = medium = low = 0
    timeline_items = []

    dept_blocks = ""
    for dept, items in grouped.items():
        dept_critical = sum(1 for i in items if classify_priority(i["deadline"]) == "CRITICAL")
        dept_high     = sum(1 for i in items if classify_priority(i["deadline"]) == "HIGH")

        if dept_critical:
            dept_risk_color = "#A32D2D"; dept_risk_label = "CRITICAL"; dot_cls = "r"
        elif dept_high:
            dept_risk_color = "#854F0B"; dept_risk_label = "HIGH"; dot_cls = "a"
        else:
            dept_risk_color = "#3B6D11"; dept_risk_label = "MEDIUM"; dot_cls = ""

        cards = ""
        for item in items:
            p        = classify_priority(item["deadline"])
            url      = item["source_url"] or "#"
            action   = item["action"]
            dl       = item["deadline"] or "Not specified"
            evidence = item["evidence"] or "Regulatory action identified from RBI circular."
            circ     = item["circular"][:65] + ("…" if len(item["circular"]) > 65 else "")

            if p == "CRITICAL":
                critical += 1
                row_cls = "row crit"; dl_cls = "dl ov"; pill_cls = "pill r"
                dl_label = dl + (" · overdue" if (parse_deadline(dl) and (parse_deadline(dl).date() - datetime.now().date()).days < 0) else "")
            elif p == "HIGH":
                high += 1
                row_cls = "row high"; dl_cls = "dl hi"; pill_cls = "pill a"
                dl_label = dl
            elif p == "MEDIUM":
                medium += 1
                row_cls = "row"; dl_cls = "dl"; pill_cls = "pill"
                dl_label = dl
            else:
                low += 1
                row_cls = "row"; dl_cls = "dl na"; pill_cls = "pill"
                dl_label = dl

            parsed = parse_deadline(dl)
            if parsed:
                timeline_items.append({"date": parsed, "deadline": dl, "action": action, "dept": dept, "priority": p})

            cards += f"""
<div class="{row_cls}">
  <div class="c1">
    <p class="at">{action}</p>
    <a class="sl" href="{url}" target="_blank">
      <i class="ti ti-external-link" aria-hidden="true"></i> {circ}
    </a>
  </div>
  <div class="c2">
    <span class="{dl_cls}">{dl_label}</span>
    <span class="{pill_cls}">{dept}</span>
  </div>
  <div class="c3"><p class="pt">{evidence}</p></div>
</div>"""

        dept_blocks += f"""
<div class="dept-card">
  <button class="dept-toggle" onclick="this.closest('.dept-card').classList.toggle('open')">
    <div class="dept-l">
      <div class="dept-dot {dot_cls}"></div>
      <span class="dept-name">{dept}</span>
      <span class="dept-risk" style="color:{dept_risk_color};">{dept_risk_label}</span>
    </div>
    <div class="dept-stats">
      <span>{len(items)} actions</span>
      <span>{dept_critical} critical</span>
      <i class="ti ti-chevron-down chevron" aria-hidden="true"></i>
    </div>
  </button>
  <div class="dept-body">
    <div class="col-heads">
      <span class="ch">Action required</span>
      <span class="ch">Deadline · dept</span>
      <span class="ch">What this means</span>
    </div>
    {cards}
  </div>
</div>"""

    timeline_items.sort(key=lambda x: x["date"])
    timeline_html = ""
    for t in timeline_items[:10]:
        pc = "#A32D2D" if t["priority"]=="CRITICAL" else "#854F0B" if t["priority"]=="HIGH" else "#3B6D11"
        timeline_html += f"""
<div class="trow">
  <div class="tc date">{t['deadline']}</div>
  <div class="tc">{t['action'][:90]}{'…' if len(t['action'])>90 else ''}</div>
  <div class="tc dept">{t['dept']}</div>
  <div class="tc"><span style="font-size:10px;font-weight:500;color:{pc};">{t['priority']}</span></div>
</div>"""

    if not timeline_html:
        timeline_html = "<div class='trow'><div class='tc' style='color:#9E958A;'>No upcoming deadlines found.</div></div>"

    heatmap_html = ""
    for dept, items in grouped.items():
        dc = sum(1 for i in items if classify_priority(i["deadline"]) == "CRITICAL")
        dh = sum(1 for i in items if classify_priority(i["deadline"]) == "HIGH")
        if dc: risk="CRITICAL"; rc="#A32D2D"
        elif dh: risk="HIGH"; rc="#854F0B"
        else: risk="MEDIUM"; rc="#3B6D11"
        heatmap_html += f"""
<div class="hrow">
  <div class="hc">{dept}</div>
  <div class="hc" style="color:{rc};font-weight:500;">{risk}</div>
  <div class="hc">{len(items)}</div>
</div>"""

    score = max(0, 100 - critical * 5 - high * 3 - medium)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Hermes Regulatory Intelligence</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@tabler/icons-webfont@latest/tabler-icons.min.css">
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{background:#F5F0E8;color:#2C2A24;font-family:"Segoe UI","IBM Plex Sans",sans-serif;font-size:13px;}}
a{{color:inherit;text-decoration:none;}}
.nav{{background:#2C2A24;padding:14px 32px;display:flex;align-items:center;justify-content:space-between;position:sticky;top:0;z-index:10;}}
.nav-brand{{display:flex;align-items:center;gap:10px;}}
.logo{{width:30px;height:30px;background:#3B6D11;border-radius:6px;display:flex;align-items:center;justify-content:center;color:#C0DD97;font-size:11px;font-weight:500;}}
.nav-title{{color:#F5F0E8;font-size:14px;font-weight:500;}}
.nav-sub{{color:#888780;font-size:11px;}}
.nav-date{{color:#888780;font-size:11px;text-align:right;line-height:1.6;}}
.wrap{{max-width:1600px;margin:0 auto;padding:24px 32px;}}
.kpis{{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin-bottom:20px;}}
.kpi{{background:white;border:0.5px solid #D6CCBA;border-radius:8px;padding:14px 16px;}}
.kpi-n{{font-size:26px;font-weight:500;color:#2C2A24;line-height:1;}}
.kpi-n.r{{color:#A32D2D;}}
.kpi-l{{font-size:11px;color:#6B6459;margin-top:3px;}}
.dept-card{{background:white;border:0.5px solid #D6CCBA;border-radius:10px;margin-bottom:12px;overflow:hidden;}}
.dept-toggle{{width:100%;background:#EAE3D5;border:none;padding:14px 16px;display:flex;align-items:center;justify-content:space-between;cursor:pointer;text-align:left;}}
.dept-toggle:hover{{background:#DDD5C5;}}
.dept-l{{display:flex;align-items:center;gap:10px;}}
.dept-dot{{width:8px;height:8px;border-radius:50%;background:#3B6D11;flex-shrink:0;}}
.dept-dot.r{{background:#A32D2D;}}
.dept-dot.a{{background:#854F0B;}}
.dept-name{{font-size:14px;font-weight:500;color:#2C2A24;}}
.dept-risk{{font-size:12px;font-weight:500;}}
.dept-stats{{display:flex;gap:14px;align-items:center;font-size:11px;color:#9E958A;}}
.chevron{{font-size:14px;color:#9E958A;transition:transform .2s;}}
.dept-card.open .chevron{{transform:rotate(180deg);}}
.dept-body{{display:none;padding:14px 16px;}}
.dept-card.open .dept-body{{display:block;}}
.col-heads{{display:grid;grid-template-columns:1fr 160px 1fr;padding:0 2px;margin-bottom:6px;}}
.ch{{font-size:10px;color:#9E958A;text-transform:uppercase;letter-spacing:.05em;font-weight:500;}}
.row{{display:grid;grid-template-columns:1fr 160px 1fr;border:0.5px solid #D6CCBA;border-radius:8px;margin-bottom:6px;overflow:hidden;background:white;}}
.row.crit{{border-color:#F09595;}}
.row.high{{border-color:#FAC775;}}
.c1{{padding:12px 14px;border-right:0.5px solid #D6CCBA;}}
.row.crit .c1{{border-right-color:#F09595;}}
.row.high .c1{{border-right-color:#FAC775;}}
.c2{{padding:12px 14px;border-right:0.5px solid #D6CCBA;display:flex;flex-direction:column;justify-content:center;gap:6px;}}
.row.crit .c2{{border-right-color:#F09595;}}
.row.high .c2{{border-right-color:#FAC775;}}
.c3{{padding:12px 14px;background:#F5F0E8;display:flex;align-items:flex-start;}}
.row.crit .c3{{background:#FCEBEB;}}
.row.high .c3{{background:#FAEEDA;}}
.at{{font-size:12px;color:#2C2A24;line-height:1.5;margin-bottom:5px;font-weight:500;}}
.row.crit .at{{color:#791F1F;}}
.row.high .at{{color:#633806;}}
.sl{{font-size:11px;color:#3B6D11;display:inline-flex;align-items:center;gap:3px;}}
.sl:hover{{text-decoration:underline;}}
.row.crit .sl{{color:#A32D2D;}}
.row.high .sl{{color:#854F0B;}}
.dl{{font-size:11px;font-weight:500;color:#2C2A24;}}
.dl.ov{{color:#A32D2D;}}
.dl.hi{{color:#854F0B;}}
.dl.na{{color:#9E958A;font-weight:400;}}
.pill{{display:inline-block;font-size:10px;padding:2px 8px;border-radius:99px;background:#EAF3DE;color:#3B6D11;}}
.pill.r{{background:#FCEBEB;color:#A32D2D;}}
.pill.a{{background:#FAEEDA;color:#854F0B;}}
.pt{{font-size:12px;color:#6B6459;line-height:1.6;}}
.row.crit .pt{{color:#791F1F;}}
.row.high .pt{{color:#633806;}}
.panels{{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:20px;}}
.panel{{background:white;border:0.5px solid #D6CCBA;border-radius:10px;padding:16px 18px;}}
.panel-title{{font-size:13px;font-weight:500;color:#2C2A24;margin-bottom:12px;border-bottom:0.5px solid #EAE3D5;padding-bottom:10px;}}
.trow{{display:grid;grid-template-columns:140px 2fr 110px 90px;gap:8px;padding:8px 0;border-bottom:0.5px solid #EAE3D5;align-items:center;}}
.trow:last-child{{border-bottom:none;}}
.tc{{font-size:11px;color:#2C2A24;}}
.tc.date{{color:#6B6459;}}
.tc.dept{{color:#6B6459;}}
.hrow{{display:grid;grid-template-columns:2fr 1fr 80px;gap:8px;padding:8px 0;border-bottom:0.5px solid #EAE3D5;align-items:center;}}
.hrow:last-child{{border-bottom:none;}}
.hc{{font-size:11px;color:#2C2A24;}}
.footer{{padding:14px 32px;background:#EAE3D5;border-top:0.5px solid #D6CCBA;display:flex;align-items:center;justify-content:space-between;}}
.ft{{font-size:11px;color:#9E958A;}}
.fl{{font-size:11px;color:#3B6D11;}}
@media(max-width:900px){{
  .kpis{{grid-template-columns:repeat(2,1fr);}}
  .panels{{grid-template-columns:1fr;}}
  .col-heads,.row{{grid-template-columns:1fr;}}
  .c1,.c2{{border-right:none;border-bottom:0.5px solid #D6CCBA;}}
}}
</style>
</head>
<body>
<div class="nav">
  <div class="nav-brand">
    <div class="logo">RD</div>
    <div>
      <div class="nav-title">Regulatory Digest</div>
      <div class="nav-sub">Hermes Agent · RBI notification feed</div>
    </div>
  </div>
  <div class="nav-date">{today}<br>{generated_time} IST · auto-generated</div>
</div>

<div class="wrap">
  <div class="kpis">
    <div class="kpi"><div class="kpi-n r">{critical}</div><div class="kpi-l">Critical items</div></div>
    <div class="kpi"><div class="kpi-n">{total}</div><div class="kpi-l">Action points</div></div>
    <div class="kpi"><div class="kpi-n">{len(grouped)}</div><div class="kpi-l">Departments</div></div>
    <div class="kpi"><div class="kpi-n">{len(timeline_items)}</div><div class="kpi-l">With deadlines</div></div>
    <div class="kpi"><div class="kpi-n">{score}</div><div class="kpi-l">Compliance score</div></div>
  </div>

  {dept_blocks}

  <div class="panels">
    <div class="panel">
      <div class="panel-title">Compliance timeline</div>
      <div class="trow" style="border-bottom:0.5px solid #D6CCBA;margin-bottom:4px;">
        <div class="tc" style="color:#9E958A;font-size:10px;text-transform:uppercase;letter-spacing:.05em;">Date</div>
        <div class="tc" style="color:#9E958A;font-size:10px;text-transform:uppercase;letter-spacing:.05em;">Action</div>
        <div class="tc" style="color:#9E958A;font-size:10px;text-transform:uppercase;letter-spacing:.05em;">Dept</div>
        <div class="tc" style="color:#9E958A;font-size:10px;text-transform:uppercase;letter-spacing:.05em;">Priority</div>
      </div>
      {timeline_html}
    </div>
    <div class="panel">
      <div class="panel-title">Department risk heatmap</div>
      <div class="hrow" style="border-bottom:0.5px solid #D6CCBA;margin-bottom:4px;">
        <div class="hc" style="color:#9E958A;font-size:10px;text-transform:uppercase;letter-spacing:.05em;">Department</div>
        <div class="hc" style="color:#9E958A;font-size:10px;text-transform:uppercase;letter-spacing:.05em;">Risk</div>
        <div class="hc" style="color:#9E958A;font-size:10px;text-transform:uppercase;letter-spacing:.05em;">Actions</div>
      </div>
      {heatmap_html}
    </div>
  </div>
</div>

<div class="footer">
  <span class="ft">Generated by Hermes Regulatory Intelligence · RBI Circulars · RBI Notifications · {generated_time}</span>
  <a href="https://rbi.org.in" class="fl" target="_blank">rbi.org.in ↗</a>
</div>

<script>
document.querySelectorAll('.dept-card').forEach(function(c,i){{if(i===0)c.classList.add('open');}});
</script>
</body>
</html>"""
    return html, total

def send_email(html, total):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"RBI Regulatory Digest — {total} Action Points | {datetime.now().strftime('%b %d, %Y')}"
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

def save_html(html):
    with open(DIGEST_HTML_PATH, "w") as f:
        f.write(html)
    print(f"HTML saved to {DIGEST_HTML_PATH}")

def main():
    if not GMAIL_USER or not GMAIL_APP_PASSWORD or not RECIPIENT:
        print("Email delivery skipped: set GMAIL_USER, GMAIL_APP_PASSWORD, and RECIPIENT environment variables.")

    conn = sqlite3.connect(DB_PATH)
    rows = get_action_points(conn)
    conn.close()
    if not rows:
        print("No action points found. Run extractor.py first.")
        return
    grouped = group_by_department(rows)
    html, total = build_html(grouped)
    save_html(html)
    if GMAIL_USER and GMAIL_APP_PASSWORD and RECIPIENT:
        send_email(html, total)
    print(f"\nDigest: {total} action points across {len(grouped)} departments")

if __name__ == "__main__":
    main()