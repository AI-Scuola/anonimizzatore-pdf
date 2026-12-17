# Specifica — Anonimizzatore PDF locale (v1, senza LLM)

## 1. Obiettivo

L'utente apre un PDF, l'app propone le zone da oscurare, l'utente le rivede ed esporta un PDF anonimizzato da cui il testo oscurato non è recuperabile in alcun modo.

| Categoria | Significato | Nella revisione | Nell'export |
|---|---|---|---|
| **NERO** | Nome o cognome di persona riconosciuto con certezza | Rettangolo nero semitrasparente (per vedere cosa copre) | Nero pieno, irreversibile |
| **GIALLO** | Caso ambiguo: forse è un nome, forse no | Evidenziazione gialla | Vedi § 6.3 |
| **SCARTATO** | L'utente ha deciso che non va oscurato | Contorno grigio tratteggiato (solo se "mostra scartati") | Nessuna modifica |

OCR delle pagine scansionate: aggiunto (Tesseract, vedi `README.md` § Scansioni). Fuori ambito in v1: LLM, altri dati personali (codice fiscale, indirizzi, telefoni). L'architettura deve però permettere di aggiungere nuovi "rilevatori" senza toccare il resto.

## 2. Struttura del progetto

```
anonimizzatore/
  pyproject.toml
  config.toml
  README.md
  scripts/download_models.py
  data/
    nomi_it.txt            # nomi propri italiani, uno per riga
    cognomi_it.txt         # cognomi italiani
    parole_comuni_ambigue.txt  # es. Rosa, Bianco, Marino, Costa, Serena, Fortunato, Sole, Pace
  src/anonimizzatore/
    extract.py     # PDF → parole con coordinate
    detect/
      base.py      # interfaccia Detector
      gliner_detector.py
      rules_detector.py   # titoli, elenchi nomi, pattern
      propagate.py        # estende i nomi trovati alle altre occorrenze
      classify.py         # assegna NERO / GIALLO
    model.py       # dataclass Detection, Session
    export.py      # export sicuro
    verify.py      # verifica automatica del PDF esportato
    server.py      # FastAPI
    static/        # index.html, app.js, style.css
  tests/
    fixtures/make_pdfs.py  # genera PDF sintetici
    test_extract.py
    test_detect.py
    test_export_security.py
```

Per gli elenchi di nomi e cognomi usa fonti aperte con licenza compatibile (es. dati ISTAT o liste open su GitHub); annota fonte e licenza in `README.md`. Se non trovi una fonte affidabile, crea un elenco iniziale ragionevole e segnalalo.

## 3. Fase 1 — Estrazione

- Usa `page.get_text("words")` (o `"rawdict"` se serve precisione al carattere) per ottenere ogni parola con il suo rettangolo, blocco e riga.
- Ricostruisci per ogni pagina un testo continuo con una mappa **offset carattere → parola/rettangolo**, così i risultati del modello (che lavora su offset) si traducono in rettangoli.
- Gestisci: parole spezzate a fine riga con trattino, testo su più colonne (rispetta l'ordine dei blocchi), tabelle, testo ruotato.
- **Pagine senza testo estraibile** (scansioni) o con immagini grandi: segnalale all'utente come "pagina non analizzabile automaticamente — oscura a mano". Non bloccare l'app.
- Segnala anche testo presente in annotazioni, campi modulo e segnalibri: in export vengono comunque eliminati (§ 6).

**Accettazione**: su un PDF di prova con due colonne e un nome spezzato a fine riga, la mappa offset→rettangoli è corretta (test).

## 4. Fase 2 — Rilevamento

Ogni rilevatore restituisce candidati `Detection(page, rects, text, source, score, reason)`.

### 4.1 GLiNER
- Modello multilingue (es. `urchade/gliner_multi-v2.1` o una variante PII; scegli dopo un piccolo confronto sui PDF di test e motiva la scelta).
- Etichette: `["persona"]` (prova anche `"person"` e tieni quella che rende meglio).
- Testo a blocchi entro il limite di token del modello, con sovrapposizione tra blocchi e deduplicazione.

### 4.2 Regole
- **Titoli**: `Sig.`, `Sig.ra`, `Dott.`, `Dott.ssa`, `Avv.`, `Ing.`, `Prof.`, `Prof.ssa`, `Arch.`, `Geom.`, `Rag.`, `Egr.`, `Gent.ma`, `Spett.le` seguiti da 1–3 parole maiuscole → candidato forte.
- **Elenchi**: parola maiuscola presente in `nomi_it.txt` seguita da una presente in `cognomi_it.txt` (o viceversa) → candidato forte.
- Forme da supportare: `MARIO ROSSI`, `Rossi Mario`, `Rossi M.`, `M. Rossi`, `De Luca`, `Dell'Acqua`, `D'Angelo`, `Di Giovanni`, nomi doppi (`Maria Grazia`), nomi stranieri (affidati soprattutto a GLiNER).
- Frasi tipiche: "nato/a a … il", "il/la sottoscritto/a", "in qualità di", "firmato" → aumentano la confidenza del nome vicino.

### 4.3 Propagazione
Per ogni nome confermato (NERO), cerca in tutto il documento le altre occorrenze: nome completo, solo cognome, iniziale + cognome, maiuscole. Le occorrenze del solo cognome diventano NERO se il cognome non è anche una parola comune, altrimenti GIALLO.

### 4.4 Classificazione NERO / GIALLO

Regole esplicite, con soglie in `config.toml`:

- **NERO** se almeno uno:
  - GLiNER con punteggio ≥ `soglia_nero` (default 0.70) e la parola non è in `parole_comuni_ambigue.txt`;
  - regola dei titoli;
  - nome + cognome dagli elenchi;
  - due rilevatori indipendenti concordano.
- **GIALLO** se almeno uno:
  - GLiNER con punteggio tra `soglia_giallo` (default 0.35) e `soglia_nero`;
  - parola in `parole_comuni_ambigue.txt` (es. "Rosa", "Bianco", "Marino", "Costa");
  - parola maiuscola singola presente negli elenchi ma senza altro contesto (anche a inizio frase);
  - nome di persona dentro un toponimo o un ente: "Via Garibaldi", "Piazza Matteotti", "Ospedale San Raffaele", "Liceo Galilei";
  - un solo rilevatore debole.
- Sotto `soglia_giallo` → ignorato.
- Ogni `Detection` conserva il motivo (`reason`), mostrato nell'interfaccia al passaggio del mouse.

**Accettazione**: sui PDF di test (§ 8) richiamo dei nomi certi ≥ 98% contando NERO+GIALLO; ogni caso ambiguo previsto dai test finisce in GIALLO e non in "ignorato".

## 5. Fase 3 — Interfaccia di revisione

App web locale (FastAPI su `127.0.0.1`, porta configurabile), avviata con un comando (`anonimizzatore` o `python -m anonimizzatore`) che apre il browser.

- Caricamento PDF con drag & drop o selettore file. Il file resta in memoria / cartella temporanea della sessione.
- Pagine mostrate come immagini (render PyMuPDF) con i rettangoli sovrapposti in HTML/SVG, nei colori del § 1.
- Interazioni:
  - clic su un rettangolo → cambia stato NERO → GIALLO → SCARTATO → NERO;
  - tasti rapidi: `N` nero, `G` giallo, `S` scarta sul rettangolo selezionato;
  - trascinare con il mouse → nuova zona NERA manuale;
  - "applica a tutte le occorrenze": la decisione su un testo vale per tutte le sue occorrenze nel documento;
  - pannello laterale con l'elenco dei rilevamenti raggruppati per testo (es. "Rossi — 12 occorrenze"), filtrabile per categoria, con navigazione alla pagina;
  - contatori in alto: neri, gialli da rivedere, pagine senza testo.
- Annulla/ripeti.
- Salvataggio/caricamento della sessione di revisione in un file locale (solo coordinate e stati; contiene testo sensibile, quindi avvisa l'utente).

## 6. Fase 4 — Export sicuro

### 6.1 Procedura (in quest'ordine)

1. Apri una **copia** del PDF originale, con le pagine ruotate già raddrizzate (`extract.upright`): altrimenti le zone cadono nel punto sbagliato.
2. Per ogni zona NERA (e GIALLA se l'utente sceglie di annerirla) aggiungi `page.add_redact_annot(rect + margine, fill=(0, 0, 0))`, con un margine di 1–2 pt per coprire bene ascendenti e discendenti.
3. `page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS, graphics=..., text=...)`: rimuove davvero testo, porzioni di immagini e grafica sotto le zone.
4. **Rasterizza**: renderizza ogni pagina a `dpi_export` (default 300, configurabile 200–400).
5. Se previsto, disegna le evidenziazioni gialle **sull'immagine** (pixel), non come annotazioni.
6. Crea un **documento nuovo vuoto** e per ogni pagina inserisci solo l'immagine, con le stesse dimensioni della pagina originale.
7. Sul nuovo documento: metadati vuoti (`set_metadata({})`), niente XMP (`del_xml_metadata()`), nessun segnalibro, allegato, modulo, annotazione o JavaScript.
8. Salva con `garbage=4, deflate=True, clean=True`, **mai** in modalità incrementale, in un file nuovo (mai sovrascrivere l'originale).
9. Esegui `verify.py` sul file prodotto (§ 6.2). Se una verifica fallisce, cancella il file e mostra l'errore.

Perché la rasterizzazione: anche con `apply_redactions` restano possibili fughe (font incorporati con sottoinsiemi di caratteri, oggetti orfani, testo nascosto, livelli opzionali). Un PDF fatto solo di immagini già oscurate non contiene nulla da recuperare. Il prezzo è che il testo non è più selezionabile; un livello OCR ricostruito dalle immagini oscurate è un'aggiunta possibile in futuro (sarebbe sicuro perché ottenuto dall'immagine già annerita), ma non in v1.

### 6.2 Verifica automatica (`verify.py`)

Sul PDF esportato:
- `page.get_text()` vuoto su ogni pagina (nessun livello di testo);
- nessun font incorporato; ogni pagina contiene esattamente un'immagine;
- nessuna annotazione, campo modulo, file allegato, segnalibro, JavaScript;
- metadati e XMP vuoti;
- un solo `%%EOF` nel file (nessun salvataggio incrementale);
- i byte grezzi del file (anche dopo decompressione degli stream) non contengono nessuno dei testi oscurati (esclusi i nomi della sintassi PDF, come `/Contents`; nei pixel compressi si cercano solo i testi di almeno 8 caratteri, perché quelli brevi compaiono per caso);
- in ogni zona NERA i pixel sono neri (controllo a campione sul render);
- numero e dimensioni delle pagine uguali all'originale.

### 6.3 Gialli non risolti al momento dell'export

Se restano zone gialle, prima di esportare chiedi all'utente:
- **"Annerisci tutti i gialli"** (opzione predefinita, la più sicura);
- **"Esporta con evidenziazione gialla"**: il testo giallo resta leggibile, l'evidenziazione è stampata nell'immagine (utile per far rivedere il documento a un'altra persona);
- **"Annulla"** per tornare alla revisione.

Nome file proposto: `<originale>_anonimizzato.pdf`.

## 7. Configurazione (`config.toml`)

```toml
[detect]
soglia_nero = 0.70
soglia_giallo = 0.35
modello_gliner = "urchade/gliner_multi-v2.1"

[export]
dpi = 300
margine_pt = 1.5
formato_immagine = "png"   # oppure "jpeg"; misura e riporta le dimensioni dei file

[server]
host = "127.0.0.1"
porta = 8765
```

## 8. Test

### 8.1 PDF sintetici (`tests/fixtures/make_pdfs.py`)
Generati con PyMuPDF, solo nomi inventati. Devono coprire:
- lettera formale con "Egr. Avv. Bianchi", firma, "Il sottoscritto Mario Rossi, nato a … il …";
- `MARIO ROSSI` in maiuscolo, `Rossi M.`, `De Luca`, `Dell'Acqua`, `D'Angelo`, nome doppio;
- nome spezzato a fine riga con trattino;
- layout a due colonne e una tabella con nomi nelle celle;
- casi ambigui attesi in GIALLO: "una rosa rossa" vs "la signora Rosa", "Via Garibaldi", "il colore bianco" vs "il dott. Bianco", "Costa" a inizio frase;
- frasi senza nomi che non devono produrre rilevamenti (falsi positivi);
- una pagina solo immagine (deve essere segnalata come non analizzabile);
- metadati compilati (autore, titolo) e un'annotazione con un nome dentro.

### 8.2 Test di sicurezza dell'export (obbligatori, mai disattivati)
Per ogni PDF di test, esporta e verifica tutti i punti del § 6.2, più:
- estrazione con un secondo strumento (es. `pypdf`) → nessun testo;
- nessuno dei nomi originali presente nel file, né in chiaro né negli stream decompressi;
- l'annotazione e i metadati originali sono spariti.

## 9. Ordine di lavoro

1. Struttura del progetto, dipendenze, `download_models.py`, generatore di PDF di test.
2. Estrazione (§ 3) + test.
3. Export sicuro e `verify.py` (§ 6), con zone inserite a mano nei test. **Va fatto prima del rilevamento**, così la garanzia di sicurezza esiste fin dall'inizio.
4. Rilevamento e classificazione (§ 4) + test di qualità con un piccolo report di richiamo/precisione.
5. Interfaccia di revisione (§ 5).
6. `README.md`: installazione, primo download dei modelli, uso, limiti noti (scansioni non analizzate, testo non selezionabile nell'export), fonti e licenze di modelli ed elenchi.

A fine di ogni passo: test verdi e un breve riepilogo all'utente.

## 10. Estensioni future (non in v1)

- ~~OCR locale per le pagine scansionate~~ (fatto).
- Livello OCR ricostruito dalle immagini già oscurate, per rendere selezionabile il testo rimasto.
- Altri rilevatori: codice fiscale, IBAN, email, telefono, indirizzi.
- Revisione dei soli casi GIALLI con un LLM locale (Ollama), sempre offline.
