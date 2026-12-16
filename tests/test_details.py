"""Paper details: date, venue and authors read from a paper's first pages."""

import csv
from pathlib import Path

import pymupdf
import pytest

from papertrail.answer.details import REFUSAL_NO_DETAILS, detail_fields
from papertrail.ingest import details as D

ROOT = Path(__file__).resolve().parent.parent


# --- Which questions are detail questions ----------------------------------------------------


@pytest.mark.parametrize("q, fields", [
    ("When were both the papers published?", ["date"]),
    ("when was BERT published", ["date"]),
    ("What year was the Transformer paper released?", ["date"]),
    ("What is the publication date of each paper?", ["date"]),
    ("Which conference was it published at?", ["venue"]),
    ("Where were these papers published?", ["venue"]),
    ("Who wrote these papers?", ["authors"]),
    ("Who are the authors of BERT?", ["authors"]),
    ("When and where was it published, and who wrote it?", ["date", "venue", "authors"]),
])
def test_detail_questions(q, fields):
    assert detail_fields(q) == fields


@pytest.mark.parametrize("q", [
    "What do the authors of BERT propose?",
    "Why do the authors think attention is not explanation?",
    "How does the Transformer use attention?",
    "What BLEU score was published for the big model?",
    "When was dropout used during training?",
])
def test_content_questions_are_not_detail_questions(q):
    assert detail_fields(q) == []


def test_no_evaluation_question_is_routed_to_details():
    """Earlier evaluation runs stay reproducible: none of their questions takes the new path."""
    for sheet in sorted((ROOT / "eval").glob("questions*.csv")):
        with sheet.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                assert detail_fields(row["question"]) == [], (sheet.name, row["question"])


# --- Reading the first pages -------------------------------------------------------------------


def kinds(text: str, page: int = 1) -> dict[str, D.Fact]:
    return {f.kind: f for f in D._patterns(text, page)}


def test_acm_publication_date_and_journal():
    f = kinds("https://doi.org/10.1145/3561048\nACM Computing Surveys, Vol. 55, No. 9, Article 194. "
              "Publication date: January 2023.")["publication_date"]
    assert (f.value, f.year, f.extra["venue"]) == ("January 2023", "2023", "ACM Computing Surveys, Vol. 55, No. 9")


def test_conference_lines():
    assert kinds("Published as a conference paper at ICLR 2015\nTITLE")["conference"].value == "ICLR 2015"
    f = kinds("31st Conference on Neural Information Processing Systems (NIPS 2017), Long Beach, CA, USA.")["conference"]
    assert f.year == "2017" and f.value.startswith("31st Conference")


def test_proceedings_only_on_page_one():
    line = "Proceedings of the 37 th International Conference on Machine Learning, Vienna, Austria, PMLR 108, 2020."
    assert "conference" in kinds(line, 1)
    assert "conference" not in kinds(line, 2)  # later pages may be references to other papers


def test_springer_book_series_and_copyright():
    k = kinds("c\n⃝The Author(s) 2022\nA. Holzinger et al. (Eds.): xxAI 2020, LNAI 13200, pp. 13–38, 2022.")
    assert (k["book_series"].value, k["book_series"].year) == ("xxAI 2020, LNAI 13200", "2022")
    assert k["copyright"].value == "2022"


def test_arxiv_stamp_gives_first_posting_month_and_version():
    f = kinds("arXiv:1409.0473v7  [cs.CL]  19 May 2016")["arxiv"]
    assert f.value == "September 2014"
    assert f.extra == {"id": "1409.0473", "version": "v7", "version_date": "19 May 2016"}


def test_date_under_the_title():
    assert kinds("ROFORMER\nJianlin Su\nNovember 9, 2023\nABSTRACT\nPosition encoding ...")["date_line"].value == "November 9, 2023"
    assert "date_line" not in kinds("TITLE\nABSTRACT\nIn a study from March 3, 2020 we ...")  # only before the abstract


def test_author_names_must_be_printed_and_not_the_title():
    front = "Attention Is All You Need\nAshish Vaswani∗\nGoogle Brain\nNoam Shazeer∗\n"
    assert D._printed("Ashish Vaswani", front, "Attention Is All You Need")
    assert not D._printed("Jane Doe", front, "Attention Is All You Need")
    assert not D._printed("Attention Is", front, "Attention Is All You Need")
    assert D._split_names("RUDRESH DWIVEDI, DEVAM DAVE, and HET NAIK") == ["Rudresh Dwivedi", "Devam Dave", "Het Naik"]


# --- Answering through the API ---------------------------------------------------------------------


def paper(path: Path, title: str, lines: list[str], author_property: str = "") -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), title, fontsize=18, fontname="hebo")
    y = 100
    for line in [*lines, "Abstract", "Transformers replace recurrence with attention in this tiny paper."]:
        page.insert_text((72, y), line, fontsize=10, fontname="helv")
        y += 18
    if author_property:
        doc.set_metadata({"author": author_property})
    doc.save(path)
    return path


@pytest.fixture
def workspace(api, tmp_path):
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    a = paper(tmp_path / "a.pdf", "Alpha Networks", ["Ada Lovelace and Alan Turing",
              "Published as a conference paper at ICLR 2019"], "Ada Lovelace, Alan Turing")
    b = paper(tmp_path / "b.pdf", "Beta Models", ["Grace Hopper", "arXiv:2104.09864v5 [cs.CL] 8 Nov 2023"])
    for p in (a, b):
        with p.open("rb") as f:
            assert api.post(f"/workspaces/{ws}/documents", files={"file": (p.name, f, "application/pdf")}).status_code == 201
    return ws


def ask(api, ws, q):
    r = api.post(f"/workspaces/{ws}/ask", json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()


def test_dates_are_answered_with_a_citation_to_the_printed_line(api, workspace, monkeypatch):
    from papertrail import llm

    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: pytest.fail("no model call for dates"))
    a = ask(api, workspace, "When were both the papers published?")
    assert not a["refused"]
    assert '"Alpha Networks" was published at ICLR 2019.' in a["final_answer"]
    assert '"Beta Models" was first posted on arXiv in April 2021 (arXiv:2104.09864)' in a["final_answer"]
    assert [c["text"] for c in a["citations"]] == ["Published as a conference paper at ICLR 2019",
                                                    "arXiv:2104.09864v5 [cs.CL] 8 Nov 2023"]
    assert all(c["page"] == 1 for c in a["citations"])
    assert a["verification"]["all_supported"] and {c["source"] for c in a["claims"]} == {"rule:paper_details"}


def test_named_paper_only(api, workspace):
    a = ask(api, workspace, "When was Beta Models published?")
    assert "Beta Models" in a["final_answer"] and "Alpha Networks" not in a["final_answer"]


def test_authors_from_pdf_property_or_model_and_only_printed_names(api, workspace, monkeypatch):
    from papertrail import llm
    from papertrail.ingest.details import AuthorsOut

    calls = []

    def fake(system, user, output, **k):
        calls.append(user)
        return AuthorsOut(authors=["Grace Hopper", "Invented Person"])

    monkeypatch.setattr(llm, "complete_json", fake)
    a = ask(api, workspace, "Who wrote these papers?")
    assert '"Alpha Networks" is by Ada Lovelace and Alan Turing.' in a["final_answer"]  # PDF property, no model call
    assert '"Beta Models" is by Grace Hopper.' in a["final_answer"]  # the invented name is not printed: dropped
    assert len(calls) == 1
    ask(api, workspace, "Who wrote these papers?")
    assert len(calls) == 1  # stored after the first time


def test_model_outage_is_reported_and_retried(api, workspace, monkeypatch):
    from papertrail import llm

    def down(*a, **k):
        raise ConnectionError("down")

    monkeypatch.setattr(llm, "complete_json", down)
    a = ask(api, workspace, "Who wrote Beta Models?")
    assert not a["refused"] and "could not be read just now" in a["final_answer"]

    from papertrail.ingest.details import AuthorsOut

    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: AuthorsOut(authors=["Grace Hopper"]))
    assert '"Beta Models" is by Grace Hopper.' in ask(api, workspace, "Who wrote Beta Models?")["final_answer"]


def test_nothing_stated_is_a_refusal(api, tmp_path):
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    p = paper(tmp_path / "c.pdf", "Gamma Study", ["Some Author"])
    with p.open("rb") as f:
        api.post(f"/workspaces/{ws}/documents", files={"file": (p.name, f, "application/pdf")})
    a = ask(api, ws, "When was it published?")
    assert a["refused"] and a["refusal_reason"] == REFUSAL_NO_DETAILS


def test_setting_off_uses_normal_search(api, workspace, monkeypatch):
    from papertrail.answer import generate
    from papertrail.config import get_settings

    searched = []
    monkeypatch.setattr(get_settings(), "paper_details", False)
    monkeypatch.setattr(generate, "retrieve", lambda *a, **k: searched.append(1) or [])
    a = ask(api, workspace, "When were both the papers published?")
    assert searched and a["refusal_reason"] == generate.REFUSAL_NO_MATCH


XAI_TITLES = ["Explainable AI Methods - A Brief Overview", "Explainable AI (XAI): Core Ideas, Techniques, and Solutions"]


@pytest.mark.parametrize("q, fields", [
    ("Who wrote 'Explainable AI (XAI): Core Ideas, Techniques, and Solutions'?", ["authors"]),  # a rewritten follow-up
    ("When was Explainable AI Methods - A Brief Overview published?", ["date"]),
    ("When was “Explainable AI (XAI)” published?", ["date"]),  # a suggested question names papers this way
    ("What methods does Explainable AI (XAI) propose?", []),  # still a content question
    ("Why was the paper's method published?", []),  # an apostrophe is not a quote
])
def test_words_in_paper_titles_do_not_decide_the_question(q, fields):
    assert detail_fields(q, XAI_TITLES) == fields
