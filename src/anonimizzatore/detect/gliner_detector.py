"""GLiNER person-name detection, fully offline."""
from __future__ import annotations

import logging
import re
import threading

from ..config import MODELS_DIR, DetectConfig, force_offline
from ..extract import PageText
from ..model import Candidate
from .rules_detector import _TITLES

# titles/articles the model sometimes includes at the start of a name ("La dott.ssa Chiara ...")
_LEAD_RE = re.compile(rf"(?:(?i:{_TITLES})|La|Il|Lo|Le|Gli|L['’])\s+")

log = logging.getLogger(__name__)
_MODEL = None
_LOCK = threading.Lock()


class ModelMissingError(RuntimeError):
    pass


def model_path(cfg: DetectConfig):
    return MODELS_DIR / cfg.modello_gliner.replace("/", "__")


def load_model(cfg: DetectConfig):
    global _MODEL
    with _LOCK:
        if _MODEL is None:
            force_offline()
            path = model_path(cfg)
            if not (path / "gliner_config.json").exists():
                raise ModelMissingError(
                    "Modello non trovato. Esegui una volta: uv run python scripts/download_models.py"
                )
            import warnings

            warnings.filterwarnings("ignore")
            from transformers.utils import logging as hf_logging

            hf_logging.set_verbosity_error()
            from gliner import GLiNER

            _MODEL = GLiNER.from_pretrained(str(path), local_files_only=True)
            _MODEL.eval()
        return _MODEL


def _chunks(text: str, size: int, overlap: int):
    """Yield (offset, chunk) windows cut at whitespace."""
    n = len(text)
    start = 0
    while start < n:
        end = min(n, start + size)
        if end < n:
            cut = text.rfind(" ", start + size // 2, end)
            cut = max(cut, text.rfind("\n", start + size // 2, end))
            if cut > start:
                end = cut
        yield start, text[start:end]
        if end >= n:
            break
        nxt = max(start + 1, end - overlap)
        sp = text.find(" ", nxt, end)
        start = sp + 1 if sp != -1 else nxt


class GlinerDetector:
    name = "gliner"

    def __init__(self, cfg: DetectConfig):
        self.cfg = cfg
        self.model = load_model(cfg)

    def detect(self, page: PageText) -> list[Candidate]:
        best: dict[tuple[int, int], Candidate] = {}
        for off, chunk in _chunks(page.text, self.cfg.blocco_caratteri, self.cfg.sovrapposizione_caratteri):
            if not chunk.strip():
                continue
            ents = self.model.predict_entities(chunk, self.cfg.etichette, threshold=self.cfg.soglia_giallo)
            for e in ents:
                s, t = off + e["start"], off + e["end"]
                while (m := _LEAD_RE.match(page.text, s, t)) and m.end() < t:
                    s = m.end()
                key = (s, t)
                score = float(e["score"])
                if key not in best or best[key].score < score:
                    best[key] = Candidate(
                        page.index, s, t, page.text[s:t], "gliner", score, False,
                        f"modello: probabilità {score:.0%}",
                    )
        return list(best.values())
