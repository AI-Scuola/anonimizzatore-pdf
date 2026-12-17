"""Dev helper: run detection on the synthetic fixtures and print results."""
import sys
import time
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fixtures.make_pdfs import build_all  # noqa: E402

from anonimizzatore.config import load_config  # noqa: E402
from anonimizzatore.detect import analyze  # noqa: E402
from anonimizzatore.extract import extract_document  # noqa: E402

use_model = "--no-model" not in sys.argv
cfg = load_config()
for name, path in build_all(ROOT / "tests" / "fixtures" / "out").items():
    t = time.time()
    dets = analyze(extract_document(pymupdf.open(path)), cfg.detect, use_model=use_model)
    print(f"== {name} ({time.time() - t:.1f}s)")
    for d in dets:
        print(f"  {d.category.value:7} {d.text!r:32} {d.score:.2f} {','.join(d.sources)}")
