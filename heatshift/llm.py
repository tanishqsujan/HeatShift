import json
import re
import time

from openai import OpenAI, RateLimitError, BadRequestError

from heatshift.config import GROQ_API_KEY, GROQ_MODEL, GROQ_BASE_URL

_client = None

NO_TOOLS_NOTE = (
    "\n\nImportant: you have no built-in tools or functions in this conversation. "
    "Never try to call a function or tool yourself. Always reply with plain text only. "
    "When asked for JSON, write the JSON as text in your reply."
)


def get_client():
    global _client
    if _client is None:
        if not GROQ_API_KEY:
            raise RuntimeError(
                "GROQ_API_KEY is missing. Create a file called .env in the project root "
                "and add the line GROQ_API_KEY=your_key_here (see README)."
            )
        _client = OpenAI(api_key=GROQ_API_KEY, base_url=GROQ_BASE_URL)
    return _client


def chat(system, user, temperature=0):
    """One call to the model. Retries if the rate limit is hit or the model tries a built-in tool."""
    temp = temperature
    for attempt in range(4):
        try:
            resp = get_client().chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {"role": "system", "content": system + NO_TOOLS_NOTE},
                    {"role": "user", "content": user},
                ],
                temperature=temp,
            )
            return (resp.choices[0].message.content or "").strip()
        except RateLimitError:
            if attempt == 3:
                raise
            time.sleep(8)
        except BadRequestError as e:
            if "tool" in str(e).lower() and attempt < 3:
                temp = 0.3
                continue
            raise


def extract_json(text):
    """Pull the first JSON object out of a model reply (it may add code fences)."""
    text = re.sub(r"```(?:json)?", "", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object found in the reply")
    return json.loads(text[start:end + 1])


def chat_json(system, user, retries=2):
    last_error = None
    for attempt in range(retries + 1):
        prompt = user
        if attempt > 0:
            prompt += ("\n\nYour last reply was not valid JSON. Reply with ONE valid JSON object only, "
                       "written as plain text, and nothing else.")
        reply = chat(system, prompt, temperature=0 if attempt == 0 else 0.3)
        try:
            return extract_json(reply)
        except Exception as e:
            last_error = e
    raise ValueError(f"The model did not return valid JSON: {last_error}")