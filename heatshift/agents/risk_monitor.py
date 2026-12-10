from heatshift.agents.base import run_tool_agent
from heatshift.state import log
from heatshift.tools.heat_index import hourly_risk
from heatshift.tools.schedule_validator import validate_plan
from heatshift.tools.weather import get_forecast as fetch_forecast, get_sample_forecast

SYSTEM = """You are the Risk Monitor Agent of HeatShift. Your job is to load the weather forecast for the plan date
and compute the heat risk for each hour. You can only do this by calling the tools, you cannot finish without them.
Work like this: first call get_forecast. If it fails, call get_fallback_forecast instead. Then call compute_hourly_risk.
Only after compute_hourly_risk has worked, reply with {"action": "final", "result": {"summary": "done"}}."""


def risk_monitor_node(state):
    s = dict(state)
    ctx = {}
    settings = s["settings"]
    site = s["site"]

    def get_forecast():
        f = fetch_forecast(s["plan_date"], site["lat"], site["lon"],
                           settings["weather_mode"], settings["simulate_weather_failure"])
        ctx["forecast"] = f
        temps = [h["temp_c"] for h in f["hours"]]
        return f"OK. source={f['source']}, {len(f['hours'])} hourly values, highest temperature {max(temps):.0f} C"

    def get_fallback_forecast():
        f = get_sample_forecast("hot_dry")
        f["source"] = "fallback sample data (the live forecast was not available)"
        ctx["forecast"] = f
        return "OK. Using stored sample data. Tell the supervisor this is not a live forecast."

    def compute_hourly_risk():
        if "forecast" not in ctx:
            raise RuntimeError("No forecast loaded yet. Get a forecast first.")
        ctx["risk"] = hourly_risk(ctx["forecast"]["hours"])
        worst = [f"{r['hour']:02d}:00" for r in ctx["risk"] if r["level"] >= 3]
        return f"OK. {len(ctx['risk'])} hours computed. Hours at 'very high / extreme': {', '.join(worst) or 'none'}"

    tools = {
        "get_forecast": {"description": "Get the hourly forecast for the plan date (may fail). No arguments.", "fn": get_forecast},
        "get_fallback_forecast": {"description": "Use stored sample data when the live forecast fails. No arguments.", "fn": get_fallback_forecast},
        "compute_hourly_risk": {"description": "Compute heat index and risk level for every hour of the loaded forecast. No arguments.", "fn": compute_hourly_risk},
    }

    task = f"Load the forecast for {s['plan_date']} at {site['name']} and compute the hourly heat risk."
    run_tool_agent(SYSTEM, task, tools, on_event=lambda m: log(s, "Risk Monitor", m),
                   must_call=["compute_hourly_risk"])

    if "forecast" not in ctx:
        get_fallback_forecast()
        log(s, "Risk Monitor", "The agent did not load a forecast, so the fallback data was used.")
    if "risk" not in ctx:
        compute_hourly_risk()

    s["forecast"] = ctx["forecast"]
    s["hourly_risk"] = ctx["risk"]

    worst = [f"{r['hour']:02d}:00" for r in ctx["risk"] if r["level"] >= 3]
    log(s, "Risk Monitor", f"Forecast source: {ctx['forecast']['source']}. "
                           f"Hours at very high / extreme heat: {', '.join(worst) or 'none'}.")

    if "fallback" in ctx["forecast"]["source"]:
        warning = ("The live forecast was not available, so stored sample data was used. "
                   "Check the real conditions on site before relying on this plan.")
        if warning not in s["notices"]:
            s["notices"].append(warning)

    if s["plan"]:
        issues = validate_plan(s, s["plan"], include_worker_rules=False)
        if issues:
            log(s, "Risk Monitor", f"The new forecast breaks {len(issues)} check(s) in the current plan. A new plan is needed.")
            s["previous_plan"] = s["plan"]
            s["plan"] = None
            s["compliance"] = None
            s["approval"] = None
            s["documents"] = []
            s["alerts"] = []
            s["constraints"] = []
            s["revisions"] = 0
            s["replan_reason"] = "weather update"
        else:
            log(s, "Risk Monitor", "The current plan is still safe under the new forecast. No change needed.")
    return s