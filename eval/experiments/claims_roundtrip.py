"""Day 8 check: split 10 logged answers into claims and check the round trip.

Checks per answer: every claim carries exactly its sentence's citations, and every number
in a sentence appears in that sentence's claims. Prints claims for manual review.
    python eval/experiments/claims_roundtrip.py [--compound]

--compound: use every logged answer with at least one sentence that goes to the LLM.
"""

import json
import re
import sys
import time

from papertrail import db
from papertrail.answer.generate import Answer, Citation, Sentence
from papertrail.verify.claims import needs_split, split_claims

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
nums = lambda t: set(re.findall(r"\d+(?:[.,]\d+)*", t))

with db.session() as conn:
    rows = conn.execute("SELECT question, answer_json, config_json FROM runs ORDER BY created_at DESC").fetchall()

seen, answers = set(), []
for r in rows:
    a = json.loads(r["answer_json"])
    v = json.loads(r["config_json"]).get("answer_prompt_version", 1)
    if a["refused"] or (r["question"], v) in seen:
        continue
    seen.add((r["question"], v))
    sents = [Sentence(s["text"], s["citations"], s.get("quote", ""), s.get("quote_found")) for s in a["sentences"]]
    cites = [Citation(c["n"], c["chunk_id"], "", "", c["page"], "", 0.0, "") for c in a["citations"]]
    answers.append((r["question"], v, Answer(r["question"], False, None, sents, cites)))
if "--compound" in sys.argv:
    answers = [x for x in answers if any(needs_split(s.text) for s in x[2].sentences)]
else:
    answers = answers[:10]

ok, total_claims, llm_answers, t0 = 0, 0, 0, time.perf_counter()
for q, v, a in answers:
    t = time.perf_counter()
    claims = split_claims(q, a)
    used_llm = any(needs_split(s.text) for s in a.sentences)
    llm_answers += used_llm
    cites_ok = all(c.citations == a.sentences[c.sentence_index].citations for c in claims)
    nums_ok = all(nums(s.text) <= set().union(set(), *(nums(c.text) for c in claims if c.sentence_index == i))
                  for i, s in enumerate(a.sentences))
    ok += cites_ok and nums_ok
    total_claims += len(claims)
    print(f"\n[v{v}] {q}  ({time.perf_counter() - t:.0f}s, llm={used_llm}, citations_ok={cites_ok}, numbers_ok={nums_ok})")
    for i, s in enumerate(a.sentences):
        print(f"  S{i}: {s.text} {s.citations}")
        for c in claims:
            if c.sentence_index == i:
                print(f"      {c.id}: {c.text}  {c.citations}{'  (split)' if c.split_by_llm else ''}")

print(f"\nRound trip OK: {ok}/{len(answers)} answers | {total_claims} claims from "
      f"{sum(len(a.sentences) for _, _, a in answers)} sentences | LLM used on {llm_answers}/{len(answers)} answers | "
      f"{time.perf_counter() - t0:.0f}s total")
