"""Client for the n8n webhook, where the LLM, its memory and its tools live."""
import requests

from .config import N8N_WEBHOOK_TOKEN, N8N_WEBHOOK_URL


class BrainError(Exception):
    """A problem that can be shown to the user as it is."""


def ask(message: str, context: str, session_id: str, provider: str = "gemini") -> dict:
    """Return {"reply": str, "tool_calls": [{"tool", "input", "output"}]}."""
    data = _post(message, context, session_id, provider)
    if not data.get("reply") and not data.get("tool_calls"):
        # Small models sometimes return nothing. No tool ran, so asking again is safe.
        data = _post(message, context, session_id, provider)
    if not data.get("reply"):
        raise BrainError("The model returned no answer. Please try again.")
    return data


def _post(message: str, context: str, session_id: str, provider: str) -> dict:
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
