from typing import Any, TypedDict


class CaseState(TypedDict, total=False):
    user_messages: list
    pending_input: Any
    site: Any
    plan_date: Any
    tasks: list
    workers: list
    preferences: dict
    asked_questions: list
    missing_info: list
    notices: list
    forecast: Any
    hourly_risk: Any
    exemptions: dict
    constraints: list
    plan: Any
    previous_plan: Any
    plan_version: int
    revisions: int
    compliance: Any
    approval: Any
    documents: list
    alerts: list
    status: str
    next: str
    replan_reason: Any
    settings: dict
    trace: list


def new_state(settings=None):
    base_settings = {
        "weather_mode": "hot_dry",          
        "simulate_weather_failure": False,
        "simulate_alert_failure": False,
    }
    if settings:
        base_settings.update(settings)

    return {
        "user_messages": [],
        "pending_input": None,
        "site": None,
        "plan_date": None,
        "tasks": [],
        "workers": [],
        "preferences": {"avoid_hours": [], "earliest_start": None, "latest_end": None},
        "asked_questions": [],
        "missing_info": [],
        "notices": [],
        "forecast": None,
        "hourly_risk": None,
        "exemptions": {},
        "constraints": [],
        "plan": None,
        "previous_plan": None,
        "plan_version": 0,
        "revisions": 0,
        "compliance": None,
        "approval": None,
        "documents": [],
        "alerts": [],
        "status": "new",
        "next": "",
        "replan_reason": None,
        "settings": base_settings,
        "trace": [],
    }


def log(state, agent, message):
    """Add one line to the trace that is shown in the app."""
    state["trace"].append({"agent": agent, "msg": message})
