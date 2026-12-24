"""Staff inbox: a small JSON file with every case that needs a person."""
import json
import secrets
from datetime import datetime

from .config import ROOT

FILE = ROOT / "tickets.json"


def load() -> list[dict]:
    return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else []


def save(reason: str, summary: str, ticket_id: str = "") -> str:
    ticket_id = ticket_id or "LUNA-" + secrets.token_hex(3).upper()
    ticket = {"id": ticket_id, "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
              "reason": reason, "summary": summary}
    FILE.write_text(json.dumps([ticket, *load()], indent=2, ensure_ascii=False), encoding="utf-8")
    return ticket_id
