"""OCR of scanned pages: extraction, detection and secure export."""
import pymupdf
import pytest

from anonimizzatore.config import ExportConfig, load_config
from anonimizzatore.detect import analyze
from anonimizzatore.detect.gliner_detector import model_path
from anonimizzatore.export import ExportOptions, export_verified
from anonimizzatore.extract import extract_document
from anonimizzatore.ocr import ocr_available

CFG = load_config()
pytestmark = pytest.mark.skipif(not ocr_available(CFG.ocr), reason="dati OCR non installati")
HAS_MODEL = (model_path(CFG.detect) / "gliner_config.json").exists()

_cache: dict = {}


def _analyze(pdfs, name, use_model=False):
    key = (name, use_model)
    if key not in _cache:
        dt = extract_document(pymupdf.open(pdfs[name]), CFG.ocr)
        _cache[key] = (dt, analyze(dt, CFG.detect, use_model=use_model))
    return _cache[key]


def _ocr_text(data: bytes) -> str:
    doc = pymupdf.open(stream=data, filetype="pdf")
    return "\n".join(extract_document(doc, CFG.ocr).pages[i].text for i in range(doc.page_count))


def test_scanned_page_is_read(pdfs):
    dt, _ = _analyze(pdfs, "scansione")
    assert [p.ocr for p in dt.pages] == [False, True]
    assert "Luca Marchetti" in dt.pages[1].text
    assert dt.pages_without_text == []
    assert any("OCR" in w for w in dt.warnings)


def test_ocr_rects_cover_the_name(pdfs):
    dt, _ = _analyze(pdfs, "scansione")
    page = dt.pages[1]
    i = page.text.find("Luca Marchetti")
    (r,) = page.rects_for_span(i, i + len("Luca Marchetti"))
    # the source text was drawn at x=60.., y=70.. with fontsize 14
    assert 140 < r[0] < 200 and 240 < r[2] < 290 and 65 < r[1] < 90


def test_mixed_page_keeps_native_text_once(pdfs):
    dt, _ = _analyze(pdfs, "misto")
    text = dt.pages[0].text
    assert text.count("Protocollo") == 1
    assert "Roberto Sartori" in text


@pytest.mark.parametrize("name", ["scansione_lettera", "misto", "scansione"])
def test_names_found_rules_only(pdfs, expected, name):
    _, dets = _analyze(pdfs, name)
    found = {d.text for d in dets if d.category.value == "nero"}
    want = {k for k, v in expected.get(name, {"Luca Marchetti": "nero"}).items() if v == "nero"}
    assert want <= found, want - found
    assert all(d.ocr for d in dets if d.page == (1 if name == "scansione" else 0))


@pytest.mark.model
@pytest.mark.skipif(not HAS_MODEL, reason="modello GLiNER non scaricato")
def test_names_found_with_model(pdfs, expected):
    _, dets = _analyze(pdfs, "scansione_lettera", use_model=True)
    found = {d.text for d in dets if d.category.value == "nero"}
    assert {"Bianchi", "Mario Rossi", "Giulia Ferretti"} <= found


@pytest.mark.parametrize("name", ["scansione_lettera", "misto", "scansione"])
def test_export_of_scans_is_unreadable_even_by_ocr(pdfs, name):
    """Strongest check for scans: OCR the exported PDF again, the names must be gone."""
    src = pdfs[name].read_bytes()
    _, dets = _analyze(pdfs, name)
    data = export_verified(src, dets, ExportConfig(dpi=200), ExportOptions())
    text = _ocr_text(data)
    for d in dets:
        for word in d.text.split():
            if len(word) >= 4:
                assert word not in text, f"{word!r} still readable after export"
    # the rest of the page is still readable
    assert "Torino" in text or "consegna" in text or "Verbale" in text


def test_without_ocr_data_page_is_flagged(pdfs, tmp_path, monkeypatch):
    from anonimizzatore import ocr

    monkeypatch.setattr(ocr, "TESSDATA_DIR", tmp_path)
    dt = extract_document(pymupdf.open(pdfs["scansione"]), CFG.ocr)
    assert dt.pages_without_text == [1]
    assert any("installa i dati" in w for w in dt.warnings)
