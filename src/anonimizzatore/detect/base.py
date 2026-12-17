from __future__ import annotations

from typing import Protocol

from ..extract import PageText
from ..model import Candidate


class Detector(Protocol):
    name: str

    def detect(self, page: PageText) -> list[Candidate]: ...
