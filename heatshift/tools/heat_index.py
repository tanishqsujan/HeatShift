import math

from heatshift.config import SUN_START, SUN_END

LEVEL_LABELS = {0: "lower", 1: "moderate", 2: "high", 3: "very high / extreme"}


def c_to_f(c):
    return c * 9 / 5 + 32


def f_to_c(f):
    return (f - 32) * 5 / 9


def heat_index_f(t, r):
    """Heat index in Fahrenheit (NWS regression). Below 80 F we just return the temperature."""
    if t < 80:
        return t
    hi = (-42.379 + 2.04901523 * t + 10.14333127 * r - 0.22475541 * t * r
          - 0.00683783 * t * t - 0.05481717 * r * r + 0.00122874 * t * t * r
          + 0.00085282 * t * r * r - 0.00000199 * t * t * r * r)
    if r < 13 and 80 <= t <= 112:
        hi -= ((13 - r) / 4) * math.sqrt((17 - abs(t - 95)) / 17)
    elif r > 85 and 80 <= t <= 87:
        hi += ((r - 85) / 10) * ((87 - t) / 5)
    return max(hi, t)


def level_from_f(hi_f):
    if hi_f < 91:
        return 0
    if hi_f < 103:
        return 1
    if hi_f <= 115:
        return 2
    return 3


def hourly_risk(hours):
    """hours = [{hour, temp_c, rh}] -> same list with heat index and level added."""
    result = []
    for h in hours:
        hi_f = heat_index_f(c_to_f(h["temp_c"]), h["rh"])
        level = level_from_f(hi_f)
        result.append({
            "hour": h["hour"],
            "temp_c": round(h["temp_c"], 1),
            "rh": round(h["rh"]),
            "heat_index_c": round(f_to_c(hi_f), 1),
            "level": level,
            "label": LEVEL_LABELS[level],
        })
    return result


def hour_allows(intensity, level, hour):
    """
    Project rule (our own assumption, not from the sources):
    heavy work counts one level higher in direct sun. Work is allowed up to level 2 (high).
    """
    adjusted = level
    if intensity == "heavy" and SUN_START <= hour < SUN_END:
        adjusted += 1
    return adjusted <= 2


def rest_guidance(level):
    if level <= 0:
        return "Normal breaks, water within reach"
    if level == 1:
        return "Short rest each hour, drink about a cup every 15-20 min"
    return "Longer rest each hour in shade, drink every 15-20 min, buddy checks"
