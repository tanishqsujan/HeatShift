from pathlib import Path

import pandas as pd
import streamlit as st

from heatshift.agents.compliance import answer_rule_question
from heatshift.graph import new_case, submit_message, approve, reject, refresh_forecast
from heatshift.presenter import plan_rows

st.set_page_config(page_title="HeatShift", page_icon="🌡️", layout="wide")

if "case" not in st.session_state:
    st.session_state.case = new_case()
    st.session_state.chat = []         
case = st.session_state.case

AGENT_ICONS = {"Planner": "🧭", "Intake": "👂", "Risk Monitor": "🌡️", "Scheduler": "🗓️",
               "Compliance": "⚖️", "Executor": "📄", "Supervisor": "🧑‍💼"}


def assistant_text(c):
    status = c["status"]
    if status == "needs_info":
        if c["missing_info"]:
            return "I need a bit more information:\n\n" + "\n".join(f"- {q}" for q in c["missing_info"])
        return "Tell me about the site, the crew and the tasks, and I will build a plan."
    if status == "awaiting_approval":
        return f"Plan v{c['plan_version']} passed the compliance review. Please review it below and approve, or reject it with feedback."
    if status == "done":
        return "Approved. The schedule document is ready and the alerts were sent (mock)."
    if status == "blocked":
        return "I could not find a plan that passes compliance after several tries. Please change the tasks or the crew."
    if status == "rejected":
        return "Plan rejected. Tell me what to change."
    return "Working..."


def run_action(fn, *args):
    try:
        with st.spinner("The agents are working..."):
            st.session_state.case = fn(st.session_state.case, *args)
        st.session_state.chat.append(("assistant", assistant_text(st.session_state.case)))
    except Exception as e:
        st.session_state.chat.append(("assistant", f"Something went wrong: {e}"))
    st.rerun()


with st.sidebar:
    st.header("Settings")
    mode = st.selectbox("Forecast source", ["hot_dry", "humid_spike", "live"],
                        help="hot_dry and humid_spike are stored sample days. live uses Open-Meteo (only works for dates within about 16 days).")
    case["settings"]["weather_mode"] = mode if case["forecast"] is None else case["settings"]["weather_mode"]
    case["settings"]["simulate_weather_failure"] = st.checkbox("Simulate weather service failure")
    case["settings"]["simulate_alert_failure"] = st.checkbox("Simulate SMS alert failure")

    if st.button("Refresh forecast and re-check plan"):
        run_action(refresh_forecast, mode)
    if st.button("Start a new case"):
        st.session_state.case = new_case()
        st.session_state.chat = []
        st.rerun()
    st.caption("Decision support only. The site supervisor and safety officer stay responsible.")

st.title("🌡️ HeatShift")
st.write("A team of agents that plans heat-safe outdoor work for a UAE site. Describe your site, crew and tasks in plain words.")

left, right = st.columns([3, 2])

with left:
    for role, text in st.session_state.chat:
        with st.chat_message(role):
            st.markdown(text)

    if case["notices"]:
        for n in case["notices"]:
            st.warning(n)

    if case["plan"]:
        st.subheader(f"Plan v{case['plan_version']} for {case['plan_date']}")
        rows = plan_rows(case)
        if rows:
            df = pd.DataFrame(rows).drop(columns=["_start"])
            st.dataframe(df, use_container_width=True, hide_index=True)
        names = {t["id"]: t["name"] for t in case["tasks"]}
        for u in case["plan"]["unscheduled"]:
            st.error(f"Not finished today: {names.get(u['task_id'], u['task_id'])} "
                     f"({u['remaining_worker_hours']} worker-hours left). {u['reason']}")
        if case["plan"]["unscheduled"]:
            st.info("Options: add more workers to the heavy task, move the remaining work to another day, "
                    "or reduce the scope. Type your choice in the chat and I will re-plan.")

    comp = case.get("compliance")
    if comp:
        st.subheader("Compliance review")
        if comp["verdict"] == "approved":
            st.success("Approved by the Compliance Agent")
            for c in comp["checks_passed"]:
                st.write("✔ " + c)
        else:
            st.error("Rejected by the Compliance Agent")
            for i in comp["issues"]:
                st.write("✖ " + i)
        st.write(comp["summary"])
        with st.expander("Sources cited"):
            for c in comp["citations"]:
                st.markdown(f"**[{c['chunk_id']}]** {c['title']}  \n{c['source']} ({c['authority']})  \n{c['url']}")

    if case["status"] == "awaiting_approval":
        st.subheader("Your decision")
        feedback = st.text_area("Feedback (needed if you reject)", placeholder="For example: no heavy work after 9:00")
        b1, b2 = st.columns(2)
        if b1.button("✅ Approve plan", type="primary"):
            run_action(approve)
        if b2.button("❌ Reject with feedback"):
            run_action(reject, feedback)

    if case["documents"]:
        st.subheader("Output")
        for d in case["documents"]:
            p = Path(d)
            mime = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    if p.suffix == ".docx" else "text/html")
            st.download_button(f"Download {p.name}", data=p.read_bytes(), file_name=p.name, mime=mime)
        for a in case["alerts"]:
            (st.success if a["status"] == "sent" else st.warning)(f"Alert via {a['channel']}: {a['status']}. {a['info']}")

    prompt = st.chat_input("Describe the site, crew and tasks, or answer my questions...")
    if prompt:
        st.session_state.chat.append(("user", prompt))
        run_action(submit_message, prompt)

with right:
    st.subheader("Agent trace")
    st.caption("Every step the agents take, in order.")
    trace_box = st.container(height=420)
    with trace_box:
        for e in case["trace"]:
            st.markdown(f"{AGENT_ICONS.get(e['agent'], '•')} **{e['agent']}**: {e['msg']}")

    if case["hourly_risk"]:
        with st.expander("Hourly heat risk", expanded=False):
            st.caption(f"Forecast source: {case['forecast']['source']}")
            st.dataframe(pd.DataFrame(case["hourly_risk"]), use_container_width=True, hide_index=True)

    with st.expander("Ask the rule book (RAG)", expanded=False):
        q = st.text_input("Question about heat safety rules")
        if st.button("Search") and q:
            try:
                res = answer_rule_question(q)
                if res["found"]:
                    st.write(res["answer"])
                    for c in res["citations"]:
                        st.caption(f"[{c['chunk_id']}] {c['source']} {c['url']}")
                else:
                    st.warning(res["answer"])
                st.caption(f"best similarity: {res['best_score']:.2f}")
            except Exception as e:
                st.error(str(e))