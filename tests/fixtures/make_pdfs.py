"""Synthetic test PDFs. All names are invented.

Run directly to write the PDFs to tests/fixtures/out for manual inspection:
    uv run python tests/fixtures/make_pdfs.py
"""
from __future__ import annotations

from pathlib import Path

import pymupdf

A4 = pymupdf.paper_rect("a4")

# Expected outcome per fixture: text -> "nero" | "giallo" | "no" (must not be flagged)
EXPECTED: dict[str, dict[str, str]] = {
    "lettera": {
        "Bianchi": "nero",          # Egr. Avv. Bianchi
        "Mario Rossi": "nero",      # Il sottoscritto Mario Rossi
        "Giulia Ferretti": "nero",  # firma
        "Torino": "no",
    },
    "varianti": {
        "MARIO ROSSI": "nero",
        "Rossi M.": "nero",
        "Francesca De Luca": "nero",
        "Paolo Dell'Acqua": "nero",
        "Chiara D'Angelo": "nero",
        "Maria Grazia Fontana": "nero",
        "Sig.ra Lombardi": "nero",
    },
    "colonne": {
        "Lorenzo Galli": "nero",
        "Rossetti": "nero",          # hyphenated across lines: Ros-setti
        "Elena Moretti": "nero",
        "Stefano Barbieri": "nero",
        "Anna Colombo": "nero",
    },
    "ambigui": {
        "Rosa": "giallo",            # first name alone, also a common word
        "Garibaldi": "giallo",       # Via Garibaldi
        "Costa": "giallo",           # Costa alone at sentence start
        "Bianco": "nero",            # dott. Bianco: title wins over ambiguity
        "rosa rossa": "no",
        "di bianco": "no",
    },
    "negativi": {},
    # OCR fixtures (scanned): checked in tests/test_ocr.py
    "scansione_lettera": {
        "Bianchi": "nero",
        "Mario Rossi": "nero",
        "Giulia Ferretti": "nero",
    },
    "misto": {
        "Roberto Sartori": "nero",   # inside an image on a page that also has typed text
        "Protocollo": "no",
    },
    "sconosciuti": {  # names NOT in the lists: only the model can find them
        "Ottavia Zampieri": "nero",
        "Kevin Okafor": "nero",
        "Ludmila Petrova": "nero",
        "Gualtiero Brusaferro": "nero",
        "Zampieri": "nero",          # propagation of the surname
    },
}

LETTERA = """Torino, 3 marzo 2026

Egr. Avv. Bianchi,

Il sottoscritto Mario Rossi, nato a Torino il 12/05/1970, in qualità di
amministratore della società, chiede la revisione del contratto di
fornitura stipulato lo scorso anno. Si allega la documentazione richiesta.

Cordiali saluti,

Giulia Ferretti
Ufficio Legale"""

VARIANTI = """ELENCO PARTECIPANTI

1. MARIO ROSSI - responsabile tecnico
2. Rossi M. - delegato
3. Francesca De Luca ha presentato la relazione finale.
4. Paolo Dell'Acqua ha moderato la discussione.
5. La dott.ssa Chiara D'Angelo ha chiuso i lavori.
6. Maria Grazia Fontana ha redatto il verbale.
7. Assente giustificata la Sig.ra Lombardi."""

COL_SX = """Il progetto, coordinato da Lorenzo Galli,
è stato avviato a gennaio. La fase di analisi
ha richiesto più tempo del previsto a causa
delle verifiche sui materiali."""

COL_DX = """La seconda parte del lavoro è stata seguita
da Elena Moretti, che ha curato i rapporti con
i fornitori e la pianificazione delle consegne."""

HYPHEN = "Il collaudo finale è stato firmato dal geom. Ros-\nsetti dopo il sopralluogo in cantiere."

AMBIGUI = """Nel giardino è sbocciata una rosa rossa molto profumata.
Ieri ha telefonato Rosa per confermare l'appuntamento.
La sede si trova in Via Garibaldi 14, al secondo piano.
Il muro è stato dipinto di bianco la settimana scorsa.
Costa ha confermato la disponibilità per lunedì.
Il verbale è stato firmato dal dott. Bianco."""

NEGATIVI = """RELAZIONE TECNICA

La presente relazione descrive le attività svolte nel trimestre.
Il Consiglio ha approvato il bilancio con voto unanime.
Le prove di carico sono state eseguite secondo la normativa vigente.
Il Comune di Milano ha rilasciato l'autorizzazione il 4 aprile."""

SCONOSCIUTI = """Alla riunione del 9 ottobre erano presenti Ottavia Zampieri e Kevin Okafor.
La relazione è stata presentata da Ludmila Petrova, responsabile del laboratorio.
Gualtiero Brusaferro ha chiesto di rinviare la decisione alla seduta successiva.
Al termine, Zampieri ha ringraziato i presenti."""


def _page(doc: pymupdf.Document) -> pymupdf.Page:
    return doc.new_page(width=A4.width, height=A4.height)


def make_lettera(path: Path) -> None:
    doc = pymupdf.open()
    page = _page(doc)
    page.insert_textbox(pymupdf.Rect(60, 70, 540, 700), LETTERA, fontsize=11, fontname="helv")
    # an annotation containing a name and filled metadata: export must drop both
    annot = page.add_text_annot((500, 60), "Verificare con Mario Rossi")
    annot.update()
    doc.set_metadata({"author": "Giulia Ferretti", "title": "Lettera Mario Rossi"})
    doc.save(path)


def make_varianti(path: Path) -> None:
    doc = pymupdf.open()
    page = _page(doc)
    page.insert_textbox(pymupdf.Rect(60, 70, 540, 700), VARIANTI, fontsize=11, fontname="helv")
    doc.save(path)


def make_colonne(path: Path) -> None:
    doc = pymupdf.open()
    page = _page(doc)
    page.insert_textbox(pymupdf.Rect(50, 70, 290, 250), COL_SX, fontsize=9.5, fontname="helv")
    page.insert_textbox(pymupdf.Rect(310, 70, 550, 250), COL_DX, fontsize=9.5, fontname="helv")
    page.insert_text((50, 290), HYPHEN, fontsize=10, fontname="helv")
    # table
    rows = [("Ruolo", "Nominativo"), ("Direttore lavori", "Stefano Barbieri"), ("Sicurezza", "Anna Colombo")]
    y = 360
    for r in rows:
        page.draw_rect(pymupdf.Rect(50, y - 14, 250, y + 6), color=(0, 0, 0), width=0.5)
        page.draw_rect(pymupdf.Rect(250, y - 14, 450, y + 6), color=(0, 0, 0), width=0.5)
        page.insert_text((55, y), r[0], fontsize=10, fontname="helv")
        page.insert_text((255, y), r[1], fontsize=10, fontname="helv")
        y += 20
    doc.save(path)


def make_ambigui(path: Path) -> None:
    doc = pymupdf.open()
    page = _page(doc)
    page.insert_textbox(pymupdf.Rect(60, 70, 540, 700), AMBIGUI, fontsize=11, fontname="helv")
    doc.save(path)


def make_negativi(path: Path) -> None:
    doc = pymupdf.open()
    page = _page(doc)
    page.insert_textbox(pymupdf.Rect(60, 70, 540, 700), NEGATIVI, fontsize=11, fontname="helv")
    doc.save(path)


def make_scansione(path: Path) -> None:
    """Page 1 has text, page 2 is image-only (simulated scan)."""
    src = pymupdf.open()
    p = _page(src)
    p.insert_textbox(pymupdf.Rect(60, 70, 540, 300), "Verbale firmato da Luca Marchetti.", fontsize=14)
    pix = p.get_pixmap(dpi=100)
    doc = pymupdf.open()
    page = _page(doc)
    page.insert_textbox(pymupdf.Rect(60, 70, 540, 300), "Pagina con testo normale.", fontsize=11)
    page2 = _page(doc)
    page2.insert_image(page2.rect, pixmap=pix)
    doc.save(path)


def make_sconosciuti(path: Path) -> None:
    doc = pymupdf.open()
    page = _page(doc)
    page.insert_textbox(pymupdf.Rect(60, 70, 540, 700), SCONOSCIUTI, fontsize=11, fontname="helv")
    doc.save(path)


def _scan_pixmap(text: str, dpi: int = 150, noise: float = 0.004, seed: int = 7) -> pymupdf.Pixmap:
    """Render text to a grayscale 'scan' with salt-and-pepper noise."""
    import random

    src = pymupdf.open()
    p = _page(src)
    p.insert_textbox(pymupdf.Rect(60, 70, 540, 760), text, fontsize=11, fontname="tiro")
    pix = p.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    rnd = random.Random(seed)
    buf = bytearray(pix.samples)
    for _ in range(int(len(buf) * noise)):
        buf[rnd.randrange(len(buf))] = rnd.choice((0, 255))
    return pymupdf.Pixmap(pymupdf.csGRAY, pix.width, pix.height, bytes(buf), False)


def make_scansione_lettera(path: Path) -> None:
    doc = pymupdf.open()
    page = _page(doc)
    page.insert_image(page.rect, pixmap=_scan_pixmap(LETTERA))
    doc.save(path)


def make_misto(path: Path) -> None:
    doc = pymupdf.open()
    page = _page(doc)
    page.insert_text((60, 60), "Protocollo n. 2026/118 - copia conforme", fontsize=10, fontname="helv")
    pix = _scan_pixmap("Verbale di consegna\n\nIl materiale è stato consegnato in data odierna.\n\n"
                       "Firmato: Roberto Sartori", dpi=200)
    page.insert_image(pymupdf.Rect(0, 80, A4.width, A4.height), pixmap=pix)
    doc.save(path)


BUILDERS = {
    "scansione_lettera": make_scansione_lettera,
    "misto": make_misto,
    "sconosciuti": make_sconosciuti,
    "lettera": make_lettera,
    "varianti": make_varianti,
    "colonne": make_colonne,
    "ambigui": make_ambigui,
    "negativi": make_negativi,
    "scansione": make_scansione,
}


def build_all(outdir: Path) -> dict[str, Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, fn in BUILDERS.items():
        path = outdir / f"{name}.pdf"
        fn(path)
        paths[name] = path
    return paths


if __name__ == "__main__":
    out = Path(__file__).parent / "out"
    for name, p in build_all(out).items():
        print(name, p)
