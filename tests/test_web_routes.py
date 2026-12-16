import json

from papertrail import db
from papertrail.api import main


def _upload(api, tiny_pdf):
    ws = api.post("/workspaces", json={"name": "W"}).json()
    r = api.post(f"/workspaces/{ws['id']}/documents", files={"file": ("tiny.pdf", tiny_pdf.read_bytes(), "application/pdf")})
    assert r.status_code == 201
    return ws, r.json()


def test_cors_allows_vite_origin(api):
    r = api.get("/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    other = api.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in other.headers


def test_page_image_renders_and_caches(api, tiny_pdf):
    from papertrail.config import get_settings

    _, doc = _upload(api, tiny_pdf)
    r = api.get(f"/documents/{doc['id']}/pages/1.png?zoom=1")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.content.startswith(b"\x89PNG")
    assert list((get_settings().data_dir / "pages").glob("*.png"))
    assert api.get(f"/documents/{doc['id']}/pages/2.png").status_code == 200


def test_page_image_404s(api, tiny_pdf):
    _, doc = _upload(api, tiny_pdf)
    assert api.get(f"/documents/{doc['id']}/pages/3.png").status_code == 404
    assert api.get(f"/documents/{doc['id']}/pages/0.png").status_code == 404
    assert api.get("/documents/missing/pages/1.png").status_code == 404
    assert api.get(f"/documents/{doc['id']}/pages/1.png?zoom=99").status_code == 422


def test_runs_route(api):
    ws = api.post("/workspaces", json={"name": "W"}).json()
    assert api.get(f"/workspaces/{ws['id']}/runs").json() == []
    claims = [{"label": "supported"}, {"label": "supported"}, {"label": "contradicted"}]
    with db.session() as conn:
        db.log_run(conn, workspace_id=ws["id"], question="q1", mode="answer+verify", config={}, claims=claims, latency_ms=5)
        db.log_run(conn, workspace_id=ws["id"], question="q2", mode="evidence_map", config={}, latency_ms=7)
    runs = api.get(f"/workspaces/{ws['id']}/runs?limit=10").json()
    assert {r["question"] for r in runs} == {"q1", "q2"}
    q1 = next(r for r in runs if r["question"] == "q1")
    assert (q1["claims"], q1["claims_supported"], q1["claims_contradicted"]) == (3, 2, 1)
    assert len(api.get(f"/workspaces/{ws['id']}/runs?limit=1").json()) == 1
    assert api.get("/workspaces/missing/runs").status_code == 404


def _make_run(root, name, cfg, metrics=True):
    d = root / name
    d.mkdir(parents=True)
    (d / "config.json").write_text(json.dumps(cfg))
    if metrics:
        (d / "metrics.json").write_text(json.dumps({"run": name, "model": "m", "questions_scored": 3}))


def test_evaluation_latest(api, tmp_path, monkeypatch):
    results = tmp_path / "eval" / "results"
    monkeypatch.setattr(main, "EVAL_RESULTS", results)
    assert api.get("/evaluation/latest").status_code == 404
    _make_run(results, "smoke-20261126-161727", {"reportable": False})
    _make_run(results, "eval-20261127-085640", {"reportable": True}, metrics=False)
    _make_run(results, "eval-20261127-090733", {"reportable": True})
    _make_run(results, "post-eval-x-20261127-160016", {"reportable": True, "post_eval": True})
    body = api.get("/evaluation/latest").json()
    assert body["run"] == "eval-20261127-090733"
    assert body["metrics"]["questions_scored"] == 3
    assert body["model"] == "m"


def test_evaluation_prefers_the_run_made_with_the_apps_settings(api, tmp_path, monkeypatch):
    """A rejected experiment run later (fusion on) must not replace the app's own result."""
    from papertrail.config import get_settings

    results = tmp_path / "eval" / "results"
    monkeypatch.setattr(main, "EVAL_RESULTS", results)
    app_settings = get_settings().snapshot()
    _make_run(results, "colab-m3-on-v5set-20261216-034238",
              {"reportable": True, "started_at": "2026-12-16T03:42:38", "settings": {**app_settings, "data_dir": "/content/x", "embedding_device": "cuda"}})
    _make_run(results, "colab-m3fusion-on-v5set-20261216-035453",
              {"reportable": True, "started_at": "2026-12-16T03:54:53", "settings": {**app_settings, "multi_paper_fusion": True}})
    body = api.get("/evaluation/latest").json()
    assert body["run"] == "colab-m3-on-v5set-20261216-034238" and body["matches_app"] is True


def test_evaluation_falls_back_to_newest_and_says_so(api, tmp_path, monkeypatch):
    from papertrail.config import get_settings

    results = tmp_path / "eval" / "results"
    monkeypatch.setattr(main, "EVAL_RESULTS", results)
    _make_run(results, "old-20261201-000000", {"reportable": True, "settings": {**get_settings().snapshot(), "embedding_model": "other"}})
    body = api.get("/evaluation/latest").json()
    assert body["run"] == "old-20261201-000000" and body["matches_app"] is False
