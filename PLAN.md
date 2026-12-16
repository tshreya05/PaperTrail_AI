# PaperTrail AI — Project Plan

Research assistant for uploaded papers: cited Q&A, claim-level verification, and a cross-paper evidence map.

- **Duration:** 4 weeks, 2–3 h/day (~50 hours total)
- **Start:** Thu 26 Nov 2026 · **Target finish:** Wed 23 Dec 2026
- **Rule:** new features go in only through a checkpoint decision. Everything else goes to `FUTURE.md`.

---

## 1. Decisions (settled 26 Nov 2026)

| # | Decision | Choice |
|---|----------|--------|
| D1 | Cross-paper evidence map | **Keep** (may narrow at Checkpoint 3) |
| D2 | LLM provider | **Local via Ollama** — `qwen2.5:7b` (default), `llama3.2:3b` for fast development; behind `papertrail/llm.py`, model set in `.env`. No paid API (changed 26 Nov). |
| D3 | Embedding model | **`BAAI/bge-small-en-v1.5`** (local, sentence-transformers), fixed for all eval runs |
| D4 | Vector store | **Qdrant, embedded mode** (`QdrantClient(path=...)`) — runs inside the Python process, persists to `data/qdrant/`. No Docker, no server, no API key (Docker would not run, changed 26 Nov). Switching to a Qdrant server later is one setting. |
| D5 | Frontend | **Streamlit** |
| D6 | Daily availability | 2–3 h/day (planned) |

---

## 2. Repository layout

```
papertrail/
  api/            FastAPI app and routes
  ingest/         PDF parsing (PyMuPDF), chunking, embedding
  retrieval/      vector search, per-paper retrieval
  answer/         grounded answering with chunk-ID citations, refusal
  verify/         claim splitting and claim verification
  evidence/       per-paper stance labelling, evidence table
  llm.py          thin provider wrapper (model, temperature, caching)
  db.py           SQLite: workspaces, documents, chunks, runs
  config.py       settings (models, top-k, thresholds) — stored with every run
eval/
  papers/         evaluation PDFs (not committed if licensing is unclear)
  questions.jsonl expected answers, expected citations, expected stances
  run_eval.py     runs the system, writes results/<run_id>/
  metrics.py      citation accuracy, retrieval recall, unsupported rate, stance accuracy
  results/        one folder per run: config.json, outputs.jsonl, metrics.json
  FAILURES.md     failure cases with explanation
ui/               Streamlit app
tests/
README.md  PLAN.md  FUTURE.md  pyproject.toml  .env.example
```

---

## 3. Data model (SQLite)

- `workspaces(id, name, created_at)`
- `documents(id, workspace_id, filename, title, n_pages, sha256, created_at)`
- `chunks(id, document_id, page, section, text, token_count)`
- `runs(id, workspace_id, question, mode, config_json, retrieved_json, answer_json, claims_json, evidence_json, latency_ms, created_at)`

Every answer, claim label, and stance is traceable to a `runs` row.

---

## 4. Week-by-week plan

### Week 1 — Grounded Q&A (26 Nov – 2 Dec)

| Day | Task | Done when |
|-----|------|-----------|
| 1 ✅ | Repo, venv, `pyproject.toml`, FastAPI skeleton, `/health`, `.env.example` | `uvicorn` serves `/health` |
| 2 ✅ | PDF parsing per page with PyMuPDF; heading detection (font-size heuristic); chunking (~400 tokens, overlap 50) with page + section metadata | Test PDF yields chunks with correct page numbers — *done 26 Nov: "Attention Is All You Need" → 37 chunks, all sections on correct pages, References skipped* |
| 3 ✅ | SQLite schema; upload endpoint `POST /workspaces/{id}/documents`; dedupe by sha256 | Upload stores doc + chunks — *done 26 Nov: upload, list, chunks, delete routes; duplicate → 200; non-PDF and scanned PDF → 422* |
| 4 ✅ | Embeddings + vector store; `retrieve(question, workspace, k)`; cache embeddings | Top-k chunks look relevant on 5 manual questions — *done 26 Nov: 5/5 expected passages at rank 1 on the Transformer paper; ~20 ms per search; off-topic top scores 0.41–0.53 vs on-topic 0.72–0.80* |
| 5 ✅ | Answer generation: LLM answers only from retrieved chunks, cites `[chunk_id]`, mapped to page numbers; JSON output | `POST /ask` returns answer + citations — *done 26 Nov, on the Transformer paper with qwen2.5:7b: answers correct 5/5, citations correct 4/5 (F1 in `eval/FAILURES.md`), refusals correct 2/2; 103–199 s per answer on CPU. Threshold refusal and run logging also built (pulled forward from Day 6)* |
| 6 ✅ | Refusal: relevance threshold on retrieval scores + model "not found" path; run logging | Off-topic question returns a clear refusal — *done 26 Nov: threshold calibrated to 0.61 with `eval/calibrate_threshold.py` on 40 labels written before scoring (`eval/results/calibration-20261126-120453`): refuses 10/10 off-topic, 0/20 answerable, 1/10 near-topic. Near-topic overlaps answerable (0.575–0.746 vs 0.662–0.867), so the LLM check handles those. Recalibrate on the full set in Week 3* |
| 7 ✅ | Buffer / tests / clean-up | — *done 26 Nov: fixed F1 with prompt v2 (quote-then-cite + third person). On 8 labelled questions: evidence-bearing citations 6/8 → 8/8, first-person answers 2/8 → 0/8 (`eval/results/citation-fix-20261126-123446`). Code-side citation repair added but never triggered (0/11 sentences); quotes paraphrased in 3/11 (F2)* |

**Checkpoint 1:** Ask a question about one paper → correct, cited answer with the right page? If not, fix ingestion and chunking before Week 2.

> **Checkpoint 1 result (26 Nov): PASS.** Over HTTP, "What dropout rate was used for the base model?" → "P_drop = 0.1", cited p8 §5.4 (185 s); off-topic question refused instantly. Across Days 5–6: answers correct 6/6, citations correct 5/6, refusals correct 3/3. Open issues for Day 7: citation mislabelling (F1); answers sometimes copy the paper's first person ("we use").

### Week 2 — Verification and evidence map (3 – 9 Dec)

| Day | Task | Done when |
|-----|------|-----------|
| 8 ✅ | Claim splitter: answer → list of atomic claims, each keeping its citation | Claims round-trip on 10 sample answers — *done 26 Nov: 12 distinct logged answers, all round-trip (citations inherited exactly, no numbers dropped). LLM called only for compound or pronoun-led sentences (3 of 12 answers, ~25 s each); compound "base … while big …" split correctly. Limitation: a vestigial "These …" with nothing to refer to is left as is* |
| 9 ✅ | Claim verifier: claim + cited passage → `supported / unsupported / contradicted` + short rationale | Labels returned in `/ask` response — *done 26 Nov: `/ask` returns `claims` (with label, reason) and a `verification` summary; `verify: false` turns it off. On 12 pre-labelled claims (true, wrong-number, wrong-citation): exact labels 11/12, supported-vs-not 12/12, false "supported" 0 (`eval/results/verifier-check-20261126-125403`). One LLM call per answer, 49–85 s. Reasons often irrelevant (F3). Planted errors are easy single-number swaps: the eval set must include subtler ones* |
| 10 ✅ | Verification mode toggle (`verify=true/false`) for the eval comparison; unsupported claims flagged or removed | Both modes work — *done 26 Nov: every verified answer carries `answer` (draft), `answer_flagged`, `answer_verified`; `policy` picks `final_answer` (default flag). Real run: the Day 5 miscited answer (F1, prompt v1) is labelled unsupported → flagged, and verified-only refuses; correct answers pass unchanged; full pipeline on a new question 146 s. Non-circular eval method for the on/off comparison written into §5* |
| 11 ✅ | Per-paper retrieval for cross-paper questions | Each paper returns its own top-k — *done 26 Nov: `POST /workspaces/{id}/search-per-paper`, question embedded once. 3 papers added (1804.09849, 1901.10430, 1905.10650). They exposed and fixed 3 parser bugs: two-column text interleaved (now column-aware), non-bold ALL-CAPS headings missed (ICLR), wrapped titles cut. Check (`eval/results/per-paper-20261126-130907`): top chunk in expected section 3/8 strict (F5); threshold cannot flag "not addressing" within one field, 4/4 above it (F4) — stance labeller must decide. Use k = 4 per paper* |
| 12 ✅ | Stance labeller: per paper → `supporting / contradicting / not addressing` + passage + reason; conservative (default to "not addressing" when unsure) | `POST /evidence-map` returns the table — *done 26 Nov: works end to end, ~6 min per 4-paper map on CPU. Accuracy is weak: 6/12 exact, 7/12 with pre-registered alternatives, 1 wrong direction (`eval/results/stance-check-20261126-133101`). Main failure: negatively framed questions and citing-other-work (F6). Fix candidates for Checkpoint 2 listed in F6. **Stance prompt v2** (yes/no/unclear mapped in code, own-findings rule, abstract included) + quote matcher fix: exact 10/20 → 15/20, held-out 4/8 → 7/8, wrong direction 3 → 0 (F6 follow-up)* |
| 13 ✅ | Start eval set: pick papers, write first 25 questions with labels **before** running the system | 25 labelled questions in `questions.jsonl` — *done 26 Nov: 25 papers chosen and downloaded (`eval/PAPERS.md`); sheet `eval/questions.csv` (not jsonl, so it opens in Excel), guide `eval/LABELLING.md`, validator with freeze lock `eval/validate_questions.py`. **All 75 questions (Q001–Q075) AI-drafted, awaiting author review**: 35 single, 20 multi, 10 contradiction, 10 unanswerable; all 25 papers used; 0 validation errors. Only 5 of 10 contradiction questions have a genuine supporting-vs-contradicting split (Q020, Q022, Q062, Q063, Q064); the other 5 test that the system does not invent disagreement. RNMT+ is used once, because its main topic (RNN vs Transformer) was used for tuning. Tuning questions excluded. Parser fixes found on the way: ligatures (NFKC), bold table rows taken as headings* |
| 14 ✅ | Buffer | — *used for stance prompt v2 (Checkpoint 2) and drafting all 75 questions (pulled forward from Day 15)* |

**Checkpoint 2:** Run on 3 papers you already know. Do claim labels and stances match your judgement? Tune prompts and thresholds; record changes in the changelog.

> **Checkpoint 2 result (26 Nov): PASS with caveats.** Checked on 4 papers with labels written before each run (`eval/FAILURES.md` F3, F6):
> - Claim verification: 12 planted claims, supported-vs-not 12/12, no false "supported"; reasons often irrelevant (F3).
> - Stances: v1 10/20 exact → **v2 15/20**, held-out 4/8 → **7/8**, wrong direction 3 → 0. Changes made: stance prompt v2, own-findings rule, abstract always shown, looser quote matcher.
> - Open: false disagreements (2/20), small sample, one labeller (the AI, checked by eye). Real measurement comes from the frozen 75-question set in Week 3.

### Week 3 — Evaluation (10 – 16 Dec)

| Day | Task | Done when |
|-----|------|-----------|
| 15 ⏳ | Finish eval set: ~25 papers, ~75 questions (single-paper, multi-paper, unanswerable, contradiction) | Labels frozen and committed — *75 drafted (Day 13); review delegated to the AI: second-pass check of all 75 rows, 6 fixes, 6 judgement rows decided; 0 validation errors. **Ready to freeze** (author may spot-check 10 rows first, see `eval/LABELLING.md`)* |
| 16 ✅ | `run_eval.py`: runs all questions, stores config + outputs per run | One full run stored — *built 26 Nov: lock-checked, resumable, one run gives both verification arms, persistent work folder. Smoke run on 3 questions (`eval/results/smoke-20261126-161727`, unfrozen): 9.8 min; found F7* |
| 17 ✅ | `metrics.py`: citation accuracy, retrieval recall@k, unsupported-claim rate, stance accuracy, refusal accuracy | `metrics.json` produced — *built 26 Nov: automatic metrics + blind hand-label sheets (`--export-labels`) for unsupported-claim rate, verifier precision/recall, answer correctness* |
> **Official run (27 Nov): `eval/results/eval-20261127-090733`** — 75/75 questions, 256 min, reportable, labels sha256 `82be474ff1ed`, `git_commit: no-commit` (no commits existed then). **Nearest commit `98922f2`**; changes after the run are listed in the run's `PROVENANCE.md` (none alter vector-mode answering).
> Automatic metrics (`metrics.md`): unanswerable refused 10/10 · answerable wrongly refused 13/55 · evidence phrases retrieved 31/77 · answers citing evidence (proxy) 20/42 · stance pairs exact 20/33, wrong direction 1/33, false disagreement 4/33.
> First reading: (1) every false refusal had missing evidence in the retrieved passages — refusals are a retrieval problem, not the model refusing good evidence; right paper retrieved 94% (single) / 75% (multi), but often not the right passage; (2) the evidence-phrase proxy undercounts correct answers (facts stated in several places), so citation accuracy needs the hand labels; (3) stances over-commit: 9 of 13 errors give a stance to papers expected "not addressing"; F7 fired twice, both wrongly.
> **Hand labels (author, blind, 27 Nov):** 57 claims; 54 of 55 answers (Q019 blank).
> - Answers: correct 30/54, partial 9/54, wrong 15/54 — of which 13 are false refusals. **When it answers: 30/41 correct, 9 partial, 2 wrong.**
> - Unsupported-claim rate: **verification off 9/57 (16%) → on 5/42 (12%)**; cost: 11/48 supported claims removed; verifier precision 4/15, recall 4/9. Small sample (9 unsupported claims), one labeller.

| 18 ✅ | Controlled comparison: verification on vs off, same config otherwise | Two runs, side-by-side table — *both arms from the one official run (draft = off, verified-only = on): unsupported 16% → 12%, at the cost of removing 23% of supported claims* |
| 19 ✅ | Failure analysis → `eval/FAILURES.md` (categorise: retrieval miss, bad citation, setup-difference confused with contradiction, parsing) | ≥10 failures explained — *F8–F15 + F7 confirmed, with a category table and question ids* |
| 20 | Fix the top 1–2 failure causes only if cheap; re-run | Final eval run ID recorded |

> **Day 20 pre-registration — retrieval fix (written 27 Nov 15:51, before any measurement):**
> - **Why:** F8 (13 false refusals, all with evidence not retrieved) and F9 (multi-paper questions: 75% paper coverage).
> - **Design (fixed in advance, no parameter search):** hybrid retrieval for `/ask` = BM25 keyword search over each chunk's paper title + section heading + text (lower-cased alphanumeric tokens, small English stop-word list, k1 = 1.5, b = 0.75) **plus** the existing bge vector search; top 30 from each, merged with reciprocal rank fusion (k = 60); final 8 passages with **at most 5 from any one paper**. The refusal threshold still uses the best *vector* score (calibration unchanged). The evidence map's per-paper retrieval is unchanged.
> - **Evaluation:** (1) retrieval-only comparison on the frozen 75 questions (evidence phrases retrieved, right-paper coverage), vector vs hybrid; (2) a full run named `post-eval-hybrid-*`, scored with the same metrics. Reported **separately** from the official run and labelled as a post-evaluation change motivated by failures on the same set.
> **Day 20 result, retrieval only (`eval/results/post-eval-retrieval-20261127-155425`, no model calls; vector reproduces the official 31/77 exactly):**
> - Single-paper questions: evidence phrases retrieved **19/37 → 27/37**, all evidence **19/35 → 25/35**, right paper **94% → 100%**.
> - Multi-paper questions: **no gain** (12/40 → 11/40; all evidence 0/20 → 0/20; paper coverage 75% → 82.5%). Needs per-named-paper retrieval — a separate change, not pre-registered, left for later.
> - The 13 official false refusals: all evidence now retrieved for 3/13 (was 0/13).
> - **Targeted post-evaluation run (`eval/results/post-eval-hybrid-targeted-20261127-160016`, hybrid, 18 questions = the 13 official false refusals + the questions whose evidence changed; 64 min):** 9 refusals became answers (Q002, Q003, Q010, Q028, Q032, Q033, Q049, Q052, Q060); 1 answer became a refusal (Q019); 4 multi-paper questions still refused (Q016, Q017, Q047, Q051). Some new answers look wrong on a first read (e.g. Q003, Q052): hybrid trades refusals for some wrong answers. **Correctness waits on the author's blind labels** (`label_answers.csv` 18 rows, `label_claims.csv` 21 claims in that folder).
> - Not a headline number: a targeted check on the affected questions only; a full post-evaluation run is optional.
> - **Diagnostic, not pre-registered — keyword-only retrieval (27 Nov):** on the 55 answerable eval questions, BM25 alone finds the most evidence (single 32/37, multi 14/40, vs hybrid 27/37 and 11/40, vector 19/37 and 12/40). On the 8 development questions (more natural wording) the order flips: vector 6/8, hybrid 6/8, keyword-only 5/8. **Likely cause: the eval questions were AI-drafted from the papers and reuse their exact terms, which favours keyword search** — a bias of the evaluation set worth stating in the README. Decision: keep hybrid as the robust choice; don't switch to keyword-only on evidence from the test set. A fair comparison needs paraphrased questions written by a person.
> **Pre-registration — named-paper retrieval (written 9 Dec 17:26, before the detector was written or any measurement):**
> - **Why:** F9. Multi-paper questions: all evidence retrieved for 0/20 under vector and hybrid; the 4 questions still refused after hybrid (Q016, Q017, Q047, Q051) are all multi-paper.
> - **Caveat stated up front:** the detection rules below were designed after the 20 multi-paper questions had been read (they are in the same frozen set), so like hybrid this is a post-evaluation change and is reported separately, never mixed into the official numbers.
> - **Detection (fixed in advance, from the papers' own text only; no per-question tuning or paper-name list):** a paper counts as *named* by a question if any of these hold:
>   1. *Short title:* the part of its title before a colon (or the whole title if it has no colon and is ≤ 6 words) appears in the question, case-insensitive, as whole words.
>   2. *Author:* the question has "`<Surname>` et al." and that surname appears in the front matter (first chunk, before "Abstract") of exactly one paper.
>   3. *Coined name:* a name-like term in the question (a word, or hyphenated compound, that has an upper-case letter or a digit and is not the first word of a sentence or a stop word — *amended 17:35, still before any code or measurement: originally only inner capitals/digits/all-caps, which would miss plain capitalised names like "Performer"*) occurs, as a whole word with an optional plural "s", **≥ 5 times** in one paper and **≥ 2×** as often as in any other paper. A hyphenated compound with no such paper falls back to its parts.
> - **Retrieval:** if **2–4** papers are named, search each named paper separately with the active mode (vector, or hybrid restricted to that paper), take `top_k // n` passages from each (the remainder to the papers with the best top score), and merge best-first by cosine; still 8 passages in total. Otherwise retrieval is unchanged. The refusal threshold still uses the best cosine score. Setting `named_paper_retrieval`, **off by default**.
> - **Evaluation:** (1) retrieval only, no model calls, on the 55 answerable frozen questions: vector vs vector+named and hybrid vs hybrid+named — evidence phrases retrieved, questions with all evidence, paper coverage, reported for multi and single separately; plus how many questions the detector fires on, and whether it names exactly the expected papers. (2) A targeted run `post-eval-named-*` of the 20 multi-paper questions with **vector + named** (one change from the official configuration), compared with the official run on the same 20: refusals and evidence retrieved; answer correctness needs the author's blind labels.
> - **Success criterion:** multi-paper all-evidence rises above 0/20 and single-paper evidence does not fall (vector 19/37). If single-paper evidence falls, report it as a cost.
>
> **Result, retrieval only (`eval/results/post-eval-named-retrieval-20261209-173041`, no model calls; the vector and hybrid arms reproduce 31/77 and 38/77 exactly): criterion not met.**
> - Multi-paper, vector → vector+named: evidence phrases **12/40 → 15/40**, all evidence **0/20 → 1/20**, paper coverage 75% → 80%. Hybrid → hybrid+named: 11/40 → 12/40, all evidence 0/20 → 0/20.
> - Single-paper, vector → vector+named: **19/37 → 16/37 (a cost)**; the detector fired on 10 of 35 single-paper questions, wrongly adding a second paper. Hybrid single-paper unchanged (27/37).
> - The 4 questions still refused after hybrid (Q016, Q017, Q047, Q051): evidence unchanged under either named arm.
> - Detector: fires on 14/20 multi-paper questions; names exactly the expected papers on 11/20. Misses "the original/base Transformer" (5 questions: no name-like term), "Sparse Transformers" and "ConvS2S" (names the paper itself does not use). False names: the plural "Transformers" points at gMLP (6 questions), a cited surname ("Bahdanau", 20× in Luong et al.) and a number ("15").
> - **Diagnostic, not pre-registered — why so little gain:** rank of each multi-paper evidence passage *within its own paper* for the question as asked (vector): only **19/40 are in that paper's top 4**, and both are in the top 4 for only 4/20 questions (Q018, Q048, Q049, Q058). So even perfect detection with 4 slots per paper caps all-evidence at 4/20. Half the passages rank 7th–43rd in their own paper: **the combined question is a poor query for each paper's half of it.** Crowding out (F9) is real but secondary.
> - **Step 2 (targeted run of the 20 multi-paper questions) not done:** the retrieval stage already fails the criterion. The three multi-paper questions whose evidence rose (Q049, Q052, Q060) were official false refusals that the hybrid targeted run already turned into answers, so at best the run would show vector+named matching hybrid on them. Recorded here as a deviation from the pre-registration.
> - **Decision:** `named_paper_retrieval` stays in the code, **off by default**, not recommended. No detector fixes made now: they would be tuned on the test set. The likely next fix is **per-paper sub-questions** (split "How do A and B each …?" into one query per paper), which needs its own pre-registration and ideally questions not in this set.

> **Pre-registration — per-paper sub-questions (written 9 Dec 17:41, before any code or measurement):**
> - **Why:** the named-paper diagnostic above: for the question as asked, only 19/40 multi-paper evidence passages rank in their own paper's top 4. A two-part question ("How do A and B each …?") is a poor query for either half.
> - **Caveat stated up front:** same frozen question set, already read; a post-evaluation change, reported separately. The paper detector is used **unchanged** (no fixes to its known errors), so detection is not tuned on the test set.
> - **Design (fixed in advance):** when the detector names 2–4 papers, one LLM call (`qwen2.5:7b`, temperature 0, seed 0, JSON-constrained, cached) writes one search query per named paper. The model sees the question and the papers' titles labelled P1…Pn; the output schema is an object with one required string per label. Prompt, verbatim:
>   - *System:* "You turn a question about several research papers into one search query per paper. For each paper, write a short standalone search query (at most 20 words) that asks only for the part of the question that this paper should answer. Keep the method and dataset names used in the question. Do not answer the question."
>   - *User:* "Question: `<question>`\n\nPapers:\nP1: `<title>`\nP2: `<title>`…"
> - Each named paper is then searched with **its own query** (vector), `top_k // n` passages each (remainder to the best top scores), merged best-first. A passage's `score` is its cosine to the query that found it; the refusal threshold is unchanged. If the call fails or a query is empty, that paper is searched with the original question. Setting `subquestion_retrieval`, **off by default**.
> - **Arms (retrieval only, vector, 55 answerable questions):** (A) vector; (B) vector + named (above); (C) **vector + named + sub-questions — the primary arm**; (D) sub-questions with the *expected* papers from the label sheet instead of the detector, multi-paper questions only — a diagnostic ceiling, not a deployable system.
> - **Metrics:** evidence phrases retrieved, questions with all evidence, paper coverage (multi and single separately); within-paper top-4 rank of each multi-paper evidence passage for arm D's queries vs the question as asked (19/40); LLM time per decomposition.
> - **Success criterion (arm C):** multi-paper evidence **≥ 20/40** and all evidence **≥ 4/20**, and single-paper evidence **not below 19/37**. If D meets it and C does not, detection is the limit.
> - **Step 2, only if C meets the criterion:** a targeted answer run `post-eval-subq-*` of the 20 multi-paper questions with arm C's settings, compared with the official run on the same 20 (refusals, evidence; correctness needs the author's blind labels).
>
> **Result, retrieval only (`eval/results/post-eval-subq-retrieval-20261209-175001`; arm A reproduces 31/77): criterion not met.**
> - Multi-paper evidence: A 12/40 · B 15/40 · **C 14/40** · D 14/40. All evidence: 0/20 · 1/20 · **2/20** · 4/20.
> - Single-paper evidence: A 19/37 · B 16/37 · **C 17/37 (a cost)**.
> - Within-paper top 4 (multi-paper evidence passages): **question as asked 19/40, sub-query 14/40.** On their own, the model's sub-queries rank the evidence *worse* than the whole question; both passages are in the top 4 for 4/20 questions either way. Even with the right papers (D), sub-questions reach only 4/20.
> - Decomposition: one LLM call of ~9–25 s on CPU (median ~12 s) per question that names papers.
> - Step 2 not run (criterion not met). `subquestion_retrieval` stays off by default. The mixed per-question effect motivated the combined design pre-registered next.

> **Pre-registration — combined multi-paper retrieval (written 9 Dec 17:50, before any code or measurement of this design):**
> - **Why:** sub-questions alone helped some multi-paper questions and hurt others. A paper's sub-query can drop wording that made the whole question match (the per-question lines of the sub-question run had been seen when this was written; its totals had not).
> - **Caveat stated up front:** this is the **third design tried on the same 20 multi-paper questions**, chosen after seeing earlier results on them. Gains on the frozen set are therefore weak evidence. The **held-out test below is the one that counts** for any claim in the README.
> - **Design (fixed in advance; detector and sub-question prompt unchanged):** when the detector names 2–4 papers:
>   1. *Both queries:* each named paper is searched with its sub-query **and** the original question.
>   2. *Keyword search too:* for each of the two queries, vector search **and** BM25 restricted to that paper (top 30 each, the BM25 parameters fixed on Day 20). The four rankings are merged with reciprocal rank fusion (k = 60).
>   3. *More passages:* **12** passages in total for these questions (`split_k(12, n)`: 6 each for 2 papers), remainder to the papers with the best top cosine. Other questions keep 8.
> - Each passage's `score` is its cosine to the **original question**, so the refusal threshold keeps its calibrated meaning. Passages are ordered best-first by that score. If the sub-query call fails, only the original question's two rankings are used. Settings `multi_paper_fusion` (off by default) and `multi_paper_top_k = 12`.
> - **Arms (retrieval only, frozen set, 55 answerable questions):** (A) vector, as officially run; (C) vector + named + sub-questions (previous); **(E) the combined design — primary**. Diagnostics only, to show which part matters: E without BM25; E with 8 passages instead of 12.
> - **Checks:** the longest 12-passage prompt must fit `llm_num_ctx` (8192); report it.
> - **Success criterion on the frozen set (arm E):** multi-paper evidence **≥ 20/40** and all evidence **≥ 4/20**; single-paper evidence **not below 19/37**.
> - **Held-out test (primary for any claim):** at least 10 new multi-paper questions written by the author, each naming 2 papers from the 25, with an evidence phrase per paper copied from the paper, written **without running the system on them** and frozen (sha256 recorded) before the comparison. Arms A vs E. Criterion: E retrieves more evidence phrases **and** more questions with all evidence than A. Nothing is changed between the frozen-set and held-out runs.
> - **Step 2, only if both criteria are met:** a targeted answer run `post-eval-fusion-*` of the 20 frozen multi-paper questions plus the held-out ones, comparing refusals, evidence and time per answer (12 passages make prompts longer) with vector; correctness needs the author's blind labels.
>
> **Result on the frozen set, retrieval only (`eval/results/post-eval-fusion-retrieval-20261209-175918`; arm A reproduces 31/77): criterion narrowly not met.**
> - Multi-paper evidence: A 12/40 · C 14/40 · **E 19/40** (criterion ≥ 20: **missed by one**). All evidence: 0/20 · 2/20 · **4/20** (met).
> - Single-paper evidence: A 19/37 · **E 21/37** (met; no cost this time: when the detector wrongly adds a paper, the extra passages still include the right ones).
> - Diagnostics: E without BM25 16/40 multi (2/20 all evidence); E with 8 passages 16/40 (2/20). Keyword search and the extra passages each contribute about 3 passages. Part of E's gain is simply 50% more passages than A.
> - Longest 12-passage prompt ≈ 4,300 tokens (Q035), within the 7,168 budget (8,192 context − 1,024 output).
> - Not compared, not pre-registered: hybrid alone gets single-paper 27/37, more than E's 21/37, because E changes only the questions the detector fires on and leaves the rest on vector search.
> - **Decision:** reported as a failure on the frozen set. No parameter changed. `multi_paper_fusion` stays **off by default**. The held-out test still runs as pre-registered once the author has written and frozen the questions (`python eval/experiments/fusion_compare.py --heldout <file>`); step 2 (answer run) is not unlocked.

> **Pre-registration — v2 configuration and a fresh-question evaluation (written 10 Dec 11:08, before any code for it and before the new questions exist):**
> - **Why:** the official run's failures. Retrieval misses (F8: 13 false refusals; F9: multi-paper), within-paper ranking (multi-paper diagnostics: answer passage often ranked 7th–40th), and incomplete answers (F10: 9 of 41 answers partial, mostly missing figures).
> - **The v2 configuration (fixed now; everything else as in the official run: `qwen2.5:7b`, bge-small embeddings, 400-token chunks, threshold 0.61, verification on, policy flag):**
>   1. **Hybrid retrieval on** (`retrieval_mode = "hybrid"`, Day 20 parameters unchanged).
>   2. **Reranker:** `BAAI/bge-reranker-base` (cross-encoder, via `sentence-transformers`, CPU, max length 512). The top 30 hybrid candidates by RRF are scored on (question, section heading + passage text) and re-sorted by reranker score; then the per-paper cap (5) applies and the top 8 are kept. The refusal threshold still uses the best *vector cosine* among the kept passages (calibration unchanged). Setting `reranker_model` (empty = off).
>   3. **Answer prompt v3** (`answer_prompt_version = 3`): v2 with one rule replaced. *"Write 1 to 5 short sentences. Each sentence makes one point."* becomes, verbatim: *"Write 1 to 6 short sentences. Each sentence makes one point. Answer every part of the question, and include the numbers (sizes, scores, counts) the sources give for it."* No other change.
>   4. **Multi-paper fusion only if it passes its own held-out test** (pre-registered 9 Dec 17:50), decided before the v2 runs. If included, the reranker re-sorts each named paper's fused candidates (top 30 per paper) and each paper keeps its `split_k(12, n)` share by reranker score.
>   - Not in v2: verifier changes, the F7 citation rule, a larger model. Those come later, separately.
> - **Development rules:** implementation is checked only on the old 75 questions and the 8 development questions (smoke tests, not reported as results). Nothing is tuned after the new questions exist.
> - **New question set (`eval/questions_v2.csv`, written by the author):** about 35–40 questions over the same 25 papers: ~20 single-paper, **10 multi-paper** (these are also the fusion held-out set), ~5–10 unanswerable. Same columns and evidence-phrase rule as v1. Written **without running the system on them**, checked by `validate_questions.py`, frozen (sha256 recorded here) before any run.
> - **Runs:** two full runs on the new set, same papers, model and cache folder: **`v1-on-v2set`** (the official configuration exactly) and **`v2-on-v2set`** (the v2 configuration). The comparison is paired per question.
> - **Blind labels:** one answer sheet and one claim sheet covering both runs, rows shuffled, run hidden; the author labels correct / partial / wrong (refusal of an answerable question = wrong) and claims supported / not, as in v1.
> - **Primary outcome:** correct answers on answerable questions, v1 config vs v2 config.
> - **Success criterion (all three):** (a) v2 has **more correct answers** than v1; (b) v2 has **at most 2 more wrong answers that are not refusals** than v1 (hybrid was seen to trade refusals for wrong answers); (c) v2 answers **no more unanswerable questions** than v1.
> - **Also reported:** per-question better/same/worse table (with ~30 answerable questions, a difference of 1–2 is noise, and the write-up will say so); partial answers; false refusals; evidence phrases retrieved; unsupported-claim rate; median time per answer (the reranker and longer answers add time).
> - **What may be claimed:** only the v1-vs-v2 numbers on the new set. The official v1 numbers on the 75-question set stay as they are and are never replaced or mixed.
>
> **v2 build (10 Dec):** done as pre-registered. Reranker in `papertrail/retrieval/rerank.py` (hybrid and fused retrieval); prompt v3 in `answer/generate.py`; settings files `eval/configs/v1.env` (official configuration, explicit) and `eval/configs/v2.env`; `run_eval.py --sheet --config`; blind paired labels `eval/blind_pair.py`; template `eval/questions_v2.csv`. Smoke test only (unfrozen, not a result): `eval/results/smoke-v2-20261210-111455`, 2 old questions, ran with the v2 settings; the reranker adds ~13 s per question on CPU. **Next:** the author writes and freezes `eval/questions_v2.csv`; then the fusion held-out test; then the two runs.
>
> **New question set frozen (10 Dec 12:12):** `eval/questions_v2.csv`, 37 questions (20 single, 10 multi, 7 unanswerable), sha256 `97c3d32d9cda05e1bbe1777660de20df973d2321bbd59b3fc36f3d61d2395ec7`. Questions and expected answers by the author. 29 evidence phrases were paraphrases and were replaced, before freezing, with exact sentences from the PDFs found by plain text search (not the retrieval system), each marked in `notes`; M08's two phrases were swapped back to the right papers; `expected_stances` cleared on multi rows (unused there).
>
> **Fusion held-out test (`eval/results/post-eval-fusion-heldout-20261210-121459`, 10 multi-paper questions): criterion met.** Evidence phrases A 7/22 → **E 10/22**; all evidence 0/10 → **1/10**; detector fired on 8/10; longest prompt ≈ 3,700 tokens. Small sample (3 more passages, 1 more question), but the rule was fixed in advance. **Decision: multi-paper fusion is part of v2** (`eval/configs/v2.env`).
>
> **v1 and v2 runs on the new set (10 Dec), automatic metrics:** `eval/results/v1-on-v2set-20261210-121543` (v1 config, 103 min) and `eval/results/v2-on-v2set-20261210-135914` (v2 config, 161 min); both reportable, labels sha256 `97c3d32d9cda…`. Commits `b08b292` / `906cad4` (no change to `papertrail/` between them); `+uncommitted-changes` = the author's README draft only.
>
> | | v1 | v2 |
> |---|---|---|
> | Answerable questions wrongly refused | 13/30 | **5/30** |
> | Evidence phrases retrieved | 15/42 | **23/42** |
> | Unanswerable questions refused | **7/7** | 5/7 (U04, U05 answered) |
> | Total run time | 103 min | 161 min |
>
> - **Criterion part (c) fails:** v2 answered 2 unanswerable questions, v1 none. Since all three parts are required, **v2 does not meet the pre-registered criterion**, whatever the hand labels show for (a) and (b). This is reported as such.
> - Correctness (the primary outcome) waits on the author's blind labels: `eval/results/blind-labels-20261210-164117` (60 answers, 53 claims, both runs shuffled, run hidden). Then `blind_pair.py split` and `compare_runs.py`.
>
> **Result with the author's blind labels (10 Dec; `eval/results/compare-v1-on-v2set-20261210-121543-vs-v2-on-v2set-20261210-135914`): v2 is worse; the pre-registered criterion fails on all three parts.**
>
> | | v1 | v2 |
> |---|---|---|
> | **Correct answers (primary)** | **13/30** | 10/30 |
> | Partial | 3 | 5 |
> | Wrong, answer given | **1** | 10 |
> | False refusals | 13 | **5** |
> | Unanswerable answered | **0/7** | 2/7 |
> | When it answers: correct | **13/17** | 10/25 |
> | Unsupported claims, verification off → on | 4/19 → 2/15 | 10/34 → 5/26 |
> | Median seconds per question | 160 | 238 |
>
> - Criterion: (a) more correct — **no** (13 → 10); (b) wrong answers given ≤ v1 + 2 — **no** (1 → 10); (c) no more unanswerable answered — **no** (0 → 2). Per question: better 8 · same 13 · worse 9.
> - **v1 replicates its official behaviour on fresh questions:** when it answers it is usually right (13/17 here, 30/41 officially); its errors are refusals. v2 converts refusals into answers, but most of the new answers are wrong.
> - **Diagnostic, not pre-registered — where v2 went wrong:** of the 9 questions that got worse, 6 are single-paper questions v1 answered correctly. v2's answers there are one sentence (so prompt v3 did not make answers longer) and confidently use a plausible but wrong passage (e.g. S14: a perplexity figure instead of the O(n√n) complexity; S15: "task-motivated" instead of attending to all tokens). In 2 of those, v1's passages contained the evidence phrase and v2's did not (S08, S15). **The likely cause is the retrieval changes (hybrid + reranker), which put more confident-looking but off-target passages in front of the model, and also push the best cosine above the refusal threshold more often.** Which component is responsible is not established (no ablation was pre-registered).
> - Retrieval metrics improved (evidence 15/42 → 23/42) while correctness fell: **more evidence retrieved did not mean better answers**, and the evidence-phrase metric is a poor stand-in for correctness.
> - **Decision:** v1 stays the default configuration. Hybrid, reranker, fusion and prompt v3 stay available but off. The official numbers and the v1 resume bullets are unchanged; this run adds that v1's behaviour held on 37 fresh questions. Any further change needs a new pre-registration and, because this set has now been used to diagnose, a further fresh question set.
>
> **Diagnostic, not pre-registered — is the refusal threshold to blame for U04/U05? (10 Dec, `eval/results/diagnostic-threshold-20261210-172544`, no model calls): no.**
> - In both runs all 7 unanswerable questions scored 0.65–0.76, above the 0.61 threshold; U04/U05 had identical best scores in v1 and v2. **In v1 the model itself refused all 7**; v2 answered two from different passages and prompt. The threshold refused none of them in either run.
> - No threshold separates the two kinds of question. Separation (chance that an answerable question outscores an unanswerable one; 0.5 = none, 1 = perfect): old set 0.71 vector / 0.68 hybrid+reranker; new set 0.64 / 0.64. Refusing every unanswerable question would refuse 49–50 of 55 answerable (old set) or 17–20 of 30 (new set).
> - Reason: these unanswerable questions are near-topic (they name a real paper and ask for something it does not report), so retrieval finds close passages anyway. **Refusal depends on the model's own judgement of the passages**, and v2's retrieval and prompt weakened it. Recalibrating the threshold is ruled out as a fix; answer-time checks are the candidates (e.g. the cited quote must contain the question's key term or number).
> - Prepared for 11 Dec: `eval/configs/v1-hybrid-rerank.env` (v1 + hybrid + reranker only) to isolate retrieval as the cause of v2's failure.
>
> **Diagnostic, not pre-registered — a key-term answer check (10 Dec, `eval/results/diagnostic-answer-check-20261210`, no model calls): does not work.** Rule fixed before looking: flag an answer when its quotes contain under a set share of the question's content words. On the 44 answers given in the two runs (author's labels; v2's 2 answered unanswerable counted wrong): at 25% coverage it flags 7/13 wrong answers **but also 9/23 correct ones**; at 50%, 9/13 wrong and 17/23 correct. Using the cited passages instead flags almost nothing (0–2 of each). Word overlap does not tell right from wrong: correct answers often quote the answer itself without the question's words (v1 S14 quotes "O(n√n)"), and wrong answers come from passages that share the question's words. **Not worth pre-registering.** A useful answer check must judge meaning, e.g. asking the model whether the quote answers *this* question.
>
> **How the 11 Dec diagnostic run will be read — written 10 Dec, before the run.** Run `diag-hybrid-rerank-on-v2set` (v1 + hybrid + reranker; prompt v2, no fusion) on `eval/questions_v2.csv` (sha256 `97c3d32d…`). Main measure: wrong answers given (author-labelled), v1 = 1, v2 = 10; also correct answers (v1 13, v2 10) and unanswerable answered (v1 0, v2 2).
> - **7 or more wrong:** retrieval (hybrid + reranker) is the main cause of v2's failure.
> - **3 or fewer wrong:** retrieval is not the main cause; the prompt v3 and/or fusion are.
> - **4–6 wrong:** both contribute; no single cause is claimed.
> - Unanswerable answered (0, 1 or 2) is reported alongside and read the same way. The run cannot separate hybrid from the reranker, or prompt v3 from fusion. It is a diagnostic on a used set: it explains, it does not establish an improvement.
>
> **Start here (11 Dec).** Pre-flight checked 10 Dec: `qwen2.5:7b` in Ollama, reranker and bge-small cached, settings file loads (hybrid, reranker, prompt 2, fusion off, top_k 8, threshold 0.61), question sheet validates against its lock.
> 1. Make sure Ollama is running, nothing else uses `eval/workdir`, then run (about 2–2½ h):
>    `.venv\Scripts\python eval\run_eval.py --sheet eval\questions_v2.csv --config eval\configs\v1-hybrid-rerank.env --name diag-hybrid-rerank-on-v2set`
> 2. Carry over labels for answers word-for-word identical to already-labelled v1/v2 answers; blind-label the rest (`eval/blind_pair.py`).
> 3. Compare with `eval/compare_runs.py` against both v1 and v2, apply the reading rules above, record in this file and in F17.
>
> **Result of the 11 Dec diagnostic run (`eval/results/diag-hybrid-rerank-on-v2set-20261211-092031`, 128.5 min): retrieval is the main cause of v2's failure** — by the rule written beforehand (7 or more wrong), at its lower edge.
> - Blind labels: 17 new answers on sheet `blind-labels-20261211-113007`; 13 word-for-word identical answers carried over from the v1/v2 sheet.
>
> | | v1 | v1 + hybrid + reranker | v2 |
> |---|---|---|---|
> | Correct (of 30) | 13 | 9 | 10 |
> | Partly correct | 3 | 3 | 5 |
> | **Wrong answers given** | 1 | **7** | 10 |
> | Answerable wrongly refused | 13 | 11 | 5 |
> | Unanswerable answered (of 7) | 0 | **0** | 2 |
> | Evidence passages retrieved (of 42) | 15 | 17 | 23 |
> | Unsupported claims, checking off → on | 4/19 → 2/15 | 4/26 → 2/20 | 10/34 → 5/26 |
>
> - **All 7 wrong answers (S05, S07, S09, S12, S14, S15, S19) are among v2's 10.** Hybrid + reranker alone reproduces most of the damage; v2's other 3 (S03, S08, M07) and its 2 answered unanswerable questions (U04, U05) come from prompt v3 and/or fusion (M07 is multi-paper, where fusion acts).
> - Per question against v1: 3 better, 20 same, 7 worse. Against v2: 6 better, 21 same, 3 worse.
> - It cannot separate hybrid from the reranker. It is a diagnostic on a used set and establishes no improvement. **v1 stays the default.** A next step would test the reranker and hybrid apart, or an answer check that judges meaning, each pre-registered on a fresh question set.
>
> **Diagnostic, not pre-registered — a meaning-based answer check (11 Dec, `eval/results/diagnostic-meaning-check-20261211`, `eval/experiments/meaning_check.py`).** After an answer is drafted, the same model is asked whether the cited passages answer *this* question and whether the answer states what they say; "does_not_answer" would turn the answer into a refusal. Run on the 58 distinct answers given in the three runs on `questions_v2`, against their blind labels. Bar written before running: flag at least 50% of wrong answers and at most 20% of correct ones.
> - **Result: passes the bar only at its edges.** Wrong flagged 9/18 (50%); correct flagged 6/31 (19%); partly correct flagged 5/9.
> - **Applied to each run (answerable questions):**
>
> | | kept correct | kept partly | kept wrong | turned into refusals |
> |---|---|---|---|---|
> | v1 (17 answered) | 13 → 11 | 3 → 2 | 1 → **0** | 4 |
> | v1 + hybrid + reranker (19) | 9 → 8 | 3 → 0 | 7 → 3 | 8 |
> | v2 (25) | 10 → 7 | 5 → 2 | 10 → 7 | 9 |
>
> - **Reading:** the check does not make the better search beat v1: hybrid + reranker with the check still has fewer correct (8 vs 13) and more wrong answers (3 vs 1) than v1 without it. On v1 it removes the one wrong answer but also 2 correct ones and adds refusals, which is v1's main weakness. The bar was a weaker test than the real goal (more correct answers without more wrong ones), so passing it narrowly is not taken as a reason to pre-register. Caveat: the same 7B model drafts and checks.
>
> **Hybrid search without the reranker — how it will be read, written 11 Dec before the run.** Settings `eval/configs/v1-hybrid.env` (v1 + hybrid; no reranker, prompt v2, no fusion) on 26 questions of `questions_v2`, chosen by rule: the 19 answerable questions the hybrid + reranker run answered (S02 S04 S05 S07 S08 S09 S10 S11 S12 S14 S15 S16 S18 S19 S20 M01 M08 M09 M10) and all 7 unanswerable. Blind labels for answers not identical to labelled ones.
> - Main measure: wrong answers given among the 19 (hybrid + reranker: 7).
> - **5 or more:** hybrid search itself causes most of the damage. **2 or fewer:** the reranker does. **3–4:** both contribute.
> - Also reported: correct answers among the 19 (hybrid + reranker: 9 correct, 3 partly), and unanswerable answered (0 of 7 tolerated; any answered counts against hybrid).
> - Limits: the 11 answerable questions the hybrid + reranker run refused are not run, so new answers there are not seen. Diagnostic on a used set: it explains, it does not establish an improvement.
>
> **Result (`eval/results/diag-hybrid-only-on-v2set-20261211-153213`, 92 min; blind labels `blind-labels-20261211-170448`, none carried over): both contribute** — 4 wrong answers, the 3–4 band of the rule above.
>
> | On the same 19 answerable questions | v1 | hybrid only | hybrid + reranker | v2 |
> |---|---|---|---|---|
> | Correct | 11 | **13** | 9 | 7 |
> | Partly correct | 3 | 2 | 3 | 3 |
> | Wrong answers given | **0** | 4 | 7 | 8 |
> | Refused | 5 | 0 | 0 | 1 |
>
> - Unanswerable: 7/7 refused (as v1 and hybrid + reranker).
> - Hybrid's 4 wrong (S05, S09, S12, S14) are all among hybrid + reranker's 7; removing the reranker fixed S07, S15, S19. So the reranker adds wrong answers on top of hybrid's, and hybrid alone still adds some compared with v1.
> - Hybrid alone gives the most correct answers on these 19 (13 vs v1's 11), at the cost of 4 wrong vs 0. The 11 other answerable questions were not run, so the full-set trade-off is unknown. A test of hybrid-only on a fresh question set, pre-registered, is the candidate next step; the reranker is dropped.
>
> **PRE-REGISTRATION — hybrid search vs vector search on a third, fresh question set (written 11 Dec 2026 17:20, before any question of the set exists).**
> - **Question:** does hybrid search (BM25 + vector, RRF) give more correct answers than v1's vector search without materially more wrong ones?
> - **Arms:** A = `eval/configs/v1.env` (vector). B = `eval/configs/v1-hybrid.env` (v1 + hybrid; no reranker, prompt v2, no fusion). Nothing else differs.
> - **Questions:** `eval/questions_v3.csv`, written by the author, about 30 answerable (single and multi) and about 7 unanswerable, over the same 25 papers; none reused or paraphrased from `questions.csv` or `questions_v2.csv`. Evidence phrases are checked against the PDF text by plain text search (not by the retrieval system); then the sheet is frozen and fingerprinted before either arm runs. No changes to code or settings after freezing.
> - **Labels:** both arms' answers on one shuffled blind sheet (`eval/blind_pair.py export`), labelled before the key is opened; correct = yes / partial / no against the expected answer.
> - **Primary outcome:** correct answers (fully correct, of the answerable questions) and wrong answers given (labelled no, not refused).
> - **Hybrid becomes the default only if all hold:** (a) B has more correct answers than A (at least 1 more); (b) B's wrong answers given ≤ A's + 1; (c) B answers no more unanswerable questions than A. Otherwise v1 stays the default.
> - **Reported regardless:** partly correct, wrongful refusals, evidence recall, unsupported-claim rates, per-question better / same / worse, run times. With about 30 questions a difference of 1–2 is within noise; the result is reported as such.
> - **Before freezing (11 Dec):** the author's sheet had its multi-paper rows scrambled (question and paper columns swapped, question letters separated by " | "); restored mechanically. 29 paraphrased evidence phrases replaced with exact PDF sentences by plain text search. T15 and T24 dropped by the author because they repeat facts tested in `questions.csv` (Q035, Q054). **Frozen 11 Dec:** 35 questions (19 single, 9 multi, 7 unanswerable), sha256 `e7701840…`.
>
> **Start here (12 Dec).** Pre-flight checked 11 Dec: `v1.env` loads as vector, `v1-hybrid.env` as hybrid (both: no reranker, prompt 2, no fusion, top_k 8); `questions_v3.csv` validates against its lock; `qwen2.5:7b` in Ollama. Make sure Ollama is running and nothing else uses `eval/workdir`, then run one after the other (about 1¾ h and 2 h):
> 1. `.venv\Scripts\python eval\run_eval.py --sheet eval\questions_v3.csv --config eval\configs\v1.env --name v1-on-v3set`
> 2. `.venv\Scripts\python eval\run_eval.py --sheet eval\questions_v3.csv --config eval\configs\v1-hybrid.env --name hybrid-on-v3set`
> 3. `python eval/blind_pair.py export <v1 run> <hybrid run>`; label the shuffled sheet; `split`; score both with `metrics.py`; `compare_runs.py`; apply the rule above.
>
> **RESULT (14 Dec) — criterion not met: v1 (vector) stays the default.** Runs `v1-on-v3set-20261214-102316` and `hybrid-on-v3set-20261214-123420`, both at commit `acf5c3b` (the hybrid run's "+uncommitted-changes" flag is the v1 run's then-untracked results folder). One shuffled blind sheet, `blind-labels-20261214-141941`; comparison `compare-v1-on-v3set-20261214-102316-vs-hybrid-on-v3set-20261214-123420`.
>
> | 28 answerable, 7 unanswerable | v1 (vector) | hybrid |
> |---|---|---|
> | **Correct** | **15** | **15** |
> | Partly correct | 1 | 3 |
> | **Wrong answers given** | 3 | 2 |
> | Wrongly refused | 9 | 8 |
> | **Unanswerable answered** | 1 (T32) | 0 |
> | Evidence passages retrieved (of 37) | 13 | 15 |
> | Unsupported claims, checking off → on | 9/26 → 4/20 | 10/32 → 5/24 |
> | Median time per question | 212 s | 194 s |
>
> - (a) more correct answers: **fails** (15 = 15). (b) wrong given ≤ v1 + 1: passes (2 ≤ 4). (c) no more unanswerable answered: passes (0 ≤ 1). All three were required.
> - Per question: hybrid better on 6 (T01 T04 T05 T19 T21 T28), worse on 5 (T02 T12 T13 T17 T18), same on 17.
> - Reading: on fresh questions, hybrid without the reranker is **not worse** than vector on any primary measure — one fewer wrong answer, one fewer unanswerable answered, two more partly correct — but it does not give more correct answers, which was the condition for switching. The differences are within noise for 35 questions. This also suggests the earlier damage on `questions_v2` came mostly from the reranker and the v3 prompt/fusion rather than from hybrid search itself.

> **Diagnostic (15 Dec, written before measuring) — where do v1's 13 misses on `questions_v3` come from?** No model calls: re-run v1's vector retrieval (bge-small, same index `eval/workdir`) for the 28 answerable questions, check it reproduces the run's saved passages, and look up each evidence phrase (same matcher as the run, `quote_in`) in the top 8 and down to rank 30. Each v1 miss (12 labelled `no`, 1 `partial`) goes in exactly one group:
> - **A — not retrieved:** some evidence phrase is not in the top 8 (split: A1 found at ranks 9–30, A2 not in the top 30).
> - **B — threshold:** all evidence in the top 8, but best cosine < 0.61, so refused before the model ran.
> - **C — model:** all evidence in the top 8 and above the threshold; the model refused, answered wrongly or partly.
>
> **Reading rule:** the group with **≥ 7 of 13** sets the next pre-registered experiment — A1: more passages (top-k) or per-paper retrieval; A2: chunking / a stronger embedding model; B: a lower threshold with the model's own refusal; C: prompt or a larger model. If no group reaches 7, the largest group goes first and the result is reported as mixed. Caveat stated in advance: evidence phrases are matched as text, so a paraphrased phrase can be counted as not retrieved; any A-question whose phrase is not found anywhere in its paper is reported separately as "phrase not matchable", not as a retrieval miss. This is diagnostic only: it changes no default and its numbers are not a result of v3.
>
> **RESULT (15 Dec) — group A2 (evidence not in the top 30), 9 of 13.** Script `eval/experiments/miss_sources.py`, output `eval/results/diagnostic-miss-sources-20261215`. Retrieval reproduced the saved run's passages exactly (28/28). Every evidence phrase was found in its paper's text, so none was set aside as unmatchable.
>
> | v1's 13 misses | Count | Questions |
> |---|---|---|
> | A1 — evidence at ranks 9–30 | 3 | T01 (rank 29), T04 (10), T08 (22) |
> | **A2 — evidence not in the top 30** | **9** | T03 T09 T19 T21 T23 T26 T27 T28 T30 |
> | B — threshold | 0 | — |
> | C — model | 1 | T05 (evidence at rank 2, model refused) |
>
> - Retrieval accounts for 12 of 13 misses; the threshold for none. Seven of the nine multi-paper questions miss at least one paper's evidence.
> - More passages would help little: questions with all evidence within the top k are 9 (k = 8), 11 (12), 11 (16), 12 (20), 14 (30).
> - Caveat, seen in the data: 4 correct answers (T13 T16 T17 T25) also have their evidence phrase outside the top 30, so the answer was sometimes in another passage. Phrase matching therefore overstates retrieval misses somewhat; the grouping is a direction, not an exact count.
> - Per the reading rule, the next pre-registered experiment is **A2: chunking or a stronger embedding model**, with per-paper retrieval for multi-paper questions as the second candidate.

> **Search-only comparison (15 Dec, written before measuring) — which index finds the evidence more often?** No model calls. Same 25 papers; plain cosine search over all chunks (checked first to reproduce v1's saved top 8 on `questions_v3`). Four options, all others unchanged:
> - **S400** — today's index: bge-small, 400-token chunks, 50 overlap (baseline).
> - **S400+H** — the same chunks, embedded with "paper title — section" in front of the text (the stored and shown text is unchanged).
> - **S200** — bge-small, 200-token chunks, 40 overlap; scored at top 16 so the model would see the same amount of text as 8 × 400.
> - **M400** — the same chunks as S400, embedded with `BAAI/bge-m3` (already on this computer; no instruction prefix, as that model expects).
>
> **Choosing set:** the answerable questions of `questions.csv` (56) and `questions_v2.csv` (30), 86 in all. `questions_v3` is reported too but **not used to choose**, since its misses motivated this test; the final claim needs a fresh set (v4).
> **Measure:** questions with *all* their evidence phrases in the passages the model would see (top 8; top 16 for S200), same matcher as before. Secondary: evidence phrases found; also seconds to embed a question.
> **Reading rule:** the option with the most such questions on the 86 is the candidate **only if it beats S400 by at least 4 questions** (smaller differences are treated as noise); a tie goes to the cheaper option (bge-small over bge-m3, fewer chunks over more). If none clears the margin, no index change is proposed. The candidate then needs a full pre-registered model run before any default changes.
>
> **Correction (15 Dec, after the first run, before reading its result as a decision).** The first run's S400 did not reproduce v1 (1/28): the app embeds each chunk with its last section heading in front (`search._passage_text`), and the script embedded the bare text. Fixed: S400, S400+H (now title + the app's text) and S200 use the app's text; the first run's bare-text indexes are kept as **S400-plain** and **M400-plain** (bge-m3 took 39 min to embed, so it was not redone with headings). M400-plain against S400-plain is a like-for-like model comparison; against S400 it is conservative, since headings help bge-small slightly.
>
> **RESULT (15 Dec) — bge-m3 clears the margin by a wide one.** `eval/experiments/index_compare.py`, output `eval/results/diagnostic-index-compare-20261215`. S400 now reproduces v1's saved top 8 on `questions_v3` (28/28).
>
> | Questions with all evidence in what the model sees | **Choosing (v1+v2 sets, 86)** | v1 set (56) | v2 set (30) | v3 set (28, not used) | Embed 25 papers | Embed a question |
> |---|---|---|---|---|---|---|
> | S400 — today | **27** (46/120 phrases) | 19 | 8 | 9 | ~2.5 min | 0.03 s |
> | S400+H — title added | 27 (44) | 19 | 8 | 9 | ~2.7 min | 0.03 s |
> | S200 — 200-token chunks, top 16 | 30 (49) | 22 | 8 | 11 | ~2.5 min | 0.02 s |
> | S400-plain — no heading | 26 (45) | 18 | 8 | 7 | ~2 min | 0.02 s |
> | **M400-plain — bge-m3, no heading** | **45** (70) | 32 | 13 | 11 | **~39 min** | 0.14 s |
>
> - Per the rule, **bge-m3 is the candidate**: +18 questions over today's index on the choosing set (margin 4), +19 like-for-like. Title headers add nothing; smaller chunks +3 (below the margin).
> - The gain is smaller on `questions_v3` (11 vs 9), the set not used to choose; the v1 set reuses the papers' wording (F16) and gains most. A fresh set must confirm it.
> - Cost: indexing is ~15× slower on this CPU (about 1.5 min per paper instead of ~5 s); searching stays well under a second.
> - Before a model run, three things change with it: the refusal threshold (0.61 was calibrated on bge-small's scores) must be recalibrated; the query instruction prefix, which the code adds for any "bge" model, must be dropped for bge-m3; and chunk sizes are counted with the embedding model's tokenizer, so chunks will differ slightly from these.

> **Pre-registration (15 Dec, before indexing or any model call) — does bge-m3 give more correct answers on `questions_v3`?**
> - **Run:** `eval/configs/v1-m3.env` = v1 with only two changes: `EMBEDDING_MODEL=BAAI/bge-m3`, and `VERIFY_CLAIMS=false` to fit in about an hour. Answer correctness was labelled on the drafted answer, which claim checking does not change, so the comparison with v1's labelled run `v1-on-v3set-20261214-102316` stays like for like; claim-checking numbers are not compared. Code change before the run: no query instruction for bge-m3 (`embed.query_prefix_for`; bge-small unchanged). Separate index `eval/workdir-m3`; the v1 index is untouched.
> - **Threshold, fixed before the run:** recalibrated for bge-m3 by the original method and question file (`calibrate_threshold.py`, `eval/calibration/attention_questions.jsonl`, lowest answerable score − 0.05). No v3 question is used to set it.
> - **Labelling:** answers identical to v1's carry their labels (`blind_pair carry`); the rest are labelled blind, shuffled.
> - **Criterion (all three, same as hybrid's on 12 Dec):** (a) more correct answers than v1 (15); (b) wrong answers given ≤ v1 + 1 (≤ 4); (c) unanswerable questions answered ≤ v1 (1).
> - **Reading:** passing makes bge-m3 a *candidate* only, because v3's misses motivated this change; it becomes the default only after a short check on a fresh set (v4), pre-registered separately, and an honest note that indexing is ~15× slower. Failing keeps bge-small, reported as a result.
> - **Prepared (15 Dec, before the run):** `eval/workdir-m3` indexed with bge-m3 — 25 papers, 1,393 chunks, 35 min. Threshold by the fixed method: **0.42** (lowest answerable 0.472 − 0.05; `eval/results/calibration-20261215-133759`). It refuses 0/20 answerable and 7/10 off-topic on the calibration file (bge-small's 0.61 refused 10/10), so bge-m3's scores separate off-topic questions less sharply and the model's own refusal carries more of the load; criterion (c) checks this.
> - **Deviation (15 Dec, noticed after question 1, before any answer was read):** `run_eval.py` always calls `ask(..., verify=True)`, so `VERIFY_CLAIMS=false` had no effect and claim checking ran as in v1's run. Kept on rather than restarted: the run is then like for like with v1 in every setting but the embedding model and threshold, and claim-checking numbers may be compared too. Cost: about 2 h instead of the planned 1 h.
>
> **RESULT (15 Dec) — criterion met: bge-m3 is a candidate (not yet the default).** Run `m3-on-v3set-20261215-134124` (129 min). Labels: 8 answers carried word for word from the 14 Dec runs, 20 new answers and 27 claims on the shuffled sheet `blind-labels-20261215-155325`. Comparison `compare-v1-on-v3set-20261214-102316-vs-m3-on-v3set-20261215-134124`.
>
> | 28 answerable, 7 unanswerable | v1 (bge-small) | bge-m3 |
> |---|---|---|
> | **Correct** | **15** | **17** |
> | Partly correct | 1 | 2 |
> | **Wrong answers given** | 3 | 3 |
> | Wrongly refused | 9 | 6 |
> | **Unanswerable answered** | 1 (T32) | 0 |
> | Evidence phrases retrieved (of 37) | 13 | 20 |
> | Correct when all evidence was retrieved | 8/9 | 13/13 |
> | Unsupported claims, checking off → on | 9/26 → 4/20 | 2/30 → 1/26 |
> | Median time per question | 212 s | 222 s |
>
> - (a) more correct: passes (17 > 15). (b) wrong ≤ v1 + 1: passes (3 ≤ 4). (c) unanswerable answered ≤ v1: passes (0 ≤ 1). (The comparison tool prints its default (b) of v1 + 2; the pre-registered v1 + 1 also passes.)
> - Per question: better on 6 (T01 T03 T05 T21 T28 T30), worse on 3 (T10 now refused, T17 says LSSL instead of HiPPO, T22 partial), same on 19.
> - Reading: retrieval improved as the search-only test predicted (evidence 13 → 20 of 37), refusals fell (9 → 6) without more wrong answers, and the lower threshold (0.42) did not let an unanswerable question through. Unsupported claims fell sharply (35% → 7% before checking), consistent with better passages. The gain in correct answers (+2) is within noise for 28 questions, and v3 is not a clean test here, since its misses motivated the change. Per this pre-registration, bge-m3 becomes the default only after a separately pre-registered check on a fresh set (v4); until then v1 stays the default.

> **Pre-registration (15 Dec, before any v4 question is written) — v1 vs bge-m3 on a fresh set, both on a Colab GPU.**
> - **Questions (`eval/questions_v4.csv`, template with three skipped `EX` rows):** about 20 new questions written by the author — roughly 12 single-paper, 5 multi-paper (one evidence phrase per paper) and 4 unanswerable — on the same 25 papers. None may repeat or rephrase a v1–v3 question; phrase them in your own words rather than the paper's (F16); evidence phrases are copied exactly from the PDF. Validated and frozen (`validate_questions.py --sheet eval/questions_v4.csv --freeze`) and the lock committed and pushed **before** either run.
> - **Runs:** `eval/colab/run_on_gpu.ipynb` on a Colab T4 GPU, both configurations in one session from the same commit: `v1.env` then `v1-m3.env`, unchanged (claim checking on, as `run_eval` forces). Search model on the GPU for both (`PAPERTRAIL_EMBEDDING_DEVICE=cuda`); answer model qwen2.5:7b in Ollama on the same GPU. The notebook checks the 25 PDFs against `eval/papers.sha256` (the laptop's copies) and stops if any differ.
> - **Never mixed with CPU runs:** a GPU can give slightly different outputs, so v4 numbers are compared only with each other. The README's speed figures stay the laptop's. bge-m3's threshold stays 0.42 (calibrated on CPU vectors; GPU vectors differ only in rounding).
> - **Labelling:** one shuffled blind sheet for both runs (`blind_pair.py export`), on the laptop.
> - **Criterion (all three, as before):** (a) bge-m3 more correct than v1; (b) wrong answers given ≤ v1 + 1; (c) unanswerable answered ≤ v1.
> - **Reading:** pass → bge-m3 becomes the evaluated default, but the app switches only after two pieces of app work (the threshold set per embedding model, and re-indexing workspaces built with another model), and the README states the slower indexing. Fail → v1 (bge-small) stays the default; v3's gain is reported as not confirmed.
> - **Frozen (15 Dec, before either run): 35 questions — 19 single, 9 multi, 7 unanswerable** (sha256 `88ee8673272c…`). Changes before freezing, none to a question or expected answer: three evidence phrases written from memory replaced with the exact PDF text (M02 BERT, M07 BERT, M08 S4); **S13** dropped (repeats v1 Q008, Mamba's throughput) and **M09** dropped (repeats v1 Q048, BERT-base vs Transformer layers). Kept, noted: M07 and M08 half-repeat earlier facts (Transformer-XL's relative encoding; Mamba's input-dependent parameters); several questions reuse the papers' wording (F16), which favours neither configuration but may raise both scores.
> - **Harness fix (15 Dec, before either run produced an answer):** on Colab the frozen-sheet check failed because git checks the sheet out with Linux line endings, which changed the file's bytes but not its content. The sheet fingerprint now ignores line endings (hashed with Windows line endings, as all four locks were made); v1–v4 locks still match on the laptop, and their git copies now match too.
>
> **RESULT (15 Dec) — criterion met on the fresh set: bge-m3 becomes the evaluated default.** Runs `colab-v1-on-v4set-20261215-111131` and `colab-m3-on-v4set-20261215-111937`, both on a Colab Tesla T4 from commit `9244884`, about 8 min each (6 s per question). One shuffled blind sheet for both, `blind-labels-20261215-165852`; comparison `compare-colab-v1-on-v4set-20261215-111131-vs-colab-m3-on-v4set-20261215-111937`.
>
> | 28 answerable, 7 unanswerable (GPU) | v1 (bge-small) | bge-m3 |
> |---|---|---|
> | **Correct** | **11** | **15** |
> | Partly correct | 3 | 0 |
> | **Wrong answers given** | 4 | 4 |
> | Wrongly refused | 10 | 9 |
> | **Unanswerable answered** | 1 (U03) | 1 (U04) |
> | Evidence phrases retrieved (of 37) | 17 | 22 |
> | Unsupported claims, checking off → on | 5/26 → 4/24 | 3/27 → 1/23 |
>
> - (a) more correct: passes (15 > 11). (b) wrong ≤ v1 + 1: passes (4 ≤ 5). (c) unanswerable answered ≤ v1: passes (1 ≤ 1).
> - Per question: better on 4 (M01 M06 S02 S15), worse on 1 (M02), same on 23.
> - Reading: the direction matches `questions_v3` (+2 there, +4 here), now on questions that played no part in choosing bge-m3. Retrieval again improved (evidence 17 → 22 of 37) and unsupported claims fell. Each set is small, so the size of the gain is uncertain; its direction is consistent across both. The weakest area is unchanged: multi-paper questions (bge-m3 answered 2 of 9 correctly and refused 6).
> - Per the v4 pre-registration, the app switches to bge-m3 only after two pieces of app work — the threshold set per embedding model (0.42 for bge-m3, 0.61 for bge-small) and re-indexing workspaces built with another model — and the README states that indexing is ~15× slower on CPU. Until that work lands, the app's shipped default stays bge-small.
> - **Done (15 Dec): the app now defaults to bge-m3.** The refusal threshold follows the embedding model (`MIN_RELEVANCE_BY_MODEL` in `papertrail/config.py`; a model without a calibrated value needs an explicit one). The database records which model built the index; on start, an index from another model is re-embedded from the stored chunks into a new collection, which becomes active only when every paper is done (questions wait with a progress message meanwhile). Checked on a copy of a real 4-paper library: re-indexed in about 4 minutes on CPU; afterwards an answerable question was answered with a correct citation and an off-topic one refused.

> **Diagnostic (15 Dec, written before measuring) — where do bge-m3's 13 misses on `questions_v4` come from?** Same method and groups as the v3 diagnostic above, applied to run `colab-m3-on-v4set-20261215-111937` (15 correct of 28, so 13 misses: 4 wrong, 9 refused, 0 partial). No model calls: re-run its vector retrieval on the laptop with `v1-m3.env` (bge-m3, threshold 0.42) and the bge-m3 index `eval/workdir-m3`, check it reproduces the run's saved passages, and look up each evidence phrase in the top 8 and down to rank 30.
> - **A — not retrieved** (A1 ranks 9–30, A2 not in the top 30) · **B — threshold** (all evidence in the top 8 but best cosine < 0.42) · **C — model** (all evidence in the top 8, above the threshold).
>
> **Reading rule:** the group with **≥ 7 of 13** sets the next pre-registered experiment — A1: per-paper retrieval for multi-paper questions or more passages; A2: chunking or retrieval changes (e.g. the untested reranker on bge-m3); B: a lower threshold; C: prompt (paper names beside passages) or a larger model. Otherwise the largest group goes first and the result is reported as mixed. Unmatchable phrases are reported separately, as before.
> - Two descriptive counts, which do not change the groups: refusals split by cause (threshold vs the model declining), and wrong answers whose cited passages come from a paper other than the question's evidence paper(s) ("paper mix-up").
> - Caveat stated in advance: the run embedded on a Colab GPU and this re-run uses the laptop CPU, so a few passages may come back in a different order. Questions whose top 8 differ are listed; their group is taken from the re-run. Diagnostic only: it changes no default.
>
> **RESULT (15 Dec) — group A1 (evidence at ranks 9–30), 7 of 13: the rule points to per-paper retrieval / more passages.** Script `eval/experiments/miss_sources.py` (now with arguments; re-running it with its defaults reproduced the v3 diagnostic exactly), output `eval/results/diagnostic-miss-sources-m3-v4-20261215`. Retrieval on the laptop CPU reproduced the GPU run's passages exactly (28/28, compared by paper and text). No phrase was unmatchable.
>
> | bge-m3's 13 misses on v4 | Count | Questions |
> |---|---|---|
> | A1 — evidence at ranks 9–30 | **7** | S05 (10) · S18 (22) · S19 (27) · M03 · M04 · M05 · M08 |
> | A2 — evidence not in the top 30 | 4 | S08 · M02 · M07 · M10 |
> | B — threshold | 0 | — |
> | C — model | 2 | S07 · S17 |
>
> - **Multi-paper questions are all retrieval misses:** all 7 multi misses are in A. In 6 of them one paper's evidence is in the top 8 and the other paper's is not; that is the pattern per-paper retrieval is meant to fix.
> - **Not the threshold:** all 9 refusals were the model declining (none by the 0.42 threshold), and none is in group B.
> - **Paper mix-ups, as defined, 0:** no wrong answer cited a paper outside the question's evidence papers. The mix-ups seen in labelling (e.g. 4000 warmup steps) came from a passage of the right paper that quotes another paper's setting, which this count cannot see.
> - Simply passing more passages helps less: questions with all evidence within the top k rise from 15 (k = 8) to 16 (12), 19 (20) and 22 (30).
> - Next, per the rule: a pre-registered per-paper retrieval experiment for multi-paper questions, tested on Colab.

> **Pre-registration (15 Dec, written before any code or measurement) — per-paper search for multi-paper questions, with bge-m3.**
> - **Why:** the diagnostic above: all 7 of bge-m3's multi-paper misses on v4 are retrieval misses, 6 with one paper's evidence in the top 8 and the other's not. Two designs for this already exist and were tested only with bge-small (9–10 Dec): **N** `named_paper_retrieval` (each named paper searched separately, 8 passages shared; failed its criterion, cost single-paper evidence) and **F** `multi_paper_fusion` (each named paper searched with the question and a model-written sub-query, vector + BM25, RRF, 12 passages; passed a 10-question held-out test, then only run bundled into v2). Both use the existing paper-name detector unchanged. No parameter is changed or tuned here.
> - **Step 1 — choose, search only (no answers; diagnostic, on used sets).** `questions_v3` + `questions_v4`: 38 single-paper and 18 multi-paper answerable questions. Settings `v1-m3.env`, index `eval/workdir-m3`, laptop CPU (F's sub-queries come from the local model, cached). Arms: **A** vector (the default) · **N** · **F** · diagnostic **A-12** (vector with 12 passages whenever the detector names 2–4 papers, to separate F's gain from simply passing more passages). Measures: multi-paper questions with all evidence retrieved (primary), multi-paper evidence phrases, single-paper evidence phrases, how often the detector fires and names exactly the expected papers.
>   - **Selection:** of N and F, the one with more multi-paper all-evidence questions (ties: more multi-paper phrases, then N as the simpler). It goes to step 2 only if it beats A by **≥ 2 multi-paper all-evidence questions (of 18)** and loses **≤ 1 single-paper evidence phrase**. Otherwise step 2 does not run, and the result is reported as a failure.
> - **Step 2 — confirm with answers, on a fresh set (Colab T4, as for v4).** A new sheet `questions_v5`, written and frozen by the author before step 2's runs, over the same 25 papers, weighted towards the target: ~15 single, **~15 multi-paper**, ~7 unanswerable; same validation and freezing as v4. Two runs: `v1-m3.env` and `v1-m3` + the chosen arm (one setting changed). One shuffled blind sheet for both.
>   - **Criterion (as for v4):** (a) more correct answers overall; (b) wrong answers given ≤ baseline + 1; (c) unanswerable answered ≤ baseline. All three needed. Multi-paper correct answers and single-paper correct answers are reported separately; a gain on multi with a loss on single is reported as such.
>   - If met, the chosen setting becomes the app default (with a README note, and for F the extra model call per multi-paper question); if not, it stays off.
>
> **Step 1 RESULT (15 Dec) — F selected, and it goes to step 2.** Script `eval/experiments/multi_compare.py`, output `eval/results/multi-compare-m3-20261215` (laptop CPU; sheets checked against their locks).
>
> | v3 + v4 answerable, bge-m3 | A vector | N named | **F fusion** | A-12 (diagnostic) |
> |---|---|---|---|---|
> | **Multi-paper, all evidence (of 18)** | 0 | 2 | **5** | 0 |
> | Multi-paper evidence phrases (of 36) | 14 | 17 | 18 | 15 |
> | Single-paper evidence phrases (of 38) | 28 | 28 | 28 | 28 |
>
> - Rule: F beats N (5 > 2) and beats A by +5 multi-paper all-evidence questions (≥ 2 needed) with no single-paper phrase lost (≤ 1 allowed): **F goes to step 2.**
> - **Not just more passages:** A-12 gives the same 12 passages as F on these questions and gets 0/18; the gain comes from searching each paper with its own query.
> - **Not free:** F is better on 7 multi-paper questions (v3 T22 T23 T26; v4 M04 M05 M07, and T25 partly) and worse on 4 (v3 T29; v4 M06 M08 M10 each lose the one phrase A found). Single-paper questions are unaffected: the detector fired on only 3 of 38.
> - Detector: fires on 16 of 18 multi-paper questions and names exactly the expected papers on 14; it misses "the original Transformer" style references (v3 T27, v4 M02, M03), as in December.
> - These are used sets (F was chosen on them), so the gain must be confirmed by step 2 on `questions_v5`.
>
> **Step 2 prepared (15 Dec):** `eval/configs/v1-m3-fusion.env` differs from `v1-m3.env` only in `MULTI_PAPER_FUSION=true` (checked by loading both). `eval/questions_v5.csv` is the template (three skipped example rows), to be written by the author and frozen before any step 2 run. The Colab notebook now runs `colab-m3-on-v5set` and `colab-m3fusion-on-v5set` on that sheet.
>
> **`questions_v5` frozen (15 Dec), before any step 2 run:** 33 questions — 14 single, 12 multi-paper, 7 unanswerable — sha256 `d20bde29f4ce…`. Changes before freezing, none to a question or expected answer: (1) 28 evidence phrases written as paraphrases were replaced with the papers' own words for the same point, found in the indexed text; (2) S09 ("What does HiPPO stand for?") dropped with the author's agreement: none of the 25 papers spells HiPPO out, so it could only be answered from outside knowledge. Checked against v1–v4: no repeated question (M06 and M10 overlap a v4 question on one paper's half only).
>
> **Step 2 RESULT (16 Dec) — criterion not met: fusion stays off.** Runs `colab-m3-on-v5set-20261216-034238` and `colab-m3fusion-on-v5set-20261216-035453`, Colab Tesla T4, commit `5ac4f9b`, 33/33 outputs each, no errors. One shuffled blind sheet for both, `blind-labels-20261216-094048`; comparison `compare-colab-m3-on-v5set-20261216-034238-vs-colab-m3fusion-on-v5set-20261216-035453`.
>
> | 26 answerable, 7 unanswerable (GPU) | bge-m3 | bge-m3 + fusion |
> |---|---|---|
> | **Correct** | **11** | **13** |
> | Partly correct | 4 | 2 |
> | **Wrong answers given** | 3 | 4 |
> | Wrongly refused | 8 | 7 |
> | **Unanswerable answered** | **0** | **1** (U06) |
> | Multi-paper correct (of 12) | 2 | 2 |
> | Multi-paper questions with all evidence retrieved (of 12) | 3 | 2 |
> | Evidence phrases retrieved (of 38) | 20 | 18 |
>
> - (a) more correct: passes (13 > 11). (b) wrong ≤ baseline + 1: passes (4 ≤ 4). (c) unanswerable answered ≤ baseline: **fails (1 > 0)**. All three were required.
> - **The (c) failure is caused by fusion:** the detector named two papers (S4 and Transformer-XL) for U06 ("What perplexity does S4 achieve on the Penn Treebank?"), and from the mixed passages the model reported S4's CIFAR-10 bits-per-dim (2.85) as a Penn Treebank perplexity.
> - **The retrieval gain from step 1 did not replicate:** on these fresh questions fusion found the evidence slightly *less* often (multi-paper all-evidence 3 → 2, phrases 10 → 9 of 24). Multi-paper correct answers are unchanged (2 → 2: better on M08, worse on M12).
> - **Part of the +2 is noise:** of the 3 questions that improved, S12 got identical passages in both runs (fusion did not fire) but a different answer — GPU generation is not bit-for-bit repeatable. S13 is a single-paper question on which the detector fired wrongly. The detector fired on 8 of 12 multi-paper questions and wrongly on 3 others (S06, S13, U06).
> - Reading: per-paper search with sub-queries looked strong when chosen on the used sets (step 1: +5 of 18) but gives no measurable gain on fresh ones, and its wrong detections can produce confidently wrong answers. `multi_paper_fusion` stays **off**; bge-m3 vector search remains the default. Multi-paper questions remain the main weakness (2 of 12 correct here).

> **App feature (16 Dec): paper details.** Questions about the papers themselves ("When were both papers published?", "Who wrote BERT?", "Which conference?") were refused: passage search finds reference lists full of other papers' years. They are now answered from each paper's first two pages, read by fixed rules (ACM publication date, conference and book-series lines, a date under the title, copyright year, and the arXiv stamp, whose identifier gives the month of first posting). Authors come from the PDF's author property when it lists several names all printed on page 1, otherwise from the model reading the front matter, keeping only names printed there. Each sentence cites the printed line; sentences are built by code, so claims are marked supported by rule (`rule:paper_details`), not by the verifier. Only questions that ask for these facts and nothing about content are routed (`papertrail/answer/details.py`); no question in any evaluation sheet is (tested), so earlier runs are unaffected. Setting `PAPERTRAIL_PAPER_DETAILS=false` turns it off. Checked on the author's 6 papers: all dates, venues and author lists correct. Not an evaluation result: no pre-registered run.

| 21 | Buffer | — |

**Checkpoint 3:** Do the numbers hold up, and are the failures understood? Decide: evidence map stays full scope, or narrowed to what is measured reliably.

> **Checkpoint 3 recommendation (27 Nov, for the author to decide):**
> - **The numbers hold up as an honest picture, and the failures are understood** (`eval/FAILURES.md`, official-run section). The strongest result is reliability when answering (30/41 correct, 2 wrong) and refusing unanswerable questions (10/10). The weakest parts are retrieval (13 false refusals) and the verifier (precision 4/15).
> - **Verification: keep it, but default the UI to `flag`, not `remove`.** Removing claims cuts unsupported claims 16% → 12% but deletes 23% of good ones; flagging keeps the information and still shows the check. Describe it in the README as "flags claims it cannot confirm", with the measured precision/recall.
> - **Evidence map: keep, but present it as experimental.** Stance exact 20/33 with only 1 wrong-direction error, but it over-commits (F14) and recovered only 1 of 5 genuine disagreements fully. Show stances with their quote and page so a reader can check, and say so in the README.
> - **Best next fix (Day 20, post-evaluation runs only, reported separately):** retrieval (F8/F9) gives the biggest gain; F7 is the cheapest. Both must be scored as `post-eval-*` runs, never mixed into the official numbers.

### Week 4 — Demo and write-up (17 – 23 Dec)

| Day | Task | Done when |
|-----|------|-----------|
| 22 ✅ | Streamlit UI: workspace, upload, ask, answer with clickable page citations, claim labels | Usable end to end — *basic UI done 26 Nov (`ui/app.py`, `scripts/start.ps1`, 4 AppTest tests); checked in the browser (evidence map, refusal). Remaining UI work (page images, demo loader, polish) handed to Kiro: `docs/KIRO_UI_PROMPT.md`* |
| 23 | Evidence-map view (table: paper · stance · passage · reason); preloaded demo workspace | Recruiter can try it in 2 minutes |
| 24 | README: problem, architecture diagram, method, eval method, results table, limitations, future work | Draft complete |
| 25 | One-command start script; clean install test on a fresh clone | Works from scratch |
| 26 | Record 2-minute demo video | Video linked in README |
| 27 | Resume bullets filled **only** from final eval run | Each number cites a run ID |
| 28 | Final review / buffer | — |

**Checkpoint 4:** Every number in README and bullets traces to `eval/results/<run_id>/metrics.json`.

---

## 5. Evaluation method

- **Set:** ~25 text-based papers, ~75 questions:
  - ~35 single-paper factual
  - ~20 multi-paper synthesis
  - ~10 contradiction / stance questions (expected stance per paper)
  - ~10 unanswerable (expected refusal)
- **Labels written before running the system**, committed with a timestamp.
- **Metrics:**
  - *Citation accuracy* — share of cited claims whose cited passage supports the claim (hand-checked sample + LLM judge, judge agreement reported)
  - *Retrieval recall@k* — expected passage appears in top-k
  - *Unsupported-claim rate* — share of claims not supported by any cited passage
  - *Stance accuracy* — per (question, paper) pair, against expected stance
  - *Refusal accuracy* — correct refusals on unanswerable questions
- **Comparison:** same questions, verification on vs off.
  - *Avoid a circular metric (decided Day 10).* The verifier must not also be the judge: removing what it calls unsupported and then scoring with it gives 0% by construction.
  - *Method:* the "on" answer (verified-only, `policy=remove`) is a subset of the "off" answer's claims, so each drafted claim is **hand-labelled once** (supported / not, by its cited passage) in a sheet that **hides the verifier's label**.
  - *Report:* unsupported-claim rate off = not-supported ÷ all drafted claims; on = not-supported ÷ kept claims; **plus the cost** — supported claims wrongly removed, and answers that became refusals.
  - *Bonus from the same labels:* verifier precision and recall against the human labels.
  - *Effort:* ~75 answers × ~2 claims ≈ 150 claims to label, ~1–1.5 h; label in Week 3 alongside the questions.
- **Reproducibility:** each run stores model names, prompts hash, top-k, thresholds, and git commit.

---

## 6. Risks

| Risk | Mitigation |
|------|------------|
| Contradiction detection unreliable (setup differences ≠ disagreement) | Conservative stance labels; report error rate; explain in README |
| Scope creep | Out-of-scope list in `FUTURE.md`; changes only at checkpoints |
| Labelling takes longer than planned | Start in Week 2 (Day 13) |
| **Local LLM is slow on CPU** (measured 3.2 tokens/s for qwen2.5:7b on i5-1235U, no GPU) — a full eval run may take 6–8 h | Cache every LLM response; verify all claims of an answer in one call, not one call per claim; keep top-k small; develop on `llama3.2:3b`; run full evals overnight; cut the eval set to ~50 questions at Checkpoint 3 if needed |
| Small local model gives weaker answers and labels than a frontier model | Constrained JSON output, strict prompts, conservative labels; report the model used next to every number |
| PDF parsing fails on scans / odd layouts | Text-based PDFs only; document limitation |
| Embedded Qdrant allows one process per data folder | API server is the only process that opens it; UI and eval scripts call the API (or use their own folder) |

---

## 7. Out of scope (→ FUTURE.md)

Knowledge graph · tutoring, quizzes, flashcards · learner profiles · continuous monitoring · multi-agent orchestration · multi-user accounts · non-PDF ingestion.

---

## 8. Deliverables

- [ ] Source repo with README
- [ ] Eval set, scripts, results, `FAILURES.md`
- [ ] 2-minute demo video
- [ ] Resume bullets tied to a final eval run

## 9. Known limitations (for README)

Text-based PDFs only · stance detection may confuse setup differences with disagreement · small eval set, AI-drafted and AI-checked (no independent human review unless the author spot-checks) · single user, no auth.
