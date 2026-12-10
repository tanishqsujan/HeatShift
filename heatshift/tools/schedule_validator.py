from datetime import date, datetime

from heatshift.config import BAN_START, BAN_END, BAN_HOURS
from heatshift.tools.heat_index import hour_allows
from heatshift.tools.acclimatization import acclimatization_limit


def ban_active(date_str):
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
    except Exception:
        return False
    return BAN_START <= (d.month, d.day) <= BAN_END


def exempt_supported(state, task_id):
    info = (state.get("exemptions") or {}).get(task_id)
    return bool(info) and info.get("verdict") == "supported"


def topo_order(tasks):
    """Order tasks so that dependencies come first. Raises ValueError on a cycle or unknown id."""
    ids = [t["id"] for t in tasks]
    for t in tasks:
        for d in t.get("depends_on", []):
            if d not in ids:
                raise ValueError(f"task '{t['name']}' depends on unknown task id '{d}'")

    remaining = {t["id"]: set(t.get("depends_on", [])) for t in tasks}
    order = []
    while remaining:
        ready = [i for i in ids if i in remaining and not remaining[i]]
        if not ready:
            raise ValueError("circular dependency between: " + ", ".join(remaining))
        for i in ready:
            order.append(i)
            del remaining[i]
        for deps in remaining.values():
            deps.difference_update(ready)
    return order


def _issue(kind, detail, rules, task_id=None, hour=None, worker=None, limit=None):
    return {"type": kind, "detail": detail, "rules": rules,
            "task_id": task_id, "hour": hour, "worker": worker, "limit": limit}


def validate_plan(state, plan, include_worker_rules=True):
    issues = []
    if not plan:
        return issues

    tasks = {t["id"]: t for t in state["tasks"]}
    risk = {r["hour"]: r for r in (state.get("hourly_risk") or [])}
    ban = ban_active(state.get("plan_date"))

    last_hour = {}
    for seg in plan["segments"]:
        last_hour[seg["task_id"]] = max(last_hour.get(seg["task_id"], -1), seg["hour"])

    booked = set()
    for seg in plan["segments"]:
        t = tasks.get(seg["task_id"])
        if not t:
            continue
        h = seg["hour"]

        if t["outdoor"]:
            if ban and h in BAN_HOURS and not exempt_supported(state, t["id"]):
                issues.append(_issue("ban_window",
                    f"'{t['name']}' is scheduled at {h:02d}:00, inside the midday break", ["MOHRE-1"], t["id"], h))
            r = risk.get(h)
            if r is None or not hour_allows(t["intensity"], r["level"], h):
                issues.append(_issue("heat_limit",
                    f"'{t['name']}' ({t['intensity']} work) at {h:02d}:00 is above the heat limit", ["HIDX-1", "HIDX-2"], t["id"], h))

        for d in t.get("depends_on", []):
            if d in last_hour and h <= last_hour[d]:
                issues.append(_issue("dependency",
                    f"'{t['name']}' starts before the task it depends on has finished", [], t["id"], h))

        for w in seg["workers"]:
            if (h, w) in booked:
                issues.append(_issue("double_booked", f"{w} is booked twice at {h:02d}:00", [], t["id"], h, w))
            booked.add((h, w))

    if include_worker_rules:
        workers = {w["name"]: w for w in state["workers"]}
        used = {}
        flagged = set()
        for seg in plan["segments"]:
            t = tasks.get(seg["task_id"])
            if not t or not t["outdoor"]:
                continue
            for w in seg["workers"]:
                used[w] = used.get(w, 0) + 1
                info = workers.get(w)
                if t["intensity"] == "heavy" and info and info["status"] != "acclimatized" and (w, t["id"]) not in flagged:
                    flagged.add((w, t["id"]))
                    issues.append(_issue("new_worker_heavy",
                        f"{w} is not acclimatized ({info['status']}) but is assigned to heavy task '{t['name']}'",
                        ["HYDR-2", "OSHA-NEW-4"], t["id"], None, w))

        for w, hours in used.items():
            info = workers.get(w)
            if not info:
                continue
            lim = acclimatization_limit(info["status"], info["day_on_site"])
            allowed = int(lim["max_hours"])
            if hours > allowed:
                issues.append(_issue("exposure_limit",
                    f"{w} ({info['status']}, day {info['day_on_site']}) has {hours} h in the heat but may only do {allowed} h today",
                    [lim["rule"], "OSHA-NEW-2"], None, None, w, allowed))
    return issues
