"""Automatic checks on an exported PDF (SPEC § 6.2). Returns a list of problems (empty = OK).

Problem messages never contain document text.
"""
from __future__ import annotations

import re

import pymupdf

_FORBIDDEN_KEYS = (b"/JavaScript", b"/JS ", b"/JS(", b"/JS<", b"/OpenAction", b"/AA ", b"/AA<",
                   b"/EmbeddedFiles", b"/AcroForm", b"/Outlines", b"/Font", b"/Annots", b"/Metadata")

# PDF syntax that may contain a name by chance ("Conte" in /Contents): ignored when looking for secrets
_STRUCTURE_NAMES = frozenset(
    b"/" + n for n in (b"Catalog Pages Page Type Kids Count Parent MediaBox Resources XObject Contents Rotate "
                       b"Subtype Image Width Height ColorSpace DeviceRGB DeviceGray BitsPerComponent Filter "
                       b"FlateDecode DCTDecode DecodeParms Predictor Colors Columns Length Size Root Info ID").split()
)
_NAME_RE = re.compile(rb"/[A-Za-z0-9]+")
# shorter texts turn up by chance in the compressed pixels of a large file; longer ones do not
_LONG_NEEDLE = 8


def _without_structure(raw: bytes) -> bytes:
    return _NAME_RE.sub(lambda m: b"/" if m.group() in _STRUCTURE_NAMES else m.group(), raw)


def verify_export(
    data: bytes,
    original: bytes,
    secrets: list[str],
    black_regions: list[tuple[int, tuple]],
) -> list[str]:
    problems: list[str] = []
    out = pymupdf.open(stream=data, filetype="pdf")
    src = pymupdf.open(stream=original, filetype="pdf")

    if data.count(b"%%EOF") != 1:
        problems.append("il file contiene salvataggi incrementali")

    if out.page_count != src.page_count:
        problems.append("numero di pagine diverso dall'originale")
    for p_out, p_src in zip(out, src):
        n = p_out.number + 1
        if abs(p_out.rect.width - p_src.rect.width) > 0.5 or abs(p_out.rect.height - p_src.rect.height) > 0.5:
            problems.append(f"pagina {n}: dimensioni diverse")
        if p_out.get_text().strip():
            problems.append(f"pagina {n}: contiene un livello di testo")
        if p_out.get_fonts():
            problems.append(f"pagina {n}: contiene font")
        if len(p_out.get_images()) != 1:
            problems.append(f"pagina {n}: non è composta da una sola immagine")
        if list(p_out.annots() or []):
            problems.append(f"pagina {n}: contiene annotazioni")
        if list(p_out.widgets() or []):
            problems.append(f"pagina {n}: contiene campi modulo")

    meta = {k: v for k, v in (out.metadata or {}).items() if v and k not in ("format", "encryption")}
    if meta:
        problems.append("metadati non vuoti")
    if out.get_xml_metadata():
        problems.append("metadati XMP presenti")
    if out.embfile_count():
        problems.append("file allegati presenti")
    if out.get_toc():
        problems.append("segnalibri presenti")

    # scan every object (and every non-image stream, decompressed) for forbidden keys and secrets
    needles = _needles(secrets)
    outside_images = data
    haystacks: list[bytes] = []
    for xref in range(1, out.xref_length()):
        try:
            obj = out.xref_object(xref, compressed=False).encode("latin-1", "replace")
        except Exception:
            continue
        for key in _FORBIDDEN_KEYS:
            if key in obj:
                problems.append(f"oggetto {xref}: chiave non ammessa {key.decode().strip()}")
        haystacks.append(_without_structure(obj))
        if not out.xref_is_stream(xref):
            continue
        if b"/Image" in obj:
            outside_images = outside_images.replace(out.xref_stream_raw(xref), b"")
            continue
        try:
            haystacks.append(out.xref_stream(xref) or b"")
        except Exception:
            problems.append(f"oggetto {xref}: contenuto non verificabile")
    haystacks.append(_without_structure(outside_images))
    if any(n in hay for hay in haystacks for n in needles) or any(
        len(n) >= _LONG_NEEDLE and n in data for n in needles
    ):
        problems.append("il file contiene testo che doveva essere oscurato")

    # every black region must be black in the rendered output
    for pno, rect in black_regions:
        r = pymupdf.Rect(rect)
        inner = pymupdf.Rect(r.x0 + 0.5, r.y0 + 0.5, r.x1 - 0.5, r.y1 - 0.5) & out[pno].rect
        if inner.is_empty:
            continue
        pix = out[pno].get_pixmap(clip=inner, dpi=72, alpha=False, colorspace=pymupdf.csGRAY)
        if pix.samples and max(pix.samples) > 60:
            problems.append(f"pagina {pno + 1}: una zona da oscurare non è completamente nera")

    out.close()
    src.close()
    # deduplicate, keep order
    return list(dict.fromkeys(problems))


def _needles(secrets: list[str]) -> list[bytes]:
    out: set[bytes] = set()
    for s in secrets:
        for part in [s, *s.split()]:
            part = part.strip(" ,.;:()\n")
            if len(part) < 4:
                continue
            for enc in ("utf-8", "utf-16-be", "latin-1"):
                try:
                    out.add(part.encode(enc))
                except UnicodeEncodeError:
                    pass
    return sorted(out)
