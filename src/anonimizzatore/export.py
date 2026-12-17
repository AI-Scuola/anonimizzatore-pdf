"""Secure export: true redaction + rasterisation into a brand-new image-only PDF.

Steps (SPEC § 6.1): redact annotations -> apply_redactions -> render each page ->
draw yellow highlights onto pixels -> new empty document with only images ->
strip metadata -> full (non-incremental) save -> verify.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

from .config import ExportConfig
from .model import Category, Detection

YELLOW = (1.0, 0.92, 0.0)
YELLOW_OPACITY = 0.40


@dataclass
class ExportOptions:
    blacken_yellow: bool = True   # SPEC § 6.3: default is the safest option


class ExportError(RuntimeError):
    pass


def _padded(rect, margin: float, page_rect: pymupdf.Rect) -> pymupdf.Rect:
    r = pymupdf.Rect(rect)
    r.x0 -= margin
    r.y0 -= margin
    r.x1 += margin
    r.y1 += margin
    return r & page_rect


def build_redacted_pdf(
    source: bytes,
    detections: list[Detection],
    cfg: ExportConfig,
    options: ExportOptions,
) -> tuple[bytes, list[str]]:
    """Return (pdf_bytes, secret_texts). secret_texts = texts that must not survive."""
    src = pymupdf.open(stream=source, filetype="pdf")
    if src.needs_pass:
        raise ExportError("Il PDF è protetto da password.")
    if any(page.rotation for page in src):
        # boxes would land in the wrong place: callers must pass the document through extract.upright()
        raise ExportError("Il PDF contiene pagine ruotate non raddrizzate.")

    black: dict[int, list[pymupdf.Rect]] = {}
    yellow: dict[int, list[pymupdf.Rect]] = {}
    secrets: list[str] = []
    for d in detections:
        if d.category == Category.SCARTATO:
            continue
        is_black = d.category == Category.NERO or options.blacken_yellow
        page_rect = src[d.page].rect
        target = black if is_black else yellow
        for r in d.rects:
            margin = (cfg.margine_ocr_pt if d.ocr else cfg.margine_pt) if is_black else 0.5
            target.setdefault(d.page, []).append(_padded(r, margin, page_rect))
        if is_black and d.text.strip():
            secrets.append(d.text)

    # 1-2: true redaction on a working copy (removes text, image pixels, vector graphics underneath)
    for pno, rects in black.items():
        page = src[pno]
        for r in rects:
            page.add_redact_annot(r, fill=(0, 0, 0))
        page.apply_redactions(
            images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
            graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED,
            text=pymupdf.PDF_REDACT_TEXT_REMOVE,
        )

    # 3-6: rasterise into a brand-new document that contains nothing but images
    # yellow highlights are drawn as page content, then flattened into the raster
    for pno, rects in yellow.items():
        page = src[pno]
        for r in rects:
            page.draw_rect(r, color=None, fill=YELLOW, fill_opacity=YELLOW_OPACITY, overlay=True)

    out = pymupdf.open()
    zoom = cfg.dpi / 72.0
    for page in src:
        # annotations (comments, form fields) are not rendered, so their content cannot leak
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False, annots=False)
        # belt and braces: paint black boxes directly on the pixels as well
        for r in black.get(page.number, []):
            pix.set_rect(_to_irect(r, zoom, pix), (0, 0, 0))
        if cfg.formato_immagine.lower() in ("jpg", "jpeg"):
            img = pix.tobytes("jpeg", jpg_quality=cfg.qualita_jpeg)
        else:
            img = pix.tobytes("png")
        new_page = out.new_page(width=page.rect.width, height=page.rect.height)
        new_page.insert_image(new_page.rect, stream=img)
    src.close()

    # 7: no metadata, no XMP
    out.set_metadata({})
    out.del_xml_metadata()
    # 8: full rewrite, never incremental
    data = out.tobytes(garbage=4, deflate=True, clean=True, no_new_id=True)
    out.close()
    return data, secrets


def _to_irect(r: pymupdf.Rect, zoom: float, pix: pymupdf.Pixmap) -> pymupdf.IRect:
    ir = pymupdf.IRect(
        int(r.x0 * zoom) - 1, int(r.y0 * zoom) - 1, int(r.x1 * zoom) + 2, int(r.y1 * zoom) + 2
    )
    return ir & pix.irect


def export_verified(
    source: bytes,
    detections: list[Detection],
    cfg: ExportConfig,
    options: ExportOptions,
) -> bytes:
    """Build the redacted PDF and run every check of verify.py; raise on any problem."""
    from .verify import verify_export

    data, secrets = build_redacted_pdf(source, detections, cfg, options)
    black_regions = [
        (d.page, r)
        for d in detections
        if d.category == Category.NERO or (d.category == Category.GIALLO and options.blacken_yellow)
        for r in d.rects
    ]
    problems = verify_export(data, source, secrets, black_regions)
    if problems:
        raise ExportError("Verifica dell'export fallita: " + "; ".join(problems))
    return data


def export_pdf(
    source: bytes,
    detections: list[Detection],
    cfg: ExportConfig,
    options: ExportOptions,
    out_path: Path,
) -> Path:
    out_path = Path(out_path)
    if out_path.exists():
        # never overwrite: the original might be selected by mistake
        raise ExportError(f"Il file {out_path.name} esiste già.")
    data = export_verified(source, detections, cfg, options)
    out_path.write_bytes(data)
    return out_path
