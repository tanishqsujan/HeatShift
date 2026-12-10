from heatshift.state import log
from heatshift.tools.alert_sender import send_alert
from heatshift.tools.doc_generator import build_schedule_doc


def executor_node(state):
    s = dict(state)
    if not s["approval"] or s["approval"].get("status") != "approved":
        log(s, "Executor", "Not approved, so nothing was sent.")
        return s

    path = build_schedule_doc(s)
    s["documents"] = [str(path)]
    log(s, "Executor", f"Created the schedule document {path.name}.")

    message = f"HeatShift: the work schedule for {s['plan_date']} is ready (version {s['plan_version']})."
    recipients = ["Crew leads"]
    s["alerts"] = []
    for channel in ["sms", "whatsapp_group"]:
        fail = s["settings"]["simulate_alert_failure"] and channel == "sms"
        try:
            info = send_alert(channel, recipients, message, simulate_failure=fail)
            s["alerts"].append({"channel": channel, "status": "sent", "info": info})
            log(s, "Executor", f"Alert sent through {channel}.")
            break
        except Exception as e:
            s["alerts"].append({"channel": channel, "status": "failed", "info": str(e)})
            log(s, "Executor", f"Alert through {channel} failed ({e}). Trying the next channel.")
    return s
