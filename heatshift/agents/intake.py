import json
from datetime import date, datetime

from heatshift.llm import chat_json
from heatshift.state import log
from heatshift.tools.schedule_validator import topo_order

CITY_COORDS = {
    "dubai": (25.2048, 55.2708), "abu dhabi": (24.4539, 54.3773), "sharjah": (25.3463, 55.4209),
    "ajman": (25.4052, 55.5136), "ras al khaimah": (25.7895, 55.9432), "fujairah": (25.1288, 56.3265),
    "umm al quwain": (25.5647, 55.5552), "al ain": (24.2075, 55.7447),
}

INTAKE_SYSTEM = """You are the Site Intake Agent of HeatShift, a heat-safe work scheduling assistant for outdoor labour in the UAE.
Read the supervisor's message and extract structured information. Reply with ONE JSON object only, no other text.
Use null or an empty list for anything the supervisor did not mention. Never invent values.

JSON format:
{
  "plan_date": "YYYY-MM-DD" or null,
  "location": "city name" or null,
  "crew": {"total": int or null, "new_workers": int or null, "returning_workers": int or null, "new_worker_day_on_site": int or null} or null,
  "tasks": [{"id": "T1", "name": "...", "duration_h": number or null, "workers_needed": int or null,
             "intensity": "heavy" or "medium" or "light" or null, "depends_on": ["T1"],
             "outdoor": true or false, "exempt_claim": true or false, "exempt_reason": "..." or null}],
  "remove_tasks": ["T2"],
  "preferences": {"avoid_hours": [ints from 0 to 23], "earliest_start": int or null, "latest_end": int or null},
  "ambiguities": ["a short question about anything unclear"]
}

Rules:
- Heavy work means digging, lifting, concrete, rebar, masonry, demolition. Medium means formwork, scaffolding, installing. Light means inspection, cleanup, painting, measuring.
- Reuse the id of an existing task when the supervisor changes it. New tasks get the next unused id (T1, T2, T3 ...). Include only tasks that are new or changed.
- depends_on lists the ids of tasks that must finish first.
- exempt_claim is true only if the supervisor says the task is exempt from the midday break or cannot be stopped or postponed. Put their reason in exempt_reason.
- Hours use the 24-hour clock. 'No work after 10' means latest_end 10.
- "crew.total" is everyone on site. Workers who are new to the heat are counted in new_workers.
- returning_workers is ONLY for workers the supervisor says are coming back after an absence of a week or more. Otherwise use null. Workers who are not described as new are experienced, do not put them in returning_workers.
- Convert dates like '20 July 2027' to 2027-07-20. Use today's date to resolve words like 'tomorrow'.
- Assume tasks are outdoor unless the supervisor says otherwise. Do not ask about things that can be assumed or were already stated.
- Only list an ambiguity if the plan cannot be made without the answer, otherwise use an empty list. Do not ask about missing hours, workers or location, the program asks those itself.
"""


def _num(x):
    try:
        v = float(x)
        return v if v > 0 else None
    except (TypeError, ValueError):
        return None


def _int(x):
    v = _num(x)
    return int(v) if v else None


def parse_date(x):
    try:
        return datetime.strptime(str(x), "%Y-%m-%d").date()
    except Exception:
        return None


def find_city(text):
    if not text:
        return None
    lower = str(text).lower()
    for name in CITY_COORDS:
        if name in lower:
            return name
    return None


def build_workers(total, new_n, returning_n, new_day):
    total = int(total)
    new_n = min(int(new_n or 0), total)
    returning_n = min(int(returning_n or 0), total - new_n)
    ok = total - new_n - returning_n
    workers = []
    for _ in range(ok):
        workers.append({"name": f"W{len(workers) + 1}", "status": "acclimatized", "day_on_site": 30})
    for _ in range(returning_n):
        workers.append({"name": f"W{len(workers) + 1}", "status": "returning", "day_on_site": 1})
    for _ in range(new_n):
        workers.append({"name": f"W{len(workers) + 1}", "status": "new", "day_on_site": int(new_day or 1)})
    return workers


def snapshot(s):
    return json.dumps({"d": s["plan_date"], "site": s["site"], "tasks": s["tasks"],
                       "workers": s["workers"], "prefs": s["preferences"]}, sort_keys=True)


def merge_message(s, data):
    d = parse_date(data.get("plan_date"))
    if d:
        s["plan_date"] = d.isoformat()

    city = find_city(data.get("location"))
    if city:
        lat, lon = CITY_COORDS[city]
        s["site"] = {"name": city.title(), "lat": lat, "lon": lon}

    crew = data.get("crew")
    if isinstance(crew, dict) and _int(crew.get("total")):
        s["workers"] = build_workers(crew["total"], crew.get("new_workers"),
                                     crew.get("returning_workers"), crew.get("new_worker_day_on_site"))

    for rid in data.get("remove_tasks") or []:
        s["tasks"] = [t for t in s["tasks"] if t["id"] != rid]
        for t in s["tasks"]:
            t["depends_on"] = [x for x in t["depends_on"] if x != rid]

    for inc in data.get("tasks") or []:
        tid = str(inc.get("id") or "").strip()
        if not tid:
            n = len(s["tasks"]) + 1
            while any(t["id"] == f"T{n}" for t in s["tasks"]):
                n += 1
            tid = f"T{n}"
        task = next((t for t in s["tasks"] if t["id"] == tid), None)
        if task is None:
            task = {"id": tid, "name": inc.get("name") or tid, "duration_h": None, "workers_needed": None,
                    "intensity": "medium", "depends_on": [], "outdoor": True,
                    "exempt_claim": False, "exempt_reason": None}
            s["tasks"].append(task)
        if inc.get("name"):
            task["name"] = inc["name"]
        if _num(inc.get("duration_h")):
            task["duration_h"] = _num(inc["duration_h"])
        if _int(inc.get("workers_needed")):
            task["workers_needed"] = _int(inc["workers_needed"])
        if inc.get("intensity") in ("heavy", "medium", "light"):
            task["intensity"] = inc["intensity"]
        if inc.get("depends_on"):
            task["depends_on"] = [str(x) for x in inc["depends_on"] if str(x) != tid]
        if isinstance(inc.get("outdoor"), bool):
            task["outdoor"] = inc["outdoor"]
        if inc.get("exempt_claim") is True:
            task["exempt_claim"] = True
        if inc.get("exempt_reason"):
            task["exempt_reason"] = str(inc["exempt_reason"])

    prefs = data.get("preferences") or {}
    avoid = [int(h) for h in (prefs.get("avoid_hours") or []) if isinstance(h, (int, float))]
    s["preferences"]["avoid_hours"] = sorted(set(s["preferences"]["avoid_hours"]) | set(avoid))
    if isinstance(prefs.get("earliest_start"), (int, float)):
        s["preferences"]["earliest_start"] = int(prefs["earliest_start"])
    if isinstance(prefs.get("latest_end"), (int, float)):
        s["preferences"]["latest_end"] = int(prefs["latest_end"])


def compute_missing(s, ambiguities):
    qs = []
    if not s["plan_date"]:
        qs.append("Which date is this plan for? (for example 20 July 2027)")
    if not s["site"]:
        qs.append("Which city is the site in? (for example Dubai)")
    if not s["workers"]:
        qs.append("How many workers are on site, and how many of them are new to working in the heat?")
    if not s["tasks"]:
        qs.append("Which tasks do you want to plan? Please give the name, hours needed and workers needed for each.")
    for t in s["tasks"]:
        if not t["duration_h"]:
            qs.append(f"How many hours does '{t['name']}' take?")
        if not t["workers_needed"]:
            qs.append(f"How many workers does '{t['name']}' need?")
        if t["exempt_claim"] and not t["exempt_reason"]:
            qs.append(f"You said '{t['name']}' is exempt from the midday break. Why can it not be postponed until after the break?")
    if s["tasks"]:
        try:
            topo_order(s["tasks"])
        except ValueError as e:
            qs.append(f"There is a problem with the task order ({e}). Which task should come first?")
    return qs


def intake_node(state):
    s = dict(state)
    text = s["pending_input"]
    s["pending_input"] = None
    s["user_messages"] = list(s["user_messages"]) + [text]
    before = snapshot(s)

    known = {"plan_date": s["plan_date"], "location": s["site"]["name"] if s["site"] else None,
             "workers_on_site": len(s["workers"]), "tasks": s["tasks"], "preferences": s["preferences"]}
    prompt = (f"Today's date: {date.today().isoformat()}\n"
              f"Information already known (JSON): {json.dumps(known)}\n"
              f"Supervisor message: {text}")

    try:
        data = chat_json(INTAKE_SYSTEM, prompt)
    except ValueError:
        log(s, "Intake", "I could not read the model's answer for this message.")
        s["notices"].append("I could not understand that message. Please send it again.")
        return s

    crew = data.get("crew")
    if isinstance(crew, dict) and crew.get("returning_workers"):
        lower = text.lower()
        if not any(w in lower for w in ["return", "back from", "absence", "came back", "rejoin", "re-join"]):
            crew["returning_workers"] = None

    merge_message(s, data)
    s["missing_info"] = compute_missing(s, data.get("ambiguities") or [])

    changed = snapshot(s) != before
    was_rejected = bool(s["approval"]) and s["approval"].get("status") == "rejected"

    if changed:
        had_plan = s["plan"] is not None
        if had_plan:
            s["previous_plan"] = s["plan"]
        s["plan"] = None
        s["compliance"] = None
        s["constraints"] = []
        s["revisions"] = 0
        s["documents"] = []
        s["alerts"] = []
        s["notices"] = []
        s["replan_reason"] = "requirements changed" if had_plan else None
        if json.loads(before)["d"] != s["plan_date"] or json.loads(before)["site"] != s["site"]:
            s["forecast"] = None
            s["hourly_risk"] = None
        log(s, "Intake", f"Understood the message and updated the case ({len(s['tasks'])} tasks, "
                         f"{len(s['workers'])} workers, date {s['plan_date']}).")
    else:
        log(s, "Intake", "The message did not change the plan inputs.")

    for a in (data.get("ambiguities") or [])[:2]:
        if a and a not in s["asked_questions"]:
            s["asked_questions"].append(a)
            s["notices"].append(f"Please confirm: {a}")

    if was_rejected:
        s["approval"] = None

    if s["missing_info"]:
        log(s, "Intake", f"Missing or unclear information, asking {len(s['missing_info'])} question(s).")
    return s