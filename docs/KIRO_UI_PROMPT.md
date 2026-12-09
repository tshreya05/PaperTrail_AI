# Kiro prompt — PaperTrail AI UI

Copy everything below the line into Kiro.

---

Improve the Streamlit UI of **PaperTrail AI** (`ui/app.py`). It is a research assistant for
uploaded academic papers: it answers questions with page-level citations, checks each claim
against the passage it cites, and builds a cross-paper evidence map (each paper labelled
supporting / contradicting / not addressing). The UI is the first thing a recruiter sees,
so it must be clear, honest about what the system is doing, and work in about 2 minutes.

## What exists now

- `ui/app.py` — basic Streamlit app, working and tested:
  - **Sidebar:** create/select workspace, upload PDFs, list papers (title, pages, chunks).
  - **Ask tab:** question → answer (`final_answer`), "Verify claims" toggle, flag/remove policy, sources as expanders (title, page, section, passage text), claim check list with labels.
  - **Evidence map tab:** question, optional paper filter → one card per paper with stance badge, quote, reason, deciding passage.
- `tests/test_ui.py` — Streamlit `AppTest` tests with a fake API (no server, no model). Buttons use stable keys (`ask_btn`, `map_btn`).
- `scripts/start.ps1` — checks Ollama, starts the API (port 8000) in a new window, opens the UI (port 8501).
- Backend: FastAPI in `papertrail/api/main.py`. Read it for the exact JSON shapes. Key routes:
  - `GET/POST /workspaces`, `GET /workspaces/{id}/documents`, `POST /workspaces/{id}/documents` (multipart `file`), `DELETE /documents/{id}`, `GET /documents/{id}/chunks`
  - `POST /workspaces/{id}/ask` `{question, verify, policy}` → `answer` (draft), `answer_flagged`, `answer_verified`, `final_answer`, `refused`, `citations[]`, `claims[]` (label, reason, citations), `verification`, `latency_ms`, `top_score`
  - `POST /workspaces/{id}/evidence-map` `{question, k, document_ids}` → `papers[]` (stance, quote, reason, passage{page,text}, source), `counts`, `latency_ms`
- Original PDFs are stored at `data/files/<sha256>.pdf` (`sha256` is on each document).

## Constraints (do not break)

1. **The UI talks only to the API over HTTP.** Never import `papertrail.db` or open `data/` from the UI: Qdrant runs embedded and allows one process per data folder.
2. **The model is local and slow** (Ollama `qwen2.5:7b` on CPU, ~3 tokens/s): a verified answer takes 2–5 minutes, an evidence map ~2 minutes per paper. Never hide this; keep long timeouts (the app uses 1800 s).
3. **Be honest in the UI.** Don't present verifier reasons as proof (they are often unreliable): the cited passage is the evidence, the reason is secondary. Don't show any accuracy numbers in the UI.
4. **Example questions must not come from `eval/questions.csv`** (the frozen evaluation set). Running the system on evaluation questions before reporting would contaminate it.
5. Keep it **Streamlit** and simple. No auth, no new frameworks, no new backend features beyond the page-image route below. Windows + PowerShell, Python 3.14 in `.venv`.
6. **Keep tests green** (`.\.venv\Scripts\python -m pytest -q`, currently 84 passing). Add `AppTest` tests for new UI behaviour, and API tests for the new route. Don't weaken existing tests.

## Tasks

1. **Cited page viewer.** Add an API route `GET /documents/{id}/pages/{n}.png` that renders page `n` of the stored PDF with PyMuPDF (sensible zoom, cached; 404 for bad id/page), with a test. In the Ask tab, each source expander shows the page image under the passage text. Same for the evidence map's "Deciding passage".
2. **Highlight the cited passage on the page image** if easy (PyMuPDF `page.search_for` on the first ~10 words of the passage text, draw a translucent box). Skip it if unreliable.
3. **Demo workspace loader.** `scripts/load_demo.py` (run while the API is up) creates a "Demo" workspace through the API and uploads: 1706.03762, 1804.09849, 1901.10430, 1905.10650, 1902.10186, 1908.04626 from `eval/papers/<id>/<id>.pdf`. Idempotent (duplicates are fine, the API dedupes). Mention it in the UI's empty state.
4. **Example questions as buttons** (not evaluation questions), e.g. for the demo set:
   - Ask: "What does multi-head attention let the model do?", "How does RNMT+ combine recurrent and Transformer components?", "What counterfactual test do Jain and Wallace use?"
   - Evidence map: "Do recurrent models still compete with Transformers in translation?", "Can convolutions replace self-attention without losing quality?"
   Before adding any example, check it is not the same question as one in `eval/questions.csv`, even if worded differently.
   Clicking fills the question box (don't auto-run; runs are slow).
5. **Better waiting experience.** Show an elapsed-time counter or clear step text during long calls (e.g. "Retrieving → Drafting answer → Checking claims"), and keep the last result visible. Disable the buttons while a call runs to prevent double submits.
6. **Answer view polish.** Make `[n]` markers easy to map to sources (e.g. source cards numbered to match). Show the flagged tags (`[unsupported]`, `[contradicted]`) visually distinct. Keep "Answer as drafted, before verification" as an expander. For refusals, explain briefly why (no relevant passage vs. passages didn't contain the answer).
7. **Evidence map polish.** A compact summary table at the top (paper · stance · page), then the cards. Grey out papers labelled by a rule (`source` starting with `rule:`), and show the rule in plain words (e.g. "below relevance threshold", "evidence describes other papers' work").
8. **Paper management.** In the sidebar, a small delete button per paper (with a confirm step) using `DELETE /documents/{id}`.
9. **About panel.** A short "How it works / limitations" expander: local model and speed; text PDFs only; claim checks and stances can be wrong; the cited passage is what to trust.

## Done when

- `.\scripts\start.ps1` plus `python scripts\load_demo.py` gives a working walkthrough: demo workspace → ask an example question → answer with numbered sources and page images → claim check → evidence map with a summary table.
- All tests pass, including new ones for the page route, demo loader (with a fake API), example-question buttons, and rule-labelled stances.
- No accuracy numbers anywhere in the UI; no evaluation questions used as examples.
