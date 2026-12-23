@echo off
rem One-time setup, also called by "Start Sky Agent.bat": Python (if it is missing), .venv and the packages.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto packages
py -3.13 -c "" >nul 2>&1
if errorlevel 1 (
    echo Python 3.13 is missing. Installing it from python.org with winget...
    winget install --id Python.Python.3.13 --exact --source winget --scope user
)
set "PYTHON=py -3.13"
py -3.13 -c "" >nul 2>&1
if errorlevel 1 set PYTHON="%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
%PYTHON% -m venv .venv
if errorlevel 1 (
    echo Please install Python 3.13 from https://www.python.org/downloads/ and start this again.
    pause
    exit /b 1
)
:packages
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
    echo The packages could not be installed. Please check your internet connection and start this again.
    pause
    exit /b 1
)
copy /y requirements.txt ".venv\installed.txt" >nul
