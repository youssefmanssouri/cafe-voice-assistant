"""Business knowledge: split documents into chunks, embed them, find the best ones."""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

from .config import DATA

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
MAX_CHARS = 600   # longest chunk; each policy section fits in one chunk
OVERLAP = 100     # repeated characters when a long section has to be split
TOP_K = 3
MIN_SCORE = 0.60  # below this, a chunk is treated as unrelated

NO_MATCH = "NO MATCHING DOCUMENT. Use a tool, or say you don't have this information."


@dataclass
class Chunk:
    source: str
    title: str
    text: str
    score: float = 0.0


def split_text(text: str, size: int = MAX_CHARS, overlap: int = OVERLAP) -> list[str]:
    parts, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            space = text.rfind(" ", start + overlap + 1, end)
            end = space if space > 0 else end
        parts.append(text[start:end].strip())
        if end == len(text):
            break
        start = end - overlap
    return parts


def load_chunks(folder: Path = DATA) -> list[Chunk]:
    """One chunk per '## heading', because each heading covers one topic."""
    chunks = []
    for path in sorted(folder.glob("*.md")):
        for section in path.read_text(encoding="utf-8").split("\n## ")[1:]:
            title, _, body = section.partition("\n")
            for part in split_text(body.strip()):
                chunks.append(Chunk(path.name, title.strip(), part))
    return chunks


class KnowledgeBase:
    def __init__(self):
        self.model = TextEmbedding(EMBED_MODEL)
        self.chunks = load_chunks()
        self.vectors = self._normalise(
            self.model.passage_embed([f"{c.title}. {c.text}" for c in self.chunks])
        )

    @staticmethod
    def _normalise(vectors) -> np.ndarray:
        v = np.array(list(vectors))
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def search(self, question: str, top_k: int = TOP_K, min_score: float = MIN_SCORE) -> list[Chunk]:
        query = self._normalise(self.model.query_embed([question]))[0]
        scores = self.vectors @ query  # cosine similarity, since vectors have length 1
        best = np.argsort(scores)[::-1][:top_k]
        return [
            Chunk(c.source, c.title, c.text, float(scores[i]))
            for i in best
            if scores[i] >= min_score
            for c in [self.chunks[i]]
        ]


@lru_cache(maxsize=1)
def knowledge_base() -> KnowledgeBase:
    return KnowledgeBase()


def format_context(chunks: list[Chunk]) -> str:
    if not chunks:
        return NO_MATCH
    return "\n\n".join(f"[{c.source} - {c.title}]\n{c.text}" for c in chunks)
