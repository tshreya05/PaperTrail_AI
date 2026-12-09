# PaperTrail AI

A research assistant for your own papers that **answers with page-level citations, checks each claim against the passage it cites, and maps how several papers agree or disagree** on a question. It runs entirely on your computer: a local 7B model via Ollama, local embeddings, no cloud API.

![PaperTrail web UI (screenshot with sample data)](docs/design/dashboard.png)
*Web UI, shown with sample data. The Streamlit app in `ui/` is a simpler fallback.*

## What it does

- **Cited answers.** Ask a question about the papers in a workspace; the answer cites the paper and page for every sentence, or the system says the papers don't answer it.
- **Claim checks.** The answer is split into claims, and each claim is checked only against the passage it cites: supported, unsupported, or contradicted. Unconfirmed claims are flagged (or removed, if you choose).
- **Cross-paper evidence map.** For one question, each paper is searched separately and labelled *supporting*, *contradicting*, or *not addressing*, with the quote and page that decided it.

## Results

Official evaluation run [`eval-20261127-090733`](eval/results/eval-20261127-090733/metrics.md): 75 questions over 25 arXiv papers, model `qwen2.5:7b` on CPU, labels frozen before the run (sha256 `82be474f…`). Hand labels were made by the author without seeing the verifier's verdicts.

| What was measured | Result |
|---|---|
| Unanswerable questions correctly refused | **10 / 10** |
| Answers given that were correct (author-labelled) | **30 / 41 (73%)** — 9 partially correct, 2 wrong |
| Correct when all the evidence was retrieved | **17 / 19**, and none refused |
| Answerable questions wrongly refused | 13 / 55 (24%) |
| Evidence passages retrieved (8 passages per question) | 31 / 77 (40%) |
| Unsupported claims: verification off → on (flagged claims removed) | 9/57 (16%) → 5/42 (12%) |
| Supported claims removed by verification | 11 / 48 (23%) |
| Verifier: flags that were right / unsupported claims caught | 4 / 15 · 4 / 9 |
| Evidence-map stances exact (paper × question pairs) | 20 / 33 (61%), 1 pointing the wrong way |
| Median time per answer, with claim checks (CPU) | ~3.5 min |

Every number above is in the run's `metrics.json`. Failures are analysed case by case in [`eval/FAILURES.md`](eval/FAILURES.md).

**What the numbers say**

1. **When it answers, it is usually right, and it doesn't invent answers to unanswerable questions.** Most errors are refusals, not wrong answers.
2. **Retrieval is the bottleneck.** Every false refusal happened when the passage with the answer wasn't among the 8 retrieved; when it was, the model answered correctly 17 times out of 19.
3. **The claim verifier is the weakest part.** It cuts unsupported claims modestly but removes more good claims than bad ones, so the app **flags** unconfirmed claims by default instead of deleting them.
4. **The evidence map is experimental.** It rarely gets a direction backwards, but it often gives a stance to papers that don't really address the question.

### Post-evaluation check (reported separately)

After the official run, a **hybrid retrieval** option (BM25 keyword search fused with the vector search) was added to address the refusals. Its design and parameters were [pre-registered](PLAN.md) before measuring. It is **off by default**.

| | Vector (official) | Hybrid |
|---|---|---|
| Single-paper questions: evidence passages retrieved | 19 / 37 | **27 / 37** |
| Multi-paper questions: evidence passages retrieved | 12 / 40 | 11 / 40 |

On a targeted re-run of the 18 affected questions ([`post-eval-hybrid-targeted-…`](eval/results/post-eval-hybrid-targeted-20261127-160016/metrics.md)), 9 of the 13 false refusals were answered; the correctness of those new answers was not hand-labelled, and a first reading shows some are wrong. These are post-evaluation results on the same question set that revealed the problem, so they are not a replacement for the official numbers.

A second post-evaluation change, **named-paper retrieval** ([pre-registered](PLAN.md) 9 Dec, off by default), detects which papers a question names and searches each one separately. It did **not** meet its success criterion ([`post-eval-named-retrieval-…`](eval/results/post-eval-named-retrieval-20261209-173041/results.json)):

| | Vector | Vector + named | Hybrid | Hybrid + named |
|---|---|---|---|---|
| Multi-paper: evidence passages retrieved | 12 / 40 | 15 / 40 | 11 / 40 | 12 / 40 |
| Multi-paper: questions with all evidence | 0 / 20 | 1 / 20 | 0 / 20 | 0 / 20 |
| Single-paper: evidence passages retrieved | 19 / 37 | 16 / 37 | 27 / 37 | 27 / 37 |

The reason: even when both papers are found, the passage with the answer is in its own paper's top 4 for only 19 of the 40 passages, because one combined question is a poor search query for each paper's half of it. A follow-up that had the model write one search query per paper also missed its criterion (multi-paper evidence 14/40, all evidence 2/20, single-paper 17/37; [`post-eval-subq-retrieval-…`](eval/results/post-eval-subq-retrieval-20261209-175001/results.json)): on their own, the model's queries ranked the answer passages lower than the original question did. A combined design (each named paper searched with both queries, keyword plus vector search, 12 passages instead of 8) came closest: multi-paper evidence 19/40 and all evidence 4/20, with single-paper evidence 21/37 ([`post-eval-fusion-retrieval-…`](eval/results/post-eval-fusion-retrieval-20261209-175918/results.json)). It still missed its pre-registered target (≥ 20/40) by one passage, and it was the third design tried on these 20 questions, so it stays off by default until it is tested on new author-written questions.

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

Design choices worth knowing:

- **Quote, then cite.** For each sentence the model first copies a short exact phrase from a source, then writes the sentence, then names the source. Code locates the quote and repairs the citation if the model named the wrong source.
- **Refusal is a feature.** A question whose best-matching passage scores below a calibrated threshold is refused without calling the model; the model can also decline when the passages don't contain the answer.
- **Code enforces what a small model forgets.** Claims without a citation are unsupported; a "supported" claim with a number missing from its passage is downgraded; stances are mapped from yes/no/unclear answers in code.
- **Everything is logged.** Every question, retrieved passage, answer, claim label, and the full settings are stored, so any result can be traced.

## Evaluation method

- **Set:** 75 questions (35 single-paper, 20 multi-paper, 10 contradiction, 10 unanswerable) over 25 arXiv papers on attention and its alternatives ([`eval/PAPERS.md`](eval/PAPERS.md)). Each answerable question has an evidence phrase copied from the paper. The set was **AI-drafted and AI-checked** (see below); answers and claims were **hand-labelled by the author**.
- **Frozen before running:** `eval/validate_questions.py --freeze` fingerprints the sheet; the runner refuses to start if the labels changed.
- **Both verification arms from one run:** the draft answer is "verification off", the answer with unconfirmed claims removed is "verification on".
- **Non-circular claim metric:** the verifier never grades itself. The author labelled every drafted claim in a sheet that hid the verifier's verdict.
- **No tuning on the test set:** failures found on the evaluation set were not fixed before reporting; later changes are scored as separate `post-eval-*` runs.

## Limitations

- **Small, AI-made evaluation set.** 75 questions, drafted and checked by an AI from the paper text (not independently reviewed), and labelled by one person. The questions often reuse the papers' exact wording, which favours keyword matching ([F16](eval/FAILURES.md)).
- **Few genuine contradictions.** Only 5 of the 10 contradiction questions have papers that truly disagree.
- **Slow on CPU.** About 3–5 minutes per verified answer and ~2 minutes per paper for the evidence map with `qwen2.5:7b` on a laptop CPU.
- **Retrieval misses.** 13 of 55 answerable questions were refused because the answer passage wasn't retrieved; multi-paper questions suffer most.
- **Verifier quality.** Low precision (4/15) and recall (4/9) on a small sample; its written reasons are often unreliable, so the UI shows the cited passage as the evidence.
- **Evidence map over-commits** and a citation rule wrongly discounts benchmark papers' own measurements ([F7](eval/FAILURES.md), [F14](eval/FAILURES.md)).
- Text-based PDFs only (no OCR); single local user, no accounts.

## Quick start (Windows, PowerShell)

Requirements: Python 3.11+ (developed on 3.14), Node.js 18+, and [Ollama](https://ollama.com).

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

The start script checks that Ollama is running, builds the web UI on first run, starts the API, and opens **http://localhost:8000**. Create a workspace, upload text-based PDFs, and ask a question. The first upload also downloads the embedding model (~130 MB).

Optional settings go in `.env` (see `.env.example`), e.g. `PAPERTRAIL_RETRIEVAL_MODE=hybrid`.

### Development

```powershell
.\.venv\Scripts\python -m pytest -q
```

```powershell
cd web; npm install; npm run dev
```

The Vite dev server runs on http://localhost:5173 against the API on port 8000. The Streamlit fallback: `streamlit run ui\app.py`.

### Reproduce the evaluation

```powershell
.\.venv\Scripts\python eval\download_papers.py
```

```powershell
.\.venv\Scripts\python eval\run_eval.py
```

```powershell
.\.venv\Scripts\python eval\metrics.py eval\results\<run-folder>
```

A full run takes about 4–5 hours on a laptop CPU and can be resumed with `--resume <run-folder>`. The official run's exact provenance is in its [`PROVENANCE.md`](eval/results/eval-20261127-090733/PROVENANCE.md).

## Project layout

```
papertrail/   ingest (parsing, chunking) · retrieval (embeddings, Qdrant, BM25) · answer · verify · evidence · api
web/          React + TypeScript + Tailwind UI (served by the API at /)
ui/           Streamlit fallback UI
eval/         questions.csv (frozen) · run_eval.py · metrics.py · FAILURES.md · results/
tests/        pytest suite (102 tests); web/src has the frontend tests
PLAN.md       plan, decisions, and day-by-day log, including pre-registrations
```

## Future work

Better retrieval for multi-paper questions (per-paper search and per-paper sub-questions were tried and were not enough, see above), a person-written paraphrased question set to compare retrieval fairly, a stronger verifier (checking one claim per call), and fixing the citation rule (F7). Out of scope for this project: see [`FUTURE.md`](FUTURE.md).

## Acknowledgements

The evaluation papers are public arXiv preprints by their respective authors (list in [`eval/PAPERS.md`](eval/PAPERS.md)); their PDFs are not redistributed here. Models: [Qwen2.5-7B-Instruct](https://ollama.com/library/qwen2.5) via Ollama and [BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5).
