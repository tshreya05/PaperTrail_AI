import pymupdf

from papertrail.config import get_settings
from papertrail.retrieval.named import (
    PaperProfile,
    candidate_terms,
    front_matter,
    named_papers,
    short_title,
)
from papertrail.retrieval.search import split_k
from tests.test_documents import upload, workspace


def profile(doc_id, title, front="", text=""):
    return PaperProfile(doc_id, short_title(title), front, text)


def test_short_title():
    assert short_title("Longformer: The Long-Document Transformer") == "Longformer"
    assert short_title("Attention is not Explanation") == "Attention is not Explanation"
    assert short_title("Generating Long Sequences with Sparse Transformers Today") is None  # 7 words, no colon
    assert short_title("") is None


def test_front_matter_stops_at_abstract():
    assert front_matter("Jane Roe Uni A Abstract We study Doe et al.") == "Jane Roe Uni A "
    assert front_matter("x" * 1000) == "x" * 600


def test_candidate_terms_skip_sentence_starts_and_plain_words():
    q = "The original Transformer used warm-up. Is warm-up still needed for a Pre-LN Transformer?"
    assert candidate_terms(q) == ["Transformer", "Pre-LN"]
    assert candidate_terms("Which is faster, S4 or Path-X?") == ["S4", "Path-X"]


def test_title_rule_is_whole_word_and_case_insensitive():
    papers = [profile("ref", "Reformer: The Efficient Transformer"), profile("lin", "Linformer: Linear")]
    assert named_papers("how do REFORMER and Linformer differ?", papers) == ["ref", "lin"]
    assert named_papers("Is a Reformers-style model used?", papers) == []
    nots = [profile("a", "Attention is not Explanation"), profile("b", "Attention is not not Explanation")]
    assert named_papers("What does Attention is not not Explanation argue?", nots) == ["b"]


def test_author_rule_needs_a_unique_surname_in_front_matter():
    papers = [
        profile("bah", "Neural MT by aligning", front="Dzmitry Bahdanau Jacobs University"),
        profile("luo", "Effective Approaches", front="Minh-Thang Luong Stanford", text="Bahdanau et al. (2015)"),
        profile("s4", "Structured State Spaces", front="Albert Gu, Karan Goel"),
        profile("mamba", "Mamba Selective", front="Albert Gu and Tri Dao"),
    ]
    assert named_papers("What do Bahdanau et al. and Luong et al. evaluate on?", papers) == ["bah", "luo"]
    assert named_papers("What do Gu et al. propose?", papers) == []  # surname in two papers: ambiguous


def test_coined_name_rule_needs_count_and_dominance():
    papers = [
        profile("alibi", "Train Short, Test Long", text="ALiBi " * 20 + "RoPE " * 3),
        profile("rope", "Rotary embeddings everywhere for all", text="RoPE " * 12 + "ALiBi"),
        profile("bert", "Deep bidirectional pretraining", text="BERT " * 30),
        profile("clark", "What does it look at", text="BERT " * 20),
    ]
    assert named_papers("How do ALiBi and RoPE differ?", papers) == ["alibi", "rope"]
    assert named_papers("How many heads in BERT?", papers) == []  # 30 vs 20: not 2x
    papers[1].text = "RoPEs " * 6  # optional plural counts
    assert named_papers("How do ALiBi and RoPE differ?", papers) == ["alibi", "rope"]
    papers[1].text = "RoPE " * 4  # under the minimum count
    assert named_papers("How do ALiBi and RoPE differ?", papers) == ["alibi"]


def test_hyphenated_term_falls_back_to_parts():
    papers = [profile("bert", "Deep bidirectional pretraining", text="BERT " * 30), profile("x", "Other one", text="")]
    assert named_papers("How many layers has BERT-base?", papers) == ["bert"]


def test_split_k():
    assert split_k(8, 2) == [4, 4]
    assert split_k(8, 3) == [3, 3, 2]


def _pdf(path, title, pages):
    d = pymupdf.open()
    for i, body in enumerate(pages):
        page = d.new_page()
        if i == 0:
            page.insert_text((72, 72), title, fontsize=16)
        page.insert_text((72, 100), body, fontsize=10)
    d.save(path)
    return path


def test_named_retrieval_gives_each_named_paper_a_share(api, tmp_path):
    s = get_settings()
    ws = workspace(api)
    # Alphaformer matches the question's wording far better, so a shared list crowds out Betaformer.
    text = "memory cost on long inputs: attention memory cost"
    upload(api, ws, _pdf(tmp_path / "a.pdf", "Alphaformer: Long Inputs", [text, text + " again"]))
    upload(api, ws, _pdf(tmp_path / "b.pdf", "Betaformer: Hashing", ["hashing buckets"]))
    upload(api, ws, _pdf(tmp_path / "c.pdf", "Gammaformer: Unrelated", ["memory cost of long inputs"]))
    q = {"question": "How do Alphaformer and Betaformer reduce memory cost on long inputs?", "k": 2}

    plain = api.post(f"/workspaces/{ws}/search", json=q).json()
    assert "Betaformer: Hashing" not in [h["document_title"] for h in plain]

    s.named_paper_retrieval = True
    try:
        named = api.post(f"/workspaces/{ws}/search", json=q).json()
    finally:
        s.named_paper_retrieval = False
    assert sorted(h["document_title"] for h in named) == ["Alphaformer: Long Inputs", "Betaformer: Hashing"]
    assert [h["score"] for h in named] == sorted((h["score"] for h in named), reverse=True)


# --- per-paper sub-questions ---

from papertrail import llm  # noqa: E402
from papertrail.retrieval import subquestions  # noqa: E402


def test_subquestion_prompt_and_schema():
    assert subquestions.user_prompt("Q?", ["Alpha", "Beta"]) == "Question: Q?\n\nPapers:\nP1: Alpha\nP2: Beta"
    assert subquestions.schema(["P1", "P2"])["required"] == ["P1", "P2"]


def test_write_subqueries_falls_back_to_the_question(monkeypatch):
    def reply(system, user, output, *, schema=None, max_retries=1):
        return output.model_validate({"P1": " alpha memory ", "P2": ""})

    monkeypatch.setattr(llm, "complete_json", reply)
    assert subquestions.write_subqueries("Q?", ["A", "B"]) == ["alpha memory", "Q?"]

    def fail(*a, **kw):
        raise llm.LLMError("down")

    monkeypatch.setattr(llm, "complete_json", fail)
    assert subquestions.write_subqueries("Q?", ["A", "B"]) == ["Q?", "Q?"]


def test_subquestion_retrieval_searches_each_paper_with_its_own_query(api, tmp_path, monkeypatch):
    s = get_settings()
    ws = workspace(api)
    upload(api, ws, _pdf(tmp_path / "a.pdf", "Alphaformer: Long Inputs", ["chunked windows", "memory cost of long inputs"]))
    upload(api, ws, _pdf(tmp_path / "b.pdf", "Betaformer: Hashing", ["hashing buckets", "training schedule"]))
    seen = []

    def reply(system, user, output, *, schema=None, max_retries=1):
        seen.append(user)
        alpha_first = user.index("Alphaformer: Long") < user.index("Betaformer: Hashing")
        q = ["chunked windows", "hashing buckets"]
        return output.model_validate(dict(zip(["P1", "P2"], q if alpha_first else q[::-1])))

    monkeypatch.setattr(llm, "complete_json", reply)
    s.subquestion_retrieval = True
    try:
        hits = api.post(f"/workspaces/{ws}/search",
                        json={"question": "How do Alphaformer and Betaformer save memory?", "k": 2}).json()
    finally:
        s.subquestion_retrieval = False
    assert len(seen) == 1 and "Alphaformer: Long Inputs" in seen[0] and "Betaformer: Hashing" in seen[0]
    assert sorted(h["text"] for h in hits) == ["chunked windows", "hashing buckets"]


# --- combined multi-paper retrieval ---


def test_fused_retrieval_keeps_what_each_query_finds(api, tmp_path, monkeypatch):
    s = get_settings()
    ws = workspace(api)
    upload(api, ws, _pdf(tmp_path / "a.pdf", "Alphaformer: Windows",
                         ["save memory with chunked windows", "zebra quokka", "unrelated tables"]))
    upload(api, ws, _pdf(tmp_path / "b.pdf", "Betaformer: Hashing",
                         ["save memory with hashing buckets", "lemur ocelot", "unrelated figures"]))

    def reply(system, user, output, *, schema=None, max_retries=1):
        a_first = user.index("Alphaformer: Windows") < user.index("Betaformer: Hashing")
        q = ["zebra quokka", "lemur ocelot"]  # each sub-query finds a passage the question cannot
        return output.model_validate(dict(zip(["P1", "P2"], q if a_first else q[::-1])))

    monkeypatch.setattr(llm, "complete_json", reply)
    s.multi_paper_fusion, s.multi_paper_top_k = True, 4
    try:
        hits = api.post(f"/workspaces/{ws}/search",
                        json={"question": "How do Alphaformer and Betaformer save memory?", "k": 8}).json()
    finally:
        s.multi_paper_fusion, s.multi_paper_top_k = False, 12
    texts = {h["text"] for h in hits}
    assert len(hits) == 4  # multi_paper_top_k, not the request's k
    assert {"save memory with chunked windows", "save memory with hashing buckets"} <= texts  # from the question
    assert {"zebra quokka", "lemur ocelot"} <= texts  # from the sub-queries
    assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)
    assert all("rrf" in h for h in hits)


def test_fused_retrieval_without_model_uses_the_question_only(api, tmp_path, monkeypatch):
    s = get_settings()
    ws = workspace(api)
    upload(api, ws, _pdf(tmp_path / "a.pdf", "Alphaformer: Windows", ["save memory with windows", "zebra quokka"]))
    upload(api, ws, _pdf(tmp_path / "b.pdf", "Betaformer: Hashing", ["save memory with hashing", "lemur ocelot"]))

    def fail(*a, **kw):
        raise llm.LLMError("down")

    monkeypatch.setattr(llm, "complete_json", fail)
    s.multi_paper_fusion, s.multi_paper_top_k = True, 2
    try:
        hits = api.post(f"/workspaces/{ws}/search",
                        json={"question": "How do Alphaformer and Betaformer save memory?"}).json()
    finally:
        s.multi_paper_fusion, s.multi_paper_top_k = False, 12
    assert sorted(h["text"] for h in hits) == ["save memory with hashing", "save memory with windows"]
