# PaperTrail AI

**Ask questions about your research papers and get answers you can check.**

PaperTrail is a private research assistant for a collection of PDF papers. Every sentence it writes cites a paper and a page, each claim is checked against the passage it cites, and for questions that span several papers it shows which papers agree, which disagree and which don't address the question. If the papers don't answer a question, it says so instead of guessing.

It runs entirely on your own computer: a local language model, local search, no cloud API. Your papers never leave the machine.

## Purpose

General chatbots answer questions about papers fluently, but you can't tell which parts came from the paper and which were made up. For research, an answer you can't trace back to its source is not worth much. PaperTrail makes every answer traceable to an exact passage.

## Features

- **Cited answers:** each sentence cites its paper and page, with the quoted passage one click away.
- **Claim checks:** the answer is split into claims, and each is checked against the passage it cites; unsupported claims are flagged.
- **Evidence map:** for one question, each paper is searched on its own and labelled *supporting*, *contradicting* or *not addressing*, with the quote that decided it.
- **Refuses when unsure:** when the retrieved passages don't hold the answer, it declines rather than inventing one.
- **Fully local and logged:** works offline; every question, retrieved passage, answer and setting is recorded.

## Architecture

```mermaid
flowchart LR
    PDF[PDF upload] --> Parse[Parse pages<br/>column-aware, headings]
    Parse --> Chunk[Chunks ≤400 tokens<br/>never cross a page or section]
    Chunk --> Store[(SQLite + embedded Qdrant<br/>bge-m3 embeddings)]
    Q[Question] --> Retrieve[Retrieve top passages<br/>vector search]
    Store --> Retrieve
    Retrieve -->|best match too weak| Refuse[Refuse]
    Retrieve --> Answer[Answer: quote, then cite<br/>local LLM, JSON-constrained]
    Answer --> Split[Split into claims]
    Split --> Verify[Check each claim<br/>against its cited passage]
    Verify --> Out[Answer with flagged claims]
    Q --> PerPaper[Retrieve per paper]
    Store --> PerPaper
    PerPaper --> Stance[Stance per paper]
    Stance --> Map[Evidence map]
```

1. **Ingest:** PDFs are parsed page by page (two-column aware) and split into chunks that never cross a page or section boundary.
2. **Index:** chunks are embedded with `bge-m3` and stored in an embedded Qdrant vector store, with metadata in SQLite. If the embedding model is changed, stored papers are re-indexed automatically on the next start.
3. **Retrieve:** the question is matched against the chunks; if even the best match is weak, the question is refused.
4. **Answer:** the model writes each sentence by first copying a short exact quote from a passage, then citing it. Code checks the quote exists and repairs wrong citations.
5. **Verify:** each claim is checked against its cited passage and flagged if unsupported.
6. **Evidence map:** each paper is searched separately and its stance on the question is decided from yes / no / unclear answers.

## Tech stack

| Layer | Technology |
|---|---|
| Language model | Qwen2.5-7B-Instruct via [Ollama](https://ollama.com) (local, CPU) |
| Embeddings | BAAI/bge-m3 (sentence-transformers); BAAI/bge-small-en-v1.5 as a faster option |
| Search | Qdrant (embedded) for vector search; optional BM25 keyword search |
| Storage | SQLite |
| Backend | Python 3.11+, FastAPI, Pydantic |
| PDF parsing | PyMuPDF |
| Frontend | React, TypeScript, Tailwind CSS (Vite); Streamlit fallback UI |
| Testing | pytest, Vitest |

## Getting started (Windows, PowerShell)

You need Python 3.11+, Node.js 18+ and Ollama.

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

The start script checks that Ollama is running, builds the web UI the first time, starts the server and opens **http://localhost:8000**. Create a workspace, upload text-based PDFs and ask a question.

The first start downloads the embedding model (bge-m3, about 2.2 GB). On a CPU, indexing takes roughly a minute per paper; asking a question takes a few minutes. For faster indexing set `PAPERTRAIL_EMBEDDING_MODEL=BAAI/bge-small-en-v1.5` (about 5 seconds per paper; it found the right passages less often in our evaluation).

Settings go in a `.env` file as `PAPERTRAIL_<NAME>=value`; the full list with defaults is in [`papertrail/config.py`](papertrail/config.py).

## Project layout

```
papertrail/   ingest (parsing, chunking) · retrieval (embeddings, Qdrant, BM25) · answer · verify · evidence · api
web/          React + TypeScript + Tailwind UI (served by the server at /)
ui/           Streamlit fallback UI
eval/         evaluation questions, scripts and results
tests/        pytest suite
```

## Acknowledgements

Models: [Qwen2.5-7B-Instruct](https://ollama.com/library/qwen2.5), [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) and [BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5). The evaluation papers are public arXiv preprints by their authors; their PDFs are not redistributed here.
