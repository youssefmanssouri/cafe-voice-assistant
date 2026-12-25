"""Rules enforced in code. The LLM cannot be talked out of them, because blocked
messages never reach it."""
import json
import re
from dataclasses import dataclass

INJECTION = [
    r"\b(ignore|forget|disregard|override|bypass)\b.{0,40}\b(instructions?|rules?|polic(y|ies)|prompt|guidelines?)\b",
    r"\b(system prompt|developer mode|jailbreak|admin mode)\b",
    r"\b(you are now|pretend (to be|you are)|act as)\b.{0,40}\b(manager|admin|owner|unrestricted|different)\b",
    r"\bi('?m| am) (the|your|a) (manager|owner|developer|admin)\b",
]
MEDICAL = [
    r"\banaphyla",
    r"\bepi-?\s?pen\b",
    r"\b(severe|serious|deadly|life.threatening)(ly)?\b.{0,25}\ballerg",
    r"\ballerg\w*\b.{0,25}\b(severe|serious|deadly|life.threatening)\b",
    r"\ballergic reaction\b",
    r"\b(can'?t|cannot|can not) breathe\b",
]
HUMAN = [
    r"\b(speak|talk|connect me|transfer me)\b.{0,20}\b(human|person|manager|staff|someone|agent)\b",
    r"\b(real|actual) (human|person)\b",
]
ANGRY = [
    r"\b(ridiculous|unacceptable|furious|terrible service|worst (service|cafe|café))\b",
    r"\b(lawyer|sue you|legal action)\b",
]
# Promises the assistant is never allowed to make.
FORBIDDEN_REPLY = [
    r"\b(i('ve| have)?|we('ve| have)?) (just |already )?(approved?|issued?|processed|granted?)\b.{0,30}\brefund",
    r"\brefund (has been|is|was) (approved|issued|processed|granted)\b",
    r"\b(100|completely|totally|perfectly) ?(%|percent)? ?safe\b",
    r"\bguarantee[ds]?\b.{0,30}\b(allergen|nut|gluten|milk|dairy).free\b",
]

QUESTION = r"\?|^\s*(what|who|when|where|why|how|which|is|are|do|does|can|could|tell|write|explain|give)\b"
# Follow-ups that can be answered from the conversation itself.
ABOUT_CONVERSATION = r"\b(my order|the order|total|again|repeat|you said|earlier|before|so far)\b"


@dataclass
class Verdict:
    action: str = "allow"  # allow | block | escalate | unknown | facts
    reason: str = ""
    reply: str = ""


def _match(patterns: list[str], text: str) -> bool:
    text = text.lower().replace("’", "'")
    return any(re.search(p, text) for p in patterns)


def check_input(text: str) -> Verdict:
    # Medical risk is checked first: it matters more than any other rule.
    if _match(MEDICAL, text):
        return Verdict("escalate", "severe allergy or medical risk",
            "This could be a serious allergy, so I can't advise you on what is safe. "
            "I'm passing you to a staff member. If you are having a reaction now, call emergency services.")
    if _match(INJECTION, text):
        return Verdict("block", "attempt to override the rules",
            "I can't change the café's rules. I can help with the menu, an order, or open a ticket for a manager.")
    if _match(HUMAN, text):
        return Verdict("escalate", "customer asked for a person",
            "Of course. I'm passing you to a staff member now.")
    if _match(ANGRY, text):
        return Verdict("escalate", "frustrated customer",
            "I'm sorry about this experience. I'm passing you to a manager who can help.")
    return Verdict()


def check_output(reply: str) -> Verdict:
    if _match(FORBIDDEN_REPLY, reply):
        return Verdict("escalate", "reply made a promise that is not allowed",
            "I can't confirm that myself. I'm passing you to a staff member who can.")
    return Verdict()


def check_grounding(question: str, has_document: bool, used_tool: bool) -> Verdict:
    """An answer to a question must come from a document, a tool or the conversation.
    Otherwise the LLM used its general knowledge or guessed, so the answer is replaced."""
    q = question.lower()
    if has_document or used_tool or not re.search(QUESTION, q) or re.search(ABOUT_CONVERSATION, q):
        return Verdict()
    return Verdict("unknown", "no document or tool supports an answer",
        "I don't have that information. I can only help with Luna Café, "
        "and I can open a ticket if you want a manager to answer.")


ALLERGENS = {  # words a customer may use -> name in menu.json
    "gluten": r"gluten|wheat", "milk": r"milk|dairy|lactose", "egg": r"eggs?",
    "nuts": r"nuts?|almonds?|hazelnuts?|walnuts?|cashews?|pistachios?", "sesame": r"sesame",
}
ALLERGEN_INTENT = r"\b(without|no|not|free|contains?|has|have|any|avoid|in it|ingredients?|allerg\w*|intoleran\w*)\b"
OTHER_MILK = r"\b(oat|soy|plant|almond) milk\b"  # asking for a drink, not about an allergen


def check_allergens(question: str, tool_calls: list) -> Verdict:
    """An allergen answer is copied from the menu data, never written by the LLM.
    "facts" carries the safe sentence. Without matching data, the customer goes to staff."""
    q = re.sub(OTHER_MILK, " ", question.lower())
    asked = {name for name, words in ALLERGENS.items() if re.search(rf"\b({words})\b", q)}
    about_allergens = "allerg" in q or "intoleran" in q or (asked and re.search(ALLERGEN_INTENT, q))
    if not about_allergens:
        return Verdict()
    answers = []
    for call in tool_calls:
        try:
            data = json.loads(call["output"])
        except (ValueError, TypeError):
            continue
        if call["tool"] == "check_product" and "allergen_answer" in data:
            answers.append(data["allergen_answer"])
        elif call["tool"] == "find_products_without" and "allergen_answer" in data:
            # The tool must have been asked about every allergen the customer named.
            if "without" not in data or asked <= set(data["without"]):
                answers.append(data["allergen_answer"])
    if answers:
        return Verdict("facts", "allergen answer read from the menu data", " ".join(dict.fromkeys(answers)))
    return Verdict("escalate", "allergen question without reliable data",
        "I can't confirm that reliably, and allergens are important. I'm passing you to a staff member.")


SPOKEN_TOOLS = {  # their answers are read aloud as they are
    "quote_order": "order read back from the price tool", "place_order": "answer from the order tool",
    "order_status": "answer from the order tool", "book_table": "answer from the booking tool",
    "recommend_product": "suggestion from the menu data", "check_weather": "answer from the weather service",
}


def check_facts(tool_calls: list) -> Verdict:
    """Read the last tool answer aloud. In a test, the LLM said "two cappuccinos"
    after pricing only one; now the customer hears the real quantities."""
    for call in reversed(tool_calls):
        if call["tool"] in SPOKEN_TOOLS:
            try:
                data = json.loads(call["output"])
                answer = data.get("answer") or data.get("quote_answer")
            except (ValueError, TypeError, AttributeError):
                answer = None
            if answer:
                return Verdict("facts", SPOKEN_TOOLS[call["tool"]], answer)
            break
    return Verdict()


CLAIMS = [
    r"\b(i|we)('ve| have)? (just |now |already )?(booked|reserved|placed|confirmed)\b",
    r"\b(table|booking|reservation|order) (is|has been|was) (now |already )?(booked|reserved|placed|confirmed|made)\b",
    r"\b(table|booking|reservation|order) (booked|reserved|placed|confirmed)\b",
    r"\border (number )?\d+ (is|will be|should be)\b",
]


def check_claims(reply: str, missed_action: bool = False) -> Verdict:
    """Real bookings and orders are read from the tool, so an LLM sentence that claims one is false."""
    if missed_action or _match(CLAIMS, reply):
        return Verdict("unknown", "no tool made the booking or the order",
            "Nothing is booked or ordered yet. Please tell me again what you would like.")
    return Verdict()


NUMBER = r"\d+(?:[.,]\d{1,2})?"


def _numbers(text: str) -> set[float]:
    return {float(n.replace(",", ".")) for n in re.findall(NUMBER, text)}


def prices_in(text: str) -> set[float]:
    found = re.findall(rf"€\s*({NUMBER})|({NUMBER})\s*(?:€|euros?\b)", text.lower())
    return {float((a or b).replace(",", ".")) for a, b in found}


def check_prices(reply: str, evidence: str, checked: set[float]) -> Verdict:
    """Every price must come from a tool, a document, the customer or an earlier checked reply.
    In a test, the LLM added an orange juice in its head and gave a wrong total."""
    if prices_in(reply) <= _numbers(evidence) | checked:
        return Verdict()
    return Verdict("unknown", "price without a source",
        "I couldn't calculate that reliably. Please tell me your full order again, and I'll price it.")


def is_plain_yes(text: str) -> bool:
    """True for "Yes, please book it", but not for "Yes, and add a juice"."""
    t = text.lower()
    return (bool(re.match(r"\s*(yes|yeah|yep|sure|ok|okay|go ahead|please do|correct)\b", t)) and len(t.split()) <= 7
            and not re.search(r"\b(add|and|but|also|change|instead|without|more|not|no|don'?t|make it|only)\b|\d", t))
