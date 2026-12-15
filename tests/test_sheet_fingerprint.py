import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
import validate_questions as vq  # noqa: E402


def test_fingerprint_ignores_line_endings(tmp_path, monkeypatch):
    rows = "id,type,question\nQ1,single,What is it?\nQ2,unanswerable,Why?\n"
    crlf, lf = tmp_path / "crlf.csv", tmp_path / "lf.csv"
    crlf.write_bytes(rows.replace("\n", "\r\n").encode())
    lf.write_bytes(rows.encode())
    monkeypatch.setattr(vq, "SHEET", crlf)
    a = vq.fingerprint()
    monkeypatch.setattr(vq, "SHEET", lf)
    assert vq.fingerprint() == a


def test_fingerprint_still_sees_a_changed_answer(tmp_path, monkeypatch):
    sheet = tmp_path / "s.csv"
    sheet.write_bytes(b"id,expected_answer\r\nQ1,6\r\n")
    monkeypatch.setattr(vq, "SHEET", sheet)
    a = vq.fingerprint()
    sheet.write_bytes(b"id,expected_answer\r\nQ1,8\r\n")
    assert vq.fingerprint() != a
