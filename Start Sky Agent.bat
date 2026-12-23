@echo off
rem Starts Sky Agent. The first time it sets everything up; the offline AI is then downloaded by the program itself.
cd /d "%~dp0"
fc /b requirements.txt ".venv\installed.txt" >nul 2>&1
if errorlevel 1 (
    echo Setting up Sky Agent. This is needed only once and takes a minute or two.
    call "%~dp0setup.bat"
    if errorlevel 1 exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m skyagent
