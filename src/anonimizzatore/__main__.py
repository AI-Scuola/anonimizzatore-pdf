"""Start the local app:  uv run anonimizzatore   (or: uv run python -m anonimizzatore)"""
from __future__ import annotations

import argparse
import logging
import threading
import webbrowser

from .config import force_offline, load_config


def main() -> None:
    force_offline()  # before any Hugging Face import
    parser = argparse.ArgumentParser(description="Anonimizzatore PDF locale")
    parser.add_argument("--no-browser", action="store_true", help="non aprire il browser")
    parser.add_argument("--no-model", action="store_true", help="usa solo regole ed elenchi")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    import uvicorn

    from .server import create_app

    app = create_app(cfg, use_model=not args.no_model)
    url = f"http://{cfg.server.host}:{cfg.server.porta}/"
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"Anonimizzatore in esecuzione su {url}  (Ctrl+C per chiudere)")
    uvicorn.run(app, host=cfg.server.host, port=cfg.server.porta, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
