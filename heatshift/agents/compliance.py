from heatshift.agents.base import run_tool_agent
from heatshift.config import MAX_REVISIONS
from heatshift.llm import chat, chat_json
from heatshift.rag.retriever import retrieve_rules, format_for_prompt, get_chunk
from heatshift.state import log
from heatshift.tools.acclimatization import acclimatization_limit
from heatshift.tools.schedule_validator import ban_active, validate_plan

JUDGE_SYSTEM = """You are the Compliance Agent of HeatShift. Decide whether a supervisor's claim that a task is exempt from
the UAE midday work ban is supported by the rules provided. Use ONLY the rules given, never outside knowledge.
Reply with ONE JSON object: {"verdict": "supported" or "not_supported" or "unclear", "reason": "one or two sentences", "citations": ["RULE-ID"]}.
Say "supported" only if the supervisor's reason clearly matches an exemption in the rules. If the rules do not clearly cover it, say "unclear"."""

REVIEW_SYSTEM = """You are the Compliance Agent of HeatShift. You review a work plan for outdoor workers.
You may call tools: search_rules finds rules in the knowledge base, acclimatization_limit gives allowed heat hours for a worker.
Call search_rules at least once to find rule text that supports your review. Only cite rule IDs that search_rules returned.
Never invent rules. When done, reply with {"action": "final", "result": {"summary": "2 or 3 sentences for the supervisor that cite rule IDs like [MOHRE-1]"}}."""


def needs_exemption_review(s):
    if not ban_active(s.get("plan_date")):
        return False
    for t in s["tasks"]:
        if t["exempt_claim"] and t["outdoor"] and t["exempt_reason"]:
            cur = s["exemptions"].get(t["id"])
            if not cur or cur.get("key") != t["exempt_reason"]:
                return True
    return False


def review_exemptions(s):
    for t in s["tasks"]:
        if not (t["exempt_claim"] and t["outdoor"] and t["exempt_reason"]):
            continue
        cur = s["exemptions"].get(t["id"])
        if cur and cur.get("key") == t["exempt_reason"]:
            continue

        result = retrieve_rules(f"exemption from the midday work ban: {t['name']}. {t['exempt_reason']}")
        if not result["found"]:
            verdict = {"verdict": "unclear", "reason": "No relevant rule was found in the knowledge base.", "citations": []}
        else:
            prompt = (f"Task: {t['name']}\nSupervisor's reason: {t['exempt_reason']}\n\n"
                      f"Rules:\n{format_for_prompt(result['chunks'])}")
            try:
                verdict = chat_json(JUDGE_SYSTEM, prompt)
            except ValueError:
                verdict = {"verdict": "unclear", "reason": "The model's answer could not be read.", "citations": []}

        verdict["key"] = t["exempt_reason"]
        s["exemptions"][t["id"]] = verdict
        log(s, "Compliance", f"Exemption claim for '{t['name']}': {verdict.get('verdict')}. {verdict.get('reason', '')} "
                             f"{['[' + c + ']' for c in verdict.get('citations', [])]}")
        if verdict.get("verdict") != "supported":
            s["notices"].append(
                f"The exemption claim for '{t['name']}' is not supported by the rules ({verdict.get('reason', '')}). "
                f"It will be scheduled outside the midday break like any other outdoor task.")


def review_plan(s):
    plan = s["plan"]
    issues = validate_plan(s, plan, include_worker_rules=True)
    ctx = {"retrieved": {}}

    def search_rules(question):
        r = retrieve_rules(question)
        if not r["found"]:
            return "NOT FOUND in the knowledge base."
        for c in r["chunks"]:
            ctx["retrieved"][c["chunk_id"]] = c
        return " | ".join(f"[{c['chunk_id']}] {c['text'][:220]}" for c in r["chunks"])

    def acclimatization_limit_tool(status, day_on_site):
        lim = acclimatization_limit(status, day_on_site)
        return f"{status} worker on day {day_on_site}: at most {lim['max_hours']} h in the heat today (rule {lim['rule']})"

    tools = {
        "search_rules": {"description": "Search the heat safety knowledge base. Args: question (string).", "fn": search_rules},
        "acclimatization_limit": {"description": "Allowed hours in the heat. Args: status ('new','returning','acclimatized'), day_on_site (int).",
                                  "fn": acclimatization_limit_tool},
    }

    lines = [i["detail"] for i in issues[:10]] or ["No problems found by the automatic checks."]
    task = ("Review this plan.\nAutomatic check results:\n- " + "\n- ".join(lines) +
            f"\nWorkers on site: {len(s['workers'])}. Midday break active on this date: {ban_active(s['plan_date'])}.")
    result = run_tool_agent(REVIEW_SYSTEM, task, tools, on_event=lambda m: log(s, "Compliance", m),
                            max_steps=4, must_call=["search_rules"])

    rule_ids = []
    for i in issues:
        for r in i["rules"]:
            if r not in rule_ids:
                rule_ids.append(r)
    if not issues:
        rule_ids = (["MOHRE-1"] if ban_active(s["plan_date"]) else []) + ["HIDX-1", "ACCL-2", "HYDR-1"]
    citations = []
    for rid in rule_ids:
        c = ctx["retrieved"].get(rid) or get_chunk(rid)
        if c:
            citations.append({"chunk_id": c["chunk_id"], "title": c["title"], "source": c["source"],
                              "authority": c["authority"], "url": c["url"]})

    if issues:
        summary = (f"Plan v{plan['version']} was rejected: {len({i['detail'] for i in issues})} issue(s) found. "
                   "The Scheduler must revise it using the constraints sent back.")
    else:
        summary = (f"Plan v{plan['version']} passed all checks: hourly heat limits [HIDX-1], task order, "
                   "and worker acclimatization limits [ACCL-2, OSHA-NEW-2].")
        if ban_active(s["plan_date"]):
            summary += " No outdoor work falls inside the midday break [MOHRE-1]."
        if s["constraints"]:
            who = ", ".join(sorted({c["worker"] for c in s["constraints"]}))
            summary += f" Constraints from the earlier review were applied for: {who}."
    comp = {"plan_version": plan["version"], "summary": summary, "citations": citations}

    if issues:
        details = []
        for i in issues:
            if i["detail"] not in details:
                details.append(i["detail"])
        comp.update({"verdict": "rejected", "issues": details, "checks_passed": []})
        s["revisions"] += 1

        known = {(c["type"], c.get("worker")) for c in s["constraints"]}
        for i in issues:
            if i["type"] == "exposure_limit" and ("max_hours", i["worker"]) not in known:
                s["constraints"].append({"type": "max_hours", "worker": i["worker"], "hours": i["limit"]})
                known.add(("max_hours", i["worker"]))
            if i["type"] == "new_worker_heavy" and ("no_heavy", i["worker"]) not in known:
                s["constraints"].append({"type": "no_heavy", "worker": i["worker"]})
                known.add(("no_heavy", i["worker"]))
        for w in s["workers"]:
            if w["status"] == "acclimatized":
                continue
            lim = acclimatization_limit(w["status"], w["day_on_site"])
            if ("max_hours", w["name"]) not in known:
                s["constraints"].append({"type": "max_hours", "worker": w["name"], "hours": int(lim["max_hours"])})
                known.add(("max_hours", w["name"]))
            if ("no_heavy", w["name"]) not in known:
                s["constraints"].append({"type": "no_heavy", "worker": w["name"]})
                known.add(("no_heavy", w["name"]))

        for d in details[:6]:
            log(s, "Compliance", f"Issue found: {d}")
        log(s, "Compliance", f"REJECTED plan v{plan['version']} with {len(details)} issue(s). "
                             f"Sent {len(s['constraints'])} constraint(s) back to the Scheduler.")
    else:
        passed = ["Heat limits per hour respected [HIDX-1]", "Task order respected",
                  "Worker acclimatization limits respected [ACCL-2]"]
        if ban_active(s["plan_date"]):
            passed.insert(0, "No outdoor work in the midday break window [MOHRE-1]")
        comp.update({"verdict": "approved", "issues": [], "checks_passed": passed})
        log(s, "Compliance", f"APPROVED plan v{plan['version']}. Waiting for the supervisor.")
    s["compliance"] = comp


def compliance_node(state):
    s = dict(state)
    if needs_exemption_review(s):
        review_exemptions(s)
    elif s["plan"]:
        review_plan(s)
    return s


def answer_rule_question(question):
    """Answer a free question from the knowledge base only, or say it is not there."""
    r = retrieve_rules(question)
    not_found = {"found": False, "best_score": r["best_score"], "citations": [],
                 "answer": "I could not find this in the knowledge base, so I will not guess. "
                           "Please check with the safety officer or the official MoHRE guidance."}
    if not r["found"]:
        return not_found

    system = ('Answer the question using ONLY the rules provided. Reply with ONE JSON object: '
              '{"answerable": true or false, "answer": "under four sentences, citing rule IDs in square brackets", '
              '"citations": ["RULE-ID"]}. Set answerable to false if the rules do not actually answer the question, '
              'even if they are about a related topic.')
    try:
        data = chat_json(system, f"Rules:\n{format_for_prompt(r['chunks'])}\n\nQuestion: {question}")
    except ValueError:
        return not_found
    if not data.get("answerable"):
        return not_found

    ids = set(data.get("citations") or [])
    chosen = [c for c in r["chunks"] if c["chunk_id"] in ids] or r["chunks"]
    return {"found": True, "best_score": r["best_score"], "answer": data.get("answer", ""),
            "citations": [{"chunk_id": c["chunk_id"], "source": c["source"], "url": c["url"]} for c in chosen]}