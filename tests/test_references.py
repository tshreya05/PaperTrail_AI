"""Reference export (BibTeX and reference lines) built from the papers' own first pages."""

import pytest

from papertrail import references as R
from papertrail.ingest import details as D
from tests.test_details import paper, workspace  # noqa: F401  (fixture)


def ref(lines: list[str], title: str = "Some Title", authors: list[str] | None = None, page: int = 1) -> R.Reference:
    facts = D._patterns("\n".join(lines), page)
    r = R._from_details("d1", title, D.Details(facts, authors=authors or []))
    r.key = R._key(r, set())
    r.text, r.bibtex = R._text(r), R._bibtex(r)
    return r


def test_acm_journal_article():
    r = ref(["ACM Computing Surveys, Vol. 55, No. 9, Article 194. Publication date: January 2023."],
            "Explainable AI: A Review", ["Ana Ruiz", "Bo Chen"])
    assert (r.entry_type, r.venue, r.year, r.month) == ("article", "ACM Computing Surveys", "2023", "January")
    assert r.fields["volume"] == "55" and r.fields["number"] == "9"
    assert r.key == "ruiz2023explainable"
    assert r.text == "Ana Ruiz and Bo Chen (2023). Explainable AI: A Review. ACM Computing Surveys, 55(9)."
    assert "@article{ruiz2023explainable," in r.bibtex
    assert "  title = {{Explainable AI: A Review}}," in r.bibtex
    assert "  author = {Ana Ruiz and Bo Chen}," in r.bibtex
    assert "  month = jan," in r.bibtex and r.missing == []


def test_conference_paper_with_arxiv_copy():
    r = ref(["Published as a conference paper at ICLR 2015", "arXiv:1409.0473v7 [cs.CL] 19 May 2016"],
            "Neural Machine Translation by Jointly Learning to Align and Translate", ["Dzmitry Bahdanau"])
    assert (r.entry_type, r.fields["booktitle"], r.year) == ("inproceedings", "ICLR 2015", "2015")
    assert r.fields["eprint"] == "1409.0473" and r.fields["archivePrefix"] == "arXiv"
    assert r.month == ""  # the conference line gives no month; the arXiv month is when it was posted, not published
    assert r.text.endswith("In ICLR 2015. arXiv:1409.0473.")


def test_springer_book_series_with_pages():
    r = ref(["A. Holzinger et al. (Eds.): xxAI 2020, LNAI 13200, pp. 13–38, 2022."], "xxAI - Beyond Explainable AI",
            ["Andreas Holzinger", "Randy Goebel"])
    assert r.fields == {"booktitle": "xxAI 2020", "series": "LNAI", "volume": "13200", "pages": "13--38"}
    assert r.year == "2022" and "In xxAI 2020, LNAI 13200, 13–38." in r.text


def test_arxiv_only_preprint_uses_first_posting_date():
    r = ref(["arXiv:2104.09864v5 [cs.CL] 8 Nov 2023"], "RoFormer", ["Jianlin Su"])
    assert (r.entry_type, r.year, r.month) == ("misc", "2021", "April")
    assert r.fields["howpublished"] == "arXiv preprint arXiv:2104.09864" and r.missing == []


def test_under_review_is_unpublished():
    r = ref(["Under review as a conference paper at ICLR 2024"], "Draft", ["Kim Lee"])
    assert r.entry_type == "unpublished" and r.note == "Under review at ICLR 2024"


def test_what_is_not_stated_is_left_out_and_said():
    r = ref(["Nothing useful here"], "The Gamma Study")
    assert r.missing == ["authors", "year", "venue"]
    assert r.key == "gamma"  # no author or year: the first title word that is not a stopword
    assert r.bibtex.startswith("% PaperTrail: the paper's first pages do not state its authors, year or venue.")
    assert "author =" not in r.bibtex and "year =" not in r.bibtex
    assert r.text == "The Gamma Study."


def test_keys_are_unique_and_special_characters_escaped():
    taken: set[str] = set()
    a = R.Reference("a", "", "misc", "Deep Nets", ["Jo Smith"], year="2020")
    b = R.Reference("b", "", "misc", "Deep Nets & 100% More_Things {x}", ["Jo Smith"], year="2020")
    assert (R._key(a, taken), R._key(b, taken)) == ("smith2020deep", "smith2020deepa")
    assert r"Deep Nets \& 100\% More\_Things \{x\}" in R._bibtex(b)
    c = R.Reference("c", "", "misc", "Über Netze", ["José Müller"], year="2019")
    assert R._key(c, taken) == "muller2019uber"


def test_titles_printed_in_capitals_are_title_cased():
    assert R._title("NEURAL MACHINE TRANSLATION BY JOINTLY LEARNING TO ALIGN AND TRANSLATE") == (
        "Neural Machine Translation by Jointly Learning to Align and Translate")
    assert R._title("THE XAI SURVEY: SELF-ATTENTION IN GAN MODELS") == "The XAI Survey: Self-Attention in GAN Models"
    assert R._title("Attention is All you Need") == "Attention is All you Need"  # mixed case is left as printed


def test_endpoint_builds_entries_and_stores_authors(api, workspace, monkeypatch):  # noqa: F811
    from papertrail import llm
    from papertrail.ingest.details import AuthorsOut

    calls = []
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: calls.append(1) or AuthorsOut(authors=["Grace Hopper"]))
    r = api.post(f"/workspaces/{workspace}/references", json={})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [e["title"] for e in body["entries"]] == ["Alpha Networks", "Beta Models"]
    alpha, beta = body["entries"]
    assert alpha["authors"] == ["Ada Lovelace", "Alan Turing"] and alpha["fields"]["booktitle"] == "ICLR 2019"
    assert beta["authors"] == ["Grace Hopper"] and beta["year"] == "2021" and beta["arxiv_id"] == "2104.09864"
    assert body["bibtex"].count("\n@") == 2 and "@inproceedings{lovelace2019alpha," in body["bibtex"]
    assert len(calls) == 1  # only Beta Models needed the model; Alpha's PDF property names both authors

    only = api.post(f"/workspaces/{workspace}/references", json={"document_ids": [beta["document_id"], "unknown"]}).json()
    assert [e["title"] for e in only["entries"]] == ["Beta Models"]
    assert len(calls) == 1  # authors were stored the first time


def test_endpoint_reports_a_model_outage(api, workspace, monkeypatch):  # noqa: F811
    from papertrail import llm

    def down(*a, **k):
        raise ConnectionError("down")

    monkeypatch.setattr(llm, "complete_json", down)
    beta = api.post(f"/workspaces/{workspace}/references", json={}).json()["entries"][1]
    assert beta["authors_error"] and "authors" in beta["missing"]
    assert "the language model did not respond" in beta["bibtex"]


def test_unknown_workspace(api):
    assert api.post("/workspaces/nope/references", json={}).status_code == 404
