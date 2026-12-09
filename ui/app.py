"""PaperTrail AI — basic Streamlit UI.

Talks only to the FastAPI backend (embedded Qdrant allows one process per data folder,
so the UI must never open the database itself).

    streamlit run ui/app.py          # API expected at http://localhost:8000
    PAPERTRAIL_API=http://host:port streamlit run ui/app.py
"""

import os

import httpx
import streamlit as st

API = os.environ.get("PAPERTRAIL_API", "http://localhost:8000").rstrip("/")
LLM_TIMEOUT = 1800  # seconds: a verified answer takes minutes on CPU

STANCE_BADGE = {"supporting": "🟢 supporting", "contradicting": "🔴 contradicting", "not_addressing": "⚪ not addressing"}
LABEL_BADGE = {"supported": "✅ supported", "unsupported": "⚠️ unsupported", "contradicted": "❌ contradicted"}

st.set_page_config(page_title="PaperTrail AI", page_icon="📄", layout="wide")


# --- API helpers ------------------------------------------------------------


def api(method: str, path: str, timeout: float = 60, **kwargs):
    try:
        r = httpx.request(method, f"{API}{path}", timeout=timeout, **kwargs)
    except httpx.HTTPError as e:
        st.error(f"Cannot reach the PaperTrail API at {API} ({e.__class__.__name__}). Is it running?")
        st.stop()
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        st.error(f"{r.status_code}: {detail}")
        return None
    return r.json() if r.content else {}


def check_api() -> dict:
    try:
        return httpx.get(f"{API}/health", timeout=5).json()
    except httpx.HTTPError:
        st.title("📄 PaperTrail AI")
        st.error(f"The API is not running at {API}.")
        st.code(".\\scripts\\start.ps1", language="powershell")
        st.caption("Or start the API alone: .\\.venv\\Scripts\\python -m uvicorn papertrail.api.main:app")
        st.stop()


# --- Sidebar: workspace and papers -----------------------------------------


def sidebar() -> str | None:
    st.sidebar.title("📄 PaperTrail AI")
    workspaces = api("GET", "/workspaces") or []
    names = {w["name"]: w["id"] for w in workspaces}

    with st.sidebar.expander("New workspace", expanded=not workspaces):
        new_name = st.text_input("Name", key="new_ws")
        if st.button("Create", disabled=not new_name.strip()):
            ws = api("POST", "/workspaces", json={"name": new_name.strip()})
            if ws:
                st.session_state["ws_id"] = ws["id"]
                st.rerun()

    if not workspaces:
        st.sidebar.info("Create a workspace to start.")
        return None

    ids = list(names.values())
    current = st.session_state.get("ws_id")
    index = ids.index(current) if current in ids else 0
    choice = st.sidebar.selectbox("Workspace", list(names), index=index)
    ws_id = names[choice]
    st.session_state["ws_id"] = ws_id

    st.sidebar.subheader("Papers")
    uploads = st.sidebar.file_uploader("Add PDFs", type=["pdf"], accept_multiple_files=True, key=f"up_{ws_id}")
    if uploads and st.sidebar.button(f"Upload {len(uploads)} file(s)"):
        for f in uploads:
            with st.sidebar.status(f"Indexing {f.name}…"):
                doc = api("POST", f"/workspaces/{ws_id}/documents", timeout=600,
                          files={"file": (f.name, f.getvalue(), "application/pdf")})
            if doc:
                note = "already in workspace" if doc.get("duplicate") else f"{doc['n_chunks']} chunks"
                st.sidebar.success(f"{doc['title'][:40]} — {note}")

    docs = api("GET", f"/workspaces/{ws_id}/documents") or []
    if not docs:
        st.sidebar.caption("No papers yet. Text-based PDFs only (scanned PDFs are rejected).")
    for d in docs:
        st.sidebar.markdown(f"**{d['title'][:60]}**  \n{d['n_pages']} pages · {d['n_chunks']} chunks")
    return ws_id


# --- Ask tab ---------------------------------------------------------------


def ask_tab(ws_id: str) -> None:
    question = st.text_input("Ask a question about the papers in this workspace", key="ask_q",
                             placeholder="e.g. What share of input tokens does BERT mask during pre-training?")
    c1, c2, _ = st.columns([2, 3, 2])
    verify = c1.toggle("Verify claims", value=True, help="Check each claim against the passage it cites (slower).")
    policy = c2.radio("Unverified claims", ["flag", "remove"], horizontal=True, disabled=not verify,
                      help="flag: keep and tag them · remove: show only supported claims")
    if st.button("Ask", type="primary", disabled=not question.strip(), key="ask_btn"):
        with st.spinner("Running the local model… a verified answer takes about 2–5 minutes on CPU."):
            st.session_state["answer"] = api("POST", f"/workspaces/{ws_id}/ask", timeout=LLM_TIMEOUT,
                                             json={"question": question.strip(), "verify": verify, "policy": policy})

    a = st.session_state.get("answer")
    if not a:
        return
    st.divider()
    st.caption(f"Q: {a['question']}  ·  {a['latency_ms'] / 1000:.0f}s"
               + (f"  ·  best match score {a['top_score']:.2f}" if a.get("top_score") is not None else ""))
    if a["refused"]:
        st.info(a["final_answer"])
        return

    st.markdown(f"### Answer\n{a['final_answer']}")
    v = a.get("verification")
    if v:
        st.caption(f"Claims: {v['supported']} supported · {v['unsupported']} unsupported · {v['contradicted']} contradicted")
        if a["final_answer"] != a["answer"]:
            with st.expander("Answer as drafted, before verification"):
                st.write(a["answer"])

    st.markdown("#### Sources")
    for c in a["citations"]:
        section = c["section"].split(" > ")[-1] if c["section"] else ""
        with st.expander(f"[{c['n']}] {c['document_title']} — page {c['page']}" + (f" — {section}" if section else "")):
            st.write(c["text"])

    if a.get("claims"):
        st.markdown("#### Claim check")
        st.caption("Each claim is checked only against the passages it cites. The verifier's written reasons can be "
                   "unreliable; read the cited passage to judge.")
        for c in a["claims"]:
            cites = "".join(f"[{n}]" for n in c["citations"]) or "(no citation)"
            st.markdown(f"- {LABEL_BADGE.get(c['label'], c['label'])} — {c['text']} {cites}")
            with st.expander("Verifier's reason", expanded=False):
                st.caption(c["reason"])


# --- Evidence map tab ------------------------------------------------------


def evidence_tab(ws_id: str) -> None:
    question = st.text_input("Question to map across papers", key="map_q",
                             placeholder="e.g. Is Reformer faster than the standard Transformer?")
    st.caption("Each paper is searched and judged separately: supporting (its own findings say yes), "
               "contradicting (they say no), or not addressing. One model call per relevant paper — "
               "about 2 minutes per paper on CPU.")
    docs = api("GET", f"/workspaces/{ws_id}/documents") or []
    picked = st.multiselect("Papers (default: all)", [d["title"] for d in docs], key="map_docs")
    ids = [d["id"] for d in docs if d["title"] in picked] or None
    if st.button("Build evidence map", type="primary", disabled=not question.strip(), key="map_btn"):
        n = len(ids or docs)
        with st.spinner(f"Judging {n} paper(s)… roughly {2 * n} minutes."):
            st.session_state["map"] = api("POST", f"/workspaces/{ws_id}/evidence-map", timeout=LLM_TIMEOUT,
                                          json={"question": question.strip(), "document_ids": ids})

    m = st.session_state.get("map")
    if not m:
        return
    st.divider()
    counts = m["counts"]
    st.caption(f"Q: {m['question']}  ·  {m['latency_ms'] / 1000:.0f}s  ·  "
               f"{counts['supporting']} supporting · {counts['contradicting']} contradicting · {counts['not_addressing']} not addressing")
    for p in m["papers"]:
        page = f"page {p['passage']['page']}" if p.get("passage") else ""
        with st.container(border=True):
            st.markdown(f"**{p['title']}** — {STANCE_BADGE.get(p['stance'], p['stance'])}  {page}")
            if p["quote"]:
                st.markdown(f"> {p['quote']}")
            st.caption(p["reason"])
            if p.get("passage"):
                with st.expander("Deciding passage"):
                    st.write(p["passage"]["text"])


# --- Page ------------------------------------------------------------------


health = check_api()
ws_id = sidebar()
st.sidebar.divider()
st.sidebar.caption(f"Model: {health.get('llm_model')} · embeddings: {health.get('embedding_model')}")
if ws_id:
    tab_ask, tab_map = st.tabs(["Ask", "Evidence map"])
    with tab_ask:
        ask_tab(ws_id)
    with tab_map:
        evidence_tab(ws_id)
else:
    st.title("📄 PaperTrail AI")
    st.write("Cited answers, claim checks, and a cross-paper evidence map for your own papers. "
             "Create a workspace in the sidebar, then add PDFs.")
