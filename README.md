# PaperTrail AI

**Ask questions about your research papers and get answers you can check.**

PaperTrail is a private research assistant. Every sentence it writes points to a paper and a page, every claim is checked against the passage it cites, and for questions that span several papers it shows which ones agree, which disagree, and which don't say. It runs entirely on your own computer: a local 7B model, local search, no cloud API, no data leaves the machine.

## The problem

General chatbots answer questions about papers fluently, but you can't tell which parts came from the paper and which were made up. For research, an answer you can't trace back to its source is not worth much.

## What PaperTrail does

| | Feature | What you get |
|---|---|---|
| 📌 | **Cited answers** | Each sentence cites its paper and page. If the papers don't answer the question, it says so instead of guessing. |
| ✅ | **Claim checks** | The answer is split into claims and each one is checked against the passage it cites: *supported*, *unsupported* or *contradicted*. Unconfirmed claims are flagged. |
| 🗺️ | **Evidence map** | For one question, each paper is searched on its own and labelled *supporting*, *contradicting* or *not addressing*, with the quote and page that decided it. |
| 🔒 | **Fully local** | `qwen2.5:7b` through Ollama, `bge-small` embeddings, SQLite and an embedded vector store. Works offline. |
| 🧾 | **Fully traceable** | Every question, retrieved passage, answer, claim label and setting is logged. |

---

## Results at a glance

Tested on **75 questions over 25 arXiv papers**. The answer key was frozen and fingerprinted before the run, and the author labelled the answers by hand without seeing the system's own verdicts.

| | |
|---|---|
| **10 / 10** | unanswerable questions correctly refused (no invented answers) |
| **73%** | of the answers it gave were fully correct (30 / 41); only 2 were wrong |
| **17 / 19** | correct when all the evidence was retrieved |
| **24%** | of answerable questions wrongly refused (13 / 55), the main weakness |
| **~3.5 min** | median time per checked answer on a laptop CPU |

### Key findings

1. **It's trustworthy when it answers.** Almost all errors are refusals, not wrong answers.
2. **Retrieval is the bottleneck.** Every wrong refusal happened because the passage holding the answer wasn't among the 8 retrieved.
3. **The claim checker is the weakest part.** It removes some unsupported claims but also removes good ones (11 of 48), so the app **flags** claims by default rather than deleting them.
4. **The evidence map is experimental.** It rarely gets a direction backwards (1 of 33), but it often assigns a stance to papers that don't really address the question.

<details>
<summary><b>Full results table</b></summary>

Official run [`eval-20261127-090733`](eval/results/eval-20261127-090733/metrics.md), `qwen2.5:7b` on CPU, labels sha256 `82be474f…`.

| What was measured | Result |
|---|---|
| Unanswerable questions correctly refused | 10 / 10 |
| Answers given that were correct (author-labelled) | 30 / 41 (73%): 9 partly correct, 2 wrong |
| Correct when all the evidence was retrieved | 17 / 19, none refused |
| Answerable questions wrongly refused | 13 / 55 (24%) |
| Evidence passages retrieved (8 passages per question) | 31 / 77 (40%) |
| Unsupported claims: checking off → on (flagged claims removed) | 9/57 (16%) → 5/42 (12%) |
| Supported claims removed by checking | 11 / 48 (23%) |
| Checker: flags that were right / unsupported claims caught | 4 / 15 · 4 / 9 |
| Evidence-map stances exactly right (paper × question pairs) | 20 / 33 (61%), 1 pointing the wrong way |
| Median time per answer, with claim checks (CPU) | ~3.5 min |

Every number is in the run's `metrics.json`. Each failure is analysed in [`eval/FAILURES.md`](eval/FAILURES.md).

</details>

### Improving retrieval (after the official run)

Because retrieval was the bottleneck, four retrieval designs were tried afterwards. Each was **pre-registered in [`PLAN.md`](PLAN.md)** (design and success target written down before measuring) and is reported separately from the official numbers.

| Design | Result | Status |
|---|---|---|
| **Hybrid search** (keyword BM25 + vector) | Single-paper evidence found 19 → **27 / 37**; 9 of the 13 wrong refusals now answered (not hand-checked; some are wrong) | Optional setting, off by default |
| **Named-paper search** (search each paper the question names) | Multi-paper evidence 12 → 15 / 40 | Missed target |
| **Per-paper sub-questions** (model writes one query per paper) | Multi-paper evidence 14 / 40 | Missed target |
| **Combined** (both queries, hybrid, 12 passages) | Multi-paper evidence **19 / 40** | Missed target (≥ 20) by one passage |

These were measured on the same questions that revealed the problem, so they stay off by default until tested on new questions. Details: [hybrid](eval/results/post-eval-hybrid-targeted-20261127-160016/metrics.md) · [named](eval/results/post-eval-named-retrieval-20261209-173041/results.json) · [sub-questions](eval/results/post-eval-subq-retrieval-20261209-175001/results.json) · [combined](eval/results/post-eval-fusion-retrieval-20261209-175918/results.json).

### Tested on fresh questions

The improvements above were then tested properly: an improved configuration ("v2": hybrid search + a reranker + an answer prompt that asks for every part and every number + combined multi-paper search) against the official one ("v1"), on **37 new questions** the system had never seen. The plan and success criterion were [pre-registered](PLAN.md), the question set was frozen (sha256 `97c3d32d…`), and the author labelled both runs' answers in one shuffled sheet without knowing which run wrote them.

| | v1 (official) | v2 |
|---|---|---|
| **Correct answers** (of 30 answerable) | **13** | 10 |
| Partly correct | 3 | 5 |
| Wrong answers given | **1** | 10 |
| Answerable questions wrongly refused | 13 | **5** |
| Unanswerable questions answered (of 7) | **0** | 2 |
| Correct when it answers | **13 / 17** | 10 / 25 |

- **v1 held up:** on new questions it behaves as in the official run. When it answers it is usually right, and it invents nothing for unanswerable questions; its errors are refusals.
- **v2 was rejected:** it refused far less and found more evidence (23 vs 15 of 42 evidence passages), but most of its extra answers were wrong. It failed all three parts of its pre-registered criterion, so **v1 stays the default**.
- **The lesson:** finding more relevant-looking passages did not give better answers. The model answered confidently from passages that were close but off-target. The refusal threshold could not have caught this either (a [diagnostic](eval/results/diagnostic-threshold-20261210-172544/results.json) found no cut-off that separates these questions), so the next fix has to check the answers, not the search.

Runs: [`v1-on-v2set`](eval/results/v1-on-v2set-20261210-121543/metrics.md) · [`v2-on-v2set`](eval/results/v2-on-v2set-20261210-135914/metrics.md) · [comparison](eval/results/compare-v1-on-v2set-20261210-121543-vs-v2-on-v2set-20261210-135914/compare.md). Analysis: [F17](eval/FAILURES.md).

---

## How it works

```mermaid
flowchart LR
    PDF[PDF upload] --> Parse[Parse pages<br/>column-aware, headings]
    Parse --> Chunk[Chunks ≤400 tokens<br/>never cross a page or section]
    Chunk --> Store[(SQLite + embedded Qdrant<br/>bge-small embeddings)]
    Q[Question] --> Retrieve[Retrieve 8 passages<br/>vector or hybrid BM25]
    Store --> Retrieve
    Retrieve -->|best match too weak| Refuse[Refuse]
    Retrieve --> Answer[Answer: quote, then cite<br/>qwen2.5:7b, JSON-constrained]
    Answer --> Split[Split into claims]
    Split --> Verify[Check each claim<br/>against its cited passage]
    Verify --> Out[Answer with flagged<br/>or removed claims]
    Q --> PerPaper[Retrieve per paper<br/>+ abstract]
    Store --> PerPaper
    PerPaper --> Stance[Stance per paper:<br/>yes / no / unclear]
    Stance --> Map[Evidence map]
```

**Design ideas**

- **Quote, then cite.** For each sentence the model first copies a short exact phrase from a source, then writes the sentence, then names the source. Code finds the quote and fixes the citation if the model named the wrong source.
- **Refusing is a feature.** If the best passage scores below a calibrated threshold, the question is refused without calling the model. The model can also decline when the passages don't hold the answer.
- **Code enforces what a small model forgets.** A claim without a citation is unsupported; a "supported" claim with a number that isn't in its passage is downgraded; stances are worked out in code from yes/no/unclear answers.

---

## How it was evaluated

- **Question set:** 75 questions (35 single-paper, 20 multi-paper, 10 contradiction, 10 unanswerable) over 25 arXiv papers on attention and its alternatives ([`eval/PAPERS.md`](eval/PAPERS.md)). Each answerable question comes with an evidence phrase copied from the paper.
- **Frozen in advance:** `eval/validate_questions.py --freeze` fingerprints the answer key, and the runner won't start if it has changed.
- **The checker never grades itself:** the author labelled every claim in a sheet that hid the checker's verdict.
- **No tuning on the test set:** problems found during the evaluation weren't fixed before reporting. Later changes are scored as separate `post-eval-*` runs.

## Limitations

- **Small, AI-made question set.** 75 questions, drafted and checked by an AI, labelled by one person. They often reuse the papers' exact wording, which favours keyword search ([F16](eval/FAILURES.md)).
- **Few real contradictions.** Only 5 of the 10 contradiction questions involve papers that truly disagree.
- **Slow on CPU.** About 3–5 minutes per checked answer and ~2 minutes per paper for the evidence map.
- **Retrieval misses**, especially on multi-paper questions.
- **Weak claim checker** (precision 4/15, recall 4/9), so the UI shows the cited passage itself as the evidence.
- **Evidence map over-commits**, and one citation rule wrongly discounts benchmark papers' own measurements ([F7](eval/FAILURES.md), [F14](eval/FAILURES.md)).
- Text-based PDFs only (no OCR); a single local user, no accounts.

---

## Try it (Windows, PowerShell)

You need Python 3.11+, Node.js 18+ and [Ollama](https://ollama.com).

```powershell
ollama pull qwen2.5:7b
```

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\python -m pip install -e ".[ui,dev]"
```

```powershell
.\scripts\start.ps1
```

The start script checks that Ollama is running, builds the web UI the first time, starts the server and opens **http://localhost:8000**. Create a workspace, upload text-based PDFs and ask a question. The first upload downloads the embedding model (~130 MB).

**Settings** (optional) go in a `.env` file as `PAPERTRAIL_<NAME>=value`. The full list with defaults is in [`papertrail/config.py`](papertrail/config.py). Common ones:

```
PAPERTRAIL_RETRIEVAL_MODE=hybrid     # vector (default) or hybrid
PAPERTRAIL_UNVERIFIED_POLICY=remove  # flag (default) or remove
PAPERTRAIL_LLM_MODEL=llama3.2:3b     # about 2x faster, less accurate
```

<details>
<summary><b>Development and reproducing the evaluation</b></summary>

Run the tests (102 backend tests; frontend tests are in `web/src`):

```powershell
.\.venv\Scripts\python -m pytest -q
```

Run the web UI with live reload on http://localhost:5173 (needs the server on port 8000):

```powershell
cd web; npm install; npm run dev
```

A simpler Streamlit UI is also available: `streamlit run ui\app.py`.

Reproduce the evaluation (about 4–5 hours on a laptop CPU, resumable with `--resume <run-folder>`):

```powershell
.\.venv\Scripts\python eval\download_papers.py
```

```powershell
.\.venv\Scripts\python eval\run_eval.py
```

```powershell
.\.venv\Scripts\python eval\metrics.py eval\results\<run-folder>
```

The official run's exact provenance is in [`PROVENANCE.md`](eval/results/eval-20261127-090733/PROVENANCE.md).

</details>

## Project layout

```
papertrail/   ingest (parsing, chunking) · retrieval (embeddings, Qdrant, BM25) · answer · verify · evidence · api
web/          React + TypeScript + Tailwind UI (served by the server at /)
ui/           Streamlit fallback UI
eval/         questions.csv (frozen) · run_eval.py · metrics.py · FAILURES.md · results/
tests/        pytest suite
PLAN.md       plan, decisions and day-by-day log, including pre-registrations
```

## What's next

- An answer check that judges meaning: ask the model whether each quote actually answers *this* question, since the fresh-question test showed that better search alone gives confident wrong answers (a simple word-overlap check [did not work](eval/results/diagnostic-answer-check-20261210/results.json))
- Find which part of v2 caused the wrong answers: a run with only hybrid search + reranker on the same 37 questions ([settings ready](eval/configs/v1-hybrid-rerank.env))
- A stronger claim checker (one claim per call)
- Fixing the citation rule behind F7
- Another fresh question set for the next pre-registered change, since the 37-question set has now been used for diagnosis

Out of scope for this project: see [`FUTURE.md`](FUTURE.md).

## Acknowledgements

The evaluation papers are public arXiv preprints by their authors (list in [`eval/PAPERS.md`](eval/PAPERS.md)); their PDFs are not redistributed here. Models: [Qwen2.5-7B-Instruct](https://ollama.com/library/qwen2.5) via Ollama and [BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5).
