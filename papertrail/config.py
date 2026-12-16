"""Settings for one run. The full settings snapshot is stored with every run so results can be reproduced."""

from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Refusal threshold (min_relevance) calibrated for each embedding model, by the same method:
# lowest answerable score on eval/calibration/attention_questions.jsonl minus 0.05.
# Cosine scores are not comparable across models, so a model without an entry here needs an
# explicit PAPERTRAIL_MIN_RELEVANCE (run eval/calibrate_threshold.py to get one).
MIN_RELEVANCE_BY_MODEL = {
    "BAAI/bge-small-en-v1.5": 0.61,  # eval/results/calibration-20261126-120453
    "BAAI/bge-m3": 0.42,  # eval/results/calibration-20261215-133759
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="PAPERTRAIL_", extra="ignore")

    # Storage
    data_dir: Path = Path("data")
    db_path: Path = Path("data/papertrail.db")
    max_upload_mb: int = 50  # larger PDF uploads are rejected with HTTP 413 (env PAPERTRAIL_MAX_UPLOAD_MB)

    # LLM (local, via Ollama)
    ollama_host: str = "http://localhost:11434"
    llm_model: str = "qwen2.5:7b"  # llama3.2:3b is ~2x faster for development
    llm_temperature: float = 0.0
    llm_seed: int = 0
    llm_num_ctx: int = 8192  # context window; retrieved chunks must fit
    llm_max_tokens: int = 1024  # max generated tokens per call
    llm_timeout_s: float = 600.0  # CPU inference is slow
    llm_cache: bool = True  # cache identical LLM requests in SQLite
    answer_prompt_version: int = 2  # 1 = original; 2 = quote-then-cite, third person; 3 = v2 + answer every part, include numbers
    verify_claims: bool = True  # split answers into claims and label each against its sources
    # Questions about the papers themselves (date, venue, authors) are answered from their first pages.
    paper_details: bool = True
    follow_ups: bool = True  # rewrite follow-up questions using the previous turn
    background_details: bool = True  # read each paper's authors in the background after upload
    # How claims are checked (env PAPERTRAIL_VERIFY_MODE). "batch": all claims of one answer in a
    # single LLM call (official runs). "per_claim": one call per claim, showing the model only that
    # claim's own cited passages; expected to be more accurate, costs one LLM call per claim on CPU.
    # Experimental and not yet measured.
    verify_mode: str = "batch"
    unverified_policy: str = "flag"  # flag: keep and tag unverified claims; remove: show supported claims only
    stance_prompt_version: int = 2  # 1 = original; 2 = yes/no/unclear mapped in code, own-findings rule, abstract included

    # Embeddings (fixed for every evaluation run)
    # bge-m3 since 15 Dec (PLAN.md, v4 result): it found the evidence more often and gave more
    # correct answers on two fresh question sets. bge-small-en-v1.5 indexes ~15x faster on CPU.
    embedding_model: str = "BAAI/bge-m3"
    # "cpu" (default, the app's target) or "cuda" for a GPU, e.g. evaluation runs on Colab
    # (env PAPERTRAIL_EMBEDDING_DEVICE). GPU vectors differ slightly from CPU ones: compare runs
    # made on the same device only.
    embedding_device: str = "cpu"

    # Vector store (Qdrant). A folder path runs Qdrant embedded in this process: no Docker,
    # no server, no API key. An http(s) URL uses a Qdrant server; ":memory:" is for tests.
    qdrant_location: str = "data/qdrant"
    qdrant_collection: str = "chunks"

    # Chunking
    chunk_tokens: int = 400
    chunk_overlap: int = 50

    # Retrieval
    top_k: int = 8
    # Below this top retrieval score the system refuses without calling the LLM. Left unset, it
    # is taken from MIN_RELEVANCE_BY_MODEL for the embedding model (0.61 for bge-small, 0.42 for
    # bge-m3); PAPERTRAIL_MIN_RELEVANCE overrides it. Near-topic questions overlap answerable
    # ones in score, so the LLM's own check handles those.
    min_relevance: float | None = None
    # "vector" (official run, 27 Nov) or "hybrid" (BM25 + vector, RRF, per-paper cap). The
    # hybrid parameters were fixed in advance (PLAN.md, Day 20 pre-registration).
    retrieval_mode: str = "vector"
    hybrid_candidates: int = 30
    rrf_k: int = 60
    max_chunks_per_paper: int = 5
    # Questions that name 2-4 papers search each named paper separately and share top_k among
    # them (PLAN.md, named-paper retrieval pre-registration, 9 Dec). Off by default: the
    # official run did not use it.
    named_paper_retrieval: bool = False
    # On top of that, the model writes one search query per named paper (one extra LLM call
    # per such question; PLAN.md, per-paper sub-questions pre-registration, 9 Dec). Off by default.
    subquestion_retrieval: bool = False
    # Combined design: each named paper searched with the question and its sub-query, vector +
    # BM25, RRF-merged; multi_paper_top_k passages for such questions (PLAN.md, combined
    # multi-paper retrieval pre-registration, 9 Dec 17:50). Off by default.
    multi_paper_fusion: bool = False
    multi_paper_top_k: int = 12
    # Cross-encoder that re-sorts the top hybrid candidates, e.g. "BAAI/bge-reranker-base"
    # (v2 configuration, PLAN.md pre-registration of 10 Dec). Empty = off. Used with hybrid
    # retrieval and multi-paper fusion only.
    reranker_model: str = ""

    @model_validator(mode="after")
    def _threshold_for_model(self) -> "Settings":
        if self.min_relevance is None:
            if self.embedding_model not in MIN_RELEVANCE_BY_MODEL:
                raise ValueError(
                    f"No calibrated refusal threshold for embedding model {self.embedding_model!r}. "
                    "Set PAPERTRAIL_MIN_RELEVANCE (eval/calibrate_threshold.py gives one)."
                )
            self.min_relevance = MIN_RELEVANCE_BY_MODEL[self.embedding_model]
        return self

    def snapshot(self) -> dict:
        """JSON-safe copy of the settings, stored with each run."""
        return self.model_dump(mode="json")


@lru_cache
def get_settings() -> Settings:
    return Settings()
