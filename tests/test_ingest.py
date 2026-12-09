from pathlib import Path

import pytest

from papertrail.ingest.chunk import approx_counter, chunk_paragraphs
from papertrail.ingest.parse import Paragraph, parse_pdf
from tests.conftest import make_pdf

ARXIV = Path("eval/papers/1706.03762/1706.03762.pdf")


def test_parse_headings_pages_and_title(tmp_path):
    d = parse_pdf(make_pdf(tmp_path / "t.pdf"))
    assert d.title == "A Tiny Test Paper"
    assert d.n_pages == 2
    by_text = {p.text: p for p in d.paragraphs}
    intro = by_text["Transformers replace recurrence with attention."]
    assert (intro.page, intro.section) == (1, "1 Introduction")
    method = by_text["We scale dot products by the square root of the key size."]
    assert (method.page, method.section) == (2, "2 Method > 2.1 Scaled Attention")
    assert all(p.text != "1" for p in d.paragraphs), "page numbers are dropped"


def test_chunks_skip_references_and_keep_pages(tmp_path):
    d = parse_pdf(make_pdf(tmp_path / "t.pdf"))
    chunks = chunk_paragraphs(d.paragraphs)
    assert [c.page for c in chunks] == [1, 2]
    assert not any("Some paper" in c.text for c in chunks)


def test_chunk_size_and_overlap():
    sentence = "Attention weights are computed from queries and keys."  # ~11 tokens
    paras = [Paragraph(3, "3 Model", " ".join([sentence] * 60))]
    chunks = chunk_paragraphs(paras, max_tokens=100, overlap=25, count=approx_counter)
    assert len(chunks) > 1
    assert all(c.token_count <= 100 for c in chunks)
    assert all(c.page == 3 and c.section == "3 Model" for c in chunks)
    # The next chunk starts with the previous chunk's trailing sentences.
    assert chunks[1].text.startswith(sentence)
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))


def test_chunks_never_cross_sections_or_pages():
    paras = [
        Paragraph(1, "1 Intro", "First page text."),
        Paragraph(2, "1 Intro", "Second page text."),
        Paragraph(2, "2 Method", "Method text."),
    ]
    chunks = chunk_paragraphs(paras)
    assert [(c.page, c.section) for c in chunks] == [(1, "1 Intro"), (2, "1 Intro"), (2, "2 Method")]


@pytest.mark.skipif(not ARXIV.exists(), reason="arXiv sample not downloaded")
def test_arxiv_attention_paper():
    d = parse_pdf(ARXIV)
    assert d.title == "Attention Is All You Need"
    sections = {p.section for p in d.paragraphs}
    assert "3 Model Architecture > 3.2 Attention > 3.2.1 Scaled Dot-Product Attention" in sections
    scaled = next(p for p in d.paragraphs if p.section.endswith("3.2.1 Scaled Dot-Product Attention"))
    assert scaled.page == 4
    chunks = chunk_paragraphs(d.paragraphs)
    text = " ".join(c.text for c in chunks)
    assert "The encoder is composed of a stack of N = 6 identical layers" in text
    assert not any(c.section.startswith("References") for c in chunks)


def test_two_column_reading_order(tmp_path):
    """Left column is read before the right, not interleaved by height."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 60), "A Two Column Paper Title", fontsize=18, fontname="hebo")
    filler = "This sentence fills the column so that it wraps across several lines of text. " * 3
    page.insert_text((72, 110), "1 Left Section", fontsize=10, fontname="hebo")
    page.insert_textbox(pymupdf.Rect(72, 118, 280, 300), "LEFTSTART " + filler + "LEFTEND", fontsize=10, fontname="helv")
    page.insert_text((320, 110), "2 Right Section", fontsize=10, fontname="hebo")
    page.insert_textbox(pymupdf.Rect(320, 118, 528, 300), "RIGHTSTART " + filler + "RIGHTEND", fontsize=10, fontname="helv")
    path = tmp_path / "two.pdf"
    doc.save(path)

    d = parse_pdf(path)
    assert d.title == "A Two Column Paper Title"
    text = " ".join(p.text for p in d.paragraphs)
    assert text.index("LEFTSTART") < text.index("LEFTEND") < text.index("RIGHTSTART") < text.index("RIGHTEND")
    left = next(p for p in d.paragraphs if "LEFTEND" in p.text)
    right = next(p for p in d.paragraphs if "RIGHTSTART" in p.text)
    assert (left.section, right.section) == ("1 Left Section", "2 Right Section")


def test_iclr_style_caps_headings(tmp_path):
    """Non-bold ALL-CAPS headings set larger than body text are detected (ICLR style)."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 60), "SOME ICLR PAPER", fontsize=17)
    page.insert_text((72, 100), "1 INTRODUCTION", fontsize=12)
    page.insert_text((72, 120), "Body text in the introduction section.", fontsize=10)
    page.insert_text((72, 150), "2.1 MODEL ARCHITECTURE", fontsize=10)
    page.insert_text((72, 170), "Body text about the model.", fontsize=10)
    path = tmp_path / "iclr.pdf"
    doc.save(path)
    by_text = {p.text: p.section for p in parse_pdf(path).paragraphs}
    assert by_text["Body text in the introduction section."] == "1 INTRODUCTION"
    assert by_text["Body text about the model."] == "1 INTRODUCTION > 2.1 MODEL ARCHITECTURE"


def test_bold_table_row_is_not_a_heading(tmp_path):
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 60), "A Benchmark Paper", fontsize=17, fontname="hebo")
    page.insert_text((72, 100), "3 Results", fontsize=12, fontname="hebo")
    page.insert_text((72, 120), "Text before the table.", fontsize=10, fontname="helv")
    page.insert_text((72, 140), "53.09 42.34 75.30 FAIL 50.55", fontsize=10, fontname="hebo")
    page.insert_text((72, 160), "Text after the table.", fontsize=10, fontname="helv")
    path = tmp_path / "table.pdf"
    doc.save(path)
    by_text = {p.text: p.section for p in parse_pdf(path).paragraphs}
    assert by_text["Text after the table."] == "3 Results"


def test_two_number_table_row_is_not_a_heading(tmp_path):
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 60), "Another Benchmark Paper", fontsize=17, fontname="hebo")
    page.insert_text((72, 100), "3 Results", fontsize=12, fontname="hebo")
    page.insert_text((72, 120), "Text before the table.", fontsize=10, fontname="helv")
    page.insert_text((72, 140), "71.71 FAIL 51.24", fontsize=10, fontname="hebo")
    page.insert_text((72, 160), "Text after the table.", fontsize=10, fontname="helv")
    path = tmp_path / "table2.pdf"
    doc.save(path)
    by_text = {p.text: p.section for p in parse_pdf(path).paragraphs}
    assert by_text["Text after the table."] == "3 Results"
