"""Merge candidates and assign NERO / GIALLO (SPEC § 4.4)."""
from __future__ import annotations

from ..config import DetectConfig
from ..extract import PageText
from ..model import Candidate, Category, Detection
from .lexicon import Lexicon

_EDGE = " \t\n,;:()[]\"«»"


def _trim(c: Candidate, text: str) -> Candidate | None:
    s, e = c.start, c.end
    while s < e and text[s] in _EDGE:
        s += 1
    while e > s and text[e - 1] in _EDGE:
        e -= 1
    # keep a trailing dot only for initials ("Rossi M.")
    if e > s and text[e - 1] == "." and not (e - s >= 2 and text[e - 2].isupper() and (e - s == 2 or not text[e - 3].isalpha())):
        e -= 1
    if e - s < 2:
        return None
    c.start, c.end, c.text = s, e, text[s:e]
    return c


def classify_page(
    page: PageText, cands: list[Candidate], cfg: DetectConfig, lex: Lexicon
) -> list[tuple[Detection, tuple[int, int]]]:
    """Return (detection, (start, end) in page text) pairs."""
    text = page.text
    cands = [t for c in cands if (t := _trim(c, text))]
    cands.sort(key=lambda c: (c.start, -c.end))
    clusters: list[list[Candidate]] = []
    end = -1
    for c in cands:
        if clusters and c.start < end:
            clusters[-1].append(c)
            end = max(end, c.end)
        else:
            clusters.append([c])
            end = c.end

    out: list[tuple[Detection, tuple[int, int]]] = []
    for cl in clusters:
        s, e = min(c.start for c in cl), max(c.end for c in cl)
        span = text[s:e]
        sources = sorted({c.source for c in cl})
        strong = any(c.strong for c in cl)
        gl = max((c.score for c in cl if c.source == "gliner"), default=0.0)
        top = max(c.score for c in cl)
        ambiguous = lex.all_ambiguous(span)
        independent = len({c.source for c in cl if c.source in ("gliner", "elenchi")}) >= 2

        if "toponimo" in sources and "titolo" not in sources:
            cat = Category.GIALLO
        elif strong:
            cat = Category.NERO
        elif gl >= cfg.soglia_nero and not ambiguous:
            cat = Category.NERO
        elif independent and gl >= cfg.soglia_giallo and not ambiguous:
            cat = Category.NERO
        elif top >= cfg.soglia_giallo:
            cat = Category.GIALLO
        else:
            continue

        rects = page.rects_for_span(s, e)
        if not rects:
            continue
        reasons = list(dict.fromkeys(c.reason for c in cl if c.reason))
        det = Detection(page=page.index, rects=rects, text=span, category=cat,
                        sources=sources, score=round(top, 3), reason="; ".join(reasons), ocr=page.ocr)
        out.append((det, (s, e)))
    return out
