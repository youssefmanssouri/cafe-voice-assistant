"""Client for the n8n webhook, where the LLM, its memory and its tools live."""
import threading
import time

import requests

from .config import N8N_WEBHOOK_TOKEN, N8N_WEBHOOK_URL


# n8n loads its stored orders and bookings when a run starts and saves them when it ends.
# Two runs at the same time would overwrite each other, so customers are served one by one.
one_at_a_time = threading.Lock()


class BrainError(Exception):
    """A problem that can be shown to the user as it is."""


def ask(message: str, context: str, session_id: str, provider: str = "gemini") -> dict:
    """Return {"reply": str, "tool_calls": [{"tool", "input", "output"}]}."""
    data = _post(message, context, session_id, provider)
    if data.get("error"):
        if "429" in data["error"]:
            raise BrainError("Gemini's free limit is reached (15 requests a minute). "
                             "Wait one minute, or choose Ollama in the sidebar.")
        raise BrainError("The language model failed. Open the Executions tab in n8n to see why.")
    if not data.get("reply") and not data.get("tool_calls"):
        # Small models sometimes return nothing. No tool ran, so asking again is safe.
        data = _post(message, context, session_id, provider)
    if not data.get("reply"):
        raise BrainError("The model returned no answer. Please try again.")
    return data


def _post(*request) -> dict:
    with one_at_a_time:
        try:
            return _send(*request)
        finally:
            time.sleep(0.3)  # n8n saves just after it answers


def _send(message: str, context: str, session_id: str, provider: str) -> dict:
    try:
        r = requests.post(
            N8N_WEBHOOK_URL,
            json={"message": message, "context": context,
                  "sessionId": session_id, "provider": provider},
            headers={"X-Luna-Token": N8N_WEBHOOK_TOKEN},
            timeout=240,
        )
    except requests.ConnectionError:
        raise BrainError("n8n is not reachable. Start n8n and check N8N_WEBHOOK_URL.")
    except requests.Timeout:
        raise BrainError("The model took too long to answer. Try again or switch model.")
    if r.status_code == 404:
        raise BrainError("n8n is running, but the workflow is not published.")
    if r.status_code in (401, 403):
        raise BrainError("n8n refused the request. Check N8N_WEBHOOK_TOKEN.")
    if not r.ok:
        raise BrainError(f"The n8n workflow failed (HTTP {r.status_code}). Open its Executions tab.")
    try:
        return r.json()
    except ValueError:
        raise BrainError("n8n sent an empty answer. Open its Executions tab.")
