import pymupdf

from anonimizzatore.extract import extract_document


def _find(pt, needle):
    i = pt.text.find(needle)
    assert i >= 0, f"{needle!r} not in page text"
    return i, i + len(needle)


def test_hyphenated_name_is_joined(pdfs):
    doc = pymupdf.open(pdfs["colonne"])
    dt = extract_document(doc)
    pt = dt.pages[0]
    s, e = _find(pt, "Rossetti")
    rects = pt.rects_for_span(s, e)
    assert len(rects) == 2  # two visual lines
    assert rects[1][1] > rects[0][1]


def test_columns_are_not_interleaved(pdfs):
    dt = extract_document(pymupdf.open(pdfs["colonne"]))
    text = dt.pages[0].text
    assert "Lorenzo Galli" in text and "Elena Moretti" in text
    assert text.find("delle verifiche sui materiali") < text.find("La seconda parte")


def test_span_rect_matches_search(pdfs):
    doc = pymupdf.open(pdfs["lettera"])
    pt = extract_document(doc).pages[0]
    s, e = _find(pt, "Mario Rossi")
    (r,) = pt.rects_for_span(s, e)
    hit = doc[0].search_for("Mario Rossi")[0]
    assert abs(r[0] - hit.x0) < 1.5 and abs(r[2] - hit.x1) < 1.5


def test_scanned_page_flagged(pdfs):
    dt = extract_document(pymupdf.open(pdfs["scansione"]))
    assert dt.pages_without_text == [1]
    assert any("senza testo" in w for w in dt.warnings)


def test_metadata_and_annots_warned(pdfs):
    dt = extract_document(pymupdf.open(pdfs["lettera"]))
    assert any("annotazioni" in w and "metadati" in w for w in dt.warnings)
