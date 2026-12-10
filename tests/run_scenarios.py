import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from heatshift.agents.compliance import answer_rule_question
from heatshift.graph import new_case, submit_message, approve, reject, refresh_forecast

FULL = ("Plan for 20 July 2027 at our Dubai site. We have 10 workers on site and 2 of them are new to the heat, "
        "it is their first day. Tasks: rebar fixing takes 3 hours with 4 workers and is heavy work. "
        "Formwork takes 2 hours with 3 workers, it is medium work and starts after the rebar fixing. "
        "Site cleanup takes 2 hours with 2 workers and is light work.")


def show(title, state, seen=0):
    print("\n" + "=" * 90)
    print(title)
    print("=" * 90)
    for e in state["trace"][seen:]:
        print(f"[{e['agent']}] {e['msg']}")
    print(f"--> status: {state['status']}")
    if state["missing_info"]:
        for q in state["missing_info"]:
            print("   QUESTION:", q)
    return len(state["trace"])


def s1():
    print("SCENARIO 1: normal run. New workers on heavy work make Compliance reject the first plan.")
    st = new_case()
    st = submit_message(st, FULL)
    n = show("Supervisor describes the day", st)
    st = approve(st)
    show("Supervisor approves", st, n)


def s2():
    print("SCENARIO 2: incomplete information. The agent asks questions instead of guessing.")
    st = new_case()
    st = submit_message(st, "I need a plan for tomorrow with some concrete work.")
    n = show("Incomplete request", st)
    st = submit_message(st, FULL)
    show("Supervisor gives the full details", st, n)


def s3():
    print("SCENARIO 3: changing requirements after a plan exists.")
    st = new_case()
    st = submit_message(st, FULL)
    n = show("First plan", st)
    st = submit_message(st, "Two more new workers joined, so 12 are on site and 4 are new. Also add a scaffolding "
                            "inspection, 1 hour, 1 worker, light work, after the formwork.")
    show("Requirements changed", st, n)


def s4():
    print("SCENARIO 4: the forecast changes. The Risk Monitor decides whether the plan is still safe.")
    st = new_case()
    st = submit_message(st, FULL)
    n = show("Plan made with the hot_dry forecast", st)
    st = refresh_forecast(st, "humid_spike")
    show("Forecast refreshed (humid_spike)", st, n)


def s5():
    print("SCENARIO 5: tool failures (weather service and SMS alert).")
    st = new_case({"simulate_weather_failure": True, "simulate_alert_failure": True})
    st = submit_message(st, FULL)
    n = show("Weather service fails", st)
    st = approve(st)
    show("Approval, SMS fails", st, n)


def s6():
    print("SCENARIO 6: conflicting information. A weak exemption claim is checked against the rules.")
    st = new_case()
    st = submit_message(st, "Plan for 20 July 2027 in Dubai. 8 workers, none are new. Task: pour concrete, 4 hours, "
                            "4 workers, heavy work. It is exempt from the midday break because we prefer to finish "
                            "before lunch.")
    show("Weak exemption reason", st)


def s7():
    print("SCENARIO 7: RAG answers and refusals.")
    for q in ["How much work can a new worker do on the first day?", "What are the rules for night shift work?"]:
        r = answer_rule_question(q)
        print("\nQ:", q)
        print("found:", r["found"], " best score:", round(r["best_score"], 3))
        print("A:", r["answer"])
        print("sources:", [c["chunk_id"] for c in r["citations"]])


SCENARIOS = {"1": s1, "2": s2, "3": s3, "4": s4, "5": s5, "6": s6, "7": s7}

if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "all"
    for key in (SCENARIOS if arg == "all" else [arg]):
        SCENARIOS[key]()
