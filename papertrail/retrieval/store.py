"""Vector store on Qdrant. Each point is one chunk; its payload carries the IDs needed
to filter by workspace or by document (per-paper retrieval for the evidence map)."""

import json
import shutil
import sqlite3
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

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


def _remove_unlisted_collections(folder: Path) -> None:
    """Delete collection folders that embedded Qdrant no longer lists. A dropped collection's
    folder can survive on Windows (it was open at the time); this runs before the folder is
    opened again, so nothing holds it. Skipped if Qdrant's own list cannot be read."""
    try:
        listed = set(json.loads((folder / "meta.json").read_text(encoding="utf-8"))["collections"])
    except (OSError, ValueError, KeyError, TypeError):
        return
    for sub in (folder / "collection").glob("*"):
        if sub.is_dir() and sub.name not in listed:
            shutil.rmtree(sub, ignore_errors=True)


def _open_client(location: str) -> QdrantClient:
    if location.startswith(("http://", "https://")):
        return QdrantClient(url=location)
    if location == ":memory:":
        return QdrantClient(location=":memory:")
    _remove_unlisted_collections(Path(location))
    return QdrantClient(path=location)  # embedded, persisted to a folder


class VectorStore:
    def __init__(self, client: QdrantClient, collection: str, dim: int):
        self.client = client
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


# One client per location: embedded Qdrant locks its folder to a single client, so every
# collection in it (the active one, and a new one while re-indexing) shares that client.
_clients: dict[str, QdrantClient] = {}


def _client(location: str) -> QdrantClient:
    if location not in _clients:
        _clients[location] = _open_client(location)
    return _clients[location]


def close_store() -> None:
    """Close the Qdrant clients cleanly (releases the embedded folder lock)."""
    for client in _clients.values():
        client.close()
    _clients.clear()
    _store.cache_clear()


@lru_cache
def _store(location: str, collection: str, dim: int) -> VectorStore:
    return VectorStore(_client(location), collection, dim)


ACTIVE_COLLECTION_KEY = "qdrant_collection"


def active_collection() -> str:
    """The collection searched and written to. Re-indexing builds a new collection and records
    it here (papertrail.retrieval.reindex); before any re-index it is the configured name."""
    from papertrail import db

    try:
        with db.session() as conn:
            name = db.get_meta(conn, ACTIVE_COLLECTION_KEY)
    except sqlite3.OperationalError:  # database from before the meta table existed
        name = None
    return name or get_settings().qdrant_collection


def get_store(dim: int) -> VectorStore:
    return _store(get_settings().qdrant_location, active_collection(), dim)


def open_store(collection: str, dim: int) -> VectorStore:
    """A store on a named collection (created if missing), in the configured location."""
    return _store(get_settings().qdrant_location, collection, dim)


def drop_collection(collection: str) -> None:
    """Delete a collection. Embedded Qdrant on Windows may leave its folder on disk while the
    folder is open; it is no longer listed, so it is unused. A new name is used for every
    rebuild for this reason: re-creating a deleted name would pick up the old vector size."""
    client = _client(get_settings().qdrant_location)
    if client.collection_exists(collection):
        client.delete_collection(collection)
