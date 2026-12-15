from papertrail.retrieval.embed import QUERY_INSTRUCTION, query_prefix_for


def test_english_bge_models_get_the_query_instruction():
    for name in ("BAAI/bge-small-en-v1.5", "BAAI/bge-base-en-v1.5", "BAAI/bge-large-en-v1.5"):
        assert query_prefix_for(name) == QUERY_INSTRUCTION


def test_bge_m3_and_other_models_get_the_bare_query():
    for name in ("BAAI/bge-m3", "sentence-transformers/all-MiniLM-L6-v2"):
        assert query_prefix_for(name) == ""
