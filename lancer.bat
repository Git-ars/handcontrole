@echo off
setlocal
cd /d "%~dp0"
title handcontrole

if exist ".venv\installe.txt" goto lancer

set "PYTHON="
py -3 -c "import sys, tkinter; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PYTHON=py -3"
if not defined PYTHON python -c "import sys, tkinter; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PYTHON=python"
if not defined PYTHON (
    echo Python 3.10 ou plus recent est necessaire.
    echo Installe-le depuis https://www.python.org/downloads/ puis relance ce fichier.
    pause
    exit /b 1
)

echo Premiere utilisation : installation en cours, quelques minutes...
%PYTHON% -m venv .venv || goto echec
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto echec
echo ok> ".venv\installe.txt"

:lancer
if "%~1"=="--installer-seulement" exit /b 0
".venv\Scripts\python.exe" -m handcontrole || goto echec
exit /b 0

:echec
echo.
echo Une erreur est survenue. Copie le texte ci-dessus pour la signaler.
if not "%~1"=="--installer-seulement" pause
exit /b 1
