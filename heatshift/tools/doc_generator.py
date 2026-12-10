from html import escape

from heatshift.config import OUTPUT_DIR
from heatshift.presenter import plan_rows

DISCLAIMER = ("Decision support only. The site supervisor and safety officer remain responsible. "
              "Rest and water timings are project defaults, not legal requirements.")

BRIEFING = [
    "Drink water often, about a cup every 15 to 20 minutes while working.",
    "Take your rest breaks in the shade, even if you feel fine.",
    "Tell your supervisor at once if you feel dizzy, sick, confused or stop sweating.",
    "Watch your buddy for signs of heat illness. New workers do less work in the first days on purpose.",
]


def _content(state):
    """Collect everything that goes into the document, so Word and HTML show the same thing."""
    site = state["site"]["name"] if state.get("site") else "unknown site"
    names = {t["id"]: t["name"] for t in state["tasks"]}
    forecast = state.get("forecast") or {}
    comp = state.get("compliance") or {}

    schedule = [[r["Task"], r["Time"], r["Workers"], r["Heat level"], r["Rest and water"]] for r in plan_rows(state)]
    carry = [f"{names.get(u['task_id'], u['task_id'])}: {u['remaining_worker_hours']} worker-hours left over. {u['reason']}"
             for u in (state["plan"] or {}).get("unscheduled", [])]
    heat = [[f"{r['hour']:02d}:00", r["temp_c"], r["rh"], r["heat_index_c"], r["label"]] for r in state["hourly_risk"]]
    cites = [f"[{c['chunk_id']}] {c['source']} ({c['authority']}) {c['url']}" for c in comp.get("citations", [])]

    return {
        "title": "HeatShift daily work schedule",
        "info": f"Site: {site}    Date: {state['plan_date']}    Plan version: {state['plan_version']}",
        "schedule": schedule,
        "carry": carry,
        "forecast_source": forecast.get("source", "n/a"),
        "heat": heat,
        "verdict": comp.get("verdict", "n/a"),
        "summary": comp.get("summary", ""),
        "checks": comp.get("checks_passed", []),
        "cites": cites,
    }


SCHEDULE_HEADERS = ["Task", "Time", "Workers", "Heat level", "Rest and water"]
HEAT_HEADERS = ["Hour", "Temp (C)", "Humidity (%)", "Heat index (C)", "Level"]


def _write_docx(c, path):
    from docx import Document          

    def table(doc, headers, rows):
        t = doc.add_table(rows=1, cols=len(headers))
        t.style = "Table Grid"
        for i, h in enumerate(headers):
            t.rows[0].cells[i].text = h
        for row in rows:
            cells = t.add_row().cells
            for i, v in enumerate(row):
                cells[i].text = str(v)

    doc = Document()
    doc.add_heading(c["title"], 0)
    doc.add_paragraph(c["info"])
    doc.add_paragraph(DISCLAIMER)
    doc.add_heading("1. Schedule", 1)
    table(doc, SCHEDULE_HEADERS, c["schedule"])
    if c["carry"]:
        doc.add_heading("Tasks that could not be finished today", 2)
        for line in c["carry"]:
            doc.add_paragraph(line, style="List Bullet")
    doc.add_heading("2. Heat conditions", 1)
    doc.add_paragraph(f"Forecast source: {c['forecast_source']}")
    table(doc, HEAT_HEADERS, c["heat"])
    doc.add_heading("3. Compliance review", 1)
    doc.add_paragraph(f"Verdict: {c['verdict']}")
    doc.add_paragraph(c["summary"])
    for line in c["checks"]:
        doc.add_paragraph(line, style="List Bullet")
    doc.add_paragraph("Sources cited:")
    for line in c["cites"]:
        doc.add_paragraph(line, style="List Bullet")
    doc.add_heading("4. Worker briefing", 1)
    for line in BRIEFING:
        doc.add_paragraph(line, style="List Bullet")
    doc.save(path)


def _write_html(c, path):
    def table(headers, rows):
        head = "".join(f"<th>{escape(h)}</th>" for h in headers)
        body = "".join("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>" for row in rows)
        return f"<table><tr>{head}</tr>{body}</table>"

    def bullets(items):
        return "<ul>" + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>"

    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{escape(c['title'])}</title>
<style>
body {{ font-family: Arial, sans-serif; margin: 40px; max-width: 900px; }}
table {{ border-collapse: collapse; width: 100%; margin: 10px 0; }}
th, td {{ border: 1px solid #999; padding: 6px 8px; text-align: left; font-size: 14px; }}
th {{ background: #eee; }}
</style></head><body>
<h1>{escape(c['title'])}</h1>
<p>{escape(c['info'])}</p>
<p><i>{escape(DISCLAIMER)}</i></p>
<h2>1. Schedule</h2>
{table(SCHEDULE_HEADERS, c['schedule'])}
{('<h3>Tasks that could not be finished today</h3>' + bullets(c['carry'])) if c['carry'] else ''}
<h2>2. Heat conditions</h2>
<p>Forecast source: {escape(c['forecast_source'])}</p>
{table(HEAT_HEADERS, c['heat'])}
<h2>3. Compliance review</h2>
<p>Verdict: {escape(str(c['verdict']))}</p>
<p>{escape(c['summary'])}</p>
{bullets(c['checks'])}
<p>Sources cited:</p>
{bullets(c['cites'])}
<h2>4. Worker briefing</h2>
{bullets(BRIEFING)}
</body></html>"""
    path.write_text(html, encoding="utf-8")


def build_schedule_doc(state):
    OUTPUT_DIR.mkdir(exist_ok=True)
    c = _content(state)
    base = f"HeatShift_{state['plan_date']}_v{state['plan_version']}"

    try:
        path = OUTPUT_DIR / f"{base}.docx"
        _write_docx(c, path)
    except Exception:
        path = OUTPUT_DIR / f"{base}.html"
        _write_html(c, path)
    return path