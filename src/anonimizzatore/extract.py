"""PDF -> page text with a per-character map to rectangles on the page."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import pymupdf

from .config import OcrConfig
from .model import Rect

log = logging.getLogger(__name__)


@dataclass
class PageText:
    index: int
    width: float
    height: float
    text: str
    # one entry per character of `text`: (rect, line_key) or None for synthetic separators
    char_map: list[tuple[Rect, tuple[int, int]] | None]
    image_area_ratio: float = 0.0
    ocr: bool = False  # text comes (at least partly) from OCR

    @property
    def has_text(self) -> bool:
        return sum(1 for c in self.text if c.isalnum()) >= 3

    def rects_for_span(self, start: int, end: int) -> list[Rect]:
        """Union of character boxes in [start, end), one rect per visual line."""
        groups: dict[tuple[int, int], list[float]] = {}
        order: list[tuple[int, int]] = []
        for i in range(max(0, start), min(end, len(self.text))):
            entry = self.char_map[i]
            if entry is None or self.text[i].isspace():
                continue
            (x0, y0, x1, y1), key = entry
            if key not in groups:
                groups[key] = [x0, y0, x1, y1]
                order.append(key)
            else:
                g = groups[key]
                g[0], g[1], g[2], g[3] = min(g[0], x0), min(g[1], y0), max(g[2], x1), max(g[3], y1)
        return [tuple(groups[k]) for k in order]


@dataclass
class DocumentText:
    pages: list[PageText]
    warnings: list[str] = field(default_factory=list)

    @property
    def pages_without_text(self) -> list[int]:
        return [p.index for p in self.pages if not p.has_text]


def _line_chars(line: dict) -> list[tuple[str, Rect]]:
    out: list[tuple[str, Rect]] = []
    for span in line["spans"]:
        for ch in span["chars"]:
            out.append((ch["c"], tuple(ch["bbox"])))
    return out


def _image_area_ratio(page: pymupdf.Page) -> float:
    page_area = abs(page.rect) or 1.0
    img_area = sum(abs(pymupdf.Rect(i["bbox"]) & page.rect) for i in page.get_image_info())
    return min(1.0, img_area / page_area)


RAW_FLAGS = pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES


def extract_page(page: pymupdf.Page, raw: dict | None = None, ocr: bool = False) -> PageText:
    """raw: an alternative 'rawdict' (e.g. from OCR); default is the page's own text."""
    if raw is None:
        raw = page.get_text("rawdict", flags=RAW_FLAGS)
    text_parts: list[str] = []
    char_map: list = []

    def emit(c: str, entry) -> None:
        text_parts.append(c)
        char_map.append(entry)

    blocks = [b for b in raw["blocks"] if b.get("type") == 0]
    for bi, block in enumerate(blocks):
        lines = [_line_chars(l) for l in block["lines"]]
        lines = [l for l in lines if l]
        for li, chars in enumerate(lines):
            # strip trailing whitespace of the line
            while chars and chars[-1][0].isspace():
                chars = chars[:-1]
            if not chars:
                continue
            nxt = next((l for l in lines[li + 1:] if l), None)
            hyphen_join = (
                nxt is not None
                and len(chars) >= 2
                and chars[-1][0] in "-­‐"
                and chars[-2][0].isalpha()
            )
            next_first = next((c for c, _ in nxt if not c.isspace()), "") if nxt else ""
            for ci, (c, rect) in enumerate(chars):
                if hyphen_join and ci == len(chars) - 1 and next_first.islower():
                    continue  # drop soft line-break hyphen: "Ros-" + "si" -> "Rossi"
                emit(c, (rect, (bi, li)))
            if not hyphen_join:
                emit("\n", None)
        emit("\n", None)

    return PageText(
        index=page.number,
        width=page.rect.width,
        height=page.rect.height,
        text="".join(text_parts),
        char_map=char_map,
        image_area_ratio=_image_area_ratio(page),
        ocr=ocr,
    )


def _extract_with_ocr(page: pymupdf.Page, ocr_cfg: OcrConfig, warnings_ocr_failed: list[int]) -> PageText:
    from .ocr import merge_rawdicts, ocr_rawdict

    native_raw = page.get_text("rawdict", flags=RAW_FLAGS)
    native = extract_page(page, native_raw)
    full = not native.has_text
    if not full and not (ocr_cfg.pagine_con_immagini and native.image_area_ratio > ocr_cfg.soglia_area_immagini):
        return native
    try:
        raw = ocr_rawdict(page, ocr_cfg)
        if not full:
            raw = merge_rawdicts(native_raw, raw)
        return extract_page(page, raw, ocr=True)
    except Exception:  # noqa: BLE001
        log.exception("OCR fallito a pagina %d", page.number + 1)
        warnings_ocr_failed.append(page.number + 1)
        return native


def upright(data: bytes) -> bytes:
    """Bake page rotation into the content, so text, boxes and rendered pages share one coordinate system."""
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        rotated = [p for p in doc if p.rotation]
        if not rotated:
            return data
        for page in rotated:
            page.remove_rotation()
        return doc.tobytes()


def extract_document(doc: pymupdf.Document, ocr_cfg: OcrConfig | None = None) -> DocumentText:
    """Extract text; with ocr_cfg (and the OCR data installed) scanned pages are read with OCR."""
    from .ocr import missing_languages, ocr_available

    warnings: list[str] = []
    use_ocr = ocr_cfg is not None and ocr_available(ocr_cfg)
    failed: list[int] = []
    if use_ocr:
        pages = [_extract_with_ocr(p, ocr_cfg, failed) for p in doc]
    else:
        pages = [extract_page(p) for p in doc]

    ocr_pages = [p.index + 1 for p in pages if p.ocr]
    if ocr_pages:
        warnings.append(
            f"Pagine lette con OCR: {', '.join(map(str, ocr_pages))}. L'OCR può sbagliare qualche lettera "
            "e mancare dei nomi: controllale con più attenzione."
        )
    if failed:
        warnings.append(f"OCR non riuscito alle pagine: {', '.join(map(str, failed))}.")
    no_text = [p.index + 1 for p in pages if not p.has_text]
    if no_text:
        hint = "Oscurale a mano trascinando il mouse."
        if ocr_cfg is not None and not use_ocr and ocr_cfg.attivo:
            hint += (" Per leggerle con l'OCR installa i dati della lingua ("
                     f"mancano: {', '.join(missing_languages(ocr_cfg))}) con scripts/download_models.py.")
        warnings.append(
            f"Pagine senza testo analizzabile: {', '.join(map(str, no_text))}. {hint}"
        )
    big_img = [p.index + 1 for p in pages if p.has_text and not p.ocr and p.image_area_ratio > 0.25]
    if big_img:
        warnings.append(
            f"Pagine con immagini rilevanti (possono contenere nomi non analizzati): {', '.join(map(str, big_img))}."
        )
    n_annots = sum(len(list(p.annots() or [])) for p in doc)
    n_widgets = sum(len(list(p.widgets() or [])) for p in doc)
    extras = []
    if n_annots:
        extras.append(f"{n_annots} annotazioni")
    if n_widgets:
        extras.append(f"{n_widgets} campi modulo")
    if doc.get_toc():
        extras.append("segnalibri")
    if doc.embfile_count():
        extras.append(f"{doc.embfile_count()} allegati")
    meta = doc.metadata or {}
    if any(meta.get(k) for k in ("author", "title", "subject", "keywords")) or doc.get_xml_metadata():
        extras.append("metadati")
    if extras:
        warnings.append(
            "Il documento contiene " + ", ".join(extras) + ": non vengono analizzati, ma l'export li elimina."
        )
    return DocumentText(pages=pages, warnings=warnings)
