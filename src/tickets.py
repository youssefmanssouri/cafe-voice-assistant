"""Staff inbox: a small JSON file with every ticket, order and booking."""
import json
import secrets
from datetime import datetime

import requests

from .config import N8N_WEBHOOK_TOKEN, N8N_WEBHOOK_URL, ROOT

FILE = ROOT / "tickets.json"


def load() -> list[dict]:
    return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else []


def save(reason: str, summary: str, ticket_id: str = "") -> str:
    ticket_id = ticket_id or "LUNA-" + secrets.token_hex(3).upper()
    ticket = {"id": ticket_id, "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
              "reason": reason, "summary": summary}
    FILE.write_text(json.dumps([ticket, *load()], indent=2, ensure_ascii=False), encoding="utf-8")
    alert(ticket)
    return ticket_id


def alert(ticket: dict):
    """Tell n8n, which can send the manager a Telegram message. The inbox works without it."""
    try:
        requests.post(f"{N8N_WEBHOOK_URL}-alert", json=ticket, timeout=3,
                      headers={"X-Luna-Token": N8N_WEBHOOK_TOKEN})
    except requests.RequestException:
        pass
