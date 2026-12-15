"""Embeddings with one local model, set by `embedding_model` (default bge-m3, 1,024 dimensions;
bge-small-en-v1.5, 384 dimensions, is the faster option). Changing it re-indexes stored papers
(papertrail.retrieval.reindex) and picks that model's refusal threshold (config).

The English bge v1.5 models expect a short instruction in front of search queries, but not in
front of the passages being searched; bge-m3 expects none. Vectors are L2-normalised, so
cosine = dot product.
"""

from functools import lru_cache
from typing import Protocol

from papertrail.config import get_settings

QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


def query_prefix_for(model_name: str) -> str:
    """The English bge v1.5 models (bge-small-en, bge-base-en, ...) expect the instruction in front
    of queries; bge-m3 and other models expect the bare query."""
    name = model_name.lower()
    return QUERY_INSTRUCTION if "bge-" in name and "-en" in name else ""


class Embedder(Protocol):
    dim: int

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class BgeEmbedder:
    def __init__(self, model_name: str, device: str = "cpu"):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name, device=device)
        self.dim = self.model.get_embedding_dimension()
        self.query_prefix = query_prefix_for(model_name)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        vecs = self.model.encode(texts, batch_size=16, normalize_embeddings=True, show_progress_bar=False)
        return vecs.tolist()

    def embed_query(self, text: str) -> list[float]:
        vec = self.model.encode(self.query_prefix + text, normalize_embeddings=True, show_progress_bar=False)
        return vec.tolist()


@lru_cache
def _embedder(model_name: str, device: str = "cpu") -> Embedder:
    return BgeEmbedder(model_name, device)


def get_embedder() -> Embedder:
    s = get_settings()
    return _embedder(s.embedding_model, s.embedding_device)
