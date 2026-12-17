"""Security tests for the export. MUST always pass: never skip or weaken them."""
import io
import zlib

import pymupdf
import pytest
from pypdf import PdfReader

from anonimizzatore.config import ExportConfig
from anonimizzatore.export import ExportError, ExportOptions, build_redacted_pdf, export_pdf
from anonimizzatore.extract import extract_document, upright
from anonimizzatore.model import Category, Detection
from anonimizzatore.verify import verify_export

CFG = ExportConfig(dpi=150)  # lower dpi keeps the tests fast; logic is identical

NAMES = {
    "lettera": ["Bianchi", "Mario Rossi", "Giulia Ferretti"],
    "varianti": ["MARIO ROSSI", "Rossi M.", "Francesca De Luca", "Paolo Dell'Acqua",
                 "Chiara D'Angelo", "Maria Grazia Fontana", "Lombardi"],
    "colonne": ["Lorenzo Galli", "Elena Moretti", "Stefano Barbieri", "Anna Colombo"],
}


def _detections(path, names, category=Category.NERO):
    doc = pymupdf.open(path)
    dets = []
    for page in doc:
        for name in names:
            for hit in page.search_for(name):
                dets.append(Detection(page=page.number, rects=[tuple(hit)], text=name, category=category))
    assert dets, "fixture names not found"
    return dets


def _all_stream_bytes(data: bytes) -> bytes:
    """Raw file + every stream decompressed with a generic inflater (independent of PyMuPDF)."""
    chunks = [data]
    pos = 0
    while True:
        i = data.find(b"stream", pos)
        if i < 0:
            break
        start = i + len(b"stream")
        start += 2 if data[start:start + 2] == b"\r\n" else 1
        end = data.find(b"endstream", start)
        if end < 0:
            break
        try:
            chunks.append(zlib.decompress(data[start:end]))
        except zlib.error:
            pass
        pos = end
    return b"".join(chunks)


@pytest.mark.parametrize("name", list(NAMES))
def test_export_removes_everything(pdfs, name):
    src = pdfs[name].read_bytes()
    dets = _detections(pdfs[name], NAMES[name])
    data, secrets = build_redacted_pdf(src, dets, CFG, ExportOptions())

    regions = [(d.page, r) for d in dets for r in d.rects]
    assert verify_export(data, src, secrets, regions) == []

    # second, independent extractor finds no text at all
    reader = PdfReader(io.BytesIO(data))
    assert all(not (p.extract_text() or "").strip() for p in reader.pages)
    assert not reader.metadata or not any(v for v in reader.metadata.values())

    blob = _all_stream_bytes(data)
    for n in NAMES[name]:
        for part in n.replace(".", "").split():
            if len(part) >= 4:
                assert part.encode() not in blob
                assert part.encode("utf-16-be") not in blob


def test_annotation_and_metadata_dropped(pdfs):
    src = pdfs["lettera"].read_bytes()
    data, _ = build_redacted_pdf(src, _detections(pdfs["lettera"], ["Bianchi"]), CFG, ExportOptions())
    doc = pymupdf.open(stream=data, filetype="pdf")
    assert not list(doc[0].annots() or [])
    assert not any(v for k, v in doc.metadata.items() if k not in ("format", "encryption"))
    assert b"Verificare" not in _all_stream_bytes(data)
    assert b"Ferretti" not in _all_stream_bytes(data)  # was in metadata author


def test_single_eof_no_incremental(pdfs):
    src = pdfs["colonne"].read_bytes()
    data, _ = build_redacted_pdf(src, _detections(pdfs["colonne"], ["Anna Colombo"]), CFG, ExportOptions())
    assert data.count(b"%%EOF") == 1


def test_black_region_pixels_are_black(pdfs):
    src = pdfs["varianti"].read_bytes()
    dets = _detections(pdfs["varianti"], ["Francesca De Luca"])
    data, _ = build_redacted_pdf(src, dets, CFG, ExportOptions())
    page = pymupdf.open(stream=data, filetype="pdf")[0]
    pix = page.get_pixmap(clip=pymupdf.Rect(dets[0].rects[0]), dpi=150, colorspace=pymupdf.csGRAY)
    assert max(pix.samples) < 30


def test_yellow_kept_readable_but_still_rasterised(pdfs):
    src = pdfs["ambigui"].read_bytes()
    dets = _detections(pdfs["ambigui"], ["Rosa per"], category=Category.GIALLO)
    data, secrets = build_redacted_pdf(src, dets, CFG, ExportOptions(blacken_yellow=False))
    assert secrets == []
    assert verify_export(data, src, secrets, []) == []
    page = pymupdf.open(stream=data, filetype="pdf")[0]
    pix = page.get_pixmap(clip=pymupdf.Rect(dets[0].rects[0]), dpi=72)
    # yellow tint present (red/green high, blue lower) and not black
    assert max(pix.samples) > 150


def test_yellow_blackened_by_default(pdfs):
    src = pdfs["ambigui"].read_bytes()
    dets = _detections(pdfs["ambigui"], ["Garibaldi"], category=Category.GIALLO)
    data, secrets = build_redacted_pdf(src, dets, CFG, ExportOptions())
    assert secrets == ["Garibaldi"]
    assert b"Garibaldi" not in _all_stream_bytes(data)


def test_verify_detects_naive_black_box(pdfs):
    """A black rectangle drawn over text is NOT redaction: verify must reject it."""
    doc = pymupdf.open(pdfs["lettera"])
    rect = doc[0].search_for("Mario Rossi")[0]
    doc[0].draw_rect(rect, color=(0, 0, 0), fill=(0, 0, 0))
    naive = doc.tobytes()
    problems = verify_export(naive, pdfs["lettera"].read_bytes(), ["Mario Rossi"], [(0, tuple(rect))])
    assert any("testo" in p for p in problems)


def test_export_never_overwrites(pdfs, tmp_path):
    out = tmp_path / "x.pdf"
    out.write_bytes(b"existing")
    with pytest.raises(ExportError):
        export_pdf(pdfs["negativi"].read_bytes(), [], CFG, ExportOptions(), out)
    assert out.read_bytes() == b"existing"


def test_export_writes_verified_file(pdfs, tmp_path):
    out = tmp_path / "ok.pdf"
    dets = _detections(pdfs["lettera"], NAMES["lettera"])
    export_pdf(pdfs["lettera"].read_bytes(), dets, CFG, ExportOptions(), out)
    assert out.exists() and out.stat().st_size > 1000


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_rotated_page(pdfs, rotation):
    """Scans often carry /Rotate: the box must cover the name where the reader sees it."""
    doc = pymupdf.open(pdfs["lettera"])
    doc[0].set_rotation(rotation)
    rotated = doc.tobytes()
    size = doc[0].rect
    dets = [Detection(page=0, rects=[(0, 0, 1, 1)], text="Mario Rossi", category=Category.NERO)]
    with pytest.raises(ExportError):
        build_redacted_pdf(rotated, dets, CFG, ExportOptions())

    src = upright(rotated)
    before = pymupdf.open(stream=rotated)[0].get_pixmap(annots=False)
    page = pymupdf.open(stream=src)[0]
    assert page.rotation == 0 and page.rect == size
    after = page.get_pixmap(annots=False)
    changed = sum(abs(a - b) > 128 for a, b in zip(before.samples, after.samples))
    assert changed < len(before.samples) * 0.001  # same appearance

    text = extract_document(pymupdf.open(stream=src)).pages[0]
    i = text.text.find("Mario Rossi")
    dets[0].rects = text.rects_for_span(i, i + len("Mario Rossi"))
    data, secrets = build_redacted_pdf(src, dets, CFG, ExportOptions())
    assert verify_export(data, src, secrets, [(0, r) for r in dets[0].rects]) == []
    # the area where the name was drawn is black
    out = pymupdf.open(stream=data)[0].get_pixmap(colorspace=pymupdf.csGRAY)
    dark = [(k % out.stride, k // out.stride) for k, v in enumerate(out.samples) if v < 30]
    grown = pymupdf.Rect(dets[0].rects[0]) + (-4, -4, 4, 4)
    inside = sum(pymupdf.Point(p) in grown for p in dark)
    assert inside > 0.6 * abs(pymupdf.Rect(dets[0].rects[0]))


def test_names_similar_to_pdf_syntax_can_be_exported(pdfs):
    """"Conte" is part of /Contents, present in every PDF: it is not a leak."""
    src = pdfs["negativi"].read_bytes()
    dets = [Detection(page=0, rects=[(70, 700, 120, 715)], text=n, category=Category.NERO) for n in ("Conte", "Page")]
    data, secrets = build_redacted_pdf(src, dets, CFG, ExportOptions())
    assert verify_export(data, src, secrets, []) == []


def test_verify_still_finds_short_names_outside_images(pdfs):
    src = pdfs["negativi"].read_bytes()
    data, _ = build_redacted_pdf(src, [], CFG, ExportOptions())
    assert any("testo" in p for p in verify_export(data + b"\n% Conte", src, ["Conte"], []))
    doc = pymupdf.open(stream=data)
    doc.set_metadata({"title": "Anna"})
    assert any("testo" in p for p in verify_export(doc.tobytes(), src, ["Anna"], []))
