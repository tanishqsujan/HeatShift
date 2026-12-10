from heatshift.agents.compliance import compliance_node, needs_exemption_review
from heatshift.agents.executor import executor_node
from heatshift.agents.intake import intake_node
from heatshift.agents.risk_monitor import risk_monitor_node
from heatshift.agents.scheduler import scheduler_node
from heatshift.config import MAX_REVISIONS
from heatshift.state import log, new_state


def decide(s):
    """Look at the state and return (next step, status, reason)."""
    if s.get("pending_input"):
        return "intake", "working", "There is a new supervisor message to understand."
    if s.get("missing_info"):
        return "END", "needs_info", "Information is missing, waiting for the supervisor's answers."
    if not (s.get("site") and s.get("plan_date")):
        return "END", "needs_info", "There is nothing to plan yet. Tell me about the site and the tasks."
    if s.get("forecast") is None:
        return "risk_monitor", "working", "No forecast for this date yet, asking the Risk Monitor."
    if needs_exemption_review(s):
        return "compliance", "working", "An exemption claim must be checked against the rules first."
    if s.get("plan") is None:
        if s.get("revisions", 0) >= MAX_REVISIONS:
            return "END", "blocked", "Compliance rejected the plan too many times. Escalating to the supervisor."
        return "scheduler", "working", "No plan yet, asking the Scheduler."

    comp = s.get("compliance")
    if comp is None or comp.get("plan_version") != s["plan"]["version"]:
        return "compliance", "working", "The current plan has not been reviewed yet."
    if comp["verdict"] == "rejected":
        if s["revisions"] >= MAX_REVISIONS:
            return "END", "blocked", "Compliance rejected the plan too many times. Escalating to the supervisor."
        s["plan"] = None
        return "scheduler", "working", "Compliance rejected the plan, the Scheduler must revise it."

    approval = s.get("approval") or {}
    status = approval.get("status")
    if status is None:
        return "END", "awaiting_approval", "The plan passed compliance. Waiting for the supervisor to approve."
    if status == "approved":
        if not s.get("documents"):
            return "executor", "working", "Approved by the supervisor, creating documents and alerts."
        return "END", "done", "Everything is finished."
    return "END", "rejected", "The supervisor rejected the plan."


def planner_node(state):
    s = dict(state)
    nxt, status, reason = decide(s)
    s["next"] = nxt
    s["status"] = status
    log(s, "Planner", f"{reason} Next: {nxt if nxt != 'END' else 'stop and wait'}.")
    return s


NODES = {
    "intake": intake_node,
    "risk_monitor": risk_monitor_node,
    "scheduler": scheduler_node,
    "compliance": compliance_node,
    "executor": executor_node,
}


def run(state, max_steps=60):
    """Planner -> agent -> planner -> agent ... until the planner says stop."""
    s = state
    for _ in range(max_steps):
        s = planner_node(s)
        if s["next"] == "END":
            return s
        s = NODES[s["next"]](s)

    s = dict(s)
    s["status"] = "blocked"
    log(s, "Planner", "Stopped after too many steps to avoid an endless loop.")
    return s


def new_case(settings=None):
    return new_state(settings)


def submit_message(state, text):
    s = dict(state)
    s["pending_input"] = text
    return run(s)


def approve(state):
    s = dict(state)
    s["approval"] = {"status": "approved", "feedback": ""}
    log(s, "Supervisor", "Approved the plan.")
    return run(s)


def reject(state, feedback=""):
    s = dict(state)
    s["approval"] = {"status": "rejected", "feedback": feedback}
    log(s, "Supervisor", f"Rejected the plan. Feedback: {feedback or '(none)'}")
    if feedback.strip():
        s["pending_input"] = feedback.strip()
    return run(s)


def refresh_forecast(state, mode):
    """The forecast changed. Clear it so the Risk Monitor reloads it and decides if a new plan is needed."""
    s = dict(state)
    s["settings"] = dict(s["settings"], weather_mode=mode)
    s["forecast"] = None
    log(s, "Supervisor", f"Asked for a forecast refresh (source: {mode}).")
    return run(s)