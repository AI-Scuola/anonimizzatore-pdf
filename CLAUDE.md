# Anonimizzatore PDF locale — regole di progetto

App desktop/locale che legge un PDF, trova i nomi di persona e produce un PDF anonimizzato:
- **nomi e cognomi certi → coperti in nero** (oscuramento irreversibile);
- **casi ambigui → evidenziati in giallo** per la revisione dell'utente.

La specifica completa, le fasi di lavoro e i criteri di accettazione sono in `SPEC.md`. Leggila prima di iniziare e procedi una fase alla volta.

## Regole non negoziabili

1. **Tutto in locale, offline.** Nessuna chiamata di rete a runtime: niente API cloud, niente LLM (né remoti né locali, in questa versione), niente telemetria. I modelli si scaricano una sola volta con `scripts/download_models.py`; a runtime imposta `HF_HUB_OFFLINE=1` e `TRANSFORMERS_OFFLINE=1`. Il server web ascolta solo su `127.0.0.1`.
2. **L'export non deve permettere di recuperare il testo oscurato.** Il PDF esportato viene ricostruito da immagini delle pagine già oscurate: nessun livello di testo, nessun oggetto originale, nessun metadato, nessun salvataggio incrementale. Un rettangolo nero disegnato sopra il testo NON è un oscuramento e non va mai usato come tale. Vedi `SPEC.md` § Export sicuro.
3. **Non leggere documenti reali.** Sviluppa e testa solo con PDF sintetici generati dai test, con nomi inventati. Non aprire, stampare o riassumere PDF dell'utente presenti sul disco.
4. **Nessun contenuto dei documenti nei log.** I log registrano conteggi, pagine, tempi ed errori, mai il testo trovato. Niente testo dei documenti in messaggi d'errore, eccezioni o file temporanei persistenti.
5. **File temporanei**: solo in una cartella temporanea dedicata alla sessione, cancellata alla chiusura e all'avvio successivo.
6. **Meglio un nero in più che un nome in chiaro.** Quando una regola è incerta, il caso diventa giallo, non viene ignorato.

## Stack

- Python 3.11+, gestione dipendenze con `uv` (o `pip` + `pyproject.toml`).
- **PyMuPDF** (`pymupdf`) per lettura, rendering, oscuramento ed export.
- **GLiNER** per il riconoscimento dei nomi (modello multilingue; verifica e annota la licenza del modello scelto in `README.md`).
- Regole ed elenchi di nomi/cognomi italiani (vedi `SPEC.md`).
- **FastAPI** + frontend HTML/JS senza framework per l'interfaccia di revisione, servito in locale.
- **pytest** per i test.

## Modo di lavorare

- Una fase di `SPEC.md` alla volta; a fine fase esegui i test e riassumi cosa funziona e cosa no.
- I test di sicurezza dell'export (`tests/test_export_security.py`) devono passare sempre: non vanno mai disattivati o indeboliti per far passare altro.
- Soglie, liste e parametri in `config.toml`, non nel codice.
- Aspetto: segui l'immagine coordinata di AI a Scuola (https://github.com/AI-Scuola/aiascuola/tree/main/immagine-coordinata). `static/stile.css`, `static/font/` e `static/logo/` sono copie: non modificarle qui.
- Codice e commenti in inglese, interfaccia e messaggi all'utente in italiano.
