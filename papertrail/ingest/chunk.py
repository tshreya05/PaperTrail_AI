"""Chunking: paragraphs -> retrieval chunks with page and section metadata.

Rules:
- A chunk never crosses a page or section boundary, so its page citation is exact.
- Paragraphs are packed until `chunk_tokens`; long paragraphs are split at sentence ends.
- Consecutive chunks in the same section overlap by about `overlap` tokens (whole sentences).
- Sections such as References are skipped; they pollute retrieval.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

from papertrail.ingest.parse import Paragraph

SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[])")
SKIP_SECTIONS = re.compile(r"^(references|bibliography|acknowledg)", re.I)

TokenCounter = Callable[[str], int]


@dataclass
class Chunk:
    ordinal: int
    page: int
    section: str
    text: str
    token_count: int


@lru_cache
def tokenizer_counter(model_name: str) -> TokenCounter:
    """Count tokens with the embedding model's own tokenizer (bge-small truncates at 512 tokens, bge-m3 at 8,192)."""
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(model_name)
    return lambda text: len(tok.encode(text, add_special_tokens=False))


def approx_counter(text: str) -> int:
    """Fallback estimate: ~1.3 tokens per word for English prose."""
    return int(len(text.split()) * 1.3) + 1


def _sentences(text: str) -> list[str]:
    return [s for s in SENTENCE_END.split(text) if s.strip()]


def _top_section(section: str) -> str:
    return section.split(" > ")[0]


def chunk_paragraphs(
    paragraphs: list[Paragraph],
    *,
    max_tokens: int = 400,
    overlap: int = 50,
    count: TokenCounter = approx_counter,
) -> list[Chunk]:
    chunks: list[Chunk] = []

    # Group paragraphs into runs that share page and section.
    runs: list[tuple[int, str, list[str]]] = []
    for p in paragraphs:
        if SKIP_SECTIONS.match(_top_section(p.section)):
            continue
        if runs and runs[-1][0] == p.page and runs[-1][1] == p.section:
            runs[-1][2].append(p.text)
        else:
            runs.append((p.page, p.section, [p.text]))

    for page, section, texts in runs:
        # Unit = a sentence, so every split point is a sentence boundary.
        units = [s for t in texts for s in _sentences(t)]
        current: list[str] = []
        current_tokens = 0

        def emit():
            text = " ".join(current)
            chunks.append(Chunk(len(chunks), page, section, text, count(text)))

        for unit in units:
            n = count(unit)
            if current and current_tokens + n > max_tokens:
                emit()
                # Carry trailing sentences forward as overlap.
                carry, carry_tokens = [], 0
                for s in reversed(current):
                    t = count(s)
                    if carry_tokens + t > overlap:
                        break
                    carry.insert(0, s)
                    carry_tokens += t
                current, current_tokens = carry, carry_tokens
            current.append(unit)
            current_tokens += n
        if current:
            emit()

    return chunks
