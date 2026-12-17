@echo off
title Anonimizzatore PDF
cd /d "%~dp0"
where uv >nul 2>nul || (
  echo Serve uv: installalo come spiegato nel README, poi riapri questo file.
  pause
  exit /b 1
)

set "MANCA="
if not exist "models\urchade__gliner_multi-v2.1\model.safetensors" set "MANCA=1"
if not exist "models\tessdata\ita.traineddata" set "MANCA=1"
if not exist "models\tessdata\eng.traineddata" set "MANCA=1"
if defined MANCA (
  echo Primo avvio: scarico le librerie e i modelli, circa 1,5 GB. Serve Internet solo adesso.
  uv run --no-dev python scripts\download_models.py || (
    echo Download non riuscito: controlla la connessione e riapri questo file.
    pause
    exit /b 1
  )
)
uv run --no-dev anonimizzatore
pause
