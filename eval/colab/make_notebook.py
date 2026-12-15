"""Writes eval/colab/run_on_gpu.ipynb (kept as a script so the notebook's code is reviewable in diffs).

    python eval/colab/make_notebook.py
"""

import json
from pathlib import Path

CELLS = [
    ("md", """# PaperTrail AI — evaluation runs on a Colab GPU

Runs **v1 (bge-small)** and **bge-m3** on the same frozen question sheet, one after the other, on this GPU, then zips the
results for download. Both runs must come from the same device: never compare a Colab run with a CPU run (PLAN.md, v4).

**Before you start:** Runtime → Change runtime type → **T4 GPU**. Then run the cells in order (Runtime → Run all works).

- Setup: about 10 minutes (install, Ollama, model download, papers).
- Each run: roughly 10–20 minutes for ~20 questions.
- Progress is copied to Google Drive every minute, so a disconnect loses at most a minute: re-run all cells and the runs resume.
"""),
    ("md", "## 1. Settings"),
    ("code", """SHEET = "eval/questions_v5.csv"     # frozen sheet; its .lock must be committed
REPO = "https://github.com/tshreya05/PaperTrail_AI.git"
COMMIT = ""                          # optional: a commit to check out ("" = latest main)
RUNS = [                             # (name, settings file) — run in this order
    ("colab-m3-on-v5set", "eval/configs/v1-m3.env"),
    ("colab-m3fusion-on-v5set", "eval/configs/v1-m3-fusion.env"),
]
USE_DRIVE = True                     # keep progress on Google Drive (recommended)
DRIVE_DIR = "/content/drive/MyDrive/papertrail-colab-results"
"""),
    ("md", "## 2. Check the GPU"),
    ("code", """!nvidia-smi --query-gpu=name,memory.total --format=csv || echo "NO GPU: set Runtime -> Change runtime type -> T4 GPU" """),
    ("md", "## 3. Get the code and install it"),
    ("code", """import os, subprocess
if not os.path.exists("/content/PaperTrail_AI"):
    !git clone -q {REPO} /content/PaperTrail_AI
%cd /content/PaperTrail_AI
!git fetch -q origin
!git checkout -q {COMMIT or "origin/main"}
!git log --oneline -1
!pip install -q -e .
"""),
    ("md", "## 4. Start Ollama and download the answer model (qwen2.5:7b, ~4.7 GB)"),
    ("code", """!apt-get -qq install -y zstd > /dev/null
!curl -fsSL https://ollama.com/install.sh | sh > /dev/null
import subprocess, time, urllib.request
ollama = subprocess.Popen(["ollama", "serve"], stdout=open("/content/ollama.log", "w"), stderr=subprocess.STDOUT)
for _ in range(60):
    try:
        urllib.request.urlopen("http://localhost:11434/api/tags", timeout=2); break
    except Exception:
        time.sleep(1)
!ollama pull qwen2.5:7b 2>&1 | tail -1
!ollama list
"""),
    ("md", """## 5. Get the 25 papers and check they are the exact files used on the laptop

If a fingerprint does not match (arXiv sometimes serves a newer version), upload a zip of the laptop's `eval/papers`
folder with the next cell instead."""),
    ("code", """!python eval/download_papers.py
import hashlib, pathlib
def check_papers():
    bad = []
    for line in pathlib.Path("eval/papers.sha256").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        sha, rel = line.split(maxsplit=1)
        p = pathlib.Path("eval") / rel
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            bad.append(rel)
    print("All 25 papers match the laptop's copies." if not bad else f"MISMATCH ({len(bad)}): {bad}\\nUpload papers.zip with the next cell.")
    return not bad
PAPERS_OK = check_papers()
"""),
    ("code", """# Only if the check above failed: upload papers.zip (made on the laptop, see PLAN.md v4 notes).
if not PAPERS_OK:
    from google.colab import files
    import zipfile
    up = files.upload()
    zipfile.ZipFile(next(iter(up))).extractall("eval")
    PAPERS_OK = check_papers()
assert PAPERS_OK, "The papers must match the laptop's copies before running."
"""),
    ("md", "## 6. Check the question sheet is frozen"),
    ("code", """!python eval/validate_questions.py --sheet {SHEET}
import sys; sys.path.insert(0, "eval")
import validate_questions as vq
vq.use_sheet(SHEET); lock = vq.check_lock()
print("Frozen:", lock["sha256"][:12], lock["by_type"])
"""),
    ("md", "## 7. Keep progress on Google Drive (and restore it after a disconnect)"),
    ("code", """import shutil, threading, glob
if USE_DRIVE:
    from google.colab import drive
    drive.mount("/content/drive")
    os.makedirs(DRIVE_DIR, exist_ok=True)
    for src in glob.glob(f"{DRIVE_DIR}/colab-*"):   # restore earlier progress
        dst = f"eval/results/{os.path.basename(src)}"
        if not os.path.exists(dst):
            shutil.copytree(src, dst); print("restored", dst)
    def _sync():
        while True:
            for src in glob.glob("eval/results/colab-*"):
                shutil.copytree(src, f"{DRIVE_DIR}/{os.path.basename(src)}", dirs_exist_ok=True)
            time.sleep(60)
    threading.Thread(target=_sync, daemon=True).start()
    print("Copying eval/results/colab-* to Drive every minute.")
"""),
    ("md", "## 8. Run both configurations (resumes automatically after a disconnect)"),
    ("code", """os.environ["PAPERTRAIL_EMBEDDING_DEVICE"] = "cuda"   # search model on the GPU, for both runs
import json
n_questions = len(vq.load_rows())
for name, config in RUNS:
    done = sorted(glob.glob(f"eval/results/{name}-*"))
    workdir = f"/content/work-{name}"
    if done:
        folder = done[-1]
        lines = [l for l in open(f"{folder}/outputs.jsonl") if l.strip()] if os.path.exists(f"{folder}/outputs.jsonl") else []
        if len(lines) >= n_questions:
            print(f"{name}: complete ({folder})"); continue
        print(f"{name}: resuming {folder} ({len(lines)}/{n_questions} done)")
        !python eval/run_eval.py --sheet {SHEET} --config {config} --workdir {workdir} --resume {folder}
    else:
        !python eval/run_eval.py --sheet {SHEET} --config {config} --workdir {workdir} --name {name}
"""),
    ("md", "## 9. Download the results\n\nBring the zip back to the laptop and tell Claude it is there; labelling happens on the laptop."),
    ("code", """!nvidia-smi --query-gpu=name --format=csv,noheader > eval/results/colab-gpu.txt
!cd eval/results && zip -qr /content/colab-results.zip colab-* colab-gpu.txt
from google.colab import files
files.download("/content/colab-results.zip")
"""),
]


def cell(kind, src):
    lines = src.strip("\n").splitlines(keepends=True)
    if kind == "md":
        return {"cell_type": "markdown", "metadata": {}, "source": lines}
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": lines}


nb = {"nbformat": 4, "nbformat_minor": 5,
      "metadata": {"accelerator": "GPU", "colab": {"gpuType": "T4", "provenance": []},
                   "kernelspec": {"display_name": "Python 3", "name": "python3"}, "language_info": {"name": "python"}},
      "cells": [cell(k, s) for k, s in CELLS]}
out = Path(__file__).with_name("run_on_gpu.ipynb")
out.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"Wrote {out}")
