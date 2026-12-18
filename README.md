# Anonimizzatore PDF

**Autori:** Enrico Bassi e Liceo Norberto Rosa

Apre un PDF, trova i nomi di persona e produce un nuovo PDF in cui sono oscurati in modo permanente:

- **nero**: nomi e cognomi riconosciuti con certezza, eliminati dal documento;
- **giallo**: casi ambigui (per esempio "Rosa", "Costa", "Via Garibaldi"), da rivedere a mano.

Il documento resta sul computer: il programma non usa servizi esterni e, dopo l'installazione, funziona senza Internet. Legge anche le scansioni, con l'OCR.

Oscura **solo i nomi di persona**. Codici fiscali, indirizzi, date, telefoni ed e-mail vanno coperti a mano, trascinando il mouse sulla pagina.

## Installazione

Servono Windows, circa 2,5 GB liberi e una connessione a Internet solo per il primo avvio.

1. Installa [uv](https://docs.astral.sh/uv/), che procura da solo Python e le librerie. Apri PowerShell dal menu Start ed esegui:

   ```powershell
   winget install --id astral-sh.uv -e
   ```

2. Scarica [lo ZIP](https://github.com/AI-Scuola/anonimizzatore-pdf/archive/refs/heads/main.zip) ed estrailo.
3. Fai doppio clic su `Avvia Anonimizzatore.bat`. La prima volta scarica librerie, modello di riconoscimento dei nomi (1,2 GB) e dati per l'OCR in italiano e inglese. Se il download si interrompe, riapri lo stesso file.

Servono alcuni minuti, di più se la connessione è lenta. Per disinstallare, cancella la cartella; per togliere anche la copia delle librerie conservata da uv, esegui prima `uv cache clean`.

## Uso

Fai doppio clic su `Avvia Anonimizzatore.bat`: si apre il browser su `http://127.0.0.1:8765/`. Per chiudere il programma, chiudi la finestra nera.

1. **Apri PDF** (o trascinalo nella finestra). Dopo l'avvio il modello impiega circa mezzo minuto a caricarsi; poi l'analisi richiede meno di un secondo per le pagine con testo e circa 5 secondi per quelle scansionate.
2. **Rivedi**:
   - clic (o `Invio`) su una zona: nero → giallo → scartato;
   - `N` / `G` / `S` sulla zona selezionata; con `Maiusc` la scelta vale per tutte le occorrenze dello stesso testo;
   - trascina sulla pagina per aggiungere una zona nera; `Canc` elimina una zona aggiunta a mano;
   - nel pannello a destra i nomi trovati sono raggruppati per testo, con i pulsanti N/G/S per tutte le occorrenze;
   - `Ctrl+Z` / `Ctrl+Y` annulla e ripete.
3. **Esporta PDF anonimizzato**. Se restano zone gialle puoi scegliere se annerirle (scelta consigliata) oppure lasciarle evidenziate in giallo e leggibili.

**Salva revisione / Carica revisione** salvano e ricaricano le tue decisioni in un file `.json`. Quel file contiene i nomi trovati: conservalo con la stessa cura del documento.

## Perché l'export non si può "annullare"

Il PDF esportato non contiene più il documento originale:

1. il testo, le immagini e la grafica sotto le zone nere vengono **eliminati** (redazione vera, non un rettangolo disegnato sopra);
2. ogni pagina viene trasformata in un'**immagine**, con i neri dipinti direttamente sui pixel;
3. si crea un **PDF nuovo** che contiene solo quelle immagini: nessun livello di testo, font, metadati, annotazioni, commenti, campi modulo, allegati, segnalibri o salvataggi precedenti.

Prima di consegnare il file, `verify.py` controlla automaticamente tutto questo: assenza di testo e font, una sola immagine per pagina, metadati vuoti, un solo `%%EOF`, nessun nome oscurato nei byte del file (anche decompressi) e zone nere davvero nere. Se un controllo fallisce, il file non viene prodotto.

**Effetto collaterale**: nel PDF esportato il testo non è selezionabile né ricercabile.

## Scansioni (OCR)

- Le pagine **senza testo** vengono lette interamente con l'OCR.
- Le pagine con testo e **immagini grandi** (es. una scansione con un'intestazione digitata) vengono lette con l'OCR solo dove non c'è già testo.
- Prima dell'OCR l'immagine viene ripulita dai puntini della scansione (binarizzazione + filtro mediano; si disattiva con `riduci_rumore = false`).
- Le pagine lette con l'OCR hanno un'etichetta nella revisione; le zone nere trovate lì ricevono un margine più ampio (`margine_ocr_pt`), perché le posizioni dell'OCR sono meno precise.
- Le pagine ruotate vengono raddrizzate prima dell'analisi. Se però il testo scansionato è di traverso, l'OCR non lo legge: ruota prima la pagina con un altro programma.
- Il testo dell'OCR resta solo in memoria: non viene mai scritto nel PDF, né in quello originale né in quello esportato.
- I PDF scansionati che contengono già un livello di testo OCR vengono letti direttamente, senza rifare l'OCR.

Parametri nella sezione `[ocr]` di `config.toml` (lingua, risoluzione, soglia per le immagini grandi).

## Limiti noti

- L'OCR può sbagliare lettere ("Rossi" → "Rossl") o saltare righe su scansioni rovinate, storte o a bassa risoluzione: controlla con più attenzione le pagine con l'etichetta OCR, e annerisci a mano ciò che manca.
- Scrittura a mano e firme non vengono riconosciute: vanno oscurate a mano.
- Annotazioni, campi modulo, allegati, segnalibri e metadati non vengono analizzati: l'esportazione li elimina, compreso ciò che è scritto nei campi di un modulo.
- I PDF protetti da password non si aprono: salvane prima una copia senza password. Il limite è di 200 MB.
- Il riconoscimento non è perfetto: rivedi sempre il documento prima di esportarlo.
- Oscurare i nomi non basta sempre a rendere anonimo un documento: ruolo, classe o circostanze possono far riconoscere una persona. Prima di pubblicare un atto, valuta anche questo, se serve con il DPO della scuola.

## Come funziona il riconoscimento

| Fonte | Cosa fa |
|---|---|
| Modello GLiNER | trova i nomi di persona, anche quelli che non sono negli elenchi |
| Titoli | `Sig.`, `Dott.ssa`, `Avv.`, `Ing.`, "il sottoscritto"… seguiti da un nome → nero |
| Elenchi | nome + cognome presenti in `data/nomi_it.txt` e `data/cognomi_it.txt` → nero |
| Iniziali | `M. Rossi`, `Rossi M.` → nero |
| Toponimi | nomi dentro vie, piazze ed enti ("Via Garibaldi") → sempre giallo |
| Parole ambigue | `data/parole_comuni_ambigue.txt` ("Rosa", "Costa"…) da sole → giallo |
| Propagazione | un nome oscurato viene cercato in tutto il documento (anche solo il cognome o in maiuscolo) |

Le soglie del modello (`soglia_nero`, `soglia_giallo`), la risoluzione dell'export (`dpi`) e gli altri parametri sono in `config.toml`. Gli elenchi in `data/` si possono ampliare liberamente, un nome per riga.

## Sviluppo

| Comando | Cosa fa |
|---|---|
| `uv run anonimizzatore` | Avvia il programma. Con `--no-model` usa solo regole ed elenchi; con `--no-browser` non apre il browser. |
| `uv run python scripts/download_models.py` | Scarica modello e dati OCR in `models/`. Con `--solo-ocr` scarica solo i dati OCR. |
| `uv run pytest` | Esegue i test. Quelli che usano il modello o l'OCR vengono saltati se i file non sono stati scaricati. |

A parte `download_models.py` e l'installazione delle librerie, niente usa la rete: in esecuzione sono impostati `HF_HUB_OFFLINE=1` e `TRANSFORMERS_OFFLINE=1`, e il server accetta solo connessioni locali.

- `tests/fixtures/make_pdfs.py` genera i PDF di prova, con soli nomi inventati (`uv run python tests/fixtures/make_pdfs.py` li salva in `tests/fixtures/out/`).
- `tests/test_export_security.py` contiene i test di sicurezza dell'export: non vanno mai disattivati.
- `tests/test_ocr.py` verifica l'OCR su scansioni sintetiche con rumore, e rilegge con l'OCR i PDF esportati per controllare che i nomi non siano più leggibili.
- `scripts/try_detect.py` stampa i rilevamenti sui PDF di prova.
- Le regole di progetto per Claude Code sono in `CLAUDE.md`, la specifica in `SPEC.md`.
- `src/anonimizzatore/static/stile.css`, `font/` e `logo/` sono copie dell'[immagine coordinata](https://github.com/AI-Scuola/aiascuola/tree/main/immagine-coordinata): non si modificano qui.
- Dopo aver clonato il repository, un doppio clic su `Attiva sincronizzazione.bat` allinea ogni commit con GitHub.

Fa parte di [AI a Scuola](https://github.com/AI-Scuola/aiascuola), la raccolta di software per le scuole.

## Fonti e licenze

Copyright © 2026 Enrico Bassi e Liceo Norberto Rosa.

Anonimizzatore PDF è software libero, distribuito con licenza [GNU AGPL-3.0](LICENSE): puoi usarlo, modificarlo e ridistribuirlo. Se distribuisci una versione modificata, o la fai usare ad altri in rete, devi renderne disponibile il codice con la stessa licenza. Il programma è fornito senza garanzie.

La licenza non riguarda il logo del Liceo Norberto Rosa, né i componenti di terzi, che mantengono le proprie:

- OCR: [Tesseract](https://github.com/tesseract-ocr/tesseract) (Apache-2.0), già incluso in PyMuPDF: non va installato a parte; dati linguistici `tessdata_best` (Apache-2.0).
- Modello: [`urchade/gliner_multi-v2.1`](https://huggingface.co/urchade/gliner_multi-v2.1), licenza Apache-2.0, con il tokenizer di `microsoft/mdeberta-v3-base` (MIT).
- Elenchi di nomi, cognomi e parole ambigue: elenchi iniziali compilati a mano per questo progetto (nomi e cognomi italiani comuni), da ampliare. Se usi fonti esterne (es. dati ISTAT), annotane qui fonte e licenza.
- Librerie principali: PyMuPDF (AGPL-3.0 o licenza commerciale Artifex), GLiNER (Apache-2.0), FastAPI (MIT).
- Carattere Titillium Web: SIL Open Font License, testo in `src/anonimizzatore/static/font/LICENZA-OFL.txt`.
