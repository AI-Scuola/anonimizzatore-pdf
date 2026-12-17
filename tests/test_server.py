import pymupdf
from fastapi.testclient import TestClient

from anonimizzatore.config import load_config
from anonimizzatore.server import create_app


def _client():
    return TestClient(create_app(load_config(), use_model=False))


def _upload(c, path):
    with open(path, "rb") as f:
        r = c.post("/api/upload", files={"file": (path.name, f, "application/pdf")})
    assert r.status_code == 200, r.text
    return r.json()


def test_full_flow(pdfs):
    c = _client()
    assert c.get("/").status_code == 200
    s = _upload(c, pdfs["ambigui"])
    cats = {d["text"]: d["category"] for d in s["detections"]}
    assert cats["Rosa"] == "giallo" and cats["Bianco"] == "nero"
    assert c.get(f"/api/{s['id']}/page/0.png").headers["content-type"] == "image/png"

    # user resolves: Rosa -> nero, Costa -> scartato, plus a manual box
    dets = s["detections"]
    for d in dets:
        if d["text"] == "Rosa":
            d["category"] = "nero"
        if d["text"] == "Costa":
            d["category"] = "scartato"
    dets.append({"id": "m1", "page": 0, "rects": [[60, 600, 200, 620]], "text": "", "category": "nero",
                 "sources": ["manuale"], "score": 1, "reason": "", "manual": True})
    assert c.put(f"/api/{s['id']}/detections", json={"detections": dets}).status_code == 200

    r = c.post(f"/api/{s['id']}/export", json={"detections": dets, "blacken_yellow": True})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert "ambigui_anonimizzato.pdf" in r.headers["content-disposition"]
    out = pymupdf.open(stream=r.content, filetype="pdf")
    assert not out[0].get_text().strip()
    assert b"Rosa" not in r.content and b"Garibaldi" not in r.content


def test_session_file_roundtrip(pdfs):
    c = _client()
    s = _upload(c, pdfs["lettera"])
    saved = c.post(f"/api/{s['id']}/session-file", json={"detections": s["detections"]}).json()
    assert saved["sha256"] == s["sha256"]
    r = c.post(f"/api/{s['id']}/load-session", json={"sha256": saved["sha256"], "detections": saved["detections"]})
    assert r.status_code == 200
    bad = c.post(f"/api/{s['id']}/load-session", json={"sha256": "x" * 64, "detections": []})
    assert bad.status_code == 400


def test_rejects_non_pdf_and_foreign_host(pdfs):
    c = _client()
    r = c.post("/api/upload", files={"file": ("a.pdf", b"hello", "application/pdf")})
    assert r.status_code == 400
    r = c.get("/", headers={"host": "evil.example.com"})
    assert r.status_code == 400


def test_invalid_page_rejected(pdfs):
    c = _client()
    s = _upload(c, pdfs["negativi"])
    bad = [{"id": "x", "page": 9, "rects": [[0, 0, 10, 10]], "text": "", "category": "nero"}]
    assert c.put(f"/api/{s['id']}/detections", json={"detections": bad}).status_code == 400
