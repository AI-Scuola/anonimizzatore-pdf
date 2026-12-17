"use strict";

const $ = (sel) => document.querySelector(sel);
const CYCLE = { nero: "giallo", giallo: "scartato", scartato: "nero" };

const st = {
  session: null,     // server session info
  dets: [],          // current detections
  selected: null,    // selected detection id
  undo: [],
  redo: [],
  scale: 1.4,        // CSS px per PDF point
  filter: "all",
  dirty: false,
};

// ---------- utilities ----------
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " error" : "");
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), isError ? 7000 : 3000);
}
function busy(on, text) {
  $("#busy").hidden = !on;
  if (text) $("#busy-text").textContent = text;
}
async function api(path, opts = {}) {
  const res = await fetch(path, opts).catch(() => {
    throw new Error("Il programma non risponde: riavvialo e riprova.");
  });
  if (!res.ok) {
    let msg = `Errore ${res.status}`;
    try { msg = (await res.json()).detail || msg; } catch (_) { /* not json */ }
    throw new Error(typeof msg === "string" ? msg : "Dati non validi: ricarica la pagina e riprova.");
  }
  return res;
}
function uid() { return Math.random().toString(16).slice(2, 14); }
function groupKey(d) { return d.manual ? "__manuale__" : d.text.replace(/\s+/g, " ").trim().toLowerCase(); }
function downloadBlob(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
}
function filenameFrom(res, fallback) {
  const cd = res.headers.get("Content-Disposition") || "";
  const m = cd.match(/filename\*=UTF-8''([^;]+)/);
  return m ? decodeURIComponent(m[1]) : fallback;
}
function modal(title, text, buttons) {
  return new Promise((resolve) => {
    $("#modal-title").textContent = title;
    $("#modal-text").textContent = text;
    const box = $("#modal-buttons");
    box.innerHTML = "";
    for (const b of buttons) {
      const el = document.createElement("button");
      el.className = "nr-bottone" + (b.primary ? " primario" : "");
      el.textContent = b.label;
      el.onclick = () => { $("#modal").close(); resolve(b.value); };
      box.appendChild(el);
    }
    $("#modal").oncancel = () => resolve(buttons[0].value);  // Esc: the first button is always the safe way out
    $("#modal").showModal();
    box.querySelector(".primario").focus();
  });
}

// ---------- state changes ----------
function snapshot() { return JSON.stringify(st.dets); }
function change(fn) {
  st.undo.push(snapshot());
  if (st.undo.length > 200) st.undo.shift();
  st.redo = [];
  fn();
  afterChange();
}
function afterChange() {
  st.dirty = true;
  renderBoxes();
  renderGroups();
  renderCounters();
  syncSoon();
}
let syncTimer = null;
function syncSoon() {
  clearTimeout(syncTimer);
  syncTimer = setTimeout(() => {
    if (!st.session) return;
    api(`/api/${st.session.id}/detections`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ detections: st.dets }),
    }).catch((e) => toast(e.message, true));
  }, 400);
}
function undo() {
  if (!st.undo.length) return;
  st.redo.push(snapshot());
  st.dets = JSON.parse(st.undo.pop());
  afterChange();
}
function redo() {
  if (!st.redo.length) return;
  st.undo.push(snapshot());
  st.dets = JSON.parse(st.redo.pop());
  afterChange();
}
function setCategory(id, cat, allOccurrences = false) {
  const d = st.dets.find((x) => x.id === id);
  if (!d) return;
  change(() => {
    const key = groupKey(d);
    for (const x of st.dets) {
      if (x.id === id || (allOccurrences && !d.manual && groupKey(x) === key)) x.category = cat;
    }
  });
}
function setGroupCategory(key, cat) {
  change(() => { for (const x of st.dets) if (groupKey(x) === key) x.category = cat; });
}

// ---------- rendering ----------
function computeScale() {
  if (!st.session) return;
  const avail = $("#viewer").clientWidth - (innerWidth > 900 ? 48 : 32);
  const maxW = Math.max(...st.session.pages.map((p) => p.width));
  st.scale = Math.max(0.3, Math.min(1.6, avail / maxW));
}

function renderPages() {
  const wrap = $("#pages");
  wrap.innerHTML = "";
  $("#dropzone").hidden = !!st.session;
  if (!st.session) return;
  computeScale();
  st.session.pages.forEach((p, n) => {
    const page = document.createElement("div");
    page.className = "page" + (p.has_text ? "" : " notext") + (p.ocr ? " ocr" : "");
    page.style.width = p.width * st.scale + "px";
    page.style.height = p.height * st.scale + "px";
    page.dataset.page = n;
    const num = document.createElement("div");
    num.className = "num";
    num.textContent = `Pagina ${n + 1}`;
    const img = document.createElement("img");
    img.loading = "lazy";
    img.alt = "";
    img.src = `/api/${st.session.id}/page/${n}.png`;
    const ov = document.createElement("div");
    ov.className = "overlay";
    attachDrawing(ov, n);
    page.append(num, img, ov);
    wrap.appendChild(page);
  });
  renderBoxes();
}

function renderBoxes() {
  const focused = document.activeElement?.dataset?.id;
  document.querySelectorAll(".overlay").forEach((ov) => (ov.innerHTML = ""));
  const overlays = document.querySelectorAll(".overlay");
  for (const d of st.dets) {
    const ov = overlays[d.page];
    if (!ov) continue;
    for (const r of d.rects) {
      const b = document.createElement("div");
      b.className = `box ${d.category}` + (d.id === st.selected ? " selected" : "");
      b.dataset.id = d.id;
      b.style.left = r[0] * st.scale + "px";
      b.style.top = r[1] * st.scale + "px";
      b.style.width = (r[2] - r[0]) * st.scale + "px";
      b.style.height = (r[3] - r[1]) * st.scale + "px";
      const label = d.manual ? "Zona aggiunta a mano" : `“${d.text.replace(/\s+/g, " ")}”`;
      b.title = `${label}\n${d.reason || ""}\nFonti: ${(d.sources || []).join(", ")}`.trim();
      b.addEventListener("mousedown", (e) => e.stopPropagation());
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        st.selected = d.id;
        setCategory(d.id, CYCLE[d.category]);
      });
      b.tabIndex = 0;
      b.setAttribute("role", "button");
      b.setAttribute("aria-label", `${d.category}: ${label}`);
      b.addEventListener("focus", () => {
        st.selected = d.id;
        document.querySelectorAll(".box").forEach((x) => x.classList.toggle("selected", x.dataset.id === d.id));
      });
      ov.appendChild(b);
    }
  }
  if (focused) document.querySelector(`.box[data-id="${focused}"]`)?.focus({ preventScroll: true });
}

function renderCounters() {
  const n = st.dets.filter((d) => d.category === "nero").length;
  const g = st.dets.filter((d) => d.category === "giallo").length;
  $("#counters").hidden = !st.session;
  $("#c-nero").textContent = n === 1 ? "1 nero" : `${n} neri`;
  $("#c-giallo").textContent = g === 1 ? "1 giallo da rivedere" : `${g} gialli da rivedere`;
  const noText = st.session ? st.session.pages.filter((p) => !p.has_text).length : 0;
  $("#c-notext").hidden = !noText;
  $("#c-notext").textContent = noText === 1 ? "1 pagina senza testo" : `${noText} pagine senza testo`;
  $("#btn-undo").disabled = !st.undo.length;
  $("#btn-redo").disabled = !st.redo.length;
  for (const id of ["#btn-export", "#btn-save", "#btn-load"]) $(id).disabled = !st.session;
  // one main action at a time: open first, then export
  $("#btn-open").classList.toggle("primario", !st.session);
  $("#btn-export").classList.toggle("primario", !!st.session);
}

function renderGroups() {
  const groups = new Map();
  for (const d of st.dets) {
    const k = groupKey(d);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(d);
  }
  const ul = $("#groups");
  ul.innerHTML = "";
  const order = { giallo: 0, misto: 1, nero: 2, scartato: 3 };
  const rows = [...groups.entries()].map(([k, list]) => {
    const cats = new Set(list.map((d) => d.category));
    const cat = cats.size === 1 ? [...cats][0] : "misto";
    return { k, list, cat };
  });
  rows.sort((a, b) => order[a.cat] - order[b.cat] || a.list[0].page - b.list[0].page);
  for (const { k, list, cat } of rows) {
    if (st.filter !== "all" && !list.some((d) => d.category === st.filter)) continue;
    const li = document.createElement("li");
    const dot = document.createElement("span");
    dot.className = `dot ${cat}`;
    const label = document.createElement("button");
    label.className = "label";
    const pages = [...new Set(list.map((d) => d.page + 1))].join(", ");
    const name = k === "__manuale__" ? "Zone aggiunte a mano" : list[0].text.replace(/\s+/g, " ");
    label.textContent = name + " ";
    const small = document.createElement("small");
    small.textContent = `${list.length}× · pag. ${pages}`;
    label.appendChild(small);
    label.title = list[0].reason || "";
    label.onclick = () => focusDetection(list[0].id);
    li.append(dot, label);
    for (const [txt, c, tip] of [["N", "nero", "Oscura tutte"], ["G", "giallo", "Segna tutte come dubbie"], ["S", "scartato", "Scarta tutte"]]) {
      const b = document.createElement("button");
      b.className = "mini";
      b.textContent = txt;
      b.title = tip + " le occorrenze";
      b.setAttribute("aria-label", `${b.title}: ${name}`);
      b.setAttribute("aria-pressed", cat === c);
      b.onclick = () => setGroupCategory(k, c);
      li.appendChild(b);
    }
    ul.appendChild(li);
  }
}

function focusDetection(id) {
  st.selected = id;
  renderBoxes();
  const el = document.querySelector(`.box[data-id="${id}"]`);
  if (el) {
    el.scrollIntoView({ behavior: "smooth", block: "center" });
  }
}

// ---------- drawing manual boxes ----------
function attachDrawing(ov, pageIndex) {
  ov.addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    const rect = ov.getBoundingClientRect();
    const x0 = e.clientX - rect.left, y0 = e.clientY - rect.top;
    const draw = document.createElement("div");
    draw.className = "drawing";
    ov.appendChild(draw);
    const move = (ev) => {
      const x1 = ev.clientX - rect.left, y1 = ev.clientY - rect.top;
      Object.assign(draw.style, {
        left: Math.min(x0, x1) + "px", top: Math.min(y0, y1) + "px",
        width: Math.abs(x1 - x0) + "px", height: Math.abs(y1 - y0) + "px",
      });
    };
    const up = (ev) => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
      draw.remove();
      const x1 = ev.clientX - rect.left, y1 = ev.clientY - rect.top;
      if (Math.abs(x1 - x0) < 4 || Math.abs(y1 - y0) < 4) { st.selected = null; renderBoxes(); return; }
      const s = st.scale;
      const p = st.session.pages[pageIndex];
      const clamp = (v, max) => Math.max(0, Math.min(max, v));
      const r = [
        clamp(Math.min(x0, x1) / s, p.width), clamp(Math.min(y0, y1) / s, p.height),
        clamp(Math.max(x0, x1) / s, p.width), clamp(Math.max(y0, y1) / s, p.height),
      ];
      const det = {
        id: uid(), page: pageIndex, rects: [r], text: "", category: "nero",
        sources: ["manuale"], score: 1, reason: "zona aggiunta a mano", manual: true,
      };
      st.selected = det.id;
      change(() => st.dets.push(det));
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
  });
}

// ---------- actions ----------
async function openPdf(file) {
  if (!file) return;
  if (st.dirty && !(await confirmDiscard())) return;
  if (st.session) api(`/api/${st.session.id}/close`, { method: "POST" }).catch(() => {});
  const fd = new FormData();
  fd.append("file", file);
  busy(true, "Analisi del documento in corso… (la prima volta il modello impiega qualche secondo a caricarsi)");
  try {
    const res = await api("/api/upload", { method: "POST", body: fd });
    const s = await res.json();
    st.session = s;
    st.dets = s.detections;
    st.undo = []; st.redo = []; st.selected = null; st.dirty = false;
    $("#doc-name").textContent = s.filename;
    $("#doc-name").title = s.filename;
    renderWarnings(s.warnings);
    renderPages();
    renderGroups();
    renderCounters();
    const g = st.dets.filter((d) => d.category === "giallo").length;
    toast(st.dets.length ? `Nomi trovati: ${st.dets.length}${g ? `, di cui ${g} da rivedere` : ""}.` : "Nessun nome trovato: controlla comunque le pagine.");
  } catch (e) {
    toast(e.message, true);
  } finally {
    busy(false);
    $("#file-input").value = "";
  }
}

async function confirmDiscard() {
  return (await modal("Revisione non esportata",
    "Se apri un altro PDF perdi le modifiche alla revisione di questo.",
    [{ label: "Resta su questo", value: false }, { label: "Apri un altro PDF", value: true, primary: true }]));
}

function renderWarnings(list) {
  const box = $("#warnings");
  box.innerHTML = "";
  for (const w of list || []) {
    const div = document.createElement("div");
    div.className = "nr-messaggio attenzione";
    div.textContent = w;
    box.appendChild(div);
  }
}

async function exportPdf() {
  if (!st.session) return;
  const g = st.dets.filter((d) => d.category === "giallo").length;
  let blackenYellow = true;
  if (g > 0) {
    const choice = await modal(
      "Restano zone gialle",
      `${g === 1 ? "C'è 1 zona gialla non ancora decisa" : `Ci sono ${g} zone gialle non ancora decise`}. Come vuoi esportare?`,
      [
        { label: "Annulla", value: null },
        { label: "Esporta con evidenziazione gialla (testo leggibile)", value: "yellow" },
        { label: "Annerisci tutti i gialli", value: "black", primary: true },
      ]);
    if (!choice) return;
    blackenYellow = choice === "black";
  }
  busy(true, "Creazione e verifica del PDF anonimizzato…");
  try {
    const res = await api(`/api/${st.session.id}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ detections: st.dets, blacken_yellow: blackenYellow }),
    });
    const blob = await res.blob();
    downloadBlob(blob, filenameFrom(res, "documento_anonimizzato.pdf"));
    st.dirty = false;
    toast("PDF anonimizzato creato e verificato.");
  } catch (e) {
    toast(e.message, true);
  } finally {
    busy(false);
  }
}

async function saveSession() {
  if (!st.session) return;
  const ok = await modal("Salva revisione",
    "Il file di revisione contiene i nomi trovati nel documento: conservalo con la stessa cura del documento originale.",
    [{ label: "Annulla", value: false }, { label: "Salva revisione", value: true, primary: true }]);
  if (!ok) return;
  try {
    const res = await api(`/api/${st.session.id}/session-file`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ detections: st.dets }),
    });
    downloadBlob(await res.blob(), filenameFrom(res, "revisione.json"));
  } catch (e) { toast(e.message, true); }
}

async function loadSession(file) {
  if (!file) return;
  if (!st.session) { toast("Apri prima il PDF a cui si riferisce la revisione.", true); return; }
  try {
    const data = JSON.parse(await file.text());
    const res = await api(`/api/${st.session.id}/load-session`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sha256: data.sha256, detections: data.detections }),
    });
    const body = await res.json();
    change(() => { st.dets = body.detections; });
    toast("Revisione caricata.");
  } catch (e) {
    toast(e.message || "File di revisione non valido.", true);
  } finally {
    $("#session-input").value = "";
  }
}

async function pollModel() {
  try {
    const s = await (await fetch("/api/status")).json();
    const label = { pronto: "modello pronto", caricamento: "carico il modello…", assente: "modello assente: solo regole", errore: "errore modello: solo regole" };
    $("#model-status").textContent = (label[s.model] || "") + (s.ocr ? " · OCR attivo" : " · OCR non disponibile");
    $("#model-status").title = s.error || "";
    if (s.model === "caricamento") setTimeout(pollModel, 1500);
  } catch (_) { /* server closed */ }
}

// ---------- events ----------
$("#file-input").addEventListener("change", (e) => openPdf(e.target.files[0]));
$("#session-input").addEventListener("change", (e) => loadSession(e.target.files[0]));
$("#btn-export").onclick = exportPdf;
$("#btn-save").onclick = saveSession;
$("#btn-undo").onclick = undo;
$("#btn-redo").onclick = redo;
$("#filter").onchange = (e) => { st.filter = e.target.value; renderGroups(); };
$("#show-discarded").onchange = (e) => document.body.classList.toggle("show-discarded", e.target.checked);
$("#btn-open").onclick = () => $("#file-input").click();
$("#btn-load").onclick = () => $("#session-input").click();

const viewer = $("#viewer");
viewer.addEventListener("dragover", (e) => { e.preventDefault(); $("#dropzone").classList.add("drag"); });
viewer.addEventListener("dragleave", () => $("#dropzone").classList.remove("drag"));
viewer.addEventListener("drop", (e) => {
  e.preventDefault();
  $("#dropzone").classList.remove("drag");
  const f = e.dataTransfer.files[0];
  if (f) openPdf(f);
});

document.addEventListener("keydown", (e) => {
  if ((e.target.tagName === "INPUT" && e.target.type !== "checkbox") || e.target.tagName === "SELECT" || $("#modal").open) return;
  const ctrl = e.ctrlKey || e.metaKey;
  if (ctrl && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); return; }
  if (ctrl && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); return; }
  if (!st.selected) return;
  if ((e.key === "Enter" || e.key === " ") && e.target.classList.contains("box")) {
    e.preventDefault();
    const d = st.dets.find((x) => x.id === st.selected);
    setCategory(d.id, CYCLE[d.category]);
    return;
  }
  const map = { n: "nero", g: "giallo", s: "scartato" };
  const k = e.key.toLowerCase();
  if (map[k] && !ctrl) { e.preventDefault(); setCategory(st.selected, map[k], e.shiftKey); return; }
  if (e.key === "Delete" || e.key === "Backspace") {
    e.preventDefault();
    const d = st.dets.find((x) => x.id === st.selected);
    if (!d) return;
    if (d.manual) change(() => { st.dets = st.dets.filter((x) => x.id !== d.id); st.selected = null; });
    else setCategory(d.id, "scartato");
    return;
  }
  if (e.key === "Escape") { st.selected = null; renderBoxes(); }
});

let resizeTimer = null;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => { if (st.session) renderPages(); }, 200);
});
window.addEventListener("beforeunload", (e) => { if (st.dirty) { e.preventDefault(); e.returnValue = ""; } });

renderCounters();
pollModel();
