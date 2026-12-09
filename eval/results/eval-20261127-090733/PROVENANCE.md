# Provenance — official run `eval-20261127-090733`

- The run recorded `"git_commit": "no-commit"` because the repository had no commits when it ran (27 Nov 2026, 09:07–13:23).
- **Nearest commit: `98922f2`** (9 Dec 2026, first commit). `config.json` is left untouched as the original run record.
- Changes made **after** the run and included in `98922f2`, and whether they affect this run's behaviour:
  - Hybrid BM25 + vector retrieval (`papertrail/retrieval/keyword.py`, `retrieve_hybrid`) — **off by default** (`retrieval_mode = "vector"`, as in this run).
  - Refusal check uses the maximum cosine score instead of the first passage's score — **identical in vector mode** (results are sorted by cosine).
  - `eval/metrics.py`: accepts the author's answer-label wording; post-evaluation banner — scoring only, no effect on outputs.
  - `run_eval.py`: `post_eval` flag — no effect on outputs.
  - Web UI and read-only API routes (`/documents/{id}/pages/{n}.png`, `/workspaces/{id}/runs`, `/evaluation/latest`, CORS) — no effect on answering.
- To reproduce: check out `98922f2`, keep `retrieval_mode = "vector"`, and run `python eval/run_eval.py` (cached answers in `eval/workdir` make reruns fast on the same machine).
