# Kiro prompt — PaperTrail AI web UI (match the design mockup)

Copy everything below the line into Kiro. Attach or point Kiro to `docs/design/ui-mockup.webp`.
This supersedes `docs/KIRO_UI_PROMPT.md` (the Streamlit polish prompt).

---

Build a new web frontend for **PaperTrail AI** that matches the design mockup in
`docs/design/ui-mockup.webp` (1536×1024) as closely as possible — layout, spacing,
colours, typography, card styles, icons, and component placement. Open the image first
and keep it open while you work.

PaperTrail AI answers questions about uploaded academic papers with page-level citations,
checks each claim against the passage it cites, and maps how several papers support,
contradict, or don't address a question. The backend (FastAPI, `papertrail/api/main.py`)
already exists and works; you are building the frontend and a few small read-only routes.

## Approach (decided)

- **New app in `web/`:** React 18 + TypeScript + Vite + Tailwind CSS, `lucide-react` icons, `recharts` for the donut and sparkline. No component framework beyond that (no MUI/Chakra), so the look is fully controlled.
- It talks to the FastAPI backend over HTTP only. Enable CORS in the API for `http://localhost:5173`.
- Production: `npm run build` → FastAPI serves `web/dist` at `/` (mount static files after the API routes), so one server on `http://localhost:8000` runs everything. Update `scripts/start.ps1` to build if `web/dist` is missing and open `http://localhost:8000`.
- **Keep `ui/app.py` (Streamlit) untouched** as a fallback.

## Design spec (from the mockup)

**Overall:** sidebar on the left (~244 px), main area on a very light lavender background (`#F5F3FF`) with soft purple glows. Cards are white, `rounded-2xl` (16 px), 1 px border `#ECE7FB`, shadow `0 4px 24px rgba(76, 29, 149, 0.06)`, 24 px padding. Font: **Inter** (headings 700, body 400/500). Base text `#1E1B4B`, secondary `#6B6B8D`.

**Colours:** primary `#5B3FD9` (buttons, active tab underline, links); primary-dark `#4C1D95`; sidebar gradient top `#2A1766` → bottom `#4A2A9E`; active nav pill `rgba(255,255,255,0.14)`; supports green `#22C55E` (pill bg `#DCFCE7`); contradicts red `#EF4444` (pill bg `#FEE2E2`); not addressed amber `#F59E0B` (pill bg `#FEF3C7`); PDF icon red `#EF4444`.

**Sidebar (top to bottom):**
1. Logo: purple open-book icon + "PaperTrail" (white, 22 px bold) + "Research Assistant" (white 70 %, 13 px).
2. Nav, icon + label, 15 px: **Workspace** (active pill), **My Papers**, **Evidence Map**, **Evaluation**, **Settings**.
3. Divider, "Current Workspace" label, a dropdown pill with a purple dot and the workspace name (e.g. "Climate Research Library"), chevron. Selecting changes workspace; the last item is "+ New workspace".
4. "Uploaded Papers (N)" with up to 3 rows: red PDF icon, file title (wrapping), "(N pages)". "View all" link to My Papers if more.
5. Promo card near the bottom (rocket icon, title, body text, primary button) — **content changes, see Honest substitutions**.
6. User row at the very bottom: avatar circle with initial, display name, secondary line, logout icon.

**Top bar (main area):** "Welcome back, {name}! 👋" (32 px bold) with subtitle "Turn your research papers into verified insights." On the right: rounded search box ("Search anything… (e.g. …)", `⌘K` badge), a status icon where the bell is, and the avatar circle.

**Hero card (full width, lavender gradient `#EDE9FE` → `#E9E3FF`, illustration on the right):** small pill "✨ AI-Powered Research Assistant"; headline "**Ask. Verify. Explore.**" with "Explore." in primary purple; body "Get grounded answers with citations, verify claims, and explore cross-paper evidence."; primary button "✨ Start a Research Question →" (focuses the question box). Right side: an illustration of stacked documents with a magnifying glass and sparkles (build it as an inline SVG of your own — no stock art), plus three floating feature chips: ✅ "Cited Answers with Sources", 🛡️ "Claim Verification (Supported / Contradicted)", 🔗 "Cross-Paper Evidence Map".

**Middle row, left (≈ 62 % width): "Ask a Question" card**
- Header: chat icon + "Ask a Question", right "Select Workspace" dropdown.
- Input with sparkle icon, placeholder, and a square primary send button with an arrow.
- Three chip buttons: "Compare findings across papers", "Verify this claim", "Show contradictory views".
- Tabs (underline style): **Answer**, **Claim Verification**, **Cross-Paper Evidence Map**, **Sources (N)**, and an **Export** dropdown on the right.
- Answer tab: green banner "✅ Answer grounded in N sources • with page citations"; answer paragraph with inline citations rendered as purple links "[Paper 1, p. 4]" (click → opens that source); right side a 180×180 rounded image; below, "💡 Key Takeaways" with bullet points; bottom a pager "‹ 1 / 4 ›" and source chips "Paper 1 p.4", "Paper 2 p.7", …

**Middle row, right (≈ 38 %): "Cross-Paper Evidence Map" card**
- Header: network icon + title, "View Details →" link (opens the Evidence Map page).
- Donut chart (green arc on light grey) with big "NN%" and "Support (overall)" in the centre; legend to the right: Supports / Contradicts / Not Addressed with counts.
- Three paper rows, each a tinted rounded card (green/red/amber tint matching stance): coloured document icon, "Paper N" bold, paper title, italic quote "“…”" and "• p. N", stance pill on the right, chevron.

**Bottom row (three cards):** "Your Research Activity" (three stat tiles + sparkline), "Quick Actions" (three icon tiles: Upload Papers, View Reports, Explore Insights), and a promo card on the right. **The stat contents and promo change — see below.**

**Responsiveness:** designed for ≥ 1280 px wide; at < 1100 px stack the middle row; sidebar collapses to icons < 900 px.

## Data mapping (what each element shows)

| Element | Source |
|---|---|
| Workspace dropdown, Uploaded Papers | `GET /workspaces`, `GET /workspaces/{id}/documents` |
| Ask | `POST /workspaces/{id}/ask` `{question, verify: true, policy: "flag"}` — read the exact response shape in `papertrail/answer/generate.py` (`Answer.to_dict`) |
| Answer text | `final_answer`; render `[n]` markers as "[Paper k, p. N]" links using `citations[n]` (number papers in order of first citation) |
| Green banner | `citations.length` sources; if `verification` has unsupported/contradicted claims, use an amber banner: "N of M claims could not be verified — tagged in the answer" |
| Image next to the answer | **the rendered PDF page of the first citation** (new route below), not a stock photo |
| Key Takeaways | the claims labelled `supported` (verbatim `claims[].text`), titled "Key Takeaways (verified claims)" |
| Pager 1/4 + source chips | step through `citations`; chip click shows that passage + page image |
| Claim Verification tab | each claim with ✅/⚠️/❌ label, its citations, the cited passage text; the verifier's `reason` shown smaller and secondary (it is often unreliable) |
| Sources tab | every citation: paper title, page, section, passage text, page image |
| Export | client-side Markdown download: question, answer with citations, sources list |
| Evidence map card / page | `POST /workspaces/{id}/evidence-map` `{question, k: 4, document_ids}`; `papers[]` → rows (stance, quote, `passage.page`, `reason`, `source`) |
| Donut "Support" | `supporting ÷ (supporting + contradicting)` among papers that address the question; label it "**Support among papers that address it**" (tooltip explains). If none address it, show "—" |
| Chips | "Compare findings across papers" → run the evidence map for the typed question; "Verify this claim" → run the evidence map with the typed text as a claim; "Show contradictory views" → evidence map, then filter to contradicting |
| Search box | `POST /workspaces/{id}/search` → dropdown of top passages (paper, page, snippet); `⌘K`/`Ctrl+K` focuses it |
| Evaluation page | official metrics from the reportable run (new route below), with the run folder name shown |

## Honest substitutions (do these instead of copying the mockup literally)

The mockup contains placeholder content that would be false in this project. Keep the **visual slot and style**, change the content:

1. **"92% Avg Accuracy" and the other activity stats** → real counts only: "Questions Asked" (runs in this workspace), "Papers Analyzed" (documents), "Claims Verified" (sum of verified claims). Sparkline = questions per day from runs. **Never show an accuracy number in the app** except on the Evaluation page, sourced from the official metrics file.
2. **"Upgrade to Pro" (sidebar and bottom-right cards, "Go Pro" button)** → there is no paid tier. Sidebar promo becomes "How it works" (runs locally on your computer; answers take a few minutes; text PDFs only) with a "Learn more" button opening an About panel. Bottom-right becomes "Runs 100 % locally" (model name from `/health`, privacy note) with a "View limitations" button.
3. **Bell with red dot** → model status indicator: green dot "Model ready" from `/health` (and an amber "Busy" while a request runs). No notifications system.
4. **Stock city photo** → the cited PDF page image (see data mapping).
5. **User "Shreya Tiwari / shreya@email.com"** → single local user, no accounts: display name comes from Settings (stored in `localStorage`, default "Researcher"); the second line shows the workspace or "Local session"; the logout icon becomes "Settings". Don't hardcode a person's name or email.
6. **"View Reports" / "Explore Insights" quick actions** → "View Evaluation" (Evaluation page) and "Evidence Map" (Evidence Map page). "Upload Papers" opens the upload dialog.
7. **Example placeholder text** ("How do urban green spaces affect temperature?", "Climate Research Library") may stay as placeholders, but example questions offered as buttons must **not** come from `eval/questions.csv` (the frozen evaluation set).

## Backend additions (small, read-only, with pytest tests)

- CORS for `http://localhost:5173`; serve `web/dist` at `/` when it exists.
- `GET /documents/{id}/pages/{n}.png?zoom=1.5` — render page `n` of `data/files/<sha256>.pdf` with PyMuPDF; 404 for a bad id or page; cache rendered PNGs under `data/pages/`.
- `GET /workspaces/{id}/runs?limit=50` — recent runs (id, question, mode, created_at, latency_ms, claim counts) from the existing `runs` table, for the activity card.
- `GET /evaluation/latest` — the newest folder in `eval/results/` whose `config.json` has `"reportable": true` and which has `metrics.json`; return its metrics plus the folder name. 404 if none. The Evaluation page shows these numbers with the run folder name and model, and links each limitation in `eval/FAILURES.md`.

## Behaviour that must be right

- **Slow local model:** a verified answer takes 2–5 minutes, an evidence map about 2 minutes per paper. Show an in-place progress state (spinner + elapsed time + step text like "Retrieving passages → Drafting answer → Checking claims"), keep the previous result visible, disable send while a request runs, no client timeout under 30 minutes.
- **Refusals:** show a neutral card ("No relevant passage found in this workspace" vs "The passages found don't answer this") instead of an answer.
- **Rule-labelled stances** (`source` starts with `rule:`): grey the row slightly and show the reason in plain words.
- Uploads: drag-and-drop or picker, PDF only, show per-file progress and the API's error message (e.g. scanned PDF rejected).
- Keyboard accessible, visible focus rings, colour is never the only signal (stance pills have text).

## Constraints

- The frontend must **only** use the HTTP API. Never read `data/` or the SQLite file directly (Qdrant runs embedded: one process per data folder).
- Don't change answering, verification, retrieval, or stance logic. Don't touch `eval/questions.csv` or `eval/questions.lock`.
- Keep all existing tests passing (`.\.venv\Scripts\python -m pytest -q`, currently 89).
- Windows + PowerShell; Node 24 is installed; Python 3.14 in `.venv`.

## Tests and checks

- **Backend:** pytest for the page-image route, runs route, evaluation route, CORS header.
- **Frontend:** Vitest + React Testing Library with a mocked API: answer renders with citation links and verified-claims list; amber banner when claims are unverified; evidence card donut and rows; refusal card; progress state while a request is pending; no element contains the text "Pro", "Upgrade", or a hardcoded accuracy percentage.
- **Visual check:** Playwright screenshot of the dashboard at 1536×1024 with a fixture (mocked API returning a 3-paper workspace, one answer, one evidence map). Put it side by side with `docs/design/ui-mockup.webp` in `docs/design/comparison.png` and fix differences in layout, spacing, colours, and typography until they match closely (content differs only where the substitutions above require it).

## Done when

- `.\scripts\start.ps1` opens `http://localhost:8000` with the new UI, and a user can: pick or create a workspace, upload PDFs, ask a question and see the cited answer with page image and verified claims, switch tabs, run the evidence map, and open the Evaluation page.
- The Playwright comparison image shows a close match to the mockup.
- All Python and frontend tests pass; no fabricated numbers, no paid-tier UI, no hardcoded personal details.
