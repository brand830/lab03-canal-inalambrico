@echo off
rem Abre el panel web del LAB 03 (doble clic).
rem Elige solo la version de UHD que sirve para el USRP elegido, si en la PC hay varias
rem (ver instalar_uhd.bat). Sin UHD funciona solo la simulacion.
rem Para controlarlo desde otra PC o el celular:  iniciar_panel.bat --red
cd /d "%~dp0"
set "PY=%USERPROFILE%\radioconda\python.exe"
if not exist "%PY%" set "PY=%USERPROFILE%\miniconda3\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -m lab.lanzador %*
if errorlevel 1 pause
