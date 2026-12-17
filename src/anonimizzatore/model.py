"""Core data types."""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum


class Category(str, Enum):
    NERO = "nero"          # certain person name: redact
    GIALLO = "giallo"      # ambiguous: needs review
    SCARTATO = "scartato"  # user decided not to redact


Rect = tuple[float, float, float, float]  # x0, y0, x1, y1 in PDF points


@dataclass
class Candidate:
    """Raw output of a detector, in page-text character offsets."""
    page: int
    start: int
    end: int
    text: str
    source: str           # "gliner", "titolo", "elenchi", "propagazione", ...
    score: float          # 0..1
    strong: bool = False  # rule-based strong evidence
    reason: str = ""


@dataclass
class Detection:
    page: int
    rects: list[Rect]
    text: str
    category: Category
    sources: list[str] = field(default_factory=list)
    score: float = 0.0
    reason: str = ""
    manual: bool = False
    ocr: bool = False  # found in OCR text: boxes are less precise, export uses a wider margin
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def to_dict(self) -> dict:
        d = asdict(self)
        d["category"] = self.category.value
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Detection":
        d = dict(d)
        d["category"] = Category(d["category"])
        d["rects"] = [tuple(r) for r in d["rects"]]
        known = cls.__dataclass_fields__
        return cls(**{k: v for k, v in d.items() if k in known})
