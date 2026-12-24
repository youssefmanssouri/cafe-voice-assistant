"""Ears: speech to text with a local Whisper model."""
import io
from functools import lru_cache

from faster_whisper import WhisperModel

from .config import WHISPER_MODEL

# A hint with business words makes Whisper more likely to spell them correctly.
HINT = "Two cappuccinos and a croissant, please. Luna Café: cappuccino, oat latte, croissant, hummus wrap, gluten, allergy."


@lru_cache(maxsize=1)
def load_model() -> WhisperModel:
    # int8 = smaller numbers, so the model runs at a usable speed on a CPU.
    return WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")


def transcribe(audio: bytes) -> str:
    segments, _ = load_model().transcribe(
        io.BytesIO(audio), language="en", initial_prompt=HINT, vad_filter=True
    )
    return " ".join(s.text.strip() for s in segments).strip()
