@echo off
setlocal
cd /d "%~dp0"
title handcontrole

fc /b requirements.txt ".venv\installe.txt" >nul 2>&1 && goto lancer

set "PYTHON="
py -3 -c "import sys, tkinter; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PYTHON=py -3"
if not defined PYTHON python -c "import sys, tkinter; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PYTHON=python"
if not defined PYTHON (
    echo Python 3.10 ou plus recent est necessaire.
    echo Installe-le depuis https://www.python.org/downloads/ puis relance ce fichier.
    pause
    exit /b 1
)

echo Installation en cours, quelques minutes la premiere fois...
if not exist ".venv\Scripts\pythonw.exe" %PYTHON% -m venv .venv || goto echec
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto echec
".venv\Scripts\python.exe" -m handcontrole --preparer || goto echec
copy /y requirements.txt ".venv\installe.txt" >nul || goto echec

:lancer
if "%~1"=="--installer-seulement" exit /b 0
rem pythonw : pas de terminal. Cette fenetre se ferme tout de suite.
start "" ".venv\Scripts\pythonw.exe" -m handcontrole
exit /b 0

:echec
echo.
echo Une erreur est survenue. Copie le texte ci-dessus pour la signaler.
if not "%~1"=="--installer-seulement" pause
exit /b 1
