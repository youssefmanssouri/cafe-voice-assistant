"""Run this before the demo: it tests every part and says how to fix what fails.

    python check.py            everything
    python check.py --quick    without the language model questions
"""
import sys
import time
import uuid

sys.stdout.reconfigure(encoding="utf-8")
failed = 0


def check(name: str, test, fix: str):
    global failed
    start = time.perf_counter()
    try:
        detail = test()
        print(f"  OK    {name} ({time.perf_counter() - start:.1f} s) {detail or ''}", flush=True)
    except Exception as error:
        failed += 1
        print(f"  FAIL  {name}: {str(error)[:200]}\n        Fix: {fix}", flush=True)


def need(condition, message: str):
    if not condition:
        raise RuntimeError(message)


print("Loading the app...")
try:
    from src import brain, config, pipeline, rag, stt, tts, vision
except ImportError as error:
    sys.exit(f"FAIL  {error}\nFix: install requirements.txt in .venv, and run this file with .venv\\Scripts\\python")

ORDER = "How much are two cappuccinos and a croissant?"


def speech():
    audio = tts.synthesize(ORDER)
    need(audio, "no audio was created")
    text = stt.transcribe(audio)
    need("cappuccino" in text.lower(), f"heard: {text}")
    return f'heard "{text}"'


def search():
    found = rag.knowledge_base().search("Is there parking near the café?")
    need(found and "parking" in found[0].title.lower(), "wrong document found")
    return found[0].title


def webhook():
    import requests
    r = requests.get(config.N8N_WEBHOOK_URL, timeout=10)
    # The webhook accepts only POST, so this exact refusal proves that it is published.
    need("not registered for GET" in r.text, "n8n is running, but the workflow is not published")


def photo():
    text = vision.describe_photo(vision.qr_png("Luna Café test"), "image/png")
    need(text, "empty answer")
    return text[:80]


def conversation(provider: str):
    session = str(uuid.uuid4())
    first = pipeline.answer(ORDER, session, provider, config.TTS_VOICE)
    need("10.20" in first.reply, f"wrong total: {first.reply}")
    second = pipeline.answer("Add an orange juice to that. What is the new total?", session, provider, config.TTS_VOICE)
    need("14.20" in second.reply, f"memory problem: {second.reply}")
    return f"tools and memory work, {first.timings['LLM']} s and {second.timings['LLM']} s"


check("Speech out and in", speech, "check the internet connection (edge-tts needs it)")
check("Document search", search, "check that the data folder is complete")
check("n8n webhook", webhook, "start n8n, import n8n/luna_cafe_workflow.json and click Publish")
check("Gemini key and photo analysis", photo, "write a valid GEMINI_API_KEY in .env and check GEMINI_MODEL")
if "--quick" not in sys.argv:
    check("Conversation with Gemini", lambda: conversation("gemini"), "check the Gemini credential in n8n (free limits reset after a while)")
    check("Conversation with Ollama", lambda: conversation("ollama"), "start Ollama, run 'ollama pull qwen2.5:3b', check the credential in n8n")
if failed:
    print(f"\n{failed} check(s) failed.")
elif "--quick" in sys.argv:
    print("\nThe quick checks passed. The conversations were not tested.")
else:
    print("\nEverything works. Last step: test your own microphone in the app.")
sys.exit(1 if failed else 0)
