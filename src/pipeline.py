"""One conversation turn, with the time of every stage."""
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

from . import brain, guardrails, rag, stt, tts


# Prices already checked in each conversation, so that "what was my total?" can be answered.
checked_prices: dict[str, set[float]] = {}
# The action that waits for a yes in each conversation: "place_order" or "book_table".
waiting_for_yes: dict[str, str] = {}
CONFIRM = {"place_order": " (Call place_order now.)", "book_table": " (Call book_table now with confirmed true.)"}
USE_TOOLS = (" (Call the right tool before you answer: quote_order with the complete order, including the earlier "
             "items, for a price; place_order or book_table to order or book. Do not answer without a tool.)")


@dataclass
class Turn:
    question: str
    reply: str = ""
    audio: bytes = b""
    verdict: str = "allow"
    reason: str = ""
    sources: list = field(default_factory=list)
    tool_calls: list = field(default_factory=list)
    timings: dict = field(default_factory=dict)
    warning: str = ""
    provider: str = ""


def next_confirmation(tool_calls: list) -> str:
    for call in reversed(tool_calls):
        output = str(call["output"])
        if '"needs_confirmation":true' in output:
            return call["tool"]
        if call["tool"] == "quote_order" and "quote_answer" in output:
            return "place_order"
    return ""


@contextmanager
def timed(timings: dict, name: str):
    start = time.perf_counter()
    try:
        yield
    finally:
        timings[name] = round(time.perf_counter() - start, 2)


def hear(audio: bytes) -> tuple[str, float]:
    timings: dict = {}
    with timed(timings, "STT"):
        text = stt.transcribe(audio)
    return text, timings["STT"]


def answer(question: str, session_id: str, provider: str, voice: str, stt_seconds: float = 0.0) -> Turn:
    turn = Turn(question, timings={"STT": stt_seconds, "RAG": 0.0, "LLM": 0.0, "TTS": 0.0})

    verdict = guardrails.check_input(question)
    if verdict.action == "allow":
        with timed(turn.timings, "RAG"):
            turn.sources = rag.knowledge_base().search(question)
        context = rag.format_context(turn.sources)
        checked = checked_prices.setdefault(session_id, set())

        # A small model often forgets the tool after a yes, so the message names it.
        waiting = waiting_for_yes.pop(session_id, "")
        expected = waiting if guardrails.is_plain_yes(question) else ""
        message = question + CONFIRM.get(expected, "")

        def missed_action() -> bool:
            return bool(expected) and expected not in [call["tool"] for call in turn.tool_calls]

        def evidence_verdict():
            claims = guardrails.check_claims(turn.reply, missed_action())
            if claims.action != "allow":
                return claims
            outputs = " ".join(str(call["output"]) for call in turn.tool_calls)
            return guardrails.check_prices(turn.reply, f"{question} {context} {outputs}", checked)

        with timed(turn.timings, "LLM"):
            result = brain.ask(message, context, session_id, provider)
            turn.tool_calls, turn.reply = result.get("tool_calls", []), result["reply"]
            if not turn.tool_calls and evidence_verdict().action != "allow":
                # No tool ran, so asking again is safe.
                result = brain.ask(message + USE_TOOLS, context, session_id, provider)
                turn.tool_calls, turn.reply = result.get("tool_calls", []), result["reply"]
        # After a missed action, the same yes can be said again.
        waiting_for_yes[session_id] = expected if missed_action() else next_confirmation(turn.tool_calls)
        verdict = guardrails.check_output(turn.reply)
        if verdict.action == "allow":
            verdict = guardrails.check_allergens(question, turn.tool_calls)
        if verdict.action == "allow" and missed_action():
            verdict = guardrails.check_claims(turn.reply, missed_action=True)
        if verdict.action == "allow":
            verdict = guardrails.check_facts(turn.tool_calls)
        if verdict.action == "allow":
            verdict = evidence_verdict()
        if verdict.action == "allow":
            verdict = guardrails.check_grounding(question, bool(turn.sources), bool(turn.tool_calls))
    if verdict.action != "allow":
        turn.reply = verdict.reply
    if verdict.action in ("allow", "facts"):
        checked_prices.setdefault(session_id, set()).update(guardrails.prices_in(turn.reply))
    turn.verdict, turn.reason = verdict.action, verdict.reason

    with timed(turn.timings, "TTS"):
        try:
            turn.audio = tts.synthesize(turn.reply, voice)
        except Exception:
            turn.warning = "Speech is not available right now, so here is the text answer."
    # The audio starts only when it is complete, so this is also the time to first audio.
    turn.timings["Total"] = round(sum(turn.timings.values()), 2)
    return turn
