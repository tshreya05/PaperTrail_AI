from papertrail.retrieval.embed import QUERY_INSTRUCTION, query_prefix_for


def test_english_bge_models_get_the_query_instruction():
    for name in ("BAAI/bge-small-en-v1.5", "BAAI/bge-base-en-v1.5", "BAAI/bge-large-en-v1.5"):
        assert query_prefix_for(name) == QUERY_INSTRUCTION


def test_bge_m3_and_other_models_get_the_bare_query():
    for name in ("BAAI/bge-m3", "sentence-transformers/all-MiniLM-L6-v2"):
        assert query_prefix_for(name) == ""


def test_embedding_device_setting_reaches_the_model(monkeypatch):
    from papertrail import config
    from papertrail.retrieval import embed

    seen = []
    monkeypatch.setattr(embed, "BgeEmbedder", lambda name, device="cpu": seen.append((name, device)) or object())
    embed._embedder.cache_clear()
    monkeypatch.setenv("PAPERTRAIL_EMBEDDING_DEVICE", "cuda")
    config.get_settings.cache_clear()
    try:
        embed.get_embedder()
        assert seen == [(config.get_settings().embedding_model, "cuda")]
    finally:
        embed._embedder.cache_clear()
        monkeypatch.delenv("PAPERTRAIL_EMBEDDING_DEVICE")
        config.get_settings.cache_clear()


def test_embedding_device_defaults_to_cpu():
    from papertrail.config import Settings

    assert Settings(_env_file=None).embedding_device == "cpu"
