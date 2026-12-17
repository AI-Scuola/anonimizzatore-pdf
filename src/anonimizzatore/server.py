"""Local review web app (FastAPI). Everything stays in memory; nothing is written to disk."""
from __future__ import annotations

import hashlib
import logging
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

import pymupdf
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import Config, load_config
from .detect import analyze
from .export import ExportError, ExportOptions, export_verified
from .extract import DocumentText, extract_document, upright
from .model import Category, Detection

log = logging.getLogger("anonimizzatore")
STATIC = Path(__file__).parent / "static"
MAX_UPLOAD = 200 * 1024 * 1024
RENDER_SCALE = 2.0


@dataclass
class Session:
    id: str
    filename: str
    pdf: bytes
    sha256: str
    doc_text: DocumentText
    detections: list[Detection]
    warnings: list[str]
    page_sizes: list[tuple[float, float]]
    png_cache: dict[int, bytes] = field(default_factory=dict)


class DetectionsIn(BaseModel):
    detections: list[dict]


class ExportIn(BaseModel):
    detections: list[dict]
    blacken_yellow: bool = True


class SessionFileIn(BaseModel):
    sha256: str
    detections: list[dict]


class _ModelState:
    status = "assente"  # "caricamento" | "pronto" | "assente" | "errore"
    error = ""


def create_app(cfg: Config | None = None, use_model: bool = True) -> FastAPI:
    cfg = cfg or load_config()
    app = FastAPI(title="Anonimizzatore PDF", docs_url=None, redoc_url=None, openapi_url=None)
    # refuse requests addressed to any other host name (protects against DNS rebinding)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
    state: dict[str, Session] = {}
    model = _ModelState()

    def warm_up() -> None:
        from .detect.gliner_detector import ModelMissingError, load_model

        model.status = "caricamento"
        try:
            load_model(cfg.detect)
            model.status = "pronto"
        except ModelMissingError as e:
            model.status, model.error = "assente", str(e)
        except Exception as e:  # noqa: BLE001
            model.status, model.error = "errore", type(e).__name__
            log.exception("caricamento modello fallito")

    if use_model:
        threading.Thread(target=warm_up, daemon=True).start()

    def current(session_id: str) -> Session:
        s = state.get(session_id)
        if not s:
            raise HTTPException(404, "Sessione non trovata: ricarica il documento.")
        return s

    def parse_dets(items: list[dict], s: Session) -> list[Detection]:
        out = []
        for d in items:
            try:
                det = Detection.from_dict(d)
            except Exception as e:  # noqa: BLE001
                raise HTTPException(400, "Rilevamento non valido.") from e
            if not 0 <= det.page < len(s.page_sizes):
                raise HTTPException(400, "Pagina non valida.")
            out.append(det)
        return out

    def session_json(s: Session) -> dict:
        return {
            "id": s.id,
            "filename": s.filename,
            "sha256": s.sha256,
            "pages": [{"width": w, "height": h, "has_text": p.has_text, "ocr": p.ocr}
                      for (w, h), p in zip(s.page_sizes, s.doc_text.pages)],
            "warnings": s.warnings,
            "detections": [d.to_dict() for d in s.detections],
            "render_scale": RENDER_SCALE,
        }

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/status")
    def status():
        from .ocr import ocr_available

        return {"model": model.status, "error": model.error, "has_session": bool(state),
                "ocr": ocr_available(cfg.ocr)}

    @app.post("/api/upload")
    async def upload(file: UploadFile = File(...)):
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Il file supera i 200 MB: dividilo in più PDF e riprova.")
        if not data.startswith(b"%PDF"):
            raise HTTPException(400, "Il file non è un PDF: scegline uno con estensione .pdf.")

        def work() -> Session:
            doc = pymupdf.open(stream=data, filetype="pdf")
            if doc.needs_pass:
                raise HTTPException(400, "Il PDF è protetto da password: salvane una copia senza password e riprova.")
            doc.close()
            pdf = upright(data)
            doc = pymupdf.open(stream=pdf, filetype="pdf")
            dt = extract_document(doc, cfg.ocr)
            warnings = list(dt.warnings)
            run_model = use_model and model.status in ("pronto", "caricamento")
            if run_model and model.status == "caricamento":
                from .detect.gliner_detector import load_model

                load_model(cfg.detect)  # waits for the warm-up thread
                model.status = "pronto"
            if not run_model:
                warnings.insert(0, "Modello di riconoscimento non disponibile: uso solo le regole e gli elenchi. "
                                   "Per scaricarlo chiudi il programma ed esegui: uv run python scripts/download_models.py")
            dets = analyze(dt, cfg.detect, use_model=run_model)
            sizes = [(p.rect.width, p.rect.height) for p in doc]
            doc.close()
            return Session(
                id=uuid.uuid4().hex, filename=Path(file.filename or "documento.pdf").name, pdf=pdf,
                sha256=hashlib.sha256(data).hexdigest(), doc_text=dt, detections=dets,
                warnings=warnings, page_sizes=sizes,
            )

        try:
            s = await run_in_threadpool(work)
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            log.exception("analisi fallita")
            raise HTTPException(400, "Impossibile leggere il PDF: aprilo con un altro programma, salvane una copia e riprova.") from e
        state.clear()  # one document at a time
        state[s.id] = s
        log.info("documento caricato: %d pagine, %d rilevamenti", len(s.page_sizes), len(s.detections))
        return session_json(s)

    @app.get("/api/{session_id}/page/{n}.png")
    def page_png(session_id: str, n: int):
        s = current(session_id)
        if not 0 <= n < len(s.page_sizes):
            raise HTTPException(404)
        if n not in s.png_cache:
            doc = pymupdf.open(stream=s.pdf, filetype="pdf")
            pix = doc[n].get_pixmap(matrix=pymupdf.Matrix(RENDER_SCALE, RENDER_SCALE), alpha=False)
            s.png_cache[n] = pix.tobytes("png")
            doc.close()
        return Response(s.png_cache[n], media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.put("/api/{session_id}/detections")
    def put_detections(session_id: str, body: DetectionsIn):
        s = current(session_id)
        s.detections = parse_dets(body.detections, s)
        return {"ok": True}

    @app.post("/api/{session_id}/export")
    async def export(session_id: str, body: ExportIn):
        s = current(session_id)
        dets = parse_dets(body.detections, s)
        try:
            data = await run_in_threadpool(
                export_verified, s.pdf, dets, cfg.export, ExportOptions(blacken_yellow=body.blacken_yellow)
            )
        except ExportError as e:
            raise HTTPException(500, str(e)) from e
        name = Path(s.filename).stem + "_anonimizzato.pdf"
        n_black = sum(d.category == Category.NERO for d in dets)
        log.info("export completato: %d pagine, %d zone nere", len(s.page_sizes), n_black)
        return Response(data, media_type="application/pdf", headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
            "Cache-Control": "no-store",
        })

    @app.post("/api/{session_id}/session-file")
    def save_session(session_id: str, body: DetectionsIn):
        s = current(session_id)
        dets = parse_dets(body.detections, s)
        payload = {"formato": "anonimizzatore-sessione-1", "filename": s.filename, "sha256": s.sha256,
                   "detections": [d.to_dict() for d in dets]}
        name = Path(s.filename).stem + ".revisione.json"
        return JSONResponse(payload, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

    @app.post("/api/{session_id}/load-session")
    def load_session(session_id: str, body: SessionFileIn):
        s = current(session_id)
        if body.sha256 != s.sha256:
            raise HTTPException(400, "Il file di revisione appartiene a un altro documento.")
        s.detections = parse_dets(body.detections, s)
        return {"detections": [d.to_dict() for d in s.detections]}

    @app.post("/api/{session_id}/close")
    def close(session_id: str):
        state.pop(session_id, None)
        return {"ok": True}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
