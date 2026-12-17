"""Detection pipeline: detectors -> classification -> propagation."""
from __future__ import annotations

import logging
import re

from ..config import DetectConfig
from ..extract import DocumentText
from ..model import Category, Detection
from .classify import classify_page
from .lexicon import APOS, CAP, LOW, PARTICLES, Lexicon, get_lexicon
from .rules_detector import RulesDetector

log = logging.getLogger(__name__)

_NOT_PROPAGATED = PARTICLES | {"sig", "dott", "avv", "ing", "prof", "via", "piazza"}


def analyze(doc_text: DocumentText, cfg: DetectConfig, use_model: bool = True) -> list[Detection]:
    lex = get_lexicon()
    detectors = [RulesDetector(lex)]
    if use_model:
        from .gliner_detector import GlinerDetector

        detectors.append(GlinerDetector(cfg))

    pairs: list[tuple[Detection, tuple[int, int]]] = []
    for page in doc_text.pages:
        if not page.has_text:
            continue
        cands = [c for d in detectors for c in d.detect(page)]
        pairs.extend(classify_page(page, cands, cfg, lex))

    pairs = propagate(doc_text, pairs, lex)
    log.info(
        "rilevamenti: %d neri, %d gialli",
        sum(d.category == Category.NERO for d, _ in pairs),
        sum(d.category == Category.GIALLO for d, _ in pairs),
    )
    return [d for d, _ in pairs]


def _variants(text: str) -> set[str]:
    words = re.findall(rf"(?:[Dd]|[Dd]ell|[Dd]all)[{APOS}][{CAP}][{LOW}{CAP}]+|[{CAP}{LOW}]+", text)
    out = {" ".join(text.split())}
    for w in words:
        if len(w) >= 3 and w.lower() not in _NOT_PROPAGATED:
            out.add(w[0].upper() + w[1:].lower() if not w.isupper() else w.capitalize())
    out |= {v.upper() for v in out}
    return out


def propagate(doc_text: DocumentText, pairs, lex: Lexicon):
    """Extend black names to their other occurrences (full name, single words, ALL CAPS)."""
    variants: set[str] = set()
    for d, _ in pairs:
        if d.category == Category.NERO and not d.manual:
            variants |= _variants(d.text)
    if not variants:
        return pairs

    by_page: dict[int, list] = {}
    for p in pairs:
        by_page.setdefault(p[0].page, []).append(p)

    # longest first so "Mario Rossi" wins over "Rossi"
    for v in sorted(variants, key=len, reverse=True):
        pattern = re.compile(
            rf"(?<![{CAP}{LOW}{APOS}])" + r"\s+".join(map(re.escape, v.split())) + rf"(?![{CAP}{LOW}])"
        )
        single_ambiguous = len(v.split()) == 1 and lex.is_ambiguous(v)
        for page in doc_text.pages:
            if not page.has_text:
                continue
            existing = by_page.setdefault(page.index, [])
            for m in pattern.finditer(page.text):
                s, e = m.span()
                overlap = [p for p in existing if p[1][0] < e and s < p[1][1]]
                if overlap:
                    for det, span in overlap:
                        if (
                            det.category == Category.GIALLO
                            and span == (s, e)
                            and "toponimo" not in det.sources
                            and not single_ambiguous
                        ):
                            det.category = Category.NERO
                            det.sources = sorted({*det.sources, "propagazione"})
                            det.reason += "; stesso nome oscurato altrove nel documento"
                    continue
                rects = page.rects_for_span(s, e)
                if not rects:
                    continue
                det = Detection(
                    page=page.index, rects=rects, text=page.text[s:e],
                    category=Category.GIALLO if single_ambiguous else Category.NERO,
                    sources=["propagazione"], score=0.8,
                    reason="stesso nome oscurato altrove nel documento", ocr=page.ocr,
                )
                existing.append((det, (s, e)))

    out = [p for page_pairs in by_page.values() for p in page_pairs]
    out.sort(key=lambda p: (p[0].page, p[1][0]))
    return out
