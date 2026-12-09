import pymupdf

from papertrail.config import get_settings
from papertrail.retrieval.keyword import BM25Index, tokenize
from papertrail.retrieval.search import cap_per_paper, fuse
from tests.test_documents import upload, workspace


def test_tokenize_keeps_plus_names_and_drops_stop_words():
    assert tokenize("What does FAVOR+ stand for in the Performer?") == ["favor+", "stand", "performer"]


def test_bm25_ranks_exact_term_and_respects_filter():
    idx = BM25Index([
        ("a:1", "a", "Performer\nAbstract\nFast Attention Via positive Orthogonal Random features (FAVOR+)"),
        ("a:2", "a", "Performer\nResults\nWe train on protein sequences."),
        ("b:1", "b", "Reformer\nAbstract\nLocality-sensitive hashing attention for long sequences."),
    ])
    hits = idx.search("What does FAVOR+ stand for?", k=3)
    assert hits[0].chunk_id == "a:1"
    assert [h.chunk_id for h in idx.search("hashing", k=3, document_id="a")] == []  # only in paper b
    assert [h.chunk_id for h in idx.search("hashing", k=3)] == ["b:1"]
    assert idx.search("the of and", k=3) == []  # only stop words


def test_title_is_indexed_so_named_papers_match():
    idx = BM25Index([("a:1", "a", "Reformer: The Efficient Transformer\nIntro\nWe study memory."),
                     ("b:1", "b", "Linformer\nIntro\nWe study memory.")])
    assert idx.search("How does Reformer save memory?", k=1)[0].chunk_id == "a:1"


def test_reciprocal_rank_fusion():
    fused = fuse([["x", "y", "z"], ["z", "x"]], rrf_k=60)
    assert max(fused, key=fused.get) == "x"  # rank 1 + rank 2 beats rank 3 + rank 1
    assert round(fused["y"], 6) == round(1 / 62, 6)


def test_cap_per_paper():
    doc_of = {"a1": "a", "a2": "a", "a3": "a", "b1": "b"}
    assert cap_per_paper(["a1", "a2", "a3", "b1"], doc_of, k=3, max_per_paper=2) == ["a1", "a2", "b1"]


def test_hybrid_mode_end_to_end(api, tiny_pdf, tmp_path):
    get_settings().retrieval_mode = "hybrid"
    get_settings().max_chunks_per_paper = 1
    ws = workspace(api)
    upload(api, ws, tiny_pdf)
    d = pymupdf.open()
    page = d.new_page()
    page.insert_text((72, 72), "Convolution Notes", fontsize=16)
    page.insert_text((72, 100), "Convolutions process images with learned filters.", fontsize=10)
    d.save(tmp_path / "conv.pdf")
    upload(api, ws, tmp_path / "conv.pdf")

    hits = api.post(f"/workspaces/{ws}/search", json={"question": "square root of the key size", "k": 4}).json()
    assert len({h["document_id"] for h in hits}) == len(hits)  # at most 1 per paper
    top = hits[0]
    assert "square root" in top["text"] and "rrf" in top and 0 <= top["score"] <= 1
    get_settings().retrieval_mode = "vector"
