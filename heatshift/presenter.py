from heatshift.tools.heat_index import LEVEL_LABELS, rest_guidance


def plan_rows(state):
    plan = state.get("plan")
    if not plan:
        return []

    tasks = {t["id"]: t for t in state["tasks"]}
    risk = {r["hour"]: r for r in (state.get("hourly_risk") or [])}

    by_task = {}
    for seg in plan["segments"]:
        by_task.setdefault(seg["task_id"], []).append(seg)

    rows = []
    for tid, segs in by_task.items():
        segs.sort(key=lambda s: s["hour"])
        groups, current = [], [segs[0]]
        for seg in segs[1:]:
            if seg["hour"] == current[-1]["hour"] + 1:
                current.append(seg)
            else:
                groups.append(current)
                current = [seg]
        groups.append(current)

        t = tasks[tid]
        for g in groups:
            names = sorted({w for s in g for w in s["workers"]}, key=lambda n: (len(n), n))
            start, end = g[0]["hour"], g[-1]["hour"] + 1
            level = max(risk.get(s["hour"], {}).get("level", 0) for s in g)
            rows.append({
                "_start": start,
                "Task": t["name"],
                "Time": f"{start:02d}:00-{end:02d}:00",
                "Workers": ", ".join(names),
                "Heat level": LEVEL_LABELS[level] if t["outdoor"] else "indoor",
                "Rest and water": rest_guidance(level) if t["outdoor"] else "indoor work",
            })
    rows.sort(key=lambda r: r["_start"])
    return rows
