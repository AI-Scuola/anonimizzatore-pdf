import pymupdf
import pytest

from anonimizzatore.config import load_config
from anonimizzatore.detect import analyze
from anonimizzatore.detect.gliner_detector import model_path
from anonimizzatore.extract import extract_document
from anonimizzatore.model import Category

CFG = load_config().detect
HAS_MODEL = (model_path(CFG) / "gliner_config.json").exists()

_cache: dict = {}


def _run(pdfs, name, use_model):
    key = (name, use_model)
    if key not in _cache:
        dt = extract_document(pymupdf.open(pdfs[name]))
        _cache[key] = (dt, analyze(dt, CFG, use_model=use_model))
    return _cache[key]


def _category_of(dt, dets, needle):
    """Category covering the first case-sensitive occurrence of `needle`, or None."""
    for page in dt.pages:
        i = page.text.find(needle)
        if i < 0:
            continue
        target = page.rects_for_span(i, i + len(needle))
        cats = set()
        for d in dets:
            if d.page != page.index:
                continue
            for r in d.rects:
                for t in target:
                    if r[0] < t[2] and t[0] < r[2] and r[1] < t[3] and t[1] < r[3]:
                        cats.add(d.category)
        if Category.NERO in cats:
            return Category.NERO
        return Category.GIALLO if Category.GIALLO in cats else None
    raise AssertionError(f"{needle!r} not found in fixture")


def _check(pdfs, expected, name, use_model):
    dt, dets = _run(pdfs, name, use_model)
    failures = []
    for needle, want in expected[name].items():
        got = _category_of(dt, dets, needle)
        if want == "no" and got is not None:
            failures.append(f"{needle!r}: atteso nessun rilevamento, ottenuto {got.value}")
        elif want == "nero" and got != Category.NERO:
            failures.append(f"{needle!r}: atteso nero, ottenuto {got and got.value}")
        elif want == "giallo" and got != Category.GIALLO:
            failures.append(f"{needle!r}: atteso giallo, ottenuto {got and got.value}")
    return failures


@pytest.mark.parametrize("name", ["lettera", "varianti", "colonne", "ambigui", "negativi"])
def test_rules_only(pdfs, expected, name):
    assert _check(pdfs, expected, name, use_model=False) == []


def test_negatives_produce_nothing(pdfs):
    _, dets = _run(pdfs, "negativi", False)
    assert dets == []


def test_scanned_page_skipped(pdfs):
    _, dets = _run(pdfs, "scansione", False)
    assert all(d.page == 0 for d in dets)


def test_titles_not_included_in_span(pdfs):
    _, dets = _run(pdfs, "varianti", False)
    texts = {d.text for d in dets}
    assert "Chiara D'Angelo" in texts and "Lombardi" in texts


@pytest.mark.model
@pytest.mark.skipif(not HAS_MODEL, reason="modello GLiNER non scaricato")
@pytest.mark.parametrize("name", ["lettera", "varianti", "colonne", "ambigui", "negativi", "sconosciuti"])
def test_with_model(pdfs, expected, name):
    assert _check(pdfs, expected, name, use_model=True) == []


@pytest.mark.model
@pytest.mark.skipif(not HAS_MODEL, reason="modello GLiNER non scaricato")
def test_recall_report(pdfs, expected):
    """SPEC § 4.4: recall of certain names >= 98% counting NERO + GIALLO."""
    total = found = 0
    for name, items in expected.items():
        if name in ("scansione_lettera", "misto"):
            continue  # scanned fixtures: covered with OCR in test_ocr.py
        dt, dets = _run(pdfs, name, True)
        for needle, want in items.items():
            if want == "nero":
                total += 1
                found += _category_of(dt, dets, needle) is not None
    print(f"\nrichiamo nomi certi: {found}/{total}")
    assert found / total >= 0.98
