@echo off
cd /d "%~dp0"
copy /y ".githooks\post-commit" ".git\hooks\post-commit" >nul && (
  echo Sincronizzazione attiva: ogni commit verra' allineato con GitHub.
) || echo Attivazione non riuscita: esegui questo file dalla cartella del repository.
pause
