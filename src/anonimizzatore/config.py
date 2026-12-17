"""Configuration loading (config.toml at the project root, with defaults)."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
MODELS_DIR = PROJECT_ROOT / "models"


@dataclass
class DetectConfig:
    soglia_nero: float = 0.70
    soglia_giallo: float = 0.35
    modello_gliner: str = "urchade/gliner_multi-v2.1"
    etichette: list[str] = field(default_factory=lambda: ["persona", "person"])
    blocco_caratteri: int = 1200
    sovrapposizione_caratteri: int = 200


@dataclass
class ExportConfig:
    dpi: int = 300
    margine_pt: float = 1.5
    margine_ocr_pt: float = 3.0
    formato_immagine: str = "png"
    qualita_jpeg: int = 90


@dataclass
class OcrConfig:
    attivo: bool = True
    lingua: str = "ita+eng"
    dpi: int = 300
    riduci_rumore: bool = True
    # also OCR the image areas of pages that have some native text (e.g. scans with a typed header)
    pagine_con_immagini: bool = True
    soglia_area_immagini: float = 0.25


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    porta: int = 8765


@dataclass
class Config:
    detect: DetectConfig = field(default_factory=DetectConfig)
    export: ExportConfig = field(default_factory=ExportConfig)
    ocr: OcrConfig = field(default_factory=OcrConfig)
    server: ServerConfig = field(default_factory=ServerConfig)


def load_config(path: Path | None = None) -> Config:
    path = path or Path(os.environ.get("ANONIMIZZATORE_CONFIG", PROJECT_ROOT / "config.toml"))
    cfg = Config()
    if path.exists():
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        for section, obj in (
            ("detect", cfg.detect), ("export", cfg.export), ("ocr", cfg.ocr), ("server", cfg.server)
        ):
            for key, value in raw.get(section, {}).items():
                if hasattr(obj, key):
                    setattr(obj, key, value)
    if cfg.server.host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Il server deve ascoltare solo in locale (127.0.0.1).")
    return cfg


def force_offline() -> None:
    """Prevent any model hub access at runtime."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ.setdefault("HF_HOME", str(MODELS_DIR / "hf"))
