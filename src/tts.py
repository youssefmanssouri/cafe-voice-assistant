"""Mouth: clean the reply, then turn it into MP3 speech with edge-tts."""
import asyncio
import re

import edge_tts

from .config import TTS_VOICE


def clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)              # code blocks
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)          # links: keep the label
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)              # bare URLs
    text = re.sub(r"^\s*(?:[-*+•]|\d+[.)])\s+", "", text, flags=re.M)  # list markers
    text = re.sub(r"[*_`#>|~]", "", text)                           # other Markdown
    text = re.sub(r"€\s?(\d+(?:\.\d+)?)", r"\1 euros", text)
    text = re.sub(r"(\d)\s?€", r"\1 euros", text)
    text = re.sub(r"\bEUR\b", "euros", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)  # emoji
    text = re.sub(r"(?<![.!?:,])\s*\n+\s*", ". ", text.strip())     # line ends become pauses
    return re.sub(r"\s+", " ", text).strip()


async def _speak(text: str, voice: str) -> bytes:
    audio = bytearray()
    async for chunk in edge_tts.Communicate(text, voice).stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
    return bytes(audio)


def synthesize(text: str, voice: str = TTS_VOICE) -> bytes:
    spoken = clean_for_speech(text)
    return asyncio.run(_speak(spoken, voice)) if spoken else b""
