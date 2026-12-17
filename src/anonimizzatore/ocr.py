"""OCR for scanned pages through Tesseract (built into PyMuPDF; needs only the language data).

Pipeline per page: render to grayscale -> denoise (3x3 median) -> Tesseract via
Pixmap.pdfocr_tobytes -> read words with coordinates -> map back to page coordinates.
The OCR result lives only in memory: it is never written into the document, so the
export pipeline (redaction + rasterisation) is unchanged.
"""
from __future__ import annotations

import logging

import numpy as np
import pymupdf

from .config import MODELS_DIR, OcrConfig

log = logging.getLogger(__name__)
TESSDATA_DIR = MODELS_DIR / "tessdata"


def missing_languages(cfg: OcrConfig) -> list[str]:
    return [lang for lang in cfg.lingua.split("+") if not (TESSDATA_DIR / f"{lang}.traineddata").exists()]


def ocr_available(cfg: OcrConfig) -> bool:
    return cfg.attivo and not missing_languages(cfg)


def _median3(img: np.ndarray) -> np.ndarray:
    """3x3 median filter (removes scanner speckle) using only numpy."""
    p = np.pad(img, 1, mode="edge")
    h, w = img.shape
    stack = np.stack([p[y:y + h, x:x + w] for y in range(3) for x in range(3)])
    return np.median(stack, axis=0).astype(np.uint8)


def _otsu(img: np.ndarray) -> int:
    hist = np.bincount(img.ravel(), minlength=256).astype(np.float64)
    total = hist.sum()
    levels = np.arange(256)
    w0 = np.cumsum(hist)
    m0 = np.cumsum(hist * levels)
    w1 = total - w0
    with np.errstate(divide="ignore", invalid="ignore"):
        between = (m0[-1] * w0 / total - m0) ** 2 / (w0 * w1)
    return int(np.nanargmax(between))


def _preprocess(pix: pymupdf.Pixmap, denoise: bool) -> pymupdf.Pixmap:
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
    if denoise:
        # binarise (Otsu) then remove isolated specks: scanner noise confuses Tesseract's layout analysis
        img = np.where(img <= _otsu(img), 0, 255).astype(np.uint8)
        img = _median3(img)
    gray = pymupdf.Pixmap(pymupdf.csGRAY, pix.width, pix.height, np.ascontiguousarray(img).tobytes(), False)
    out = pymupdf.Pixmap(pymupdf.csRGB, gray)  # MuPDF's OCR writer reads RGB pixmaps only
    out.set_dpi(pix.xres, pix.yres)
    return out


def ocr_rawdict(page: pymupdf.Page, cfg: OcrConfig) -> dict:
    """OCR the rendered page and return a PyMuPDF-style 'rawdict' in page coordinates."""
    pix = page.get_pixmap(dpi=cfg.dpi, colorspace=pymupdf.csGRAY, alpha=False, annots=False)
    pix = _preprocess(pix, cfg.riduci_rumore)
    pdf = pix.pdfocr_tobytes(language=cfg.lingua, tessdata=str(TESSDATA_DIR))
    with pymupdf.open(stream=pdf, filetype="pdf") as odoc:
        opage = odoc[0]
        raw = opage.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
        sx = page.rect.width / opage.rect.width
        sy = page.rect.height / opage.rect.height
    ox, oy = page.rect.x0, page.rect.y0

    def tr(b):
        return (ox + b[0] * sx, oy + b[1] * sy, ox + b[2] * sx, oy + b[3] * sy)

    for block in raw["blocks"]:
        block["bbox"] = tr(block["bbox"])
        for line in block.get("lines", []):
            line["bbox"] = tr(line["bbox"])
            for span in line["spans"]:
                span["bbox"] = tr(span["bbox"])
                for ch in span["chars"]:
                    ch["bbox"] = tr(ch["bbox"])
    return raw


def merge_rawdicts(native: dict, ocr: dict) -> dict:
    """Native text blocks + OCR blocks that do not overlap native text (mixed pages)."""
    native_rects = [pymupdf.Rect(b["bbox"]) for b in native["blocks"] if b.get("type") == 0]
    kept = []
    for b in ocr["blocks"]:
        if b.get("type") != 0:
            continue
        lines = []
        for line in b["lines"]:
            r = pymupdf.Rect(line["bbox"])
            overlap = max((abs(r & n) for n in native_rects), default=0.0)
            if overlap < 0.3 * (abs(r) or 1):
                lines.append(line)
        if lines:
            kept.append({**b, "lines": lines})
    return {**native, "blocks": [*native["blocks"], *kept]}
