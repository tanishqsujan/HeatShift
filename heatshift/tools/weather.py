import json

import requests

from heatshift.config import DATA_DIR, WORK_START_HOUR, WORK_END_HOUR


def get_sample_forecast(mode="hot_dry"):
    with open(DATA_DIR / "forecasts.json", encoding="utf-8") as f:
        samples = json.load(f)
    key = mode if mode in samples else "hot_dry"
    return {"source": f"sample data ({key})", "hours": samples[key]}


def get_live_forecast(date, lat, lon):
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": "temperature_2m,relative_humidity_2m",
        "start_date": date,
        "end_date": date,
        "timezone": "Asia/Dubai",
    }
    r = requests.get("https://api.open-meteo.com/v1/forecast", params=params, timeout=10)
    r.raise_for_status()
    hourly = r.json()["hourly"]

    hours = []
    for t, temp, rh in zip(hourly["time"], hourly["temperature_2m"], hourly["relative_humidity_2m"]):
        hour = int(t[11:13])
        if WORK_START_HOUR <= hour < WORK_END_HOUR and temp is not None and rh is not None:
            hours.append({"hour": hour, "temp_c": temp, "rh": rh})
    if not hours:
        raise RuntimeError("The weather service returned no data for that date")
    return {"source": "Open-Meteo live forecast", "hours": hours}


def get_forecast(date, lat, lon, mode="hot_dry", simulate_failure=False):
    if simulate_failure:
        raise RuntimeError("Weather service unreachable (simulated failure)")
    if mode == "live":
        return get_live_forecast(date, lat, lon)
    return get_sample_forecast(mode)
