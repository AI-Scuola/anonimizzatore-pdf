"""One-time download of the GLiNER model and the OCR language data into ./models (the only step that uses the network).

Usage:  uv run python scripts/download_models.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from anonimizzatore.config import MODELS_DIR, load_config  # noqa: E402

os.environ["HF_HOME"] = str(MODELS_DIR / "hf")
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"


def main() -> None:
    if "--solo-ocr" in sys.argv:
        download_tessdata()
        return
    cfg = load_config()
    name = cfg.detect.modello_gliner
    target = MODELS_DIR / name.replace("/", "__")
    from huggingface_hub import snapshot_download

    print(f"Scarico {name} in {target} ...")
    snapshot_download(
        repo_id=name,
        local_dir=str(target),
        allow_patterns=["*.json", "*.safetensors", "*.md"],  # skip duplicate pytorch_model.bin
    )
    # GLiNER also needs the backbone tokenizer/config referenced by the model
    import json

    cfg_file = target / "gliner_config.json"
    if cfg_file.exists():
        backbone = json.loads(cfg_file.read_text(encoding="utf-8")).get("model_name")
        if backbone:
            print(f"Scarico il backbone {backbone} nella cache locale ...")
            snapshot_download(
                repo_id=backbone,
                allow_patterns=["*.json", "*.model", "*.txt"],  # tokenizer + config only, no weights
            )
    download_tessdata()
    print("Fatto. Da ora l'app funziona offline.")


TESSDATA_URL = "https://github.com/tesseract-ocr/tessdata_best/raw/main/{lang}.traineddata"


def download_tessdata() -> None:
    """Italian (+ English) Tesseract language data into ./models/tessdata."""
    import shutil
    import urllib.request

    from anonimizzatore.ocr import TESSDATA_DIR

    TESSDATA_DIR.mkdir(parents=True, exist_ok=True)
    for lang in ("ita", "eng"):
        dest = TESSDATA_DIR / f"{lang}.traineddata"
        if dest.exists():
            continue
        print(f"Scarico i dati OCR per la lingua '{lang}' ...")
        tmp = dest.with_suffix(".part")
        with urllib.request.urlopen(TESSDATA_URL.format(lang=lang)) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        tmp.replace(dest)


if __name__ == "__main__":
    main()
