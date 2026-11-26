@echo off
rem Abre el panel web del LAB 03. Usa el Python de radioconda si existe (USRP);
rem si no, el Python del sistema (solo simulacion).  Doble clic para iniciar.
rem Para controlarlo desde otra PC o el celular:  iniciar_panel.bat --red
cd /d "%~dp0"
set "PY=%USERPROFILE%\radioconda\python.exe"
if not exist "%PY%" set "PY=%USERPROFILE%\miniconda3\python.exe"
if not exist "%PY%" set "PY=python"
echo Usando: %PY%
"%PY%" panel.py %*
if errorlevel 1 pause
