@echo off
rem Instala UNA sola vez por PC un segundo UHD (4.10) en el entorno "lab03uhd" de radioconda.
rem Asi la PC tiene UHD 4.8 (radioconda) y UHD 4.10, y el panel y los scripts usan solos
rem el que sirva para cada USRP (cada USRP solo funciona con el UHD de su FPGA).
rem No modifica radioconda ni los USRP. Requiere internet (unos minutos, ~1 GB).
cd /d "%~dp0"
set "BASE=%USERPROFILE%\radioconda"
if not exist "%BASE%\python.exe" goto sin_radioconda
set "MAMBA=%BASE%\Scripts\mamba.exe"
if not exist "%MAMBA%" set "MAMBA=%BASE%\Scripts\conda.exe"
if exist "%BASE%\envs\lab03uhd\python.exe" goto ya_existe
echo Instalando UHD 4.10 en el entorno lab03uhd. Espere unos minutos...
"%MAMBA%" create -y -n lab03uhd -c conda-forge python=3.12 uhd=4.10.0.0 numpy scipy pyyaml matplotlib plotly
if errorlevel 1 goto fallo
goto revisar
:ya_existe
echo El entorno lab03uhd ya existe: no hay que instalar nada.
:revisar
echo.
"%BASE%\python.exe" -m lab.uhd_auto --refrescar
echo.
echo Listo. Abra el panel con iniciar_panel.bat
pause
exit /b 0
:sin_radioconda
echo No se encontro radioconda en %BASE%
echo Instalelo primero desde https://github.com/ryanvolz/radioconda/releases
pause
exit /b 1
:fallo
echo La instalacion fallo. Revise la conexion a internet y vuelva a ejecutar este archivo.
pause
exit /b 1
