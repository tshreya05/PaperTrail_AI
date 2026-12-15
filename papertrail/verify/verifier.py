"""Claim verification: label each claim against ONLY the passages it cites.

Labels:
- supported: the cited passages state the claim (paraphrase is fine; numbers must match)
- contradicted: the cited passages state something that conflicts with the claim
- unsupported: the cited passages neither state nor contradict it

By default (settings.verify_mode = "batch") all claims of one answer are checked in a single
LLM call (CPU budget). With "per_claim", each claim gets its own call showing only that claim
and its own cited passages, with the same SYSTEM prompt, user-message format, schema and
labels; a call that fails leaves only its claim unsupported. The model writes a short reason
before its label. Two rules are enforced in code, not left to the model, in both modes:
- a claim with no citation is unsupported, without calling the model;
- a "supported" claim containing a number that appears in none of its cited passages is
  downgraded to unsupported (small models are prone to accepting a wrong figure).
"""

import re
from dataclasses import asdict, dataclass

from pydantic import BaseModel

from papertrail import llm
from papertrail.config import get_settings
from papertrail.verify.claims import Claim

LABELS = ["supported", "unsupported", "contradicted"]
VERIFY_MODES = ("batch", "per_claim")

SYSTEM = """You check claims against source passages from research papers.

For each claim, use ONLY the passages that claim cites. Ignore your own knowledge.
- "supported": the cited passages state what the claim says. Paraphrase is fine, but every number, name, and condition in the claim must match the passages.
- "contradicted": the cited passages state something that conflicts with the claim, such as a different number.
- "unsupported": the cited passages do not state the claim and do not contradict it. If any part of the claim is missing from the passages, it is unsupported.

For each claim, first write "reason": one short sentence naming the words in the passage that decide it. Then give "label".
Return one verdict for every claim id."""


class VerdictOut(BaseModel):
    claim_id: str
    reason: str
    label: str


class VerifyOut(BaseModel):
    verdicts: list[VerdictOut]


@dataclass
class Verdict:
    claim_id: str
    label: str
    reason: str
    source: str  # "llm", "rule:no_citation", "rule:number_missing", "rule:no_verdict"
    # The model's own verdict, kept when a rule overrides it; None when the model gave none.
    model_label: str | None = None
    model_reason: str | None = None


def verify_schema(claim_ids: list[str]) -> dict:
    item = {
        "claim_id": {"type": "string", "enum": claim_ids},
        "reason": {"type": "string"},
        "label": {"type": "string", "enum": LABELS},
    }
    return {
        "type": "object",
        "properties": {"verdicts": {"type": "array", "items": {"type": "object", "properties": item, "required": list(item)}}},
        "required": ["verdicts"],
    }


def _numbers(text: str) -> set[str]:
    """Numbers with thousands separators removed: "100,000" -> "100000"."""
    return {n.replace(",", "") for n in re.findall(r"\d+(?:[.,]\d+)*", text)}


def missing_numbers(claim: str, passages: list[str]) -> set[str]:
    found = set().union(*(_numbers(p) for p in passages)) if passages else set()
    return _numbers(claim) - found


def _check(claims: list[Claim], passages_by_chunk: dict[str, str]) -> dict[str, Verdict]:
    """One LLM call labelling `claims`, showing only the passages these claims cite."""
    # Number passages P1..Pn once, even when several claims cite the same chunk.
    order: dict[str, str] = {}
    for c in claims:
        for cid in c.chunk_ids:
            if cid in passages_by_chunk:
                order.setdefault(cid, f"P{len(order) + 1}")
    passages = "\n\n".join(f"[{label}]\n{passages_by_chunk[cid]}" for cid, label in order.items())
    lines = "\n".join(
        f"{c.id} (cites {', '.join(order[cid] for cid in c.chunk_ids if cid in order)}): {c.text}" for c in claims
    )
    user = f"Passages:\n\n{passages}\n\nClaims:\n{lines}"
    out = llm.complete_json(SYSTEM, user, VerifyOut, schema=verify_schema([c.id for c in claims]))
    ids = {c.id for c in claims}
    verdicts: dict[str, Verdict] = {}
    for v in out.verdicts:
        if v.claim_id in ids and v.claim_id not in verdicts and v.label in LABELS:
            verdicts[v.claim_id] = Verdict(v.claim_id, v.label, v.reason.strip(), "llm", v.label, v.reason.strip())
    return verdicts


def _check_per_claim(claims: list[Claim], passages_by_chunk: dict[str, str]) -> dict[str, Verdict]:
    """One LLM call per claim. A claim whose call fails is left without a verdict (so it becomes
    unsupported, "rule:no_verdict", like a verdict the batch call omits) and the others go on.
    If every call fails, the last error is raised, as the batch call would: Ollama being down
    must not quietly mark a whole answer unsupported."""
    verdicts: dict[str, Verdict] = {}
    errors: dict[str, str] = {}
    last: llm.LLMError | None = None
    for c in claims:
        try:
            verdicts.update(_check([c], passages_by_chunk))
        except llm.LLMError as e:
            errors[c.id], last = str(e), e
    if last is not None and len(errors) == len(claims):
        raise last
    for cid, msg in errors.items():
        verdicts[cid] = Verdict(cid, "unsupported", f"The verifier failed on this claim: {msg}", "rule:no_verdict")
    return verdicts


def verify_claims(claims: list[Claim], passages_by_chunk: dict[str, str], *, mode: str | None = None) -> list[Verdict]:
    """Label every claim. `passages_by_chunk` maps chunk_id -> passage text. `mode` is "batch"
    (one LLM call for all claims) or "per_claim" (one call per claim); default: settings.verify_mode."""
    mode = mode or get_settings().verify_mode
    if mode not in VERIFY_MODES:
        raise ValueError(f"verify_mode must be one of {VERIFY_MODES}, not {mode!r}")
    verdicts: dict[str, Verdict] = {}
    to_check = []
    for c in claims:
        if not [cid for cid in c.chunk_ids if cid in passages_by_chunk]:
            verdicts[c.id] = Verdict(c.id, "unsupported", "The claim cites no passage.", "rule:no_citation")
        else:
            to_check.append(c)

    if to_check:
        checked = _check(to_check, passages_by_chunk) if mode == "batch" else _check_per_claim(to_check, passages_by_chunk)
        for cid, v in checked.items():
            verdicts.setdefault(cid, v)

    for c in to_check:
        v = verdicts.get(c.id)
        if v is None:
            verdicts[c.id] = Verdict(c.id, "unsupported", "The verifier returned no verdict for this claim.", "rule:no_verdict")
        elif v.label == "supported":
            missing = missing_numbers(c.text, [passages_by_chunk[cid] for cid in c.chunk_ids if cid in passages_by_chunk])
            if missing:
                verdicts[c.id] = Verdict(
                    c.id, "unsupported",
                    f"Number(s) {', '.join(sorted(missing))} do not appear in the cited passage(s).",
                    "rule:number_missing",
                    v.model_label, v.model_reason,  # the model said "supported"
                )
    return [verdicts[c.id] for c in claims]


def summarize(verdicts: list[Verdict]) -> dict:
    counts = {label: sum(v.label == label for v in verdicts) for label in LABELS}
    return {**counts, "total": len(verdicts), "all_supported": bool(verdicts) and counts["supported"] == len(verdicts)}


def verdict_dicts(verdicts: list[Verdict]) -> list[dict]:
    return [asdict(v) for v in verdicts]
