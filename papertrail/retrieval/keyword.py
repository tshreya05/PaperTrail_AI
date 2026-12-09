"""BM25 keyword search over a workspace's chunks (pure Python, in memory).

Embeddings match meaning but can miss exact terms ("FAVOR+", "ListOps", "warmup_steps",
model names). BM25 matches those terms. Each chunk is indexed with its paper title and
section heading, so a question that names a paper ("the Reformer paper") also matches
that paper's chunks. The index is cached per workspace and rebuilt when its set of
chunks changes (papers added or removed).

Parameters are fixed in advance (PLAN.md, Day 20 pre-registration): k1 = 1.5, b = 0.75.
"""

import math
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass

K1 = 1.5
B = 0.75

STOP_WORDS = frozenset(
    "a an and are as at be but by can did do does for from has have how in into is it its of on or "
    "that the their them they this to was were what when where which who why will with".split()
)


def tokenize(text: str) -> list[str]:
    """Lower-cased alphanumeric tokens, keeping '+' inside names like FAVOR+; stop words removed."""
    return [t for t in re.findall(r"[a-z0-9]+(?:\+)?", text.lower()) if t not in STOP_WORDS]


@dataclass
class KeywordHit:
    chunk_id: str
    document_id: str
    score: float


class BM25Index:
    def __init__(self, docs: list[tuple[str, str, str]]):
        """docs: (chunk_id, document_id, text to index)."""
        self.ids = [d[0] for d in docs]
        self.doc_of = {d[0]: d[1] for d in docs}
        self.tfs = [Counter(tokenize(d[2])) for d in docs]
        self.lengths = [sum(tf.values()) for tf in self.tfs]
        self.avg_len = (sum(self.lengths) / len(self.lengths)) if self.lengths else 0.0
        df = Counter(term for tf in self.tfs for term in tf)
        n = len(docs)
        self.idf = {term: math.log(1 + (n - f + 0.5) / (f + 0.5)) for term, f in df.items()}

    def search(self, query: str, k: int, document_id: str | None = None) -> list[KeywordHit]:
        terms = [t for t in set(tokenize(query)) if t in self.idf]
        if not terms:
            return []
        scored = []
        for i, tf in enumerate(self.tfs):
            if document_id and self.doc_of[self.ids[i]] != document_id:
                continue
            norm = K1 * (1 - B + B * self.lengths[i] / self.avg_len) if self.avg_len else K1
            s = sum(self.idf[t] * tf[t] * (K1 + 1) / (tf[t] + norm) for t in terms if tf[t])
            if s > 0:
                scored.append((s, i))
        scored.sort(reverse=True)
        return [KeywordHit(self.ids[i], self.doc_of[self.ids[i]], round(s, 4)) for s, i in scored[:k]]


_cache: dict[str, tuple[tuple, BM25Index]] = {}


def get_index(conn: sqlite3.Connection, workspace_id: str) -> BM25Index:
    rows = conn.execute(
        """SELECT c.id, c.document_id, c.section, c.text, d.title
           FROM chunks c JOIN documents d ON d.id = c.document_id
           WHERE d.workspace_id = ? ORDER BY c.id""",
        (workspace_id,),
    ).fetchall()
    signature = (len(rows), rows[0]["id"] if rows else "", rows[-1]["id"] if rows else "")
    cached = _cache.get(workspace_id)
    if cached and cached[0] == signature:
        return cached[1]
    index = BM25Index([(r["id"], r["document_id"], f"{r['title']}\n{r['section'] or ''}\n{r['text']}") for r in rows])
    _cache[workspace_id] = (signature, index)
    return index
