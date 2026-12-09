"""Claim splitting: answer sentences -> atomic, self-contained claims.

A claim states one fact and can be read on its own, so the verifier can check it against
its cited passage. Each claim inherits the citations (and quote) of the sentence it came
from; citations never cross sentences.

Answers are already short sentences that usually state one fact, so to save CPU time a
sentence goes to the LLM only if it looks compound (long, or joined by "while", "and",
";" ...) or opens with a pronoun that needs resolving ("These functions...", "It ...").
All such sentences in one answer are sent in a single call. Everything else becomes one
claim unchanged.
"""

import re
from dataclasses import asdict, dataclass

from pydantic import BaseModel

from papertrail import llm

COMPOUND = re.compile(r";|\b(while|whereas|but|and|which|whereby|respectively)\b", re.I)
PRONOUN_START = re.compile(r"^(it|its|this|these|those|they|their|such|that|he|she)\b", re.I)
MAX_SIMPLE_WORDS = 18

SYSTEM = """You split sentences from an answer into atomic claims.

An atomic claim states exactly one fact and can be understood on its own.

Rules:
- Use only what the sentence says. Do not add, drop, or change facts.
- Keep numbers, names, units, and terms exactly as written.
- Replace pronouns and vague references ("it", "these", "they", "this model") with what they refer to, using the question and the full answer as context.
- If a sentence already states one fact and is understandable on its own, return it unchanged as its only claim.
- Return every numbered sentence you were given, with its number as "index"."""


class SplitItem(BaseModel):
    index: int
    claims: list[str]


class SplitOut(BaseModel):
    sentences: list[SplitItem]


@dataclass
class Claim:
    id: str  # "c1", "c2", ... within one answer
    text: str
    sentence_index: int  # 0-based position in the answer
    citations: list[int]  # display numbers inherited from the sentence
    chunk_ids: list[str]
    quote: str = ""
    quote_found: bool | None = None
    split_by_llm: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def needs_split(sentence: str) -> bool:
    s = sentence.strip()
    return len(s.split()) > MAX_SIMPLE_WORDS or bool(COMPOUND.search(s)) or bool(PRONOUN_START.match(s))


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)*", text))


def _check_split(sentence: str, claims: list[str]) -> list[str]:
    """Reject a split that dropped a number from the sentence or came back empty."""
    claims = [c.strip() for c in claims if c.strip()]
    if not claims:
        return [sentence]
    if not _numbers(sentence) <= set().union(*(_numbers(c) for c in claims)):
        return [sentence]
    return claims


def split_claims(question: str, answer) -> list[Claim]:
    """Split an Answer (papertrail.answer.generate.Answer) into claims."""
    if answer.refused:
        return []
    chunk_by_n = {c.n: c.chunk_id for c in answer.citations}
    to_split = [i for i, s in enumerate(answer.sentences) if needs_split(s.text)]

    split_texts: dict[int, list[str]] = {}
    if to_split:
        numbered = "\n".join(f"{i}. {answer.sentences[i].text}" for i in to_split)
        full = " ".join(s.text for s in answer.sentences)
        user = f"Question: {question}\n\nFull answer: {full}\n\nSentences to split:\n{numbered}"
        out = llm.complete_json(SYSTEM, user, SplitOut)
        for item in out.sentences:
            if item.index in to_split:
                split_texts[item.index] = _check_split(answer.sentences[item.index].text, item.claims)

    claims: list[Claim] = []
    for i, s in enumerate(answer.sentences):
        texts = split_texts.get(i, [s.text])
        for t in texts:
            claims.append(Claim(
                id=f"c{len(claims) + 1}",
                text=t,
                sentence_index=i,
                citations=list(s.citations),
                chunk_ids=[chunk_by_n[n] for n in s.citations if n in chunk_by_n],
                quote=s.quote,
                quote_found=s.quote_found,
                split_by_llm=i in split_texts,
            ))
    return claims
