# Handoff prompt — PaperTrail AI (remaining work)

Copy everything below the line into Kiro as the task prompt.

---

You are continuing work on **PaperTrail AI**, a research assistant for uploaded academic
papers. It answers questions with page-level citations, verifies each claim against its
cited passage, and maps how several papers support, contradict, or don't address a
question. It is a 4-week portfolio project; the README and resume bullets must be
trustworthy, so the **rules section matters more than any feature**.

Read these first, in this order: `PLAN.md` (plan, decisions, day-by-day status),
`eval/FAILURES.md` (known failures F1–F7 and decisions about them), `eval/LABELLING.md`
(how the evaluation set was made), then skim `papertrail/`.

## Current state (as of 26 Nov 2026)

Built and tested (80 pytest tests passing):

| Area | Where | Notes |
|---|---|---|
| PDF parsing and chunking | `papertrail/ingest/` | PyMuPDF; column-aware reading order, heading detection (bold or ALL-CAPS), NFKC, table rows not treated as headings; chunks never cross a page or section |
| Storage | `papertrail/db.py` | SQLite: workspaces, documents, chunks, runs (every answer logged with settings), LLM cache |
| Retrieval | `papertrail/retrieval/` | `BAAI/bge-small-en-v1.5` embeddings; **Qdrant embedded mode** (folder `data/qdrant`, no Docker, no API key); per-paper retrieval |
| LLM | `papertrail/llm.py` | **Local Ollama only**, `qwen2.5:7b`, JSON-schema constrained, temperature 0, seed 0, SQLite cache. About 3 tokens/s on CPU: a verified answer takes 2–5 min |
| Answering | `papertrail/answer/generate.py` | Prompt v2 (quote-then-cite, third person); v1 kept for reproducibility; refusal below `min_relevance` 0.61 or when the model says unanswerable |
| Claim verification | `papertrail/verify/` | Claim splitter (LLM only for compound sentences), verifier (one call per answer), number guard; `flag` / `remove` policies |
| Evidence map | `papertrail/evidence/stance.py` | Stance prompt v2 (yes/no/unclear mapped in code, own-findings rule, abstract always shown); v1 kept |
| API | `papertrail/api/main.py` | FastAPI: workspaces, documents (upload/list/chunks/delete), `search`, `search-per-paper`, `ask`, `evidence-map` |
| UI (basic) | `ui/app.py` | Streamlit: workspace + upload sidebar, Ask tab (answer, sources, claim check), Evidence map tab. Talks **only** to the API |
| Start script | `scripts/start.ps1` | Checks Ollama, starts API in a new window, opens UI at :8501 |
| Evaluation set | `eval/questions.csv` | 75 questions (35 single, 20 multi, 10 contradiction, 10 unanswerable) over 25 arXiv papers (`eval/PAPERS.md`, PDFs via `eval/download_papers.py`, not committed). **AI-drafted and AI-checked; no independent human review** |
| Eval tooling | `eval/validate_questions.py`, `eval/run_eval.py`, `eval/metrics.py` | Validator + freeze lock; resumable runner (one run gives both verification arms); automatic metrics + blind hand-label sheets |

The author will freeze the labels and start the official overnight run themselves
(`python eval/run_eval.py`, ~4.5–5 h). It writes `eval/results/eval-<timestamp>/`.

## Rules (do not break these)

1. **Never edit `eval/questions.csv` or `eval/questions.lock` after freezing.** Label mistakes found later go in the `notes` column of a *new* run's write-up and in `eval/FAILURES.md`, not into the labels.
2. **Never change prompts, rules, thresholds, or retrieval because of what the system got wrong on an evaluation question.** That is tuning on the test set. If a fix is wanted (e.g. F7), make it after the official run and score it as a separate run whose folder name starts with `post-eval-`, reported separately and labelled as such.
3. **Every number in the README, demo, and resume bullets must come from `metrics.json` of a run with `"reportable": true`**, and cite that run folder. No rounding up, no numbers from development runs (`smoke-*`, `--unfrozen`), no numbers from memory.
4. **Hand labels are human-only.** Do not fill `label_claims.csv` or `label_answers.csv` (created by `metrics.py --export-labels`). If the AI labels them, the headline metric becomes the AI grading itself. Ask the author to do it.
5. **Describe the evaluation set accurately:** "75 questions over 25 papers, AI-drafted and AI-checked (no independent human review)". Only write "author-reviewed" or "spot-checked" if the author actually did it and says so.
6. **Local model only.** No OpenAI/Anthropic/other paid APIs. Default model stays `qwen2.5:7b`; report the model next to every number.
7. **Embedded Qdrant allows one process per data folder.** The UI and scripts must go through the API (or use their own `PAPERTRAIL_DATA_DIR`). Never open `data/` from a second process while the API runs.
8. **Keep tests green** (`.\.venv\Scripts\python -m pytest -q`) and add tests for new behaviour. Don't delete or loosen existing tests to make them pass.
9. **Out of scope** (see `FUTURE.md`): knowledge graphs, tutoring/quizzes, accounts/auth, multi-agent orchestration, non-PDF ingestion, continuous monitoring. New features only if they fix a checkpoint failure.
10. Windows + PowerShell, Python 3.14 in `.venv`. Commit only when the author asks.

## Tasks, in order

### 1. Score the official run (after the author's overnight run finishes)
- `python eval/metrics.py eval/results/<run>` → `metrics.json`, `metrics.md`.
- `python eval/metrics.py eval/results/<run> --export-labels` → ask the author to fill `label_claims.csv` (`supported` = yes/no, judged only against the cited passages) and `label_answers.csv` (`correct` = yes/partial/no). Then re-run the first command so hand-label metrics are added.
- Done when: `metrics.md` contains both automatic and hand-label sections, and `reportable` is true.

### 2. Failure analysis
- From the official run's `outputs.jsonl`, add failures to `eval/FAILURES.md` until there are **at least 10 explained cases** (F1–F7 exist). For each: question id, what happened, category (retrieval miss / wrong citation / unsupported claim / false refusal / missed refusal / stance polarity / setup-difference read as contradiction / citation rule F7 / parsing), evidence from the output, and whether it is fixable.
- Done when: ≥10 entries and a short summary table of categories with counts from the run.

### 3. Checkpoint 3 recommendation
- Write a short section in `PLAN.md` under Checkpoint 3: given stance accuracy, false disagreements, F7, and that only 5 of 10 contradiction questions have a genuine split, recommend keeping the evidence map at full scope or narrowing it (e.g. "presented as experimental", or limited to supporting / not addressing). The author decides.

### 4. UI improvements (keep it Streamlit, keep it simple)
- **Cited page viewer:** in the Ask tab, each source expander shows the PDF page image. Add an API route that renders a page with PyMuPDF (e.g. `GET /documents/{id}/pages/{n}.png`, using the stored file `data/files/<sha256>.pdf`), with a test.
- **Demo workspace:** a script (`scripts/load_demo.ps1` or a Python script) that creates a "Demo" workspace with 4–6 papers from `eval/papers/` through the API, so a visitor can try it in 2 minutes. Suggested: 1706.03762, 1804.09849, 1901.10430, 1905.10650, 1902.10186, 1908.04626.
- **Example questions** as clickable buttons that are *not* evaluation questions.
- Show a clear note that the model runs locally on CPU and answers take minutes; show verifier reasons as secondary to the cited passage (they are often unreliable, F3).
- Done when: the start script + demo loader give a working walkthrough (upload/list, ask with citations and page image, claim check, evidence map) and tests pass.

### 5. README.md (the main deliverable)
Sections: one-paragraph summary · screenshot or GIF · quick start (Ollama + `ollama pull qwen2.5:7b`, venv, `pip install -e ".[ui,dev]"`, `python eval/download_papers.py`, `.\scripts\start.ps1`) · how it works (pipeline diagram in Mermaid: ingest → retrieve → answer with quote-then-cite → split claims → verify → flag/remove; per-paper retrieval → stance) · evaluation method (set construction and its honest description, freeze lock, both verification arms from one run, blind hand labels, non-circular metric) · **results table filled only from the official `metrics.json`, with the run folder name** · limitations (text PDFs only; CPU speed; small AI-made eval set; one labeller; stance false disagreements; F3 reasons; F7 citation rule; only 5 genuine contradiction questions) · future work (`FUTURE.md`).
- Done when: every number has a source run; quick start works on a fresh clone (task 6).

### 6. Fresh-clone test
- Clone the repo into a temporary folder, create a new venv, install, download papers, run the tests and the start script. Fix anything missing (dependencies in `pyproject.toml`, paths, docs).
- Done when: the README quick start works verbatim on a clean clone.

### 7. Optional: F7 fix as a post-evaluation run
- Only after tasks 1–2. Fix the citation rule (benchmark papers name tested models with citations; their measurements are still their own findings), add tests, run the evaluation into a `post-eval-*` folder, and report it **separately** from the official result, clearly labelled.

### 8. Demo video script and resume bullets
- `docs/DEMO_SCRIPT.md`: a 2-minute script (what to click, what to say) using the demo workspace. The author records it.
- Resume bullets in `docs/RESUME.md` from the template in `PLAN.md` §11, filled **only** from the official run's `metrics.json` (cite the run folder next to each number). If a metric is missing, leave the placeholder.

### 9. Checkpoint 4
- Go through README, demo script, and resume bullets; list every number with its source (`metrics.json` key + run folder) in a table at the end of `docs/RESUME.md`. Anything without a source is removed.

## Useful commands

```powershell
.\.venv\Scripts\python -m pytest -q
.\scripts\start.ps1
.\.venv\Scripts\python eval\validate_questions.py
.\.venv\Scripts\python eval\run_eval.py --unfrozen --ids Q001,Q023 --name dev   # development only, never reported
.\.venv\Scripts\python eval\metrics.py eval\results\<run>
.\.venv\Scripts\python -m papertrail.ingest eval\papers\1706.03762\1706.03762.pdf   # inspect parsing/chunks
```

## Known issues (document, don't hide)
- CPU-only: ~3 tokens/s; verified answer 2–5 min; evidence map ~2 min per paper.
- F3: verifier reasons often quote irrelevant text; labels are more reliable than reasons.
- F6: stance labelling still makes false disagreements; v2 improved exact stances 10/20 → 15/20 on development questions (not the eval set).
- F7: the citation rule downgrades benchmark papers' own measurements (seen on Q063 in a development run); deliberately not fixed before the official run.
- Two-line headings lose their second line; RoFormer's title is truncated.
- Evaluation set: AI-drafted and AI-checked; only 5 of 10 contradiction questions have a genuine supporting-vs-contradicting split.
