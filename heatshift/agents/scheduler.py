from heatshift.config import (WORK_START_HOUR, WORK_END_HOUR, SHIFT_HOURS, BAN_HOURS)
from heatshift.state import log
from heatshift.tools.heat_index import hour_allows
from heatshift.tools.schedule_validator import (ban_active, exempt_supported, topo_order, validate_plan)


def build_plan(s):
    tasks = s["tasks"]
    by_id = {t["id"]: t for t in tasks}
    workers = [w["name"] for w in s["workers"]]
    prefs = s["preferences"]
    risk = {r["hour"]: r for r in s["hourly_risk"]}
    ban = ban_active(s["plan_date"])

    cap = {w: float(SHIFT_HOURS) for w in workers}
    no_heavy = set()
    for c in s["constraints"]:
        if c["type"] == "max_hours":
            cap[c["worker"]] = min(cap[c["worker"]], c["hours"])
        elif c["type"] == "no_heavy":
            no_heavy.add(c["worker"])

    start_h = max(WORK_START_HOUR, prefs.get("earliest_start") or 0)
    end_h = min(WORK_END_HOUR, prefs.get("latest_end") or WORK_END_HOUR)
    avoid = set(prefs.get("avoid_hours") or [])

    busy = {}
    used = {w: 0 for w in workers}
    segments, unscheduled = [], []
    last_hour, left = {}, {}

    for tid in topo_order(tasks):
        t = by_id[tid]
        total = max(1, int(round(t["duration_h"] * t["workers_needed"])))   

        earliest, blocked = start_h, False
        for d in t["depends_on"]:
            if left.get(d, 0) > 0 or d not in last_hour:
                blocked = True
            else:
                earliest = max(earliest, last_hour[d] + 1)
        if blocked:
            left[tid] = total
            unscheduled.append({"task_id": tid, "remaining_worker_hours": total,
                                "reason": "It depends on a task that could not be finished today."})
            continue

        remaining = total
        for hour in range(earliest, end_h):
            if remaining <= 0:
                break
            if hour in avoid:
                continue
            if t["outdoor"]:
                if ban and hour in BAN_HOURS and not exempt_supported(s, tid):
                    continue
                r = risk.get(hour)
                if r is None or not hour_allows(t["intensity"], r["level"], hour):
                    continue

            free = [w for w in workers if w not in busy.get(hour, set())]
            if t["outdoor"]:
                free = [w for w in free if cap[w] >= 1]
            if t["intensity"] == "heavy":
                free = [w for w in free if w not in no_heavy]
            free.sort(key=lambda w: (used[w], workers.index(w)))
            take = free[:min(t["workers_needed"], remaining)]
            if not take:
                continue

            for w in take:
                busy.setdefault(hour, set()).add(w)
                used[w] += 1
                if t["outdoor"]:
                    cap[w] -= 1
            segments.append({"task_id": tid, "hour": hour, "workers": take})
            remaining -= len(take)
            last_hour[tid] = hour

        left[tid] = remaining
        if remaining > 0:
            unscheduled.append({"task_id": tid, "remaining_worker_hours": remaining,
                                "reason": "Not enough safe working hours or eligible workers left today."})

    return {"segments": segments, "unscheduled": unscheduled}


def scheduler_node(state):
    s = dict(state)
    try:
        plan = build_plan(s)
    except ValueError as e:
        s["missing_info"] = [f"I cannot order the tasks: {e}. Please fix the task order."]
        log(s, "Scheduler", f"Could not build a plan: {e}")
        return s

    s["plan_version"] = s["plan_version"] + 1
    plan["version"] = s["plan_version"]
    s["plan"] = plan
    s["compliance"] = None
    s["approval"] = None
    reason = s["replan_reason"]
    s["replan_reason"] = None

    placed = sum(len(seg["workers"]) for seg in plan["segments"])
    log(s, "Scheduler", f"Built plan v{plan['version']}"
                        f"{' (' + reason + ')' if reason else ''}: {placed} worker-hours placed, "
                        f"{len(plan['unscheduled'])} task(s) not finished today, "
                        f"{len(s['constraints'])} constraint(s) from compliance applied.")

    self_issues = validate_plan(s, plan, include_worker_rules=False)
    if self_issues:
        log(s, "Scheduler", f"Self-check found {len(self_issues)} basic problem(s).")
    else:
        log(s, "Scheduler", "Self-check passed (ban window, heat limits, task order).")
    return s
