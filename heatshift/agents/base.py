import json

from heatshift.llm import chat_json


def run_tool_agent(system, task, tools, on_event=None, max_steps=6, must_call=None):
    """
    tools = {"name": {"description": "...", "fn": callable}}
    must_call = tools that must have worked before the model is allowed to finish
    Returns {"final": dict or None, "calls": [...]}
    """
    must_call = must_call or []
    tool_text = "\n".join(f"- {name}: {info['description']}" for name, info in tools.items())
    history = []
    calls = []
    seen = set()

    for step in range(max_steps):
        prompt = (
            f"TASK:\n{task}\n\nAVAILABLE TOOLS:\n{tool_text}\n\n"
            "WHAT HAS HAPPENED SO FAR:\n" + ("\n".join(history) if history else "(nothing yet)") + "\n\n"
            'Reply with ONE JSON object. To use a tool: {"action": "call_tool", "tool": "<name>", "args": {...}}. '
            'When you are finished: {"action": "final", "result": {...}}.'
        )
        try:
            data = chat_json(system, prompt)
        except ValueError as e:
            history.append(f"Step {step + 1}: your reply was not valid JSON. Reply with one JSON object only.")
            if on_event:
                on_event("the model's reply could not be read for one step, trying again")
            continue

        if data.get("action") == "final":
            missing = [t for t in must_call
                       if not any(c["tool"] == t and c["status"] == "ok" for c in calls)]
            if missing:
                history.append(f"Step {step + 1}: you cannot finish yet. You have not successfully called: "
                               f"{', '.join(missing)}. Call it first.")
                continue
            return {"final": data.get("result") or {}, "calls": calls}

        name = data.get("tool")
        args = data.get("args") or {}
        if name not in tools:
            history.append(f"Step {step + 1}: '{name}' is not a tool. Use only the listed tools.")
            continue

        key = (name, json.dumps(args, sort_keys=True, default=str))
        if key in seen:
            history.append(f"Step {step + 1}: you already made this exact call. Use its result and give your final answer.")
            continue
        seen.add(key)

        try:
            result = tools[name]["fn"](**args)
            status = "ok"
        except Exception as e:
            result = f"ERROR: {e}"
            status = "failed"

        calls.append({"tool": name, "args": args, "status": status, "result": str(result)})
        if on_event:
            on_event(f"called {name}({json.dumps(args)}) -> {status}: {str(result)[:160]}")
        history.append(f"Step {step + 1}: called {name} with {json.dumps(args)} and got: {str(result)[:700]}")

    return {"final": None, "calls": calls}