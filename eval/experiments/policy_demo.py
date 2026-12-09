"""Day 10 check: full pipeline (answer -> claims -> verdicts -> flag / remove) on real questions."""

import sys
import time

from papertrail import db
from papertrail.answer.generate import ask
from papertrail.config import get_settings
from papertrail.retrieval.store import close_store

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
cases = [
    (1, "How are positions encoded since there is no recurrence?"),
    (1, "What dropout rate was used for the base model?"),
    (2, "What is the inner-layer dimensionality of the feed-forward network?"),
]
s = get_settings()
with db.session() as conn:
    ws = db.list_workspaces(conn)[0]["id"]
for version, q in cases:
    s.answer_prompt_version = version
    t = time.perf_counter()
    with db.session() as conn:
        a = ask(conn, ws, q, verify=True)
    print(f"\n[prompt v{version}] {q}  ({time.perf_counter() - t:.0f}s incl. cache hits)")
    print(f"  draft:    {a.text}")
    for c in a.citations:
        print(f"            [{c.n}] p{c.page} {c.section.split(' > ')[-1]}")
    for c in a.claims:
        print(f"  {c['id']} {c['label']:12s} [{c['source']}] {c['text']}  -- {c['reason'][:110]}")
    print(f"  flagged:  {a.flagged_text}")
    print(f"  verified: {a.verified_text}")
close_store()
