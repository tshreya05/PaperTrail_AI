"""Vector store on Qdrant. Each point is one chunk; its payload carries the IDs needed
to filter by workspace or by document (per-paper retrieval for the evidence map)."""

import uuid
from dataclasses import dataclass
from functools import lru_cache

from qdrant_client import QdrantClient, models

from papertrail.config import get_settings

_NAMESPACE = uuid.UUID("6f1f0b8e-3a52-4c1e-9a43-5b8f2f0c7d11")


def point_id(chunk_id: str) -> str:
    """Qdrant needs integer or UUID IDs; derive a stable UUID from the chunk ID."""
    return str(uuid.uuid5(_NAMESPACE, chunk_id))


@dataclass
class Hit:
    chunk_id: str
    document_id: str
    page: int
    score: float


class VectorStore:
    def __init__(self, location: str, collection: str, dim: int):
        if location.startswith(("http://", "https://")):
            self.client = QdrantClient(url=location)
        elif location == ":memory:":
            self.client = QdrantClient(location=":memory:")
        else:
            self.client = QdrantClient(path=location)  # embedded, persisted to a folder
        self.collection = collection
        if not self.client.collection_exists(collection):
            self.client.create_collection(
                collection, vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE)
            )

    def upsert(self, workspace_id: str, chunks: list[dict], vectors: list[list[float]]) -> None:
        points = [
            models.PointStruct(
                id=point_id(c["id"]),
                vector=v,
                payload={
                    "chunk_id": c["id"],
                    "document_id": c["document_id"],
                    "workspace_id": workspace_id,
                    "page": c["page"],
                },
            )
            for c, v in zip(chunks, vectors, strict=True)
        ]
        self.client.upsert(self.collection, points=points, wait=True)

    def search(
        self, vector: list[float], workspace_id: str, k: int, document_id: str | None = None
    ) -> list[Hit]:
        must = [models.FieldCondition(key="workspace_id", match=models.MatchValue(value=workspace_id))]
        if document_id:
            must.append(models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id)))
        result = self.client.query_points(
            self.collection, query=vector, query_filter=models.Filter(must=must), limit=k, with_payload=True
        )
        return [
            Hit(p.payload["chunk_id"], p.payload["document_id"], p.payload["page"], p.score)
            for p in result.points
        ]

    def vectors(self, chunk_ids: list[str]) -> dict[str, list[float]]:
        """Stored (normalised) vectors for the given chunks."""
        points = self.client.retrieve(self.collection, ids=[point_id(c) for c in chunk_ids], with_vectors=True, with_payload=True)
        return {p.payload["chunk_id"]: list(p.vector) for p in points}

    def delete_document(self, document_id: str) -> None:
        self.client.delete(
            self.collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id))]
                )
            ),
            wait=True,
        )

    def count(self, workspace_id: str | None = None) -> int:
        flt = None
        if workspace_id:
            flt = models.Filter(
                must=[models.FieldCondition(key="workspace_id", match=models.MatchValue(value=workspace_id))]
            )
        return self.client.count(self.collection, count_filter=flt, exact=True).count


def close_store() -> None:
    """Close the embedded Qdrant client cleanly (releases the folder lock)."""
    if _store.cache_info().currsize:
        for store in list(_open_stores):
            store.client.close()
        _open_stores.clear()
        _store.cache_clear()


_open_stores: list[VectorStore] = []


@lru_cache
def _store(location: str, collection: str, dim: int) -> VectorStore:
    store = VectorStore(location, collection, dim)
    _open_stores.append(store)
    return store


def get_store(dim: int) -> VectorStore:
    """One store per process: embedded Qdrant locks its folder to a single client."""
    s = get_settings()
    return _store(s.qdrant_location, s.qdrant_collection, dim)
