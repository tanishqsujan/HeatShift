from heatshift.config import SHIFT_HOURS

NEW_WORKER = [0.2, 0.4, 0.6, 0.8, 1.0]     
RETURNING_WORKER = [0.5, 0.6, 0.8, 1.0]    


def acclimatization_limit(status, day_on_site):
    """How many hours in the heat is this worker allowed today?"""
    day = max(1, int(day_on_site or 1))
    if status == "new":
        table, rule = NEW_WORKER, "ACCL-2"
    elif status == "returning":
        table, rule = RETURNING_WORKER, "ACCL-3"
    else:
        return {"fraction": 1.0, "max_hours": float(SHIFT_HOURS), "rule": "ACCL-1"}

    fraction = table[day - 1] if day <= len(table) else 1.0
    return {"fraction": fraction, "max_hours": round(fraction * SHIFT_HOURS, 1), "rule": rule}
