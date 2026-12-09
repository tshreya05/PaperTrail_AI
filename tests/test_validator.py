import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
import validate_questions as vq  # noqa: E402


def test_split_list():
    assert vq.split_list(" a | b |  | c ") == ["a", "b", "c"]
    assert vq.split_list("") == []


def test_lock_detects_edits_after_freeze(tmp_path, monkeypatch):
    sheet, lock = tmp_path / "questions.csv", tmp_path / "questions.lock"
    sheet.write_text("id,type\nQ001,single\n", encoding="utf-8")
    monkeypatch.setattr(vq, "SHEET", sheet)
    monkeypatch.setattr(vq, "LOCK", lock)

    with pytest.raises(SystemExit, match="not found"):
        vq.check_lock()
    lock.write_text(json.dumps({"sha256": vq.fingerprint()}), encoding="utf-8")
    assert vq.check_lock()["sha256"] == vq.fingerprint()

    sheet.write_text("id,type\nQ001,multi\n", encoding="utf-8")  # a label changed after freezing
    with pytest.raises(SystemExit, match="changed after it was frozen"):
        vq.check_lock()


def test_excel_mangled_ids_are_repaired(tmp_path, monkeypatch):
    papers = tmp_path / "papers"
    for pid in ("1901.02860", "2004.05150", "1409.0473"):
        (papers / pid).mkdir(parents=True)
        (papers / pid / f"{pid}.pdf").write_bytes(b"%PDF")
    monkeypatch.setattr(vq, "PAPERS", papers)
    assert vq.canon_paper("1901.0286") == "1901.02860"  # Excel dropped the trailing zero
    assert vq.canon_paper("1409.0473") == "1409.0473"
    assert vq.canon_paper("9999.1") == "9999.1"  # unknown stays unknown
    assert vq._canon_cell("1901.0286 | 2004.0515") == "1901.02860 | 2004.05150"
    assert vq._canon_cell("2004.0515=supporting | 1409.0473=not_addressing", with_stance=True) == \
        "2004.05150=supporting | 1409.0473=not_addressing"
