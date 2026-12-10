"""Cross-encoder reranking (v2 configuration, PLAN.md pre-registration of 10 Dec).

The embedding search scores the question and each passage separately; a cross-encoder reads
them together and ranks the candidates more precisely. It reorders the top candidates only;
the refusal threshold still uses vector cosine, so its calibration is unchanged.
"""

from functools import lru_cache

MAX_LENGTH = 512


@lru_cache
def get_reranker(model_name: str):
    from sentence_transformers import CrossEncoder

    return CrossEncoder(model_name, device="cpu", max_length=MAX_LENGTH)


def rerank_scores(model_name: str, question: str, passages: list[str]) -> list[float]:
    """One relevance score per passage (higher = more relevant)."""
    if not passages:
        return []
    scores = get_reranker(model_name).predict([(question, p) for p in passages], show_progress_bar=False)
    return [float(x) for x in scores]
